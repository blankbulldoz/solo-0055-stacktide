from collections import defaultdict


def event_profile(allocations):
    delta = defaultdict(lambda: [0, 0])
    for item in allocations:
        delta[item.start][0] += item.cpu
        delta[item.start][1] += item.memory
        delta[item.end][0] -= item.cpu
        delta[item.end][1] -= item.memory
    cpu = memory = 0
    points = sorted(delta)
    for start, end in zip(points, points[1:]):
        cpu += delta[start][0]
        memory += delta[start][1]
        yield start, end, cpu, memory


def forbidden_spans(pool, step, allocations):
    spans = [(start, end, 'maintenance') for start, end in pool.blackouts]
    for start, end, cpu, memory in event_profile(allocations):
        cpu_full = cpu + step.cpu > pool.cpu
        memory_full = memory + step.memory > pool.memory
        if cpu_full or memory_full:
            label = 'cpu-memory' if cpu_full and memory_full else 'cpu' if cpu_full else 'memory'
            spans.append((start, end, label))
    return tuple(sorted(spans))


def open_interval(ready, length, forbidden):
    start = ready
    causes = []
    for left, right, reason in forbidden:
        if right <= start:
            continue
        if left >= start + length:
            break
        causes.append((reason, start, right))
        start = right
    return start, tuple(causes)
