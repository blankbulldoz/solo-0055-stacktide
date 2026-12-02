"""Discrete workload tier sweeps over one fixed computation graph.

A sweep keeps the graph shape, pools, releases, failure scripts and deadline
identical and only substitutes step workloads with user-supplied discrete
tiers.  Each tier may touch several steps at once.  The Cartesian product of
the tier sets is the value range; a run budget limits how many combinations
are actually scheduled, while the dependency lower bound stays available for
every combination so that range-wide conclusions remain provable.
"""
from dataclasses import replace

from .bounds import dependency_bound
from .scheduler import run_schedule
from ..model.document import normalize, parse_document
from ..model.errors import InputError
from ..model.fields import array, identifier, integer, object_fields, unique_ids
from ..model.graph import build_graph
from ..records.identity import digest

SWEEP_FORMAT = 'stacktide-sweep/1'
MAX_TIER_GROUPS = 8
MAX_TIERS_PER_GROUP = 6
SCENARIO_FIELDS = ('name', 'deadline', 'pools', 'steps')


def parse_sweep(body, scenario):
    """Validate a sweep request against an already parsed base scenario."""
    obj = object_fields(body, '工量试算', ('tier_groups', 'budget'), SCENARIO_FIELDS)
    known = {step.id for step in scenario.steps}
    groups_raw = array(obj['tier_groups'], 'tier_groups', 1, MAX_TIER_GROUPS)
    groups = []
    touched = set()
    for gi, raw in enumerate(groups_raw):
        at = f'tier_groups[{gi}]'
        group = object_fields(raw, at, ('id', 'tiers'))
        group_id = identifier(group['id'], f'{at}.id')
        tiers_raw = array(group['tiers'], f'{at}.tiers', 1, MAX_TIERS_PER_GROUP)
        tiers = []
        for ti, tier_raw in enumerate(tiers_raw):
            tat = f'{at}.tiers[{ti}]'
            tier = object_fields(tier_raw, tat, ('id', 'workloads'))
            tier_id = identifier(tier['id'], f'{tat}.id')
            workloads_raw = array(tier['workloads'], f'{tat}.workloads', 1, len(known))
            workloads = {}
            for wi, item in enumerate(workloads_raw):
                wat = f'{tat}.workloads[{wi}]'
                row = object_fields(item, wat, ('step', 'work'))
                step_id = identifier(row['step'], f'{wat}.step')
                if step_id not in known:
                    raise InputError(f'{wat}.step', f'任务 {step_id} 不在当前计算图中')
                if step_id in workloads:
                    raise InputError(f'{wat}.step', f'任务 {step_id} 在同一档位中重复出现')
                workloads[step_id] = integer(row['work'], f'{wat}.work', 1, 5000)
            tiers.append({'id': tier_id, 'workloads': workloads})
        unique_ids((tier['id'] for tier in tiers), f'{at}.tiers')
        covered = set(tiers[0]['workloads'])
        for tier in tiers[1:]:
            if set(tier['workloads']) != covered:
                raise InputError(f'{at}.tiers', '同一档位组的每个档位必须给出相同任务集合的工量')
        overlap = touched & covered
        if overlap:
            raise InputError(at, f'任务 {min(overlap)} 同时出现在多个档位组中')
        touched |= covered
        groups.append({'id': group_id, 'tiers': tiers, 'steps': tuple(sorted(covered))})
    unique_ids((group['id'] for group in groups), 'tier_groups')
    budget = integer(obj['budget'], 'budget', 1, 10_000)
    return groups, budget


def scenario_with_workloads(scenario, workloads):
    """A scenario variant sharing every field except the substituted work."""
    steps = tuple(replace(step, work=workloads.get(step.id, step.work)) for step in scenario.steps)
    return replace(scenario, steps=steps)


def _combine(selections, groups):
    workloads = {}
    signature = []
    for index, group in zip(selections, groups):
        tier = group['tiers'][index]
        signature.append({'group': group['id'], 'tier': tier['id']})
        workloads.update(tier['workloads'])
    return workloads, signature


def _iter_combinations(groups):
    """Deterministic enumeration: the slowest-varying axis is the first group."""
    totals = [len(group['tiers']) for group in groups]
    cursor = [0] * len(groups)
    while True:
        yield list(cursor)
        axis = len(groups) - 1
        while axis >= 0:
            cursor[axis] += 1
            if cursor[axis] < totals[axis]:
                break
            cursor[axis] = 0
            axis -= 1
        if axis < 0:
            return


def _verdict(status, finish, deadline):
    if status != 'succeeded':
        return 'incomplete'
    return 'met' if finish <= deadline else 'missed'


def run_sweep(document):
    """Sweep discrete workload tiers under a run budget.

    The graph shape, pools, releases, failure scripts and deadline stay fixed;
    only the user-supplied workload tiers are substituted per combination.
    """
    base_document = {key: document[key] for key in SCENARIO_FIELDS}
    base_scenario, _ = parse_document(base_document)
    groups, budget = parse_sweep(document, base_scenario)

    total_combinations = 1
    for group in groups:
        total_combinations *= len(group['tiers'])

    results = []
    observed = {'met': [], 'missed': [], 'incomplete': []}
    floor_overdue = True
    floor_values = []
    scheduled = 0
    for cursor in _iter_combinations(groups):
        workloads, signature = _combine(cursor, groups)
        variant = scenario_with_workloads(base_scenario, workloads)
        graph = build_graph(variant.steps)
        floor = dependency_bound(variant, graph)['end']
        floor_values.append(floor)
        # None means some step has no eligible pool even after relaxing all
        # resources, so the floor cannot promise an on-time completion either.
        if floor is None or floor <= base_scenario.deadline:
            floor_overdue = False
        row = {
            'signature': signature,
            'workloads': [{'step': key, 'work': workloads[key]}
                          for key in sorted(workloads)],
            'dependency_floor': floor,
            'status': 'unscheduled',
            'deadline_status': 'unscheduled',
            'finish': None,
            'completed': None,
            'report_id': None,
        }
        if scheduled < budget:
            state, _ = run_schedule(variant, graph)
            scheduled += 1
            total = len(variant.steps)
            complete = len(state.publications)
            finish = max((row.end for pool_rows in state.allocations.values() for row in pool_rows),
                         default=0)
            status = 'succeeded' if complete == total else (
                'failed' if any(item['status'] == 'failed' for item in state.terminal.values())
                else 'blocked')
            verdict = _verdict(status, finish, base_scenario.deadline)
            row.update({'status': status, 'deadline_status': verdict, 'finish': finish,
                        'completed': complete})
            row['report_id'] = digest(normalize(variant))
            observed[verdict].append(row)
        results.append(row)

    coverage = 'full' if scheduled == total_combinations else 'partial'
    sampled = scheduled
    return _assemble(base_scenario, groups, budget, total_combinations, results,
                     observed, floor_overdue, floor_values, coverage, sampled)


def _extreme(rows, key, reverse):
    candidates = [row for row in rows if row[key] is not None]
    if not candidates:
        return None
    chosen = sorted(candidates, key=lambda row: (row[key], row['report_id']), reverse=reverse)[0]
    return {'finish': chosen[key], 'signature': chosen['signature'],
            'deadline_status': chosen['deadline_status']}


def _assemble(scenario, groups, budget, total_combinations, results, observed,
              floor_overdue, floor_values, coverage, sampled):
    earliest = _extreme(results, 'finish', False)
    latest = _extreme(results, 'finish', True)
    unscheduled = [row['signature'] for row in results if row['status'] == 'unscheduled']
    claims = _claims(scenario.deadline, coverage, observed, total_combinations, sampled,
                     floor_overdue, floor_values, unscheduled)
    return {
        'format': SWEEP_FORMAT,
        'scenario_id': digest(normalize(scenario)),
        'deadline': scenario.deadline,
        'tier_groups': [
            {'id': group['id'], 'steps': list(group['steps']),
             'tiers': [{'id': tier['id'], 'workloads': [
                 {'step': key, 'work': value} for key, value in sorted(tier['workloads'].items())]}
                for tier in group['tiers']]}
            for group in groups
        ],
        'budget': budget,
        'range_size': total_combinations,
        'scheduled': sampled,
        'coverage': coverage,
        'observed': {key: len(value) for key, value in observed.items()},
        'extremes': {'earliest': earliest, 'latest': latest},
        'floor': {'min': min((value for value in floor_values if value is not None), default=None),
                  'all_overdue': floor_overdue},
        'unscheduled': unscheduled,
        'claims': claims,
        'combinations': results,
    }


def _claims(deadline, coverage, observed, total_combinations, sampled, floor_overdue,
            floor_values, unscheduled):
    """Every range-wide wording must point at the evidence that supports it."""
    claims = []

    def add(kind, wording, evidence):
        claims.append({'kind': kind, 'wording': wording, 'evidence': evidence})

    if coverage == 'full':
        if observed['met'] and not observed['missed'] and not observed['incomplete']:
            add('all-met', f'全部 {total_combinations} 组取值均按期完成',
                {'basis': 'exhaustive-schedule', 'scheduled': sampled, 'range_size': total_combinations})
        elif observed['incomplete']:
            add('not-all-met', f'全部取值已逐一实算，其中 {len(observed["incomplete"])} 组未能完成',
                {'basis': 'exhaustive-schedule', 'scheduled': sampled, 'range_size': total_combinations,
                 'incomplete_signatures': [row['signature'] for row in observed['incomplete']]})
        elif observed['missed']:
            add('not-all-met', f'全部取值已逐一实算，其中 {len(observed["missed"])} 组超过期限 {deadline}',
                {'basis': 'exhaustive-schedule', 'scheduled': sampled, 'range_size': total_combinations})
        if observed['met']:
            add('some-met', f'{len(observed["met"])} 组取值按期完成，最早与最晚结果可精确核对',
                {'basis': 'exhaustive-schedule', 'earliest_and_latest': True})
        return claims

    add('partial', f'预算 {sampled}/{total_combinations} 组用于实算，其余 {len(unscheduled)} 组只给依赖下界',
        {'basis': 'budget-capped', 'scheduled': sampled, 'range_size': total_combinations,
         'unscheduled_signatures': unscheduled})
    if floor_overdue:
        add('all-missed',
            f'即使预算不足以逐一实算，全部 {total_combinations} 组取值的依赖下界都已超过期限 {deadline}，全范围必超期',
            {'basis': 'dependency-floor', 'min_floor': min(value for value in floor_values
                                                           if value is not None),
             'deadline': deadline, 'range_size': total_combinations})
    else:
        add('no-range-guarantee',
            '未覆盖取值的依赖下界未全部超期，不能声称全范围一定按期或一定超期；两端仅代表已实算取值',
            {'basis': 'budget-capped', 'scheduled': sampled, 'range_size': total_combinations})
    if observed['incomplete']:
        add('observed-incomplete',
            f'已实算取值中 {len(observed["incomplete"])} 组未能完成，失败或阻塞已明确计入期限判定',
            {'basis': 'exhaustive-schedule',
             'incomplete_signatures': [row['signature'] for row in observed['incomplete']]})
    return claims
