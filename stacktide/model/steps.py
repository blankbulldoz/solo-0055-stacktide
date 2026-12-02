from .fields import array, content_key, identifier, integer, object_fields, unique_ids
from .types import InputEdge, Step


def parse_inputs(values, at):
    edges = []
    for i, raw in enumerate(array(values, at, 0, 12)):
        location = f'{at}[{i}]'
        edge = object_fields(raw, location, ('source', 'size'), ('key',))
        key = edge.get('key')
        edges.append(InputEdge(identifier(edge['source'], f'{location}.source'),
                               integer(edge['size'], f'{location}.size', 0, 2000),
                               None if key is None else content_key(key, f'{location}.key')))
    unique_ids((edge.source for edge in edges), at)
    return tuple(sorted(edges, key=lambda edge: edge.source))


def parse_steps(values):
    steps = []
    for index, raw in enumerate(array(values, 'steps', 1, 100)):
        at = f'steps[{index}]'
        obj = object_fields(raw, at, ('id', 'work', 'cpu', 'memory'),
                            ('pools', 'inputs', 'release', 'failures', 'retries', 'backoff'))
        pools = [identifier(key, f'{at}.pools') for key in array(obj.get('pools', []), f'{at}.pools', 0, 12)]
        unique_ids(pools, f'{at}.pools')
        steps.append(Step(
            identifier(obj['id'], f'{at}.id'),
            integer(obj['work'], f'{at}.work', 1, 5000),
            integer(obj['cpu'], f'{at}.cpu', 1, 128),
            integer(obj['memory'], f'{at}.memory', 1, 4096),
            tuple(sorted(pools)), parse_inputs(obj.get('inputs', []), f'{at}.inputs'),
            integer(obj.get('release', 0), f'{at}.release', 0, 100_000),
            integer(obj.get('failures', 0), f'{at}.failures', 0, 4),
            integer(obj.get('retries', 0), f'{at}.retries', 0, 3),
            integer(obj.get('backoff', 0), f'{at}.backoff', 0, 10_000),
        ))
    unique_ids((step.id for step in steps), 'steps')
    return tuple(sorted(steps, key=lambda step: step.id))
