"""从已提交结果复原某个择局提交前缀的日历，并试算下一次放置。

定位一律使用引擎提交次序（``Commit.seq``），不使用模拟刻度或事件顺序。
复原时只回放已经选中的放置；候选池摘要保留在对应尝试明细里，不参与占用。
"""
from dataclasses import asdict

from ..model.errors import InputError
from .capacity import event_profile
from .candidates import propose_placements
from .result import candidate_summary
from .state import ScheduleState


def _seq_bounds(result, seq):
    if type(seq) is not int or not 1 <= seq <= len(result.commits):
        raise InputError('commit', f'提交次序需要是 1 到 {len(result.commits)} 之间的整数')


def restore_state(result, seq):
    """重建第 ``seq`` 次择局刚提交后的临时日历索引。

    返回的 :class:`ScheduleState` 可直接交给 :func:`propose_placements`，
    其中出版物只包含该前缀内成功尝试发布的结果。
    """
    _seq_bounds(result, seq)
    state = ScheduleState(result.scenario)
    for commit in result.commits[:seq]:
        state.allocations[commit.row.pool].append(commit.row)
        state.ingress[commit.row.pool].extend(commit.placement.transfers)
        state.attempts[commit.step].append(commit.detail)
        state.events.append((commit.row.start, 'start', commit.step, commit.attempt))
        state.events.append((commit.row.end, commit.outcome, commit.step, commit.attempt))
        if commit.outcome == 'succeeded':
            state.publications[commit.step] = commit.row
        if commit.outcome != 'retry':
            state.terminal[commit.step] = {'status': commit.outcome, 'causes': []}
    return state


def commit_brief(commit):
    return {'seq': commit.seq, 'step': commit.step, 'attempt': commit.attempt,
            'outcome': commit.outcome, 'pool': commit.row.pool,
            'start': commit.row.start, 'end': commit.row.end}


def occupancy_at(result, seq):
    """第 ``seq`` 次提交后每个池的计算区间、入口预留、两维负载与已发布输入。"""
    state = restore_state(result, seq)
    pools = {}
    for pool in result.scenario.pools:
        compute = sorted(state.allocations[pool.id], key=lambda row: (row.start, row.end, row.step))
        ingress = sorted(state.ingress[pool.id], key=lambda move: move.start)
        pools[pool.id] = {
            'pool': pool.id, 'cpu': pool.cpu, 'memory': pool.memory,
            'blackouts': [list(span) for span in pool.blackouts],
            'compute': [asdict(row) for row in compute],
            'ingress': [asdict(move) for move in ingress],
            'load': [{'from': lo, 'to': hi, 'cpu': cpu, 'memory': memory}
                     for lo, hi, cpu, memory in event_profile(compute) if cpu or memory],
        }
    return {'seq': seq, 'located_by': 'engine-submission-order',
            'current': commit_brief(result.commit(seq)), 'pools': pools,
            'publications': {key: {'pool': row.pool, 'start': row.start, 'end': row.end}
                            for key, row in state.publications.items()}}


def trial_next_placement(result, seq, step_id=None):
    """用前缀时刻已发布的输入，沿用当前候选试算入口推算下一次放置。

    未指定 ``step_id`` 时，默认试算第 ``seq`` 次提交所属任务的下一次尝试：
    若刚提交的是待重试失败，则释放刻度为其结束加该任务的 ``backoff``。
    """
    _seq_bounds(result, seq)
    pivot = result.commit(seq)
    step_id = step_id or pivot.step
    step = next((item for item in result.scenario.steps if item.id == step_id), None)
    if step is None:
        raise InputError('step', f'任务 {step_id} 未定义')
    state = restore_state(result, seq)
    prior = [commit for commit in result.commits if commit.step == step_id and commit.seq <= seq]
    number = prior[-1].attempt + 1 if prior else 1
    if prior and prior[-1].outcome == 'retry':
        release = prior[-1].row.end + step.backoff
    else:
        release = step.release
    placements = tuple(propose_placements(result.scenario, step, number, release, state))
    candidates = [candidate_summary(item) for item in placements]
    selected = min(placements, key=lambda item: item.order_key()) if placements else None
    return {'seq': seq, 'step': step_id, 'attempt': number, 'release': release,
            'candidates': candidates,
            'selected': candidate_summary(selected) if selected is not None else None,
            'feasible': bool(placements)}
