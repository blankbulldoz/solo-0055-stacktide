"""按计算图寻找两份运行报告之间的任务对应关系。

老的按 ID 对照在 :mod:`stacktide.views.comparison`，保持不变。本模块面向
「新方案批量改名、支路中间插步」的发布审核场景：

* 用户先给出若干**确认对**（硬种子，冲突会显式上报）；
* 综合计算规格（work/cpu/memory/可用池）、依赖方向（入边/出边与拓扑位置）
  和输入量（边上的 size，按多重集对齐，与数组顺序和任务命名无关）打分；
* 只有一对一、分数足够高且相对次优有明显优势的关系才自动推断；
* 一个任务仍有多个合理对应时，全部作为候选留给用户确认，绝不强行配对；
* 确实没有任何合理对应的任务才列为移除/新增；
* 已确认对即使规格、依赖、输入量或尝试结果变化也保留对应，并分别给出
  规格、依赖、排程三组变化明细。

入口 :func:`match_graph` 接受已计算的报告（``calculate``/``replay`` 的
返回值），也宽容地接受原始场景文档（会现场计算）。
"""

from ..model.errors import InputError
from .comparison import signatures

FORMAT = 'stacktide-graph-match/1'

#: 进入候选列表的最低相似度。低于它视为没有合理对应（移除/新增）。
CANDIDATE_FLOOR = 0.55
#: 自动推断要求的最低总分。
AUTO_MIN_SCORE = 0.80
#: 自动推断要求的最优与次优分差（两侧都要满足一对一优势）。
AUTO_MARGIN = 0.10
#: 依赖边对齐时，非身份边被视为「同一条边改写」的最低 token 相似度。
EDGE_ALIGN_FLOOR = 0.50
#: 每个待确认任务最多回显的候选数。
MAX_CANDIDATES = 8

SPEC_WEIGHTS = (('work', 0.45), ('cpu', 0.30), ('memory', 0.25))
CHANGE_CONDITIONS = (('release', '释放刻度'), ('failures', '已知失败次数'),
                     ('retries', '允许重试'), ('backoff', '退避刻度'))
SPEC_CHANGE_FIELDS = (('work', '工作量'), ('cpu', '计算槽'),
                      ('memory', '内存'), ('pools', '声明工作池'))


# ---------------------------------------------------------------------------
# 基础相似度
# ---------------------------------------------------------------------------

def number_similarity(before, after):
    """整数标量相似度：相等为 1，否则按较大值归一化的相对差。"""
    if before == after:
        return 1.0
    base = max(abs(before), abs(after), 1)
    return max(0.0, 1.0 - abs(before - after) / base)


def pool_similarity(left_pools, right_pools):
    """声明池集合的 Jaccard；空集合表示「任意池」，两侧皆空为完全一致。"""
    if not left_pools and not right_pools:
        return 1.0
    if not left_pools or not right_pools:
        # 一方限定池、另一方不限定：可兼容但不是同一规格。
        return 0.45
    left, right = set(left_pools), set(right_pools)
    union = left | right
    return len(left & right) / len(union) if union else 1.0


def spec_similarity(left_step, right_step):
    return sum(weight * number_similarity(left_step[field], right_step[field])
               for field, weight in SPEC_WEIGHTS)


def hungarian_max(matrix):
    """矩形权重矩阵的最大权一对一匹配（补零成方阵后用 Hungarian 最小化）。

    返回 ``(总权重, [(行, 列, 权重), ...])``；未匹配边贡献 0，由调用方按
    ``max(两侧边数)`` 归一化，因此插步导致的边数差异会自然拉低相似度。
    """
    n = len(matrix)
    m = len(matrix[0]) if n else 0
    if n == 0 or m == 0:
        return 0.0, []
    size = max(n, m)
    cost = [[0.0] * size for _ in range(size)]
    for i in range(n):
        for j in range(m):
            cost[i][j] = -float(matrix[i][j])
    u = [0.0] * (size + 1)
    v = [0.0] * (size + 1)
    pair_row = [0] * (size + 1)   # pair_row[列] = 分配到该列的行（1 基）
    way = [0] * (size + 1)
    for i in range(1, size + 1):
        pair_row[0] = i
        j0 = 0
        minv = [float('inf')] * (size + 1)
        used = [False] * (size + 1)
        while True:
            used[j0] = True
            i0 = pair_row[j0]
            delta = float('inf')
            j1 = 0
            for j in range(1, size + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(size + 1):
                if used[j]:
                    u[pair_row[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if pair_row[j0] == 0:
                break
        while True:
            j1 = way[j0]
            pair_row[j0] = pair_row[j1]
            j0 = j1
            if j0 == 0:
                break
    matches = []
    total = 0.0
    for j in range(1, size + 1):
        i = pair_row[j]
        if i and i <= n and j <= m:
            weight = matrix[i - 1][j - 1]
            matches.append((i - 1, j - 1, weight))
            total += weight
    return total, matches


# ---------------------------------------------------------------------------
# 报告索引
# ---------------------------------------------------------------------------

class ReportIndex:
    """把一份报告整理成匹配所需的图视图。"""

    def __init__(self, report):
        self.report = report
        scenario = report['scenario']
        self.name = scenario.get('name', '')
        self.steps = {step['id']: step for step in scenario['steps']}
        # 结果行按拓扑序插入；HTTP 往返后字典顺序仍然保留。
        ordered = [key for key in report.get('steps', {}) if key in self.steps]
        ordered.extend(key for key in self.steps if key not in ordered)
        self.order = tuple(ordered)
        self.incoming = {key: [{'peer': edge['source'], 'size': edge['size']}
                               for edge in step.get('inputs', [])]
                         for key, step in self.steps.items()}
        self.out_edges = {key: [] for key in self.steps}
        for key, edges in self.incoming.items():
            for edge in edges:
                self.out_edges[edge['peer']].append({'peer': key, 'size': edge['size']})
        self.depth = {}
        self.height = {}
        self._ranks()

    def _ranks(self):
        def depth(key):
            if key in self.depth:
                return self.depth[key]
            edges = self.incoming[key]
            self.depth[key] = 0 if not edges else 1 + max(depth(e['peer']) for e in edges)
            return self.depth[key]

        def height(key):
            if key in self.height:
                return self.height[key]
            edges = self.out_edges[key]
            self.height[key] = 0 if not edges else 1 + max(height(e['peer']) for e in edges)
            return self.height[key]

        for key in self.steps:
            depth(key)
            height(key)

    def brief(self, key):
        result = self.report.get('steps', {}).get(key, {})
        attempts = result.get('attempts', []) if isinstance(result, dict) else []
        return {'id': key, 'status': result.get('status'),
                'finish': attempts[-1]['end'] if attempts else None}


def coerce_report(value):
    """接受报告对象；若给的是原始场景文档则先完整试算。"""
    if isinstance(value, dict) and isinstance(value.get('scenario'), dict) \
            and isinstance(value.get('steps'), dict):
        return value
    if isinstance(value, dict) and isinstance(value.get('steps'), list):
        from ..records.report import calculate
        return calculate(value)
    raise InputError('对照', '匹配需要两份已计算报告或合法场景文档')


# ---------------------------------------------------------------------------
# 打分
# ---------------------------------------------------------------------------

def edge_token_similarity(left_edge, right_edge, left_index, right_index, mapping):
    """两条边的相似度：已建立对应的邻点身份 + 输入量 + 邻点规格/池。"""
    identity = 1.0 if mapping.get(left_edge['peer']) == right_edge['peer'] else 0.0
    size_score = number_similarity(left_edge['size'], right_edge['size'])
    left_peer = left_index.steps[left_edge['peer']]
    right_peer = right_index.steps[right_edge['peer']]
    neighbor_spec = spec_similarity(left_peer, right_peer)
    neighbor_pool = pool_similarity(tuple(left_peer.get('pools', [])),
                                    tuple(right_peer.get('pools', [])))
    return (0.45 * identity + 0.30 * size_score
            + 0.15 * neighbor_spec + 0.10 * neighbor_pool)


def edge_set_score(left_edges, right_edges, left_index, right_index, mapping):
    """边多重集对齐得分（与边的数组顺序无关），返回 0..1 与配对明细。"""
    if not left_edges and not right_edges:
        return 1.0, []
    matrix = [[edge_token_similarity(a, b, left_index, right_index, mapping)
               for b in right_edges] for a in left_edges]
    total, pairs = hungarian_max(matrix)
    return total / max(len(left_edges), len(right_edges)), pairs


def position_similarity(left_index, right_index, left_id, right_id):
    return sum((
        number_similarity(len(left_index.incoming[left_id]),
                          len(right_index.incoming[right_id])),
        number_similarity(len(left_index.out_edges[left_id]),
                          len(right_index.out_edges[right_id])),
        number_similarity(left_index.depth[left_id], right_index.depth[right_id]),
        number_similarity(left_index.height[left_id], right_index.height[right_id]),
    )) / 4.0


def score_pair(left_index, right_index, left_id, right_id, mapping):
    """返回 ``(总分, 理由列表, 分量)``。"""
    left_step = left_index.steps[left_id]
    right_step = right_index.steps[right_id]
    spec = spec_similarity(left_step, right_step)
    pool = pool_similarity(tuple(left_step.get('pools', [])),
                           tuple(right_step.get('pools', [])))
    incoming, _ = edge_set_score(left_index.incoming[left_id],
                                 right_index.incoming[right_id],
                                 left_index, right_index, mapping)
    outgoing, _ = edge_set_score(left_index.out_edges[left_id],
                                 right_index.out_edges[right_id],
                                 left_index, right_index, mapping)
    position = position_similarity(left_index, right_index, left_id, right_id)
    total = (0.40 * spec + 0.05 * pool + 0.30 * incoming
             + 0.15 * outgoing + 0.10 * position)

    reasons = []
    if spec >= 0.999:
        reasons.append('计算规格一致（工作量、计算槽、内存相同）')
    elif spec >= 0.75:
        reasons.append(f'计算规格相近（规格相似度 {spec:.0%}）')
    if pool >= 0.999:
        if left_step.get('pools') and right_step.get('pools'):
            reasons.append('声明工作池集合相同')
        else:
            reasons.append('均未限定工作池')
    left_in = left_index.incoming[left_id]
    right_in = right_index.incoming[right_id]
    if incoming >= 0.999 and len(left_in) == len(right_in):
        reasons.append(f'入边依赖方向与输入量吻合（{len(left_in)} 条）')
    elif incoming >= 0.6:
        reasons.append(f'入边结构与输入量相近（{len(left_in)} → {len(right_in)} 条）')
    left_out = left_index.out_edges[left_id]
    right_out = right_index.out_edges[right_id]
    if outgoing >= 0.999 and len(left_out) == len(right_out):
        reasons.append(f'出边依赖方向吻合（{len(left_out)} 条下游）')
    elif outgoing >= 0.6:
        reasons.append(f'出边结构相近（{len(left_out)} → {len(right_out)} 条下游）')
    if position >= 0.999:
        reasons.append('在依赖链中的层级与位置一致')
    elif position >= 0.75:
        reasons.append('依赖层级相近')
    if not reasons:
        reasons.append('存在部分特征相似')
    return total, reasons, {'spec': spec, 'pool': pool, 'incoming': incoming,
                            'outgoing': outgoing, 'position': position}


# ---------------------------------------------------------------------------
# 确认对与冲突
# ---------------------------------------------------------------------------

def normalize_confirmations(raw, left_index, right_index):
    """把多种宽松写法的确认集归一为 ``[{index,left,right}]``。"""
    if raw is None:
        return []
    if isinstance(raw, dict):
        items = list(raw.items())
    elif isinstance(raw, list):
        items = []
        for i, item in enumerate(raw):
            if isinstance(item, dict):
                left = item.get('left', item.get('before', item.get('old')))
                right = item.get('right', item.get('after', item.get('new')))
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                left, right = item
            else:
                raise InputError('confirmations',
                                 f'第 {i + 1} 个确认对需要是 {{left, right}} 或 [左任务, 右任务]')
            items.append((left, right))
    else:
        raise InputError('confirmations', '确认对应需要是数组或 {左任务: 右任务} 映射')

    entries = []
    for i, pair in enumerate(items):
        if not isinstance(pair, tuple) or len(pair) != 2:
            raise InputError('confirmations', f'第 {i + 1} 个确认对格式无法识别')
        left, right = pair
        if not isinstance(left, str) or not isinstance(right, str):
            raise InputError('confirmations', f'第 {i + 1} 个确认对的任务标识必须是字符串')
        if left not in left_index.steps:
            raise InputError('confirmations.left',
                             f'确认对引用了基准中不存在的任务 {left}')
        if right not in right_index.steps:
            raise InputError('confirmations.right',
                             f'确认对引用了当前中不存在的任务 {right}')
        entries.append({'index': i, 'left': left, 'right': right})
    return entries


def detect_conflicts(entries):
    """同一任务被确认到两个对象时给出显式冲突；返回冲突列表与涉事条目下标。"""
    by_left = {}
    by_right = {}
    for entry in entries:
        by_left.setdefault(entry['left'], []).append(entry)
        by_right.setdefault(entry['right'], []).append(entry)

    conflicts = []
    bad_indices = set()
    for left_id, group in by_left.items():
        targets = sorted({item['right'] for item in group})
        if len(targets) > 1:
            bad_indices.update(item['index'] for item in group)
            conflicts.append({
                'type': 'left_multiple', 'side': 'left', 'id': left_id,
                'message': f'基准任务 {left_id} 被确认到多个当前任务：{ "、".join(targets) }',
                'pairs': [{'left': item['left'], 'right': item['right'],
                           'index': item['index']} for item in group],
            })
    for right_id, group in by_right.items():
        sources = sorted({item['left'] for item in group})
        if len(sources) > 1:
            bad_indices.update(item['index'] for item in group)
            conflicts.append({
                'type': 'right_multiple', 'side': 'right', 'id': right_id,
                'message': f'当前任务 {right_id} 被多个基准任务确认：{ "、".join(sources) }',
                'pairs': [{'left': item['left'], 'right': item['right'],
                           'index': item['index']} for item in group],
            })
    return conflicts, bad_indices


# ---------------------------------------------------------------------------
# 变化明细（规格 / 依赖 / 排程）
# ---------------------------------------------------------------------------

def _attempt_brief(attempt):
    if not attempt:
        return None
    return {'attempt': attempt.get('attempt'), 'pool': attempt.get('pool'),
            'start': attempt.get('start'), 'end': attempt.get('end'),
            'outcome': attempt.get('outcome')}


def _edge_change_row(before, after, kind):
    # kept/resized 来自映射身份对齐，邻点虽然改名但对应关系已确立；
    # 只有 rewired（无身份、靠特征对齐）才算依赖方向上的改接。
    source_changed = kind == 'rewired' and bool(
        before and after and before['peer'] != after['peer'])
    return {'kind': kind,
            'before_source': before['peer'] if before else None,
            'after_source': after['peer'] if after else None,
            'before_size': before['size'] if before else None,
            'after_size': after['size'] if after else None,
            'size_changed': bool(before and after and before['size'] != after['size']),
            'source_changed': source_changed}


def dependency_side(left_index, right_index, left_id, right_id, mapping, incoming):
    """对齐一对任务的入边或出边，标出保留/改量/改写/新增/移除。"""
    left_edges = (left_index.incoming[left_id] if incoming
                  else left_index.out_edges[left_id])
    right_edges = (right_index.incoming[right_id] if incoming
                   else right_index.out_edges[right_id])

    rows = []
    used_right = set()
    matched_left = set()

    # 1) 身份对齐：已建立的对应把边的邻点直接对上。
    for i, left_edge in enumerate(left_edges):
        mapped_peer = mapping.get(left_edge['peer'])
        if mapped_peer is None:
            continue
        for j, right_edge in enumerate(right_edges):
            if j in used_right:
                continue
            if right_edge['peer'] == mapped_peer:
                kind = 'kept' if left_edge['size'] == right_edge['size'] else 'resized'
                rows.append(_edge_change_row(left_edge, right_edge, kind))
                used_right.add(j)
                matched_left.add(i)
                break

    # 2) 剩余边按特征相似度做最优对齐（可识别插步造成的改接）。
    leftover_left = [i for i in range(len(left_edges)) if i not in matched_left]
    leftover_right = [j for j in range(len(right_edges)) if j not in used_right]
    if leftover_left and leftover_right:
        matrix = [[edge_token_similarity(left_edges[i], right_edges[j],
                                         left_index, right_index, mapping)
                   for j in leftover_right] for i in leftover_left]
        _, pairs = hungarian_max(matrix)
        for pi, pj, weight in pairs:
            i, j = leftover_left[pi], leftover_right[pj]
            if weight < EDGE_ALIGN_FLOOR:
                continue
            kind = 'resized' if left_edges[i]['size'] != right_edges[j]['size'] else 'rewired'
            rows.append(_edge_change_row(left_edges[i], right_edges[j], kind))
            matched_left.add(i)
            used_right.add(j)

    # 3) 对不上的边分别列为移除/新增。
    for i, left_edge in enumerate(left_edges):
        if i not in matched_left:
            rows.append(_edge_change_row(left_edge, None, 'removed'))
    for j, right_edge in enumerate(right_edges):
        if j not in used_right:
            rows.append(_edge_change_row(None, right_edge, 'added'))

    return {'direction': 'incoming' if incoming else 'outgoing',
            'before_count': len(left_edges), 'after_count': len(right_edges),
            'edges': rows}


def schedule_changes(left_report, right_report, left_id, right_id):
    old = left_report.get('steps', {}).get(left_id, {})
    new = right_report.get('steps', {}).get(right_id, {})
    old_attempts = old.get('attempts', []) if isinstance(old, dict) else []
    new_attempts = new.get('attempts', []) if isinstance(new, dict) else []
    old_finish = old_attempts[-1]['end'] if old_attempts else None
    new_finish = new_attempts[-1]['end'] if new_attempts else None

    conditions = []
    return {
        'status_before': old.get('status'),
        'status_after': new.get('status'),
        'causes_before': old.get('causes', []),
        'causes_after': new.get('causes', []),
        'attempt_count_before': len(old_attempts),
        'attempt_count_after': len(new_attempts),
        'finish_before': old_finish,
        'finish_after': new_finish,
        'finish_delta': (new_finish - old_finish)
                         if old_finish is not None and new_finish is not None else None,
        'signature_changed': signatures(old) != signatures(new) if old and new else True,
        'attempts': [
            {'index': i + 1,
             'before': _attempt_brief(old_attempts[i]) if i < len(old_attempts) else None,
             'after': _attempt_brief(new_attempts[i]) if i < len(new_attempts) else None,
             'changed': (old_attempts[i] if i < len(old_attempts) else None) !=
                        (new_attempts[i] if i < len(new_attempts) else None)}
            for i in range(max(len(old_attempts), len(new_attempts)))
        ],
    }


def pair_changes(left_index, right_index, left_id, right_id, mapping):
    left_step = left_index.steps[left_id]
    right_step = right_index.steps[right_id]

    spec_changes = []
    for field, label in SPEC_CHANGE_FIELDS:
        before, after = left_step.get(field), right_step.get(field)
        if before != after:
            spec_changes.append({'field': field, 'label': label,
                                 'before': list(before) if isinstance(before, tuple) else before,
                                 'after': list(after) if isinstance(after, tuple) else after})

    condition_changes = []
    for field, label in CHANGE_CONDITIONS:
        before, after = left_step.get(field, 0), right_step.get(field, 0)
        if before != after:
            condition_changes.append({'field': field, 'label': label,
                                      'before': before, 'after': after})

    schedule = schedule_changes(left_index.report, right_index.report, left_id, right_id)
    schedule['conditions'] = condition_changes

    dependencies = {
        'incoming': dependency_side(left_index, right_index, left_id, right_id,
                                   mapping, incoming=True),
        'outgoing': dependency_side(left_index, right_index, left_id, right_id,
                                    mapping, incoming=False),
    }
    return {'spec': spec_changes, 'dependencies': dependencies, 'schedule': schedule}


# ---------------------------------------------------------------------------
# 主匹配
# ---------------------------------------------------------------------------

def _round_score(value):
    return round(float(value), 4)


def _forced_pair(score_matrix, free_left, free_right):
    """找出满足「双侧一对一、高分、明显优势」的一对；没有则返回 None。

    ``score_matrix[left][right]`` 为总分浮点。
    """
    candidates = []
    for left_id in free_left:
        ranked = sorted(((score_matrix[left_id][right_id], right_id)
                         for right_id in free_right),
                        key=lambda item: (-item[0], item[1]))
        if not ranked:
            continue
        best_score, best_right = ranked[0]
        second_score = ranked[1][0] if len(ranked) > 1 else -1.0
        forward_margin = best_score - second_score
        if best_score < AUTO_MIN_SCORE or forward_margin < AUTO_MARGIN:
            continue
        # 右侧的反向唯一性：该右任务的最佳左任务必须也是本左任务且有优势。
        reverse_ranked = sorted(
            ((score_matrix[other][best_right], other) for other in free_left),
            key=lambda item: (-item[0], item[1]))
        if not reverse_ranked or reverse_ranked[0][1] != left_id:
            continue
        reverse_margin = (reverse_ranked[0][0]
                          - (reverse_ranked[1][0] if len(reverse_ranked) > 1 else -1.0))
        if reverse_margin < AUTO_MARGIN:
            continue
        candidates.append((min(forward_margin, reverse_margin), best_score,
                           left_id, best_right))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (-item[0], -item[1], item[2], item[3]))
    _, score, left_id, right_id = candidates[0]
    return left_id, right_id, score


def match_graph(left_report, right_report, confirmations=None):
    """计算图对应主入口。

    :param left_report: 基准运行报告（``calculate``/``replay`` 结果）或场景文档
    :param right_report: 当前运行报告或场景文档
    :param confirmations: 用户已确认对，支持
        ``[{"left": id, "right": id}]``、``[(left, right), ...]`` 或
        ``{left_id: right_id}``
    :return: 可直接 JSON 序列化的对照结果字典
    """
    left_index = ReportIndex(coerce_report(left_report))
    right_index = ReportIndex(coerce_report(right_report))

    entries = normalize_confirmations(confirmations, left_index, right_index)
    conflicts, bad_indices = detect_conflicts(entries)

    mapping = {}
    confirmed_keys = set()
    echo_confirmations = []
    for entry in entries:
        conflicted = entry['index'] in bad_indices
        echo_confirmations.append({'left': entry['left'], 'right': entry['right'],
                                   'status': 'conflict' if conflicted else 'confirmed'})
        if conflicted:
            continue
        mapping[entry['left']] = entry['right']
        confirmed_keys.add((entry['left'], entry['right']))
    reverse = {right: left for left, right in mapping.items()}

    inferred = []
    while True:
        free_left = [key for key in left_index.order if key not in mapping]
        free_right = [key for key in right_index.order if key not in reverse]
        if not free_left or not free_right:
            break
        cells = {}
        score_matrix = {}
        for left_id in free_left:
            cells[left_id] = {}
            score_matrix[left_id] = {}
            for right_id in free_right:
                score, reasons, _ = score_pair(left_index, right_index,
                                               left_id, right_id, mapping)
                cells[left_id][right_id] = {'score': score, 'reasons': reasons}
                score_matrix[left_id][right_id] = score
        decision = _forced_pair(score_matrix, free_left, free_right)
        if decision is None:
            break
        left_id, right_id, score = decision
        reasons = cells[left_id][right_id]['reasons']
        mapping[left_id] = right_id
        reverse[right_id] = left_id
        inferred.append((left_id, right_id, score, reasons))

    # 最终候选：仍未配对的左任务，对所有未被占用的右任务打分。
    pending = []
    reasonable_rights = set()
    pending_lefts = set()
    for left_id in left_index.order:
        if left_id in mapping:
            continue
        scored = []
        for right_id in right_index.order:
            if right_id in reverse:
                continue
            score, reasons, _ = score_pair(left_index, right_index,
                                           left_id, right_id, mapping)
            if score >= CANDIDATE_FLOOR:
                scored.append((right_id, score, reasons))
        if not scored:
            continue
        pending_lefts.add(left_id)
        scored.sort(key=lambda item: (-item[1], item[0]))
        reasonable_rights.update(right_id for right_id, _, _ in scored)
        top = scored[:MAX_CANDIDATES]
        pending.append({
            'left': left_id,
            'best_score': _round_score(scored[0][1]),
            'candidates': [{'right': right_id, 'score': _round_score(score),
                            'reasons': reasons}
                           for right_id, score, reasons in top],
        })

    matches = []
    for left_id in left_index.order:
        right_id = mapping.get(left_id)
        if right_id is None:
            continue
        is_confirmed = (left_id, right_id) in confirmed_keys
        if is_confirmed:
            score, reasons, _ = score_pair(left_index, right_index,
                                           left_id, right_id, mapping)
        else:
            inferred_row = next(item for item in inferred
                                if item[0] == left_id and item[1] == right_id)
            score, reasons = inferred_row[2], inferred_row[3]
        matches.append({
            'left': left_id,
            'right': right_id,
            'status': 'confirmed' if is_confirmed else 'inferred',
            'score': _round_score(score),
            'reasons': reasons,
            'changes': pair_changes(left_index, right_index,
                                    left_id, right_id, mapping),
        })

    removed = [left_index.brief(key) for key in left_index.order
               if key not in mapping and key not in pending_lefts]
    added = [right_index.brief(key) for key in right_index.order
             if key not in reverse and key not in reasonable_rights]

    left_summary = left_index.report.get('summary', {})
    right_summary = right_index.report.get('summary', {})
    return {
        'format': FORMAT,
        'mode': 'graph',
        'left': {'report_id': left_index.report.get('report_id'),
                 'name': left_index.name,
                 'finish': left_summary.get('finish'),
                 'deadline_status': left_summary.get('deadline_status')},
        'right': {'report_id': right_index.report.get('report_id'),
                  'name': right_index.name,
                  'finish': right_summary.get('finish'),
                  'deadline_status': right_summary.get('deadline_status')},
        'finish_delta': (right_summary.get('finish', 0) - left_summary.get('finish', 0))
                         if left_summary and right_summary else None,
        'confirmations': echo_confirmations,
        'conflicts': conflicts,
        'matches': matches,
        'pending': pending,
        'removed': removed,
        'added': added,
        'counts': {
            'confirmed': sum(1 for row in matches if row['status'] == 'confirmed'),
            'inferred': sum(1 for row in matches if row['status'] == 'inferred'),
            'pending': len(pending),
            'added': len(added),
            'removed': len(removed),
            'conflicts': len(conflicts),
        },
    }


# 语义别名，方便不同调用习惯导入。
graph_compare = match_graph
compare_graph = match_graph
