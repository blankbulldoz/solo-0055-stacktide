from .errors import InputError
from .fields import array, identifier, integer, object_fields, unique_ids
from .types import InputEdge, InputGroup, Step


def parse_inputs(values, at):
    edges = []
    for i, raw in enumerate(array(values, at, 0, 12)):
        location = f'{at}[{i}]'
        edge = object_fields(raw, location, ('source', 'size'))
        edges.append(InputEdge(identifier(edge['source'], f'{location}.source'),
                               integer(edge['size'], f'{location}.size', 0, 2000)))
    unique_ids((edge.source for edge in edges), at)
    return tuple(sorted(edges, key=lambda edge: edge.source))


def parse_groups(values, at, required_sources):
    """Redundant source groups: each group is satisfied by `need` distinct successful sources."""
    groups = []
    seen = set(required_sources)
    for index, raw in enumerate(array(values, at, 0, 4)):
        location = f'{at}[{index}]'
        obj = object_fields(raw, location, ('id', 'need', 'sources'))
        group_id = identifier(obj['id'], f'{location}.id')
        edges = parse_inputs(obj['sources'], f'{location}.sources')
        if not edges:
            raise InputError(f'{location}.sources', '每个来源分组至少需要一个来源')
        integer(obj['need'], f'{location}.need', 1, len(edges))
        need = obj['need']
        repeated = sorted({edge.source for edge in edges} & seen)
        if repeated:
            raise InputError(f'{location}.sources', f'来源 {repeated[0]} 在本任务的必需输入或其他分组中重复')
        seen.update(edge.source for edge in edges)
        groups.append(InputGroup(group_id, need, edges))
    unique_ids((group.id for group in groups), at)
    return tuple(sorted(groups, key=lambda group: group.id))


def parse_steps(values):
    steps = []
    for index, raw in enumerate(array(values, 'steps', 1, 100)):
        at = f'steps[{index}]'
        obj = object_fields(raw, at, ('id', 'work', 'cpu', 'memory'),
                            ('pools', 'inputs', 'groups', 'release', 'failures', 'retries', 'backoff'))
        pools = [identifier(key, f'{at}.pools') for key in array(obj.get('pools', []), f'{at}.pools', 0, 12)]
        unique_ids(pools, f'{at}.pools')
        inputs = parse_inputs(obj.get('inputs', []), f'{at}.inputs')
        groups = parse_groups(obj.get('groups', []), f'{at}.groups',
                              tuple(edge.source for edge in inputs))
        steps.append(Step(
            identifier(obj['id'], f'{at}.id'),
            integer(obj['work'], f'{at}.work', 1, 5000),
            integer(obj['cpu'], f'{at}.cpu', 1, 128),
            integer(obj['memory'], f'{at}.memory', 1, 4096),
            tuple(sorted(pools)), inputs,
            integer(obj.get('release', 0), f'{at}.release', 0, 100_000),
            integer(obj.get('failures', 0), f'{at}.failures', 0, 4),
            integer(obj.get('retries', 0), f'{at}.retries', 0, 3),
            integer(obj.get('backoff', 0), f'{at}.backoff', 0, 10_000),
            groups,
        ))
    unique_ids((step.id for step in steps), 'steps')
    return tuple(sorted(steps, key=lambda step: step.id))
