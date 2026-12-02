from ..model.pools import eligible
from .bounds import duration
from .capacity import forbidden_spans, open_interval
from .groups import chosen_edges
from .transfers import stage_inputs
from .types import Placement


def propose_placements(scenario, step, attempt, release, state, chosen):
    effective = tuple(chosen_edges(step, chosen)) if chosen else tuple(
        (edge, None) for edge in step.inputs)
    upstream = max((state.publications[edge.source].end for edge, _ in effective), default=0)
    for pool in eligible(scenario.pools, step):
        landing, transfers = stage_inputs(step, attempt, pool, state.publications,
                                          state.ingress[pool.id], chosen)
        length = duration(step.work, pool.rate)
        forbidden = forbidden_spans(pool, step, state.allocations[pool.id])
        start, constraints = open_interval(max(release, landing), length, forbidden)
        yield Placement(pool.id, start, start + length, release, upstream, landing, transfers, constraints)
