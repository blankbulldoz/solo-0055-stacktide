"""Plan material reuse for a second round from a verified first-round report.

The two rounds run strictly one after another. Before round two starts, copies
left in each pool by round one may be discarded; the copies kept within the
per-pool residency budget stay for the whole round. A round-two input edge
whose content key and size both match a resident copy skips the entrance, but
the step still waits for its own upstream to succeed in this round. Anything
not resident keeps using the entrance as usual.
"""
from ..engine.bounds import duration
from ..engine.scheduler import POLICY, run_schedule
from ..model.document import normalize, parse_document
from ..model.errors import InputError
from ..model.fields import integer, object_fields
from ..views.summary import summarize
from .identity import digest
from .replay import replay

FORMAT = 'stacktide-plan/1'
EXACT_LIMIT = 128     # retention combinations compared one by one at most
TRIAL_LIMIT = 256     # bounded-search evaluations, including the cold baseline
SPACE_LIMIT = 1_000_000  # cap while estimating the bounded combination space
TRIALS_LISTED = 32
STATUS_RANK = {'met': 0, 'missed': 1, 'incomplete': 2}
REASONS = {
    'no-key': '输入边未声明内容键，不能复用，仍走入口搬运',
    'no-copy': '第一轮未在此池留下内容键与大小都相符的副本',
    'budget': '第一轮在此池留有副本，但驻留预算内未保留',
}


def parse_budgets(value, pools):
    if not isinstance(value, dict):
        raise InputError('budgets', '需要一个对象，按工作池分别给出驻留字节预算')
    known = {pool.id for pool in pools}
    budgets = {}
    for key, raw in value.items():
        if key not in known:
            raise InputError(f'budgets.{key}', f'工作池 {key} 未定义')
        budgets[key] = integer(raw, f'budgets.{key}', 0, 1_000_000)
    return budgets


def extract_copies(report):
    """Materials that landed at each consuming pool during the verified round.

    Every attempt that ran brought its keyed non-local inputs into the pool it
    occupied; the same material counts once per pool.
    """
    declared = {step['id']: step['inputs'] for step in report['scenario']['steps']}
    copies = {}
    for step_id, detail in report['steps'].items():
        for attempt in detail['attempts']:
            for edge in declared[step_id]:
                if edge.get('key') is not None and edge['size'] > 0:
                    copies.setdefault(attempt['pool'], set()).add((edge['key'], edge['size']))
    return copies


def ingress_ticks(state):
    return sum(move.end - move.start for group in state.ingress.values() for move in group)


def rank_key(summary, selection):
    """按期优先、再尽早完工；并列时少留驻留字节，再按字典序保证确定。"""
    retained = sum(size for mats in selection.values() for _, size in mats)
    identity = tuple(sorted((pid, key, size) for pid, mats in selection.items() for key, size in mats))
    return STATUS_RANK[summary['deadline_status']], summary['finish'], retained, identity


def feasible_subsets(copies, budget, cap):
    """Retention subsets of one pool within budget, or None once past cap."""
    subsets = [(frozenset(), 0)]
    for item in sorted(copies):
        _, size = item
        grown = [(held | {item}, total + size) for held, total in subsets if total + size <= budget]
        subsets.extend(grown)
        if len(subsets) > cap:
            return None
    return [held for held, _ in subsets]


def count_space(pools, copies, budgets):
    """Exact combination count, or None once it grows past SPACE_LIMIT."""
    space = 1
    for pool in pools:
        ways = {0: 1}
        for _, size in sorted(copies.get(pool.id, ())):
            for total, count in list(ways.items()):
                if total + size <= budgets.get(pool.id, 0):
                    ways[total + size] = ways.get(total + size, 0) + count
            if sum(ways.values()) > SPACE_LIMIT:
                return None
        space *= sum(ways.values())
        if space > SPACE_LIMIT:
            return None
    return space


class Search:
    """Deterministic trial runner: each evaluation replays round two once."""

    def __init__(self, scenario, graph):
        self.scenario = scenario
        self.graph = graph
        self.evaluated = 0
        self.trials = []

    def evaluate(self, selection):
        state, bound = run_schedule(self.scenario, self.graph, selection)
        summary = summarize(self.scenario, state, bound)
        self.evaluated += 1
        self.trials.append({
            'retained': {pid: [[key, size] for key, size in sorted(mats)]
                         for pid, mats in sorted(selection.items()) if mats},
            'finish': summary['finish'],
            'deadline_status': summary['deadline_status'],
            'entrance_ticks': ingress_ticks(state),
        })
        return summary, state


def exact_plan(search, pool_ids, per_pool):
    """Compare every feasible retention combination within EXACT_LIMIT."""
    best = None
    cold = None
    selection = {}

    def visit(index):
        nonlocal best, cold
        if index == len(pool_ids):
            summary, state = search.evaluate(selection)
            if not any(selection.values()):
                cold = (summary, state)
            key = rank_key(summary, selection)
            if best is None or key < best[0]:
                best = (key, dict(selection), summary, state)
            return
        pid = pool_ids[index]
        for subset in per_pool[pid]:
            selection[pid] = subset
            visit(index + 1)
        selection.pop(pid, None)

    visit(0)
    return best, cold


def bounded_plan(search, pool_ids, copies, budgets):
    """Greedy gain within TRIAL_LIMIT evaluations for larger inputs."""
    candidates = sorted((pid, key, size) for pid in pool_ids for key, size in copies.get(pid, ())
                        if size <= budgets.get(pid, 0))
    selection = {}
    cold_summary, cold_state = search.evaluate(selection)
    current = rank_key(cold_summary, selection)
    best = (current, selection, cold_summary, cold_state)
    while search.evaluated < TRIAL_LIMIT:
        champion = None
        for pid, key, size in candidates:
            held = selection.get(pid, frozenset())
            if (key, size) in held:
                continue
            if sum(volume for _, volume in held) + size > budgets.get(pid, 0):
                continue
            if search.evaluated >= TRIAL_LIMIT:
                break
            trial = {**selection, pid: held | {(key, size)}}
            summary, state = search.evaluate(trial)
            key_ = rank_key(summary, trial)
            if champion is None or key_ < champion[0]:
                champion = (key_, trial, summary, state)
        if champion is None or champion[0] >= best[0]:
            break
        best = champion
        selection = best[1]
    return best, (cold_summary, cold_state)


def explain_pools(scenario, state, cold_state, copies, budgets, selection):
    """Per pool: what is retained, which edges hit it, and why the rest move."""
    rows = []
    for pool in scenario.pools:
        held = selection.get(pool.id, frozenset())
        available = copies.get(pool.id, set())
        hits, moves = [], []
        for step in scenario.steps:
            for attempt in state.attempts[step.id]:
                if attempt['pool'] != pool.id:
                    continue
                transferred = {move['source'] for move in attempt['placement']['transfers']}
                for edge in step.inputs:
                    if not edge.size or state.publications[edge.source].pool == pool.id:
                        continue
                    if edge.source not in transferred:
                        hits.append({'step': step.id, 'attempt': attempt['attempt'], 'source': edge.source,
                                     'key': edge.key, 'size': edge.size,
                                     'spared_ticks': duration(edge.size, pool.bandwidth)})
                        continue
                    if edge.key is None:
                        reason = 'no-key'
                    elif (edge.key, edge.size) not in available:
                        reason = 'no-copy'
                    else:
                        reason = 'budget'
                    moves.append({'step': step.id, 'attempt': attempt['attempt'], 'source': edge.source,
                                  'key': edge.key, 'size': edge.size,
                                  'ticks': duration(edge.size, pool.bandwidth),
                                  'reason': reason, 'detail': REASONS[reason]})
        rows.append({
            'pool': pool.id,
            'budget': budgets.get(pool.id, 0),
            'used': sum(size for _, size in held),
            'copies': [{'key': key, 'size': size} for key, size in sorted(available)],
            'retained': [{'key': key, 'size': size} for key, size in sorted(held)],
            'hits': hits,
            'moves': moves,
            'entrance_ticks': {
                'cold': sum(move.end - move.start for move in cold_state.ingress[pool.id]),
                'planned': sum(move.end - move.start for move in state.ingress[pool.id]),
            },
        })
    return rows


def plan(document):
    obj = object_fields(document, '复用计划', ('previous', 'scenario', 'budgets'))
    verified = replay(obj['previous'])
    scenario, graph = parse_document(obj['scenario'])
    budgets = parse_budgets(obj['budgets'], scenario.pools)
    known = {pool.id for pool in scenario.pools}
    copies = {pid: mats for pid, mats in extract_copies(verified).items() if pid in known}
    pool_ids = [pool.id for pool in scenario.pools]

    search = Search(scenario, graph)
    per_pool = {}
    space = 1
    exact = True
    for pool in scenario.pools:
        subsets = feasible_subsets(copies.get(pool.id, ()), budgets.get(pool.id, 0), EXACT_LIMIT)
        if subsets is None:
            exact = False
            break
        per_pool[pool.id] = subsets
        space *= len(subsets)
        if space > EXACT_LIMIT:
            exact = False
            break
    if exact:
        (_, selection, planned_summary, planned_state), (cold_summary, cold_state) = \
            exact_plan(search, pool_ids, per_pool)
        note = f'组合空间 {space} 种，未超过精确上限 {EXACT_LIMIT}，全部逐一试算比较。'
    else:
        (_, selection, planned_summary, planned_state), (cold_summary, cold_state) = \
            bounded_plan(search, pool_ids, copies, budgets)
        space = count_space(scenario.pools, copies, budgets)
        estimate = '无法精确计数' if space is None else f'约 {space} 种'
        note = (f'组合空间（{estimate}）超过精确上限 {EXACT_LIMIT}，改为有界试算：从空驻留出发逐步增益，'
                f'评估 {search.evaluated} 种（上限 {TRIAL_LIMIT}），不含移除与交换，未穷尽全部组合。')

    chosen = {pid: [[key, size] for key, size in sorted(mats)]
              for pid, mats in sorted(selection.items()) if mats}
    for trial in search.trials:
        trial['selected'] = trial['retained'] == chosen
    listed = search.trials[:TRIALS_LISTED]
    pools = explain_pools(scenario, planned_state, cold_state, copies, budgets, selection)
    return {
        'format': FORMAT,
        'policy': POLICY,
        'previous': {'report_id': verified['report_id'], 'name': verified['scenario']['name'],
                     'finish': verified['summary']['finish']},
        'scenario': {'name': scenario.name, 'input_id': digest(normalize(scenario))},
        'budgets': {pid: budgets.get(pid, 0) for pid in pool_ids},
        'selection': {pid: [{'key': key, 'size': size} for key, size in mats] for pid, mats in chosen.items()},
        'cold': cold_summary,
        'planned': planned_summary,
        'savings': {
            'entrance_ticks': ingress_ticks(cold_state) - ingress_ticks(planned_state),
            'finish_ticks': cold_summary['finish'] - planned_summary['finish'],
            'moved_bytes': cold_summary['moved'] - planned_summary['moved'],
        },
        'pools': pools,
        'search': {
            'mode': 'exact' if exact else 'bounded',
            'criteria': '按期优先，再尽早完工；并列时少留驻留字节',
            'evaluated': search.evaluated,
            'space': space,
            'complete': exact,
            'note': note,
            'trials': listed,
            'trials_omitted': len(search.trials) - len(listed),
        },
    }
