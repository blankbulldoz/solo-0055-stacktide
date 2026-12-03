"""错误报告变体库：每个变体都应被验证器拒绝，并给出指定规则编号。

变体基于受审场景的“正确报告”做最小篡改，保持其余部分不动，从而保证
拒绝原因可归因到单一计算规则。M14 是关键区分项：它仍然是合法排程，
只是比首次可用晚了一刻，必须由 R10（而非 R02/R03 等合法性规则）拒绝。
"""

import copy

from .oracle import canonical_digest, seal_report


def _rebuild_id(report):
    """篡改后重算 report_id，模拟“自洽但内容错误”的假报告（绕过 R00 摘要）。"""
    report = copy.deepcopy(report)
    report['report_id'] = canonical_digest(
        {key: value for key, value in report.items() if key != 'report_id'})
    return report


def _first_compute(report):
    lane = report['lanes'][0]
    return lane, sorted(lane['compute'], key=lambda row: (row['start'], row['step']))[0]


def build_mutants(scenario_loader):
    """scenario_loader: 名称 -> 场景 dict。返回 [(变体名, 场景, 坏报告, 预期规则集合)]。"""
    mutants = []

    def add(name, scenario_key, mutate, expected):
        base = seal_report_from(scenario_loader(scenario_key))
        broken = mutate(copy.deepcopy(base))
        mutants.append((name, scenario_loader(scenario_key), broken, expected))

    def seal_report_from(scenario):
        from .oracle import expected_schedule
        return seal_report(expected_schedule(scenario))

    # M01 直接撕裂 report_id，必须被 R00 身份检查拦住
    def m01(report):
        report['report_id'] = '0' * 64
        return report
    add('M01 撕裂内容摘要', 's1', m01, {'R00'})

    # M02 计算槽超载：把第二个尝试提前到与首个尝试同刻（槽位不够）
    def m02(report):
        lane, first = _first_compute(report)
        second = sorted(lane['compute'], key=lambda row: row['start'])[1]
        second['start'] = first['start']
        second['end'] = first['start'] + (second['end'] - second['start'])
        step_row = _sync_step(report, second)
        return _rebuild_id(report)
    add('M02 计算槽超载', 's1', m02, {'R02'})

    # M03 内存超载：把第二个高内存尝试提前到与首个尝试重叠的刻度（槽有余、内存不够）
    def m03(report):
        lane = report['lanes'][0]
        rows = sorted(lane['compute'], key=lambda row: (row['start'], row['step']))
        target = rows[1]
        target['start'] -= 1
        target['end'] -= 1
        _sync_step(report, target)
        return _rebuild_id(report)
    add('M03 内存超载', 's2', m03, {'R03'})

    # M04 入口单通道冲突：让第二路搬运与第一路在同池入口重叠
    def m04(report):
        lane = next(lane for lane in report['lanes'] if lane['ingress'])
        moves = sorted(lane['ingress'], key=lambda move: move['start'])
        moves[1]['start'] = moves[0]['start']
        moves[1]['end'] = moves[0]['start'] + (moves[1]['end'] - moves[1]['start'])
        return _rebuild_id(report)
    add('M04 入口搬运重叠', 's5', m04, {'R04'})

    # M05 搬运早于上游发布：把搬运起点挪到上游结束之前
    def m05(report):
        lane = next(lane for lane in report['lanes'] if lane['ingress'])
        move = sorted(lane['ingress'], key=lambda move: move['start'])[0]
        source_end = next(
            row['end'] for view in report['steps'].values()
            for row in view['attempts']
            if row['step'] == move['source'] and row['outcome'] == 'succeeded')
        move['start'] = source_end - 1
        return _rebuild_id(report)
    add('M05 搬运早于发布', 's5', m05, {'R05'})

    # M06 违反半开区间：把第二路入口搬运的起点挪到第一路搬运内部（端点不可侵入）
    def m06(report):
        lane = next(lane for lane in report['lanes'] if len(lane['ingress']) >= 2)
        moves = sorted(lane['ingress'], key=lambda move: move['start'])
        moves[1]['start'] = moves[0]['end'] - 1
        moves[1]['end'] = moves[1]['start'] + (moves[1]['end'] - moves[1]['start'])
        return _rebuild_id(report)
    add('M06 侵入半开端点', 's5', m06, {'R06', 'R04'})

    # M07 撞维护窗：把首个尝试拉长到覆盖维护窗起点
    def m07(report):
        lane, first = _first_compute(report)
        blackout = lane['blackouts'][0]
        first['end'] = blackout[0] + 1
        _sync_step(report, first)
        return _rebuild_id(report)
    add('M07 撞维护窗', 's4', m07, {'R07'})

    # M08 抹掉退避：重试起点早于“前次结束+退避”
    def m08(report):
        view = next(view for view in report['steps'].values()
                    if len(view['attempts']) > 1)
        first, second = view['attempts'][0], view['attempts'][1]
        second['start'] = first['end']
        second['end'] = first['end'] + (second['end'] - second['start'])
        lane = next(lane for lane in report['lanes']
                    if any(row['step'] == second['step'] for row in lane['compute']))
        for row in lane['compute']:
            if row['step'] == second['step'] and row['attempt'] == second['attempt']:
                row['start'], row['end'] = second['start'], second['end']
        return _rebuild_id(report)
    add('M08 退避被压缩', 's6', m08, {'R08'})

    # M09 篡改结局序列：失败尝试被改成成功（下游却还在等）
    def m09(report):
        view = next(view for view in report['steps'].values()
                    if any(row['outcome'] in ('retry', 'failed')
                           for row in view['attempts']))
        first = view['attempts'][0]
        first['outcome'] = 'succeeded'
        for lane in report['lanes']:
            for row in lane['compute']:
                if row['step'] == first['step'] and row['attempt'] == first['attempt']:
                    row['outcome'] = 'succeeded'
        return _rebuild_id(report)
    add('M09 失败尝试伪装成功', 's6', m09, {'R08'})

    # M10 下游在上游成功前开工
    def m10(report):
        target = next(step_id for step_id, view in report['steps'].items()
                      if any(step['id'] == step_id and step.get('inputs')
                             for step in report['scenario']['steps']))
        row = report['steps'][target]['attempts'][0]
        source = next(edge['source'] for step in report['scenario']['steps']
                      if step['id'] == target for edge in step['inputs'])
        source_end = next(r['end'] for r in report['steps'][source]['attempts']
                          if r['outcome'] == 'succeeded')
        row['start'] = source_end - 1
        for lane in report['lanes']:
            for lane_row in lane['compute']:
                if lane_row['step'] == target and lane_row['attempt'] == row['attempt']:
                    lane_row['start'] = row['start']
        return _rebuild_id(report)
    add('M10 下游提前开工', 's6', m10, {'R05'})

    # M11 摘要造假：finish 减一，制造 R11 不一致
    def m11(report):
        report['summary']['finish'] -= 1
        return _rebuild_id(report)
    add('M11 摘要 finish 造假', 's1', m11, {'R11'})

    # M12 期限判定造假：missed 改成 met
    def m12(report):
        report['summary']['deadline_status'] = 'met'
        return _rebuild_id(report)
    add('M12 期限状态造假', 's4', m12, {'R14'})

    # M13 依赖下界造假：dependency_floor 减一
    def m13(report):
        if report['bound']['end'] is not None:
            report['bound']['end'] -= 1
        report['summary']['dependency_floor'] = report['bound']['end']
        return _rebuild_id(report)
    add('M13 依赖下界造假', 's5', m13, {'R13'})

    # M14 合法但多等一刻：把一个无依赖任务的首次尝试整体推迟 1 刻。
    # 选择资源充裕池上的独立任务，使全部容量/维护/搬运约束依然成立；
    # 必须由 R10 首次可用区间拒绝，而不是 R02/R03/R06 等合法性规则。
    def m14(report):
        lane = next(lane for lane in report['lanes']
                    if all(not move['step'] == _solo_step(report, lane)
                           for move in lane['ingress']))
        target_id = _solo_step(report, lane)
        target = next(row for row in lane['compute']
                      if row['step'] == target_id and row['attempt'] == 1)
        target['start'] += 1
        target['end'] += 1
        _sync_step(report, target)
        return _rebuild_id(report)
    add('M14 合法但多等一刻', 's5', m14, {'R10'})

    # M15 择局错误：把同刻候选的池改成另一个合格池（开始刻度相同，违反 R09）
    def m15(report):
        target = next(step_id for step_id, view in report['steps'].items()
                      if len(view['attempts'][0]['candidates']) > 1)
        row = report['steps'][target]['attempts'][0]
        other = next(candidate for candidate in row['candidates']
                     if candidate['pool'] != row['pool'])
        row['pool'] = other['pool']
        for lane in report['lanes']:
            for lane_row in lane['compute']:
                if lane_row['step'] == target and lane_row['attempt'] == row['attempt']:
                    lane_row['pool'] = other['pool']
        return _rebuild_id(report)
    add('M15 同刻择局换池', 's8', m15, {'R09'})

    return mutants


def _sync_step(report, compute_row):
    view = report['steps'][compute_row['step']]
    for row in view['attempts']:
        if row['attempt'] == compute_row['attempt']:
            row['start'] = compute_row['start']
            row['end'] = compute_row['end']
            row['pool'] = compute_row['pool']
    return compute_row


def _solo_step(report, lane):
    """找该池上没有入口搬运、无上游、也没有任何下游的叶子独立任务。

    推迟叶子任务不会改变任何搬运的就绪刻度，因此篡改后的排程仍然完全合法，
    只是比首次可用晚了一刻——专门用来检验 R10 能否区分“合法但多等”。
    """
    moved_steps = {move['step'] for move in lane['ingress']}
    has_downstream = {edge['source'] for step in report['scenario']['steps']
                      for edge in step.get('inputs', [])}
    for step in report['scenario']['steps']:
        if step['id'] in moved_steps or step.get('inputs') or step['id'] in has_downstream:
            continue
        if any(row['step'] == step['id'] for row in lane['compute']):
            return step['id']
    raise RuntimeError('该池上找不到可安全推迟的叶子独立任务')
