from ..model.pools import eligible
from .bounds import duration
from .capacity import forbidden_spans, open_interval
from .transfers import stage_inputs
from .types import Placement


def propose_placements(scenario, step, attempt, release, state):
    upstream = max((state.publications[edge.source].end for edge in step.inputs), default=0)
    for pool in eligible(scenario.pools, step):
        landing, transfers = stage_inputs(step, attempt, pool, state.publications, state.ingress[pool.id],
                                          state.landed, state.floor)
        length = duration(step.work, pool.rate)
        forbidden = forbidden_spans(pool, step, state.allocations[pool.id])
        ready = max(release, landing)
        held = (('cutoff', ready, state.floor),) if state.floor > ready else ()
        start, constraints = open_interval(max(ready, state.floor), length, forbidden)
        yield Placement(pool.id, start, start + length, release, upstream, landing, transfers,
                        held + constraints)
