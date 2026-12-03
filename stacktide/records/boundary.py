"""排查入口：从一份已核验的报告定位择局提交前缀并试算下一次放置。

请求体为 ``{"report": 报告, "commit": 提交次序, "step": 可选任务 id}``。
报告先经 :func:`stacktide.records.replay.replay` 核对内容标识并完整复算，
再由同一份确定性规则重建提交台账，因此返回的占用与候选都能回溯到报告。
"""
from ..engine.restore import occupancy_at, trial_next_placement
from ..engine.scheduler import submit_schedule
from ..model.document import parse_document
from ..model.errors import InputError
from ..model.fields import identifier, integer, object_fields
from .replay import replay


def inspect_request(body):
    obj = object_fields(body, '排查', ('report', 'commit'), ('step',))
    report = obj['report']
    if not isinstance(report, dict):
        raise InputError('report', '需要一份已提交的报告对象')
    verified = replay(report)
    scenario, graph = parse_document(verified['scenario'])
    result = submit_schedule(scenario, graph)
    commit = integer(obj['commit'], 'commit', 1, 100_000)
    if commit > len(result.commits):
        raise InputError('commit',
                         f'按引擎提交次序只有 {len(result.commits)} 次择局提交，无法定位第 {commit} 次')
    step_id = obj.get('step')
    if step_id is not None:
        step_id = identifier(step_id, 'step')
        if not any(step.id == step_id for step in scenario.steps):
            raise InputError('step', f'任务 {step_id} 未定义')
    occupancy = occupancy_at(result, commit)
    trial = trial_next_placement(result, commit, step_id)
    return {
        'report_id': verified['report_id'],
        'commit': commit,
        'located_by': 'engine-submission-order',
        'commits': result.ledger(),
        'current': occupancy['current'],
        'occupancy': occupancy['pools'],
        'publications': occupancy['publications'],
        'trial': trial,
        'following_commit': result.ledger()[commit] if commit < len(result.commits) else None,
    }
