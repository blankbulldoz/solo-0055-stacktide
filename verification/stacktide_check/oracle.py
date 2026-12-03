"""独立排程预言机：从零重实现 stacktide/1 的全部计算规则。

本文件刻意不 import 任何 stacktide.* 模块，也不调用其时间/占用辅助函数。
所有预期值（尝试、搬运、发布、摘要、依赖下界、事件序、等待链）都由这里
独立推导，作为核对公开报告的“第二依据”。

规则编号见 README，关键实现选择：
- 区间扫描 open_scan 用按起点排序的占用段逐个碰撞推进，自写一遍；
- 入口搬运按 (上游发布刻度, 源 id) 排序后串行排队，半开区间端点可立即复用；
- 全局择局按 (开始, -依赖秩, 完成, 任务 id) 取最小；
- 每次决策后重扫就绪前沿，复刻引擎的“逐轮竞赛”过程。
"""

import hashlib
import json


def duration(work, rate):
    """R01 耗时 = 工作量 / 速率，向上取整（整数算术）。"""
    return (work + rate - 1) // rate


def _merge_blackouts(spans):
    """规范化维护窗：按端点排序后合并相接/重叠段，与引擎解析规则一致。"""
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(end, merged[-1][1])
        else:
            merged.append([start, end])
    return merged


def canonical_digest(document):
    """规范化摘要：排序键、紧凑分隔、UTF-8 后做 sha256（独立实现）。"""
    blob = json.dumps(document, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')
    return hashlib.sha256(blob).hexdigest()


class Scenario:
    def __init__(self, raw):
        self.name = raw['name']
        self.deadline = raw['deadline']
        self.pools = {}
        for pool in raw['pools']:
            self.pools[pool['id']] = {
                'id': pool['id'], 'cpu': pool['cpu'], 'memory': pool['memory'],
                'rate': pool['rate'], 'bandwidth': pool['bandwidth'],
                'blackouts': tuple(tuple(span) for span in
                                   _merge_blackouts(pool.get('blackouts', []))),
            }
        self.steps = {}
        for step in raw['steps']:
            edges = tuple(sorted(
                ((edge['source'], edge['size']) for edge in step.get('inputs', [])),
                key=lambda edge: edge[0]))
            self.steps[step['id']] = {
                'id': step['id'], 'work': step['work'], 'cpu': step['cpu'],
                'memory': step['memory'],
                'pools': tuple(sorted(step.get('pools', []))),
                'inputs': edges, 'release': step.get('release', 0),
                'failures': step.get('failures', 0), 'retries': step.get('retries', 0),
                'backoff': step.get('backoff', 0),
            }
        self.order = self._topo_order()

    def _topo_order(self):
        pending = {key: len(step['inputs']) for key, step in self.steps.items()}
        children = {key: [] for key in pending}
        for step in self.steps.values():
            for source, _ in step['inputs']:
                children[source].append(step['id'])
        ready = sorted(key for key, count in pending.items() if count == 0)
        order = []
        while ready:
            key = ready.pop(0)
            order.append(key)
            for child in sorted(children[key]):
                pending[child] -= 1
                if pending[child] == 0:
                    ready.append(child)
            ready.sort()
        if len(order) != len(self.steps):
            raise ValueError('依赖图有环')
        return tuple(order)

    def eligible(self, step):
        out = []
        for pool_id in sorted(self.pools):
            pool = self.pools[pool_id]
            if (not step['pools'] or pool_id in step['pools']) \
                    and pool['cpu'] >= step['cpu'] and pool['memory'] >= step['memory']:
                out.append(pool)
        return tuple(out)


def open_scan(ready, length, forbidden):
    """最早可行起点扫描。forbidden=(start,end,reason)，半开区间。

    起点被 [left,right) 覆盖就推到 right；right<=起点的段已无影响。
    返回 (start, 实际推迟过的约束元组)。
    """
    start = ready
    causes = []
    for left, right, reason in sorted(forbidden):
        if right <= start:
            continue
        if left >= start + length:
            break
        causes.append((reason, start, right))
        start = right
    return start, tuple(causes)


def load_segments(allocations, pool, step_cpu, step_memory):
    """R02/R03 由逐段占用量构造禁止段：cpu 或 memory 任一越界即禁。"""
    delta = {}
    for row in allocations:
        d = delta.setdefault(row['start'], [0, 0])
        d[0] += row['cpu']
        d[1] += row['memory']
        d = delta.setdefault(row['end'], [0, 0])
        d[0] -= row['cpu']
        d[1] -= row['memory']
    points = sorted(delta)
    spans = [(left, right, 'maintenance') for left, right in pool['blackouts']]
    cpu_used = memory_used = 0
    for index, point in enumerate(points[:-1]):
        cpu_used += delta[point][0]
        memory_used += delta[point][1]
        nxt = points[index + 1]
        cpu_full = cpu_used + step_cpu > pool['cpu']
        memory_full = memory_used + step_memory > pool['memory']
        if cpu_full or memory_full:
            if cpu_full and memory_full:
                label = 'cpu-memory'
            elif cpu_full:
                label = 'cpu'
            else:
                label = 'memory'
            spans.append((point, nxt, label))
    return tuple(sorted(spans))


def stage_inputs(scenario, step, attempt, dest, publications, reservations):
    """R04 入口暂排：各非本地输入按目的池单通道串行，半开端点可立即复用。"""
    sources = sorted(
        ((publications[source]['end'], source, size) for source, size in step['inputs']))
    slots = [(move['start'], move['end'], 'ingress') for move in reservations]
    landed = 0
    staged = []
    for ready, source, size in sources:
        origin = publications[source]['pool']
        arrival = ready
        if size and origin != dest['id']:
            length = duration(size, dest['bandwidth'])
            start, _ = open_scan(ready, length, sorted(slots))
            arrival = start + length
            staged.append({
                'step': step['id'], 'attempt': attempt, 'source': source,
                'origin': origin, 'destination': dest['id'], 'size': size,
                'ready': ready, 'start': start, 'end': arrival,
            })
            slots.append((start, arrival, 'ingress'))
        landed = max(landed, arrival)
    return landed, tuple(staged)


def dependency_bound(scenario):
    """R13 依赖下界：放松容量/搬运/维护/失败后的最短独立耗时与调度秩。"""
    shortest, earliest, source = {}, {}, {}
    for key in scenario.order:
        step = scenario.steps[key]
        options = [duration(step['work'], pool['rate']) for pool in scenario.eligible(step)]
        shortest[key] = min(options) if options else None
        if shortest[key] is None or any(earliest[src] is None for src, _ in step['inputs']):
            earliest[key], source[key] = None, None
            continue
        past = max(((earliest[src], src) for src, _ in step['inputs']), default=(0, None))
        earliest[key] = max(step['release'], past[0]) + shortest[key]
        source[key] = past[1] if past[0] > step['release'] else None
    viable = [(value, key) for key, value in earliest.items() if value is not None]
    if viable:
        target_value, target_key = max(viable)
    else:
        target_value, target_key = None, None
    chain, tail = [], target_key
    while tail is not None:
        chain.append(tail)
        tail = source[tail]
    successors = {key: [] for key in scenario.steps}
    for key in scenario.order:
        for src, _ in scenario.steps[key]['inputs']:
            successors[src].append(key)
    rank = {}
    for key in reversed(scenario.order):
        rank[key] = (shortest[key] or 0) + max((rank[c] for c in successors[key]), default=0)
    end = target_value if all(value is not None for value in earliest.values()) else None
    return {'end': end, 'path': list(reversed(chain)),
            'earliest': earliest, 'rank': rank}


def expected_schedule(raw_scenario):
    """独立推导完整预期报告（不含摘要身份字段，由调用方补 digest）。"""
    scenario = Scenario(raw_scenario)
    bound = dependency_bound(scenario)

    allocations = {pool_id: [] for pool_id in scenario.pools}
    ingress = {pool_id: [] for pool_id in scenario.pools}
    publications, terminal, attempts = {}, {}, {key: [] for key in scenario.steps}
    events = []
    waiting = {key: scenario.steps[key]['release'] for key in scenario.steps}
    def placement_for(step, number, pool):
        landed, transfers = stage_inputs(
            scenario, step, number, pool, publications, ingress[pool['id']])
        length = duration(step['work'], pool['rate'])
        forbidden = load_segments(allocations[pool['id']], pool, step['cpu'], step['memory'])
        upstream = max((publications[src]['end'] for src, _ in step['inputs']), default=0)
        start, constraints = open_scan(max(waiting[step['id']], landed), length, forbidden)
        return {
            'pool': pool['id'], 'start': start, 'end': start + length,
            'release': waiting[step['id']], 'upstream': upstream,
            'data_ready': landed, 'transfers': transfers, 'constraints': constraints,
        }

    while waiting:
        contest = []
        for key in scenario.order:
            if key not in waiting:
                continue
            step = scenario.steps[key]
            blocked = [src for src, _ in step['inputs']
                       if src in terminal and src not in publications]
            if blocked:
                terminal[key] = {'status': 'blocked', 'causes': list(blocked)}
                waiting.pop(key)
                continue
            if any(src not in publications for src, _ in step['inputs']):
                continue
            # 尝试号始终基于已落定的尝试数，重试回队后正确递增
            number = len(attempts[key]) + 1
            placements = tuple(placement_for(step, number, pool)
                               for pool in scenario.eligible(step))
            if not placements:
                terminal[key] = {'status': 'ineligible', 'causes': []}
                waiting.pop(key)
                continue
            choice = min(placements, key=lambda item: (item['start'], item['end'], item['pool']))
            order = (choice['start'], -bound['rank'][key], choice['end'], key)
            contest.append((order, key, number, choice, placements))
        if not contest:
            if not waiting:
                break
            # 固定点传播：无可用池/重试耗尽的任务终态后，其下游级联进入 blocked。
            progressed = False
            for key in scenario.order:
                if key not in waiting:
                    continue
                step = scenario.steps[key]
                blocked = [src for src, _ in step['inputs']
                           if src in terminal and src not in publications]
                if blocked:
                    terminal[key] = {'status': 'blocked', 'causes': list(blocked)}
                    waiting.pop(key)
                    progressed = True
            if progressed:
                continue
            raise RuntimeError('就绪前沿为空但仍有等待任务（图或规则实现有误）')
        _, key, number, choice, placements = min(contest, key=lambda entry: entry[0])
        step = scenario.steps[key]
        success = number > step['failures']
        can_retry = (not success) and number <= step['retries']
        outcome = 'succeeded' if success else 'retry' if can_retry else 'failed'
        row = {
            'step': key, 'attempt': number, 'pool': choice['pool'],
            'start': choice['start'], 'end': choice['end'],
            'cpu': step['cpu'], 'memory': step['memory'], 'outcome': outcome,
        }
        allocations[choice['pool']].append(row)
        ingress[choice['pool']].extend(choice['transfers'])
        decision = {**row, 'placement': choice,
                    'candidates': [
                        {'pool': item['pool'], 'start': item['start'],
                         'end': item['end'], 'data_ready': item['data_ready']}
                        for item in placements]}
        attempts[key].append(decision)
        events.append((choice['start'], 'start', key, number))
        events.append((choice['end'], outcome, key, number))
        if success:
            publications[key] = row
        if not can_retry:
            terminal[key] = {'status': outcome, 'causes': []}
        waiting.pop(key)
        if can_retry:
            waiting[key] = choice['end'] + step['backoff']

    return _assemble_report(scenario, bound, allocations, ingress,
                            publications, terminal, attempts, events)


def _wait_chain(placement):
    released = placement['release']
    upstream = max(released, placement['upstream'])
    landed = max(upstream, placement['data_ready'])
    gates = [('upstream', released, upstream), ('transport', upstream, landed)]
    gates.extend(placement['constraints'])
    return [{'reason': reason, 'from': start, 'to': end, 'ticks': end - start}
            for reason, start, end in gates if end > start]


def _event_profile(allocations):
    delta = {}
    for row in allocations:
        delta.setdefault(row['start'], [0, 0])
        delta.setdefault(row['end'], [0, 0])
        delta[row['start']][0] += row['cpu']
        delta[row['start']][1] += row['memory']
        delta[row['end']][0] -= row['cpu']
        delta[row['end']][1] -= row['memory']
    points = sorted(delta)
    profile = []
    cpu = memory = 0
    for index, point in enumerate(points[:-1]):
        cpu += delta[point][0]
        memory += delta[point][1]
        if cpu or memory:
            profile.append({'from': point, 'to': points[index + 1],
                            'cpu': cpu, 'memory': memory})
    return profile


def _assemble_report(scenario, bound, allocations, ingress,
                     publications, terminal, attempts, events):
    lanes = []
    for pool_id in sorted(scenario.pools):
        pool = scenario.pools[pool_id]
        rows = sorted(allocations[pool_id], key=lambda r: (r['start'], r['end'], r['step']))
        lanes.append({
            'pool': pool_id, 'cpu': pool['cpu'], 'memory': pool['memory'],
            'blackouts': [list(span) for span in pool['blackouts']],
            'compute': [dict(row) for row in rows],
            'ingress': [dict(move) for move in
                        sorted(ingress[pool_id], key=lambda move: move['start'])],
            'load': _event_profile(rows),
        })
    steps_view = {}
    for key in scenario.order:
        rows = []
        for row in attempts[key]:
            placement = dict(row['placement'])
            placement['constraints'] = [list(item) for item in placement['constraints']]
            placement['transfers'] = [dict(move) for move in placement['transfers']]
            rows.append({**row, 'placement': placement, 'wait': _wait_chain(placement)})
        steps_view[key] = {**terminal[key], 'attempts': rows}
    ordered_events = sorted(events, key=lambda row: (row[0], row[1] == 'start', row[2], row[3]))
    event_log = [{'at': tick, 'event': kind, 'step': key, 'attempt': number}
                 for tick, kind, key, number in ordered_events]
    all_rows = [row for group in allocations.values() for row in group]
    finish = max((row['end'] for row in all_rows), default=0)
    total = len(scenario.steps)
    completed = len(publications)
    summary = {
        'steps': total, 'completed': completed,
        'attempts': sum(len(group) for group in attempts.values()),
        'finish': finish, 'dependency_floor': bound['end'],
        'deadline': scenario.deadline,
        'deadline_status': (
            'incomplete' if completed < total
            else 'met' if finish <= scenario.deadline else 'missed'),
        'moved': sum(move['size'] for group in ingress.values() for move in group),
    }
    normalized = {
        'name': scenario.name, 'deadline': scenario.deadline,
        'pools': [
            {'id': pool['id'], 'cpu': pool['cpu'], 'memory': pool['memory'],
             'rate': pool['rate'], 'bandwidth': pool['bandwidth'],
             'blackouts': _merge_blackouts(pool['blackouts'])}
            for pool in sorted(scenario.pools.values(), key=lambda item: item['id'])],
        'steps': [
            {'id': step['id'], 'work': step['work'], 'cpu': step['cpu'],
             'memory': step['memory'], 'pools': list(step['pools']),
             'inputs': [{'source': src, 'size': size} for src, size in step['inputs']],
             'release': step['release'], 'failures': step['failures'],
             'retries': step['retries'], 'backoff': step['backoff']}
            for step in sorted(scenario.steps.values(), key=lambda item: item['id'])],
    }
    return {
        'format': 'stacktide/1', 'policy': 'earliest-start/1',
        'scenario': normalized, 'bound': bound, 'summary': summary,
        'lanes': lanes, 'steps': steps_view, 'events': event_log,
    }


def seal_report(report):
    """补齐 input_id/report_id，得到与公开格式一致的完整报告对象。"""
    sealed = dict(report)
    sealed['input_id'] = canonical_digest(sealed['scenario'])
    sealed['report_id'] = canonical_digest(
        {key: value for key, value in sealed.items() if key != 'report_id'})
    return sealed
