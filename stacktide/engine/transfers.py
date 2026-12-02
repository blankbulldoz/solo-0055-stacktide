from .bounds import duration
from .capacity import open_interval
from .types import Transfer


def stage_inputs(step, attempt, destination, publications, reservations, resident=frozenset()):
    """A preview reserves nothing globally. Data is staged in arrival order.

    A resident (content key, size) copy kept from an earlier round already sits
    in the destination pool: the edge skips the entrance but still waits for
    its own upstream to succeed in this round.
    """
    sources = sorted(((publications[edge.source].end, edge.source, edge.size, edge.key)
                      for edge in step.inputs), key=lambda item: (item[0], item[1]))
    landed = 0
    staged = []
    slots = [(move.start, move.end, 'ingress') for move in reservations]
    for ready, source, size, key in sources:
        origin = publications[source].pool
        arrival = ready
        if size and origin != destination.id and (key, size) not in resident:
            length = duration(size, destination.bandwidth)
            start, _ = open_interval(ready, length, sorted(slots))
            arrival = start + length
            staged.append(Transfer(step.id, attempt, source, origin, destination.id, size, ready, start, arrival))
            slots.append((start, arrival, 'ingress'))
        landed = max(landed, arrival)
    return landed, tuple(staged)
