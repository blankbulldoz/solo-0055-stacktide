"""暴力刻度举证器：用逐刻度枚举 + 逐轮竞赛独立重放整个排程。

与 oracle 的“排序占用段 + 碰撞推进”不同，本模块对视野内每个整数刻度 t
和每个合格池直接做可行性判定：
  * 计算窗 [t, t+L) 不得与维护窗或既有计算占用在 cpu/内存任一维超载；
  * 非本地输入按 (就绪刻度, 源 id) 排序后在入口单通道上逐段排队，
    全部搬运必须在 t 之前（不含 t）到齐；
  * t 不得早于释放刻度与上游发布刻度。
每个池取首个可行刻度后，再按 (开始, 完成, 池 id) 择池；每轮就绪任务按
(开始, -依赖秩, 完成, 任务 id) 取赢家，完整复刻确定性择局，但实现路径
与 oracle 完全不同，两套算法必须产出同一份排程。
"""

from .oracle import Scenario, dependency_bound, duration

HORIZON = 40


def _segments_overlap(left_a, right_a, left_b, right_b):
    return left_a < right_b and left_b < right_a


def _compute_feasible(pool, step, start, length, allocations):
    """R02/R03/R06/R07：逐既有占用核对两维容量与维护窗（半开，端点可相接）。"""
    end = start + length
    for blackout_start, blackout_end in pool['blackouts']:
        if _segments_overlap(start, end, blackout_start, blackout_end):
            return False, ('maintenance', blackout_start, blackout_end)
    for row in allocations:
        if not _segments_overlap(start, end, row['start'], row['end']):
            continue
        if row['cpu'] + step['cpu'] > pool['cpu']:
            return False, ('cpu', row['start'], row['end'])
        if row['memory'] + step['memory'] > pool['memory']:
            return False, ('memory', row['start'], row['end'])
    return True, None


def _queue_transfers(step, dest, publications, reservations):
    """R04：把该尝试的非本地输入在入口队列里逐段摆放，返回到齐刻度与搬运段。"""
    cursor_rows = [dict(move) for move in reservations]
    landed = 0
    moves = []
    for source, size in sorted(step['inputs'],
                               key=lambda edge: (publications[edge[0]]['end'], edge[0])):
        ready = publications[source]['end']
        origin = publications[source]['pool']
        arrival = ready
        if size and origin != dest['id']:
            length = duration(size, dest['bandwidth'])
            probe = ready
            while True:
                move_end = probe + length
                clash = next((row for row in cursor_rows
                              if _segments_overlap(probe, move_end,
                                                   row['start'], row['end'])), None)
                if clash is None:
                    break
                probe = clash['end']
            arrival = probe + length
            cursor_rows.append({'step': step['id'], 'start': probe, 'end': arrival})
            moves.append((source, probe, arrival))
        landed = max(landed, arrival)
    return landed, tuple(moves)


def earliest_witness(scenario, step, waiting_release, publications, allocations, ingress):
    """逐刻度暴力搜索每个合格池的首次可行刻度，再按 (开始,完成,池) 择局。

    返回 {'pool','start','end','landed','moves','per_pool':{池: 举证}}。
    per_pool 保留每个池被否决刻度的首个原因，作为可复现反例证据；
    没有任何可行池时 pool 为 None。
    """
    best = None
    per_pool = {}
    for pool in scenario.eligible(step):
        length = duration(step['work'], pool['rate'])
        pool_rows = allocations[pool['id']]
        blocked = {}
        candidate = None
        for tick in range(waiting_release, HORIZON + 1):
            if tick + length > HORIZON + 1:
                break
            upstream_ready = max((publications[src]['end'] for src, _ in step['inputs']),
                                 default=0)
            if tick < upstream_ready:
                blocked.setdefault(tick, ('upstream', upstream_ready))
                continue
            landed, moves = _queue_transfers(
                step, pool, publications, ingress[pool['id']])
            if landed > tick:
                blocked.setdefault(tick, ('ingress', landed))
                continue
            ok, reason = _compute_feasible(pool, step, tick, length, pool_rows)
            if not ok:
                blocked.setdefault(tick, reason)
                continue
            candidate = {'pool': pool['id'], 'start': tick, 'end': tick + length,
                         'landed': landed, 'moves': moves}
            break
        per_pool[pool['id']] = {'first_feasible': candidate,
                                'first_blocked_ticks': sorted(blocked.items())[:4]}
        if candidate is not None and (best is None or
                                      (candidate['start'], candidate['end'], candidate['pool'])
                                      < (best['start'], best['end'], best['pool'])):
            best = candidate
    if best is None:
        return {'pool': None, 'start': None, 'end': None, 'landed': None,
                'moves': (), 'per_pool': per_pool}
    return {**best, 'per_pool': per_pool}


def independent_replay(raw_scenario):
    """用暴力刻度举证逐轮重放排程，返回每次决策的独立举证与最终资源表。"""
    scenario = Scenario(raw_scenario)
    bound = dependency_bound(scenario)

    allocations = {pool_id: [] for pool_id in scenario.pools}
    ingress = {pool_id: [] for pool_id in scenario.pools}
    publications, terminal = {}, {}
    attempts_count = {key: 0 for key in scenario.steps}
    waiting = {key: scenario.steps[key]['release'] for key in scenario.steps}
    findings = []

    while waiting:
        contest = []
        for key in scenario.order:
            if key not in waiting:
                continue
            step = scenario.steps[key]
            blocked_upstream = [src for src, _ in step['inputs']
                                if src in terminal and src not in publications]
            if blocked_upstream:
                terminal[key] = {'status': 'blocked', 'causes': list(blocked_upstream)}
                waiting.pop(key)
                continue
            if any(src not in publications for src, _ in step['inputs']):
                continue
            number = attempts_count[key] + 1
            witness = earliest_witness(
                scenario, step, waiting[key], publications, allocations, ingress)
            if witness['pool'] is None:
                terminal[key] = {'status': 'ineligible', 'causes': []}
                waiting.pop(key)
                findings.append({'step': key, 'attempt': number, 'ineligible': True,
                                 'per_pool': witness['per_pool']})
                continue
            order_key = (witness['start'], -bound['rank'][key], witness['end'], key)
            contest.append((order_key, key, number, witness))
        if not contest:
            if not waiting:
                break
            # 固定点传播：与 oracle 同语义，按拓扑序级联结算 blocked
            progressed = False
            for key in scenario.order:
                if key not in waiting:
                    continue
                step = scenario.steps[key]
                blocked_upstream = [src for src, _ in step['inputs']
                                    if src in terminal and src not in publications]
                if blocked_upstream:
                    terminal[key] = {'status': 'blocked', 'causes': list(blocked_upstream)}
                    waiting.pop(key)
                    progressed = True
            if progressed:
                continue
            raise RuntimeError('暴力重放：就绪前沿为空但仍有等待任务')
        order_key, key, number, witness = min(contest, key=lambda entry: entry[0])
        step = scenario.steps[key]
        success = number > step['failures']
        can_retry = (not success) and number <= step['retries']
        outcome = 'succeeded' if success else 'retry' if can_retry else 'failed'
        findings.append({
            'step': key, 'attempt': number, 'winner_key': order_key,
            'contest': [entry[0] for entry in contest],
            'witness': witness, 'outcome': outcome,
        })
        row = {'step': key, 'attempt': number, 'pool': witness['pool'],
               'start': witness['start'], 'end': witness['end'],
               'cpu': step['cpu'], 'memory': step['memory'], 'outcome': outcome}
        allocations[witness['pool']].append(row)
        for source, move_start, move_end in witness['moves']:
            size = next(size for src, size in step['inputs'] if src == source)
            ingress[witness['pool']].append({
                'step': key, 'attempt': number, 'source': source,
                'origin': publications[source]['pool'],
                'destination': witness['pool'], 'size': size,
                'ready': publications[source]['end'],
                'start': move_start, 'end': move_end})
        attempts_count[key] = number
        if success:
            publications[key] = {'pool': witness['pool'], 'end': witness['end']}
        if not can_retry:
            terminal[key] = {'status': outcome, 'causes': []}
        waiting.pop(key)
        if can_retry:
            waiting[key] = witness['end'] + step['backoff']

    return {'scenario': scenario, 'bound': bound, 'findings': findings,
            'allocations': allocations, 'ingress': ingress,
            'publications': publications, 'terminal': terminal}


def compare_report(raw_scenario, report):
    """把暴力重放结果与受审报告逐尝试对比，产出带规则编号的违规清单。"""
    replay = independent_replay(raw_scenario)
    violations = []
    for finding in replay['findings']:
        step_id, attempt = finding['step'], finding['attempt']
        if finding.get('ineligible'):
            view = report['steps'].get(step_id)
            if view and view['attempts']:
                violations.append({
                    'rule': 'R10', 'step': step_id, 'attempt': attempt,
                    'kind': 'ineligible-but-scheduled',
                    'message': f'{step_id} 无任何可行池，报告却安排了尝试',
                    'counterexample': finding['per_pool'],
                })
            continue
        witness = finding['witness']
        view = report['steps'].get(step_id)
        row = next((item for item in view['attempts']
                    if item['attempt'] == attempt), None) if view else None
        if row is None:
            violations.append({
                'rule': 'R09', 'step': step_id, 'attempt': attempt,
                'kind': 'missing-attempt',
                'message': f'{step_id} 第 {attempt} 次尝试在独立重放中必然发生，报告却缺失',
            })
            continue
        reported = (row['pool'], row['start'], row['end'])
        expected = (witness['pool'], witness['start'], witness['end'])
        if reported == expected:
            # 起点与择池一致，再独立核对入口搬运段的形状
            placement_moves = {(m['source'], m['start'], m['end'])
                               for m in row['placement']['transfers']}
            rebuilt = set(witness['moves'])
            if placement_moves != rebuilt:
                violations.append({
                    'rule': 'R04', 'step': step_id, 'attempt': attempt,
                    'kind': 'transfer-shape',
                    'message': '暴力入口复排的搬运 (源,起,止) 与报告记录不一致',
                    'counterexample': {'reported': sorted(placement_moves),
                                       'rebuilt': sorted(rebuilt)},
                })
            continue
        if row['start'] > witness['start']:
            violations.append({
                'rule': 'R10', 'step': step_id, 'attempt': attempt,
                'kind': 'late-but-legal',
                'message': (f'{step_id} 第{attempt}次尝试排在 {row["pool"]}@{row["start"]}，'
                            f'但刻度 {witness["start"]} 在池 {witness["pool"]} 已可行——'
                            f'合法但多等了 {row["start"] - witness["start"]} 刻，'
                            f'违反首次可用区间承诺'),
                'counterexample': {
                    'earliest_pool': witness['pool'], 'earliest_start': witness['start'],
                    'earliest_end': witness['end'], 'landed': witness['landed'],
                    'evidence': witness['per_pool'][witness['pool']],
                },
            })
        elif row['start'] == witness['start']:
            violations.append({
                'rule': 'R09', 'step': step_id, 'attempt': attempt,
                'kind': 'tie-break',
                'message': (f'{step_id} 第{attempt}次尝试择局 {row["pool"]}@{row["start"]}，'
                            f'同刻竞赛赢家应为 {witness["pool"]}（按 (开始,-秩,完成,id)）'),
                'counterexample': {
                    'contest_keys': finding['contest'],
                    'winner_key': finding['winner_key'],
                    'per_pool': witness['per_pool'],
                },
            })
        else:
            violations.append({
                'rule': 'R10', 'step': step_id, 'attempt': attempt,
                'kind': 'impossible-slot',
                'message': (f'{step_id} 第{attempt}次尝试声称 {row["pool"]}@{row["start"]} '
                            f'可行，暴力刻度扫描在该刻度给出否决原因'),
                'counterexample': {
                    'reported': reported,
                    'evidence': witness['per_pool'].get(row['pool']),
                },
            })
    return replay, violations
