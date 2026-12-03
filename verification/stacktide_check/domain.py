"""有界小输入域 B0 的定义与强制检查。

本模块不导入 stacktide 包。验证套件的全部“预期答案”都只在这个明示的
有界域内推导；超域输入必须被拒绝，避免小场景结论被悄悄外推。

B0（时间单位为整数刻度，所有区间为半开 [start, end)）：
  工作池   1..3 个；cpu ∈ 1..8；memory ∈ 1..24；
           rate ∈ 1..5；bandwidth ∈ 1..6；
           每池维护窗 0..2 段，端点 ∈ 0..24，窗可相接（端点同一刻度）。
  任务     1..6 个；work ∈ 1..20；cpu ∈ 1..8；memory ∈ 1..24；
           允许池声明 0..3 个；上游边 0..4 条，size ∈ 0..24；
           release ∈ 0..12；failures ∈ 0..2；retries ∈ 0..2；backoff ∈ 0..4。
  期限     1..40。所有观察时刻都落在 0..40 的视野内。
"""

LIMITS = {
    'pool_count': (1, 3),
    'pool_cpu': (1, 8),
    'pool_memory': (1, 24),
    'pool_rate': (1, 5),
    'pool_bandwidth': (1, 6),
    'blackouts_per_pool': (0, 2),
    'blackout_endpoint': (0, 24),
    'step_count': (1, 6),
    'work': (1, 20),
    'step_cpu': (1, 8),
    'step_memory': (1, 24),
    'pool_links': (0, 3),
    'inputs': (0, 4),
    'transfer_size': (0, 24),
    'release': (0, 12),
    'failures': (0, 2),
    'retries': (0, 2),
    'backoff': (0, 4),
    'deadline': (1, 40),
    'horizon': 40,
}


class DomainError(ValueError):
    """输入不属于有界域 B0。"""


def _in(value, name):
    lo, hi = LIMITS[name]
    if not isinstance(value, int) or isinstance(value, bool) or not (lo <= value <= hi):
        raise DomainError(f'{name}={value!r} 超出 B0 允许范围 [{lo},{hi}]')


def require_bounded(scenario):
    """对一份规范化场景对象强制 B0 约束；违规即抛 DomainError。"""
    if not isinstance(scenario, dict):
        raise DomainError('场景不是 JSON 对象')
    if set(scenario) != {'name', 'deadline', 'pools', 'steps'}:
        raise DomainError('场景顶层字段集合必须恰好为 name/deadline/pools/steps')
    _in(scenario['deadline'], 'deadline')

    pool_lo, pool_hi = LIMITS['pool_count']
    pools = scenario['pools']
    if not (pool_lo <= len(pools) <= pool_hi):
        raise DomainError(f'工作池数量 {len(pools)} 超出 B0 范围 [{pool_lo},{pool_hi}]')
    pool_ids = set()
    for pool in pools:
        allowed = {'id', 'cpu', 'memory', 'rate', 'bandwidth', 'blackouts'}
        required = {'id', 'cpu', 'memory', 'rate', 'bandwidth'}
        if not required <= set(pool) <= allowed:
            raise DomainError(f"池 {pool.get('id')} 字段集合不符合规范")
        if not isinstance(pool['id'], str) or not pool['id']:
            raise DomainError('存在无 id 的工作池')
        if pool['id'] in pool_ids:
            raise DomainError(f"池 id 重复：{pool['id']}")
        pool_ids.add(pool['id'])
        _in(pool['cpu'], 'pool_cpu')
        _in(pool['memory'], 'pool_memory')
        _in(pool['rate'], 'pool_rate')
        _in(pool['bandwidth'], 'pool_bandwidth')
        b_lo, b_hi = LIMITS['blackouts_per_pool']
        blackouts = pool.get('blackouts', [])
        if not (b_lo <= len(blackouts) <= b_hi):
            raise DomainError(f"池 {pool['id']} 维护窗数量超出 B0")
        previous_end = -1
        for span in blackouts:
            if len(span) != 2:
                raise DomainError(f"池 {pool['id']} 维护窗必须是 [起,止) 两元组")
            lo, hi = LIMITS['blackout_endpoint']
            start, end = span
            _in(start, 'blackout_endpoint')
            _in(end, 'blackout_endpoint')
            if not (start < end):
                raise DomainError(f"池 {pool['id']} 维护窗 {span} 必须为正长度半开区间")
            if start < previous_end:
                raise DomainError(f"池 {pool['id']} 维护窗未按端点排序或重叠：{span}")
            previous_end = end

    step_lo, step_hi = LIMITS['step_count']
    steps = scenario['steps']
    if not (step_lo <= len(steps) <= step_hi):
        raise DomainError(f'任务数量 {len(steps)} 超出 B0 范围 [{step_lo},{step_hi}]')
    step_ids = set()
    for step in steps:
        required = {'id', 'work', 'cpu', 'memory'}
        optional = {'pools', 'inputs', 'release', 'failures', 'retries', 'backoff'}
        if not required <= set(step) <= required | optional:
            raise DomainError(f"任务 {step.get('id')} 字段集合不符合规范")
        if not isinstance(step['id'], str) or not step['id']:
            raise DomainError('存在无 id 的任务')
        if step['id'] in step_ids:
            raise DomainError(f"任务 id 重复：{step['id']}")
        step_ids.add(step['id'])
        _in(step['work'], 'work')
        _in(step['cpu'], 'step_cpu')
        _in(step['memory'], 'step_memory')
        links = step.get('pools', [])
        l_lo, l_hi = LIMITS['pool_links']
        if not (l_lo <= len(links) <= l_hi) or len(set(links)) != len(links):
            raise DomainError(f"任务 {step['id']} 的池声明非法")
        unknown = set(links) - pool_ids
        if unknown:
            raise DomainError(f"任务 {step['id']} 引用未定义池 {sorted(unknown)}")
        edges = step.get('inputs', [])
        i_lo, i_hi = LIMITS['inputs']
        if not (i_lo <= len(edges) <= i_hi):
            raise DomainError(f"任务 {step['id']} 上游边数量超出 B0")
        sources = []
        for edge in edges:
            if set(edge) != {'source', 'size'}:
                raise DomainError(f"任务 {step['id']} 的上游边字段非法")
            sources.append(edge['source'])
            _in(edge['size'], 'transfer_size')
        if len(set(sources)) != len(sources):
            raise DomainError(f"任务 {step['id']} 的上游来源重复")
        _in(step.get('release', 0), 'release')
        _in(step.get('failures', 0), 'failures')
        _in(step.get('retries', 0), 'retries')
        _in(step.get('backoff', 0), 'backoff')

    unknown_refs = {edge['source'] for step in steps for edge in step.get('inputs', [])} - step_ids
    if unknown_refs:
        raise DomainError(f'存在指向未定义任务的上游引用：{sorted(unknown_refs)}')
    _detect_cycle(steps)
    return True


def _detect_cycle(steps):
    pending = {step['id']: len(step.get('inputs', [])) for step in steps}
    children = {key: [] for key in pending}
    for step in steps:
        for edge in step.get('inputs', []):
            children[edge['source']].append(step['id'])
    heap = sorted(key for key, count in pending.items() if count == 0)
    seen = 0
    while heap:
        key = heap.pop(0)
        seen += 1
        for child in sorted(children[key]):
            pending[child] -= 1
            if pending[child] == 0:
                heap.append(child)
        heap.sort()
    if seen != len(steps):
        raise DomainError('依赖图存在环，B0 只接受无环计算图')
