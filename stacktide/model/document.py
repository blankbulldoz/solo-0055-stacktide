import json
from dataclasses import asdict

from .errors import InputError
from .fields import integer, object_fields
from .graph import build_graph
from .pools import parse_pools, validate_pool_links
from .steps import parse_steps
from .types import Scenario


def parse_document(value):
    obj = object_fields(value, '场景', ('name', 'deadline', 'pools', 'steps'))
    name = obj['name']
    if not isinstance(name, str) or not name.strip() or len(name) > 80 or not name.isprintable():
        raise InputError('name', '场景名称需要 1 到 80 个可见字符')
    deadline = integer(obj['deadline'], 'deadline', 1, 1_000_000)
    pools = parse_pools(obj['pools'])
    steps = parse_steps(obj['steps'])
    validate_pool_links(steps, pools)
    return Scenario(name.strip(), pools, steps, deadline), build_graph(steps)


def normalize(scenario):
    """The public identity uses sorted keys and already normalized model fields.

    Anonymous input edges omit the optional content key so single-round
    documents keep the identity they had before material reuse existed.
    """
    data = json.loads(json.dumps(asdict(scenario), ensure_ascii=False))
    for step in data['steps']:
        for edge in step['inputs']:
            if edge['key'] is None:
                del edge['key']
    return data


def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise InputError('JSON', f'字段 {key} 重复')
            result[key] = value
        return result

    def invalid_number(value):
        raise InputError('JSON', f'{value} 不是有限数字')

    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid_number)
    except (ValueError, UnicodeError, RecursionError) as exc:
        if isinstance(exc, InputError):
            raise
        raise InputError('JSON', '无法读取文档。请核对编码、数字、嵌套和标点') from exc
