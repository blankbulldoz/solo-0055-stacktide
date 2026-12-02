from .bounds import duration
from .capacity import open_interval
from .types import Transfer


def stage_inputs(step, attempt, destination, publications, reservations, landed=None, floor=0):
    """A preview reserves nothing globally. Data is staged in arrival order.

    landed maps (step, source, destination) to the tick a kept transfer already
    delivers that input, so a continuation does not stage it again. New transfers
    never start before floor.
    """
    landed = landed or {}
    sources = sorted(((publications[edge.source].end, edge.source, edge.size) for edge in step.inputs))
    arrived = 0
    staged = []
    slots = [(move.start, move.end, 'ingress') for move in reservations]
    for ready, source, size in sources:
        origin = publications[source].pool
        arrival = ready
        if size and origin != destination.id:
            reuse = landed.get((step.id, source, destination.id))
            if reuse is not None:
                arrival = max(ready, reuse)
            else:
                length = duration(size, destination.bandwidth)
                start, _ = open_interval(max(ready, floor), length, sorted(slots))
                arrival = start + length
                staged.append(Transfer(step.id, attempt, source, origin, destination.id, size, ready, start, arrival))
                slots.append((start, arrival, 'ingress'))
        arrived = max(arrived, arrival)
    return arrived, tuple(staged)
