"""公开报告的独立规则验证器。

输入：一份场景对象 + 一份待审报告（完整 stacktide/1 报告或其篡改变体）。
输出：VerificationResult，其中每条违规都带规则编号、定位与可复现反例。

本模块不 import stacktide.*；预期答案全部来自同包 oracle/prover。
规则清单（与 README 对应）：
  R00 身份与完整性    R01 耗时取整        R02 计算槽容量      R03 内存容量
  R04 入口单通道搬运  R05 依赖与发布      R06 半开区间端点    R07 维护窗
  R08 失败/重试/退避  R09 确定性择局      R10 首次可用区间
  R11 摘要一致        R12 事件时间线      R13 依赖下界        R14 期限判定
"""

from dataclasses import dataclass, field

from .oracle import Scenario, canonical_digest, duration, expected_schedule, seal_report
from .prover import compare_report


@dataclass
class Violation:
    rule: str
    kind: str
    message: str
    location: str = ''
    counterexample: dict = field(default_factory=dict)

    def as_dict(self):
        data = {'rule': self.rule, 'kind': self.kind, 'message': self.message}
        if self.location:
            data['location'] = self.location
        if self.counterexample:
            data['counterexample'] = self.counterexample
        return data


@dataclass
class VerificationResult:
    ok: bool
    violations: list
    expected: dict = None

    def as_dict(self):
        return {'ok': self.ok,
                'violations': [v.as_dict() for v in self.violations]}


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def verify_report(raw_scenario, report, enforce_domain=None):
    """核对报告。enforce_domain 给定时先跑 B0 域检查（域违规直接 R00）。"""
    violations = []

    if enforce_domain is not None:
        try:
            enforce_domain(raw_scenario)
        except Exception as exc:
            violations.append(Violation('R00', 'domain', f'输入不属于有界域 B0：{exc}'))
            return VerificationResult(False, violations)

    if not isinstance(report, dict):
        violations.append(Violation('R00', 'shape', '报告不是 JSON 对象'))
        return VerificationResult(False, violations)

    expected = seal_report(expected_schedule(raw_scenario))
    scenario = Scenario(raw_scenario)

    _check_identity(report, expected, violations)
    _check_structure(report, scenario, violations)
    if violations:
        # 结构已坏时后续逐条核对没有共同基础，先返回可定位的问题。
        return VerificationResult(False, violations, expected)

    _check_attempts(report, scenario, violations)
    _check_transfers(report, scenario, violations)
    _check_publications_and_dependencies(report, scenario, violations)
    _check_failures(report, scenario, violations)
    _check_summary(report, expected, violations)
    _check_events(report, expected, violations)
    _check_bound(report, expected, violations)
    _check_equivalence(report, expected, violations)

    if not any(v.rule in ('R02', 'R03', 'R04', 'R07', 'R08') for v in violations):
        # 只有在基础合法性成立时，最早可用/择局举证才有意义。
        _, earliness = compare_report(raw_scenario, report)
        for item in earliness:
            violations.append(Violation(
                item['rule'], item['kind'], item['message'],
                location=f"steps.{item.get('step') or '*'}",
                counterexample=item.get('counterexample', {})))

    return VerificationResult(not violations, violations, expected)


def _check_identity(report, expected, violations):
    if report.get('format') != 'stacktide/1' or report.get('policy') != 'earliest-start/1':
        violations.append(Violation('R00', 'format', 'format/policy 与受支持版本不一致'))
    if report.get('input_id') != expected['input_id']:
        violations.append(Violation(
            'R00', 'input_id', 'input_id 与规范化场景摘要不一致',
            counterexample={'reported': report.get('input_id'),
                            'expected': expected['input_id']}))
    claimed = report.get('report_id')
    body = {key: value for key, value in report.items() if key != 'report_id'}
    try:
        actual = canonical_digest(body)
    except (TypeError, ValueError):
        actual = None
    if actual is None:
        violations.append(Violation('R00', 'report_id', '报告内容无法规范化摘要'))
    elif claimed != actual:
        violations.append(Violation(
            'R00', 'report_id', 'report_id 与报告正文不一致（内容被改动或重算标识缺失）',
            counterexample={'reported': claimed, 'recomputed': actual}))


def _check_structure(report, scenario, violations):
    for key in ('scenario', 'summary', 'bound', 'lanes', 'steps', 'events'):
        if key not in report:
            violations.append(Violation('R00', 'missing', f'报告缺少顶层字段 {key}'))
    if violations:
        return
    if report['scenario'] != expected_scenario_shape(scenario):
        violations.append(Violation('R00', 'scenario', '报告冻结的场景与受审输入规范化结果不同'))
    if set(report['steps']) != set(scenario.steps):
        violations.append(Violation('R00', 'steps', 'steps 视图的任务集合与场景不一致'))
    lane_pools = {lane['pool'] for lane in report['lanes']}
    if lane_pools != set(scenario.pools):
        violations.append(Violation('R00', 'lanes', 'lanes 的工作池集合与场景不一致'))


def expected_scenario_shape(scenario):
    return {
        'name': scenario.name, 'deadline': scenario.deadline,
        'pools': [
            {'id': pool['id'], 'cpu': pool['cpu'], 'memory': pool['memory'],
             'rate': pool['rate'], 'bandwidth': pool['bandwidth'],
             'blackouts': [list(span) for span in pool['blackouts']]}
            for pool in sorted(scenario.pools.values(), key=lambda item: item['id'])],
        'steps': [
            {'id': step['id'], 'work': step['work'], 'cpu': step['cpu'],
             'memory': step['memory'], 'pools': list(step['pools']),
             'inputs': [{'source': src, 'size': size} for src, size in step['inputs']],
             'release': step['release'], 'failures': step['failures'],
             'retries': step['retries'], 'backoff': step['backoff']}
            for step in sorted(scenario.steps.values(), key=lambda item: item['id'])],
    }


def _check_attempts(report, scenario, violations):
    for lane in report['lanes']:
        pool = scenario.pools[lane['pool']]
        for row in lane['compute']:
            step = scenario.steps.get(row['step'])
            if step is None:
                violations.append(Violation('R00', 'unknown-step',
                                            f"未知任务 {row['step']} 出现在池 {lane['pool']}",
                                            location=f"lanes.{lane['pool']}"))
                continue
            location = f"steps.{step['id']}.attempts[{row['attempt']}]"
            # R01 耗时取整
            need = duration(step['work'], pool['rate'])
            if row['end'] - row['start'] != need or not _is_int(row['start']):
                violations.append(Violation(
                    'R01', 'duration',
                    f"尝试长度 {row['end'] - row['start']} 不等于 ceil({step['work']}/{pool['rate']})={need}",
                    location, {'reported': [row['start'], row['end']], 'expected_length': need}))
            # R07 维护窗：计算窗与任何维护窗重叠即违规
            for blackout in pool['blackouts']:
                if row['start'] < blackout[1] and blackout[0] < row['end']:
                    violations.append(Violation(
                        'R07', 'blackout-overlap',
                        f"尝试窗 [{row['start']},{row['end']}) 撞上维护窗 {list(blackout)}",
                        location, {'blackout': list(blackout)}))
        # R02/R03 逐刻度两维容量。半开区间端点可相接：超载重叠由容量规则拒绝，
        # 端点同一刻的接续（前者 end == 后者 start）天然不落在同一段内。
        ticks = sorted({point for row in lane['compute'] for point in (row['start'], row['end'])})
        for left, right in zip(ticks, ticks[1:]):
            active = [row for row in lane['compute'] if row['start'] <= left < row['end']]
            cpu = sum(row['cpu'] for row in active)
            memory = sum(row['memory'] for row in active)
            if cpu > pool['cpu']:
                violations.append(Violation(
                    'R02', 'cpu-over-capacity',
                    f"池 {lane['pool']} 刻度 [{left},{right}) 计算槽占用 {cpu} 超过容量 {pool['cpu']}",
                    f'lanes.{lane["pool"]}',
                    {'tick': left, 'used': cpu, 'capacity': pool['cpu'],
                     'occupants': [r['step'] for r in active]}))
            if memory > pool['memory']:
                violations.append(Violation(
                    'R03', 'memory-over-capacity',
                    f"池 {lane['pool']} 刻度 [{left},{right}) 内存占用 {memory} 超过容量 {pool['memory']}",
                    f'lanes.{lane["pool"]}',
                    {'tick': left, 'used': memory, 'capacity': pool['memory'],
                     'occupants': [r['step'] for r in active]}))
        # R06 半开区间：所有端点必须是非负整数；负起点或非整数端点没有刻度语义
        for row in lane['compute']:
            if not (_is_int(row['start']) and _is_int(row['end'])
                    and row['start'] >= 0 and row['end'] > row['start']):
                violations.append(Violation(
                    'R06', 'bad-interval',
                    f"池 {lane['pool']} 上 {row['step']}#{row['attempt']} 的区间 "
                    f"[{row['start']},{row['end']}) 不符合非负整数半开区间",
                    f'lanes.{lane["pool"]}'))


def _check_transfers(report, scenario, violations):
    for lane in report['lanes']:
        pool = scenario.pools[lane['pool']]
        moves = sorted(lane['ingress'], key=lambda move: (move['start'], move['end']))
        for move in moves:
            location = f"lanes.{lane['pool']}.ingress.{move['step']}#{move['attempt']}"
            step = scenario.steps.get(move['step'])
            if step is None:
                violations.append(Violation('R00', 'unknown-step',
                                            f"搬运引用未知任务 {move['step']}", location))
                continue
            # R01 搬运时长同样按带宽向上取整
            need = duration(move['size'], pool['bandwidth'])
            if move['end'] - move['start'] != need:
                violations.append(Violation(
                    'R01', 'transfer-duration',
                    f"搬运长度 {move['end'] - move['start']} 不等于 ceil({move['size']}/{pool['bandwidth']})={need}",
                    location))
            # R05 搬运不得早于上游发布
            upstream_end = _attempt_end(report, move['source'])
            if upstream_end is None:
                violations.append(Violation(
                    'R05', 'source-unpublished',
                    f"搬运源 {move['source']} 没有成功发布，却产生了搬运", location))
            elif move['start'] < upstream_end:
                violations.append(Violation(
                    'R05', 'before-publication',
                    f"搬运在刻度 {move['start']} 开始，但上游 {move['source']} 到 {upstream_end} 才发布",
                    location, {'transfer_start': move['start'], 'source_end': upstream_end}))
            # 搬运必须在对应计算开始前到齐
            compute = _find_attempt(report, move['step'], move['attempt'])
            if compute is not None and move['end'] > compute['start']:
                violations.append(Violation(
                    'R04', 'late-arrival',
                    f"搬运到齐 {move['end']} 晚于计算开始 {compute['start']}", location))
        # R04/R06 单通道半开规则：同一入口的搬运不得真重叠；
        # 端点相接（前者 end == 后者 start）合法，正是半开区间的复用边界。
        for index, move in enumerate(moves):
            for other in moves[index + 1:]:
                if move['start'] < other['end'] and other['start'] < move['end']:
                    violations.append(Violation(
                        'R04', 'ingress-contention',
                        f"池 {lane['pool']} 入口搬运 {move['step']}#{move['attempt']} 与 "
                        f"{other['step']}#{other['attempt']} 在单通道上重叠",
                        f'lanes.{lane["pool"]}.ingress',
                        {'a': [move['start'], move['end']],
                         'b': [other['start'], other['end']]}))
        # 零搬运量/同池边不得产生搬运记录
        for move in moves:
            step = scenario.steps[move['step']]
            edge = next((e for e in step['inputs'] if e[0] == move['source']), None)
            if edge is None:
                violations.append(Violation(
                    'R04', 'phantom-transfer',
                    f"不存在 {move['source']} -> {move['step']} 的边，却出现搬运",
                    f'lanes.{lane["pool"]}.ingress'))
            elif edge[1] == 0 or move['origin'] == lane['pool']:
                violations.append(Violation(
                    'R04', 'local-edge-transfer',
                    f"零搬运量或同池边 {move['source']} -> {move['step']} 不应占用入口",
                    f'lanes.{lane["pool"]}.ingress'))


def _check_publications_and_dependencies(report, scenario, violations):
    for step_id, view in report['steps'].items():
        step = scenario.steps[step_id]
        attempts = view['attempts']
        if not attempts:
            # blocked（上游终态失败）与 ineligible（无可用池）任务合法地没有任何尝试
            if view['status'] not in ('blocked', 'ineligible'):
                violations.append(Violation(
                    'R05', 'no-attempt',
                    f'任务 {step_id} 终态为 {view["status"]} 却没有任何尝试记录',
                    f'steps.{step_id}'))
            continue
        # R05 只有末次成功尝试才发布；任何尝试开始都要求上游已发布
        succeeded = [row for row in attempts if row['outcome'] == 'succeeded']
        if len(succeeded) > 1:
            violations.append(Violation(
                'R05', 'multi-publication', f'任务 {step_id} 出现多次成功尝试',
                f'steps.{step_id}'))
        terminal_ok = view['status'] in ('succeeded', 'failed', 'blocked', 'ineligible')
        if not terminal_ok:
            violations.append(Violation(
                'R05', 'bad-terminal-status',
                f"任务 {step_id} 终态 {view['status']} 非法", f'steps.{step_id}'))
        if view['status'] == 'succeeded' and not succeeded:
            violations.append(Violation(
                'R05', 'success-without-publication',
                f'任务 {step_id} 标记成功却没有成功尝试', f'steps.{step_id}'))
        for row in attempts:
            for source, _ in step['inputs']:
                source_end = _attempt_end(report, source)
                if source_end is None:
                    violations.append(Violation(
                        'R05', 'upstream-never-published',
                        f"{step_id} 在 {source} 从未成功发布的情况下开工",
                        f'steps.{step_id}.attempts[{row["attempt"]}]',
                        {'upstream': source}))
                elif row['start'] < source_end:
                    violations.append(Violation(
                        'R05', 'premature-start',
                        f"{step_id} 于 {row['start']} 开工，早于上游 {source} 发布刻度 {source_end}",
                        f'steps.{step_id}.attempts[{row["attempt"]}]',
                        {'start': row['start'], 'upstream_end': source_end}))
            if row['start'] < step['release']:
                violations.append(Violation(
                    'R05', 'before-release',
                    f"{step_id} 于 {row['start']} 开工，早于释放刻度 {step['release']}",
                    f'steps.{step_id}.attempts[{row["attempt"]}]'))


def _check_failures(report, scenario, violations):
    for step_id, view in report['steps'].items():
        step = scenario.steps[step_id]
        attempts = view['attempts']
        outcomes = [row['outcome'] for row in attempts]
        expected_outcomes = []
        for number in range(1, len(attempts) + 1):
            success = number > step['failures']
            can_retry = (not success) and number <= step['retries']
            expected_outcomes.append(
                'succeeded' if success else 'retry' if can_retry else 'failed')
        if outcomes != expected_outcomes[:len(outcomes)]:
            violations.append(Violation(
                'R08', 'outcome-sequence',
                f'{step_id} 尝试结局序列 {outcomes} 与 failures={step["failures"]},'
                f'retries={step["retries"]} 推导的 {expected_outcomes} 不符',
                f'steps.{step_id}',
                {'reported': outcomes, 'expected': expected_outcomes}))
        # R08 重试释放刻度 = 前次结束 + 退避；失败也占用算力（已在 R02/R03 覆盖）
        for previous, current in zip(attempts, attempts[1:]):
            gap = current['start'] - previous['end']
            if gap < step['backoff']:
                violations.append(Violation(
                    'R08', 'backoff-violated',
                    f'{step_id} 重试间隔 {gap} 小于退避 {step["backoff"]}',
                    f'steps.{step_id}',
                    {'prev_end': previous['end'], 'next_start': current['start'],
                     'backoff': step['backoff']}))
        if view['status'] in ('failed', 'blocked'):
            for lane in report['lanes']:
                for row in lane['compute']:
                    step = scenario.steps.get(row['step'])
                    if step is None:
                        continue
                    if any(src == step_id for src, _ in step['inputs']) and \
                            view['status'] == 'failed' and row['outcome'] == 'succeeded':
                        violations.append(Violation(
                            'R08', 'ran-after-exhaustion',
                            f"{row['step']} 在 {step_id} 重试耗尽后仍成功，下游应不可开工",
                            f'steps.{row["step"]}'))


def _check_summary(report, expected, violations):
    if report['summary'] != expected['summary']:
        for key in expected['summary']:
            if report['summary'].get(key) != expected['summary'][key]:
                rule = 'R14' if key == 'deadline_status' else 'R11'
                violations.append(Violation(
                    rule, f'summary-{key}',
                    f"摘要字段 {key}={report['summary'].get(key)} 与独立复算值 "
                    f"{expected['summary'][key]} 不一致",
                    'summary',
                    {'reported': report['summary'].get(key),
                     'expected': expected['summary'][key]}))


def _check_events(report, expected, violations):
    if report['events'] != expected['events']:
        violations.append(Violation(
            'R12', 'event-timeline',
            '逐刻度事件时间线与独立回放不一致（同刻度应先发布结束事件、后开始事件，再按 id/尝试号排序）',
            'events',
            {'reported_head': report['events'][:6], 'expected_head': expected['events'][:6]}))


def _check_bound(report, expected, violations):
    if report['bound'] != expected['bound']:
        violations.append(Violation(
            'R13', 'dependency-bound',
            '依赖下界（最短独立耗时/路径/调度秩）与独立复算不一致',
            'bound',
            {'reported': report['bound'], 'expected': expected['bound']}))


def _check_equivalence(report, expected, violations):
    """逐字段对比确定性排程结果，覆盖等待链、候选与泳道细节。"""
    for section in ('lanes', 'steps'):
        if report.get(section) != expected[section]:
            violations.append(Violation(
                'R09', f'{section}-mismatch',
                f'{section} 与独立预言机的确定性结果不一致',
                section,
                {'reported': report.get(section), 'expected': expected[section]}))


def _attempt_end(report, step_id):
    view = report.get('steps', {}).get(step_id)
    if not view:
        return None
    succeeded = [row for row in view['attempts'] if row['outcome'] == 'succeeded']
    return succeeded[-1]['end'] if succeeded else None


def _find_attempt(report, step_id, attempt):
    view = report.get('steps', {}).get(step_id)
    if not view:
        return None
    for row in view['attempts']:
        if row['attempt'] == attempt:
            return row
    return None
