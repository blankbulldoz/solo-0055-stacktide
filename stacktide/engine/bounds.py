from ..model.pools import eligible


def duration(work, rate):
    return (work + rate - 1) // rate


def relaxed_inputs(step, earliest):
    """Relaxed predecessor set: every required edge plus the earliest feasible edge per group."""
    for edge in step.inputs:
        yield edge.source
    for group in step.groups:
        reachable = [edge.source for edge in group.sources if earliest[edge.source] is not None]
        if reachable:
            yield min(reachable, key=lambda source: (earliest[source], source))


def dependency_bound(scenario, graph):
    """Relax shared capacity, transport, maintenance, and scripted failures."""
    shortest = {}
    earliest = {}
    source = {}
    for key in graph.order:
        step = graph.steps[key]
        shortest[key] = min((duration(step.work, pool.rate) for pool in eligible(scenario.pools, step)), default=None)
        predecessors = tuple(relaxed_inputs(step, earliest))
        if shortest[key] is None or any(earliest[pred] is None for pred in predecessors):
            earliest[key], source[key] = None, None
            continue
        past = max(((earliest[pred], pred) for pred in predecessors), default=(0, None))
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
