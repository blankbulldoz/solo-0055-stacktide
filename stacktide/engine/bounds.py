from ..model.pools import eligible


def duration(work, rate):
    return (work + rate - 1) // rate


def dependency_bound(scenario, graph):
    """Relax shared capacity, transport, maintenance, and scripted failures."""
    shortest = {}
    earliest = {}
    source = {}
    for key in graph.order:
        step = graph.steps[key]
        shortest[key] = min((duration(step.work, pool.rate) for pool in eligible(scenario.pools, step)), default=None)
        if shortest[key] is None or any(earliest[edge.source] is None for edge in step.inputs):
            earliest[key], source[key] = None, None
            continue
        past = max(((earliest[edge.source], edge.source) for edge in step.inputs), default=(0, None))
        earliest[key] = max(step.release, past[0]) + shortest[key]
        source[key] = past[1] if past[0] > step.release else None
    target = max((value, key) for key, value in earliest.items() if value is not None) if any(
        value is not None for value in earliest.values()) else (None, None)
    chain = []
    tail = target[1]
    while tail is not None:
        chain.append(tail)
        tail = source[tail]
    rank = {}
    for key in reversed(graph.order):
        rank[key] = (shortest[key] or 0) + max((rank[c] for c in graph.successors[key]), default=0)
    return {'end': target[0] if all(value is not None for value in earliest.values()) else None,
            'path': list(reversed(chain)), 'earliest': earliest, 'rank': rank}
