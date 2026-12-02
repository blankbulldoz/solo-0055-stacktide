from dataclasses import dataclass
from heapq import heapify, heappop, heappush

from .errors import InputError


@dataclass(frozen=True)
class Graph:
    steps: dict
    successors: dict
    order: tuple[str, ...]


def build_graph(steps):
    lookup = {step.id: step for step in steps}
    children = {key: [] for key in lookup}
    unresolved = {step.id: len(step.inputs) for step in steps}
    for step in steps:
        for edge in step.inputs:
            if edge.source not in lookup:
                raise InputError(f'steps.{step.id}.inputs', f'上游任务 {edge.source} 未定义')
            children[edge.source].append(step.id)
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
    return Graph(lookup, {key: tuple(values) for key, values in children.items()}, tuple(order))
