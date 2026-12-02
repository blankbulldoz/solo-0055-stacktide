from dataclasses import dataclass
from heapq import heapify, heappop, heappush

from .errors import InputError


@dataclass(frozen=True)
class Graph:
    steps: dict
    successors: dict
    order: tuple[str, ...]


def all_upstream(step):
    yield from (edge.source for edge in step.inputs)
    for group in step.groups:
        yield from (edge.source for edge in group.sources)


def build_graph(steps):
    lookup = {step.id: step for step in steps}
    children = {key: [] for key in lookup}
    unresolved = {}
    for step in steps:
        references = tuple(all_upstream(step))
        unresolved[step.id] = len(set(references))
        for source in set(references):
            if source not in lookup:
                raise InputError(f'steps.{step.id}.inputs', f'上游任务 {source} 未定义')
            children[source].append(step.id)
    ready = [key for key, pending in unresolved.items() if pending == 0]
    heapify(ready)
    order = []
    while ready:
        key = heappop(ready)
        order.append(key)
        for child in children[key]:
            unresolved[child] -= 1
            if unresolved[child] == 0:
                heappush(ready, child)
    if len(order) != len(steps):
        blocked = ', '.join(key for key, count in unresolved.items() if count)
        raise InputError('steps', f'依赖图中有环。无法完成排序的任务 {blocked}')
    return Graph(lookup, {key: tuple(sorted(values)) for key, values in children.items()}, tuple(order))
