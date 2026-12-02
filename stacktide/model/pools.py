from .errors import InputError
from .fields import array, identifier, integer, object_fields, unique_ids
from .types import Pool


def parse_blackouts(values, location):
    spans = []
    for i, bounds in enumerate(array(values, location, 0, 40)):
        at = f'{location}[{i}]'
        start, end = array(bounds, at, 2, 2)
        start = integer(start, f'{at}[0]', 0, 100_000)
        end = integer(end, f'{at}[1]', start + 1, 100_001)
        spans.append((start, end))
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return tuple(merged)


def parse_pools(values):
    pools = []
    for i, raw in enumerate(array(values, 'pools', 1, 12)):
        at = f'pools[{i}]'
        obj = object_fields(raw, at, ('id', 'cpu', 'memory', 'rate', 'bandwidth'), ('blackouts',))
        pools.append(Pool(
            identifier(obj['id'], f'{at}.id'),
            integer(obj['cpu'], f'{at}.cpu', 1, 128),
            integer(obj['memory'], f'{at}.memory', 1, 4096),
            integer(obj['rate'], f'{at}.rate', 1, 100),
            integer(obj['bandwidth'], f'{at}.bandwidth', 1, 10000),
            parse_blackouts(obj.get('blackouts', []), f'{at}.blackouts'),
        ))
    unique_ids((p.id for p in pools), 'pools')
    return tuple(sorted(pools, key=lambda p: p.id))


def eligible(pools, step):
    """Distinguish a real pool from a pool able to hold the full reservation."""
    return tuple(pool for pool in pools if (not step.pools or pool.id in step.pools)
                 and pool.cpu >= step.cpu and pool.memory >= step.memory)


def validate_pool_links(steps, pools):
    known = {pool.id for pool in pools}
    for step in steps:
        if missing := set(step.pools) - known:
            raise InputError(f'steps.{step.id}.pools', f'工作池 {min(missing)} 未定义')
