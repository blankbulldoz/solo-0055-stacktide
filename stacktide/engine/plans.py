from dataclasses import dataclass

from ..model.pools import eligible
from .scheduler import run_schedule

MODE = 'deadline-first'
LIMIT = 60


@dataclass(frozen=True)
class Plan:
    id: str
    placement: str
    pins: tuple[tuple[str, str], ...] = ()


def _choices(scenario, graph):
    """Steps able to start on more than one pool that holds the whole reservation."""
    choices = []
    for key in graph.order:
        pools = tuple(pool.id for pool in eligible(scenario.pools, graph.steps[key]))
        if len(pools) > 1:
            choices.append((key, pools))
    return choices


def _single_plans(scenario, graph):
    for key, pools in _choices(scenario, graph):
        for pool in pools:
            yield Plan(f'place:{key}={pool}', 'earliest-start', ((key, pool),))


def _pair_plans(scenario, graph):
    choices = _choices(scenario, graph)
    for left in range(len(choices)):
        for right in range(left + 1, len(choices)):
            (first, pools_a), (second, pools_b) = choices[left], choices[right]
            for pool_a in pools_a:
                for pool_b in pools_b:
                    yield Plan(f'place:{first}={pool_a}+{second}={pool_b}', 'earliest-start',
                               ((first, pool_a), (second, pool_b)))


def catalogue(scenario, graph):
    """Deterministic alternatives; the untouched plan is always trial one."""
    yield Plan('original', 'earliest-start')
    yield Plan('policy:earliest-finish', 'earliest-finish')
    yield Plan('policy:ingress-first', 'ingress-first')
    yield from _single_plans(scenario, graph)
    yield from _pair_plans(scenario, graph)


def catalogue_size(scenario, graph):
    choices = _choices(scenario, graph)
    singles = sum(len(pools) for _, pools in choices)
    pairs = sum(len(choices[left][1]) * len(choices[right][1])
                for left in range(len(choices)) for right in range(left + 1, len(choices)))
    return 3 + singles + pairs


def _measure(state, steps, deadline):
    finish = max((row.end for group in state.allocations.values() for row in group), default=0)
    completed = all(step.id in state.publications for step in steps)
    ingress_ticks = sum(move.end - move.start for group in state.ingress.values() for move in group)
    status = 'incomplete' if not completed else 'met' if finish <= deadline else 'missed'
    return {'finish': finish, 'ingress_ticks': ingress_ticks, 'completed': completed,
            'deadline_status': status}


def _row(plan, position, measured):
    return {'id': plan.id, 'placement': plan.placement, 'pins': [list(pin) for pin in plan.pins],
            'position': position, **measured}


def _select(rows, deadline):
    """Full-graph success first; on-time by entry occupancy then finish; else earliest finish."""
    full = [row for row in rows if row['completed']]
    if not full:
        return rows[0], 'original-only'
    on_time = [row for row in full if row['finish'] <= deadline]
    if on_time:
        return min(on_time, key=lambda row: (row['ingress_ticks'], row['finish'], row['position'])), 'on-time'
    earliest = min(full, key=lambda row: (row['finish'], row['ingress_ticks'], row['position']))
    return earliest, 'earliest-finish'


def search(scenario, graph, budget):
    """Compare at most ``budget`` complete trials; the original plan is always trial one."""
    listed = catalogue_size(scenario, graph)
    rows = []
    runs = {}
    for position, plan in enumerate(catalogue(scenario, graph)):
        if position >= budget:
            break
        state, bound = run_schedule(scenario, graph, plan.placement, plan.pins)
        rows.append(_row(plan, position, _measure(state, scenario.steps, scenario.deadline)))
        runs[plan.id] = (state, bound)
    chosen, reason = _select(rows, scenario.deadline)
    trial = {
        'mode': MODE,
        'budget': budget,
        'listed': listed,
        'compared': len(rows),
        'remaining': listed - len(rows),
        'budget_exhausted': len(rows) < listed,
        'selected': chosen['id'],
        'selected_position': chosen['position'],
        'reason': reason,
        'candidates': rows,
    }
    return trial, runs[chosen['id']], chosen
