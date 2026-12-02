from .bounds import duration
from .capacity import open_interval
from .groups import chosen_edges
from .types import Transfer


def stage_inputs(step, attempt, destination, publications, reservations, chosen):
    """A preview reserves nothing globally. Data is staged in arrival order."""
    effective = tuple(chosen_edges(step, chosen)) if chosen else (
        ((edge, None) for edge in step.inputs))
    sources = sorted((publications[edge.source].end, edge.source, edge.size, group)
                     for edge, group in effective)
    landed = 0
    staged = []
    slots = [(move.start, move.end, 'ingress') for move in reservations]
    for ready, source, size, group in sources:
        origin = publications[source].pool
        arrival = ready
        if size and origin != destination.id:
            length = duration(size, destination.bandwidth)
            start, _ = open_interval(ready, length, sorted(slots))
            arrival = start + length
            staged.append(Transfer(step.id, attempt, source, origin, destination.id,
                                   size, ready, start, arrival, group))
            slots.append((start, arrival, 'ingress'))
        landed = max(landed, arrival)
    return landed, tuple(staged)
