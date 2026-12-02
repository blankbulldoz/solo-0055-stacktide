"""Bounded what-if search over redundant source-group selections.

The deterministic base schedule already resolves every group. A trial pins one
step's group selections and replays the whole schedule, so every returned plan
is itself a full report that the replay endpoint can verify.
"""
from itertools import combinations

from ..model.errors import InputError
from .groups import readiness
from .scheduler import run_schedule
from ..views.wait import waiting_chain

DEFAULT_CAP = 64
MAX_CAP = 256


def ingress_usage(state):
    moves = [move for lane in state.ingress.values() for move in lane]
    return {'ticks': sum(move.end - move.start for move in moves),
            'bytes': sum(move.size for move in moves),
            'count': len(moves)}


def group_config(step):
    return [(group.id, group.need, tuple(edge.source for edge in group.sources))
            for group in step.groups]


def enumerate_choices(config):
    pools = []
    for group_id, need, sources in config:
        pools.append([(group_id, tuple(pair)) for pair in combinations(sources, need)])
    combos = [[]]
    for pool in pools:
        combos = [head + [item] for head in combos for item in pool]
    combos.sort(key=lambda items: tuple((group_id, sources) for group_id, sources in items))
    return combos


def trial_evidence(step_id, state):
    """The gates observed by the target step, reusing the report's wait grammar."""
    attempts = state.attempts.get(step_id, [])
    terminal = state.terminal.get(step_id)
    return {
        'status': terminal['status'] if terminal else 'unreached',
        'causes': terminal['causes'] if terminal else [],
        'first_start': attempts[0]['start'] if attempts else None,
        'last_end': attempts[-1]['end'] if attempts else None,
        'waits': waiting_chain(attempts[0]['placement']) if attempts else [],
    }


def key_of(pins_for_target):
    return tuple((group_id, sources) for group_id, sources in sorted(pins_for_target.items()))


def run_probe(scenario, graph, target, mode, latest_by=None, cap=DEFAULT_CAP, report_builder=None):
    step = graph.steps.get(target)
    if step is None:
        raise InputError('target', f'任务 {target} 不在场景中')
    config = group_config(step)
    if not config:
        raise InputError('target', f'任务 {target} 没有来源分组，无需候选试算')
    if mode not in ('earliest', 'latest'):
        raise InputError('mode', "试算模式需要是 earliest 或 latest")
    if mode == 'latest':
        if latest_by is None:
            raise InputError('by', '最迟开工试算需要给定 by 时刻')
        if type(latest_by) is not int or not 1 <= latest_by <= 1_000_000:
            raise InputError('by', 'by 需要 1 到 1000000 之间的整数')
    if type(cap) is not int or not 1 <= cap <= MAX_CAP:
        raise InputError('cap', f'试算上限需要 1 到 {MAX_CAP} 之间的整数')

    base_state, _ = run_schedule(scenario, graph)
    base_readiness, detail = readiness(step, base_state.publications, base_state.terminal)
    if base_readiness == 'short':
        return {'target': target, 'mode': mode, 'by': latest_by, 'trials': 0, 'cap': cap,
                'exhausted': True, 'combinations': 0, 'shortage': detail,
                'plans': [], 'infeasible': [], 'undecided': [],
                'base': base_summary(target, base_state)}

    combos = enumerate_choices(config)
    plans, infeasible = [], []
    undecided = []
    exhausted = len(combos) <= cap
    for combo in combos[:cap]:
        pins = {target: {group_id: list(sources) for group_id, sources in combo}}
        state, _ = run_schedule(scenario, graph, pins)
        usage = ingress_usage(state)
        evidence = trial_evidence(target, state)
        selection_key = key_of(pins[target])
        if evidence['status'] != 'succeeded':
            infeasible.append({'selections': pins[target], 'selection_key': selection_key,
                               'reason': 'terminal', 'evidence': evidence})
            continue
        record = {'selections': pins[target], 'selection_key': selection_key,
                  'start': evidence['first_start'], 'end': evidence['last_end'],
                  'ingress': usage, 'evidence': evidence}
        if mode == 'latest' and evidence['first_start'] > latest_by:
            record['reason'] = 'late'
            infeasible.append(record)
        else:
            plans.append(record)
    if not exhausted:
        undecided = [{'selections': {group_id: list(sources) for group_id, sources in combo},
                      'selection_key': key_of({group_id: sources for group_id, sources in combo})}
                     for combo in combos[cap:]]

    if mode == 'earliest':
        plans.sort(key=lambda row: (row['start'], row['end'], row['ingress']['ticks'],
                                    row['ingress']['bytes'], row['selection_key']))
    else:
        plans.sort(key=lambda row: (row['ingress']['ticks'], row['ingress']['bytes'],
                                    row['ingress']['count'], row['start'], row['selection_key']))
    infeasible.sort(key=lambda row: row['selection_key'])
    for row in plans:
        row.pop('selection_key')
    for row in infeasible:
        row.pop('selection_key')
    best = plans[0] if plans else None
    if best is not None and report_builder is not None:
        best['report'] = report_builder(pins={target: best['selections']})

    return {'target': target, 'mode': mode, 'by': latest_by, 'trials': min(cap, len(combos)),
            'cap': cap, 'exhausted': exhausted, 'combinations': len(combos),
            'shortage': [], 'plans': plans, 'infeasible': infeasible, 'undecided': undecided,
            'base': base_summary(target, base_state)}


def base_summary(target, state):
    evidence = trial_evidence(target, state)
    return {'status': evidence['status'], 'start': evidence['first_start'],
            'end': evidence['last_end'], 'ingress': ingress_usage(state)}
