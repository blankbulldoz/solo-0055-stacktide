from ..model.pools import eligible
from .bounds import duration
from .capacity import forbidden_spans, open_interval
from .transfers import stage_inputs
from .types import Placement


def propose_placements(scenario, step, attempt, release, state, resident=None):
    upstream = max((state.publications[edge.source].end for edge in step.inputs), default=0)
    for pool in eligible(scenario.pools, step):
        held = () if resident is None else resident.get(pool.id, ())
        landing, transfers = stage_inputs(step, attempt, pool, state.publications, state.ingress[pool.id], held)
        length = duration(step.work, pool.rate)
        forbidden = forbidden_spans(pool, step, state.allocations[pool.id])
        start, constraints = open_interval(max(release, landing), length, forbidden)
        yield Placement(pool.id, start, start + length, release, upstream, landing, transfers, constraints)
