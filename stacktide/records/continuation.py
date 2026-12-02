from dataclasses import replace

from ..engine.scheduler import POLICY, run_schedule
from ..engine.state import ScheduleState
from ..engine.types import Allocation, Transfer
from ..model.document import normalize, parse_document
from ..model.errors import InputError
from ..model.fields import integer, object_fields
from ..model.pools import parse_blackouts
from ..model.types import Scenario
from ..views.summary import summarize
from ..views.timeline import event_log, pool_lanes
from ..views.wait import explain_steps
from .identity import digest
from .replay import replay

FORMAT = 'stacktide/continuation/1'


def parse_maintenance(value, scenario, cutoff):
    """Post-cutoff pool maintenance windows, keyed by pool id."""
    if not isinstance(value, dict):
        raise InputError('maintenance', '需要一个对象，按工作池给出维护窗')
    known = {pool.id for pool in scenario.pools}
    windows = {}
    for key, raw in value.items():
        if key not in known:
            raise InputError(f'maintenance.{key}', f'工作池 {key} 未定义')
        spans = parse_blackouts(raw, f'maintenance.{key}')
        for start, end in spans:
            if start < cutoff:
                raise InputError(f'maintenance.{key}', f'维护窗 [{start}, {end}) 早于截点 {cutoff}')
        if spans:
            windows[key] = spans
    return windows


def merge_scenario(scenario, windows):
    pools = []
    for pool in scenario.pools:
        extra = windows.get(pool.id, ())
        if extra:
            merged = parse_blackouts([list(span) for span in (*pool.blackouts, *extra)], 'maintenance')
            pool = replace(pool, blackouts=merged)
        pools.append(pool)
    return Scenario(scenario.name, tuple(pools), scenario.steps, scenario.deadline)


def seed(scenario, graph, verified, cutoff):
    """Rebuild the schedule state at the cutoff from a verified report.

    Compute and transfers that started before the cutoff are kept and finish as
    planned; kept transfers still deliver their input to the same consumer.
    """
    state = ScheduleState(scenario, floor=cutoff)
    lanes = {lane['pool']: lane for lane in verified['lanes']}
    for pool in scenario.pools:
        lane = lanes[pool.id]
        for entry in lane['compute']:
            if entry['start'] < cutoff:
                state.allocations[pool.id].append(Allocation(
                    entry['step'], entry['attempt'], entry['pool'], entry['start'], entry['end'],
                    entry['cpu'], entry['memory'], entry['outcome']))
        for entry in lane['ingress']:
            if entry['start'] < cutoff:
                state.ingress[pool.id].append(Transfer(
                    entry['step'], entry['attempt'], entry['source'], entry['origin'],
                    entry['destination'], entry['size'], entry['ready'], entry['start'], entry['end']))
                key = (entry['step'], entry['source'], entry['destination'])
                state.landed[key] = min(state.landed.get(key, entry['end']), entry['end'])
    waiting = {}
    for key in graph.order:
        step = graph.steps[key]
        kept = [row for row in verified['steps'][key]['attempts'] if row['start'] < cutoff]
        for row in kept:
            decision = {name: value for name, value in row.items() if name not in ('wait', 'kept')}
            decision['kept'] = True
            state.attempts[key].append(decision)
            state.events.append((row['start'], 'start', key, row['attempt']))
            state.events.append((row['end'], row['outcome'], key, row['attempt']))
        if not kept:
            waiting[key] = step.release
            continue
        last = kept[-1]
        if last['outcome'] == 'succeeded':
            state.publications[key] = Allocation(key, last['attempt'], last['pool'], last['start'],
                                                 last['end'], last['cpu'], last['memory'], 'succeeded')
            state.terminal[key] = {'status': 'succeeded', 'causes': []}
        elif last['outcome'] == 'failed':
            state.terminal[key] = {'status': 'failed', 'causes': []}
        else:
            waiting[key] = last['end'] + step.backoff
    return state, waiting


def check_interruptible(state, windows):
    for pool_id, spans in windows.items():
        for start, end in spans:
            for row in state.allocations[pool_id]:
                if row.start < end and start < row.end:
                    raise InputError(f'maintenance.{pool_id}',
                                     f'维护窗 [{start}, {end}) 与不可中断的计算 {row.step} '
                                     f'第 {row.attempt} 次 [{row.start}, {row.end}) 冲突')


def continue_run(report, cutoff, maintenance):
    verified = verify(report)
    cutoff = integer(cutoff, 'cutoff', 0, 100_000)
    scenario, graph = parse_document(verified['scenario'])
    windows = parse_maintenance(maintenance, scenario, cutoff)
    effective = merge_scenario(scenario, windows)
    state, waiting = seed(effective, graph, verified, cutoff)
    check_interruptible(state, windows)
    state, bound = run_schedule(effective, graph, state, waiting)
    lanes = pool_lanes(effective, state)
    for lane in lanes:
        for entry in lane['compute'] + lane['ingress']:
            entry['kept'] = entry['start'] < cutoff
    recorded = {pool: [list(span) for span in spans] for pool, spans in sorted(windows.items())}
    document = {
        'format': FORMAT, 'policy': POLICY, 'base': report, 'cutoff': cutoff, 'maintenance': recorded,
        'scenario': normalize(effective),
        'input_id': digest({'base': verified['report_id'], 'cutoff': cutoff, 'maintenance': recorded}),
        'summary': summarize(effective, state, bound), 'bound': bound, 'lanes': lanes,
        'steps': explain_steps(graph, state), 'events': event_log(state),
    }
    return {**document, 'report_id': digest(document)}


def replay_continuation(document):
    if not isinstance(document, dict) or document.get('format') != FORMAT or document.get('policy') != POLICY:
        raise InputError('报告', '这份报告的格式或排程规则不受支持')
    recorded = {key: value for key, value in document.items() if key != 'report_id'}
    try:
        intact = digest(recorded) == document.get('report_id')
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise InputError('报告', '无法规范化报告内容') from exc
    if not intact:
        raise InputError('report_id', '报告内容与标识不匹配')
    result = continue_run(document.get('base'), document.get('cutoff'), document.get('maintenance'))
    if result['report_id'] != document['report_id']:
        raise InputError('报告', '报告标识成立，但按所附场景复算后的结果不一致')
    return result


def verify(document):
    """Open a frozen report of either format and confirm it by recomputation."""
    if isinstance(document, dict) and document.get('format') == FORMAT:
        return replay_continuation(document)
    return replay(document)


def continue_request(body):
    obj = object_fields(body, '接续', ('report', 'cutoff'), ('maintenance',))
    return continue_run(obj['report'], obj['cutoff'], obj.get('maintenance', {}))
