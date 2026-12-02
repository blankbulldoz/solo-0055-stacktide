"""Answer whether one recorded attempt can start earlier by moving one competitor.

Only the two named attempts and their transfers are rescheduled. Every other
attempt, transfer, and maintenance window stays committed as recorded: fixed
transfers must still fetch their output from the recorded origin pool at the
recorded tick, and fixed downstream starts must still see their inputs land.
Failure, backoff, and publication follow the same rules as the scheduler.
"""
from dataclasses import asdict

from ..model.document import parse_document
from ..model.errors import InputError
from ..model.fields import identifier, integer, object_fields
from ..model.pools import eligible
from .bounds import duration
from .capacity import forbidden_spans, open_interval
from .scheduler import run_schedule
from .transfers import stage_edges
from .types import Allocation

CAPACITY_LABELS = {'maintenance': '维护窗', 'cpu': '计算槽不足',
                   'memory': '内存不足', 'cpu-memory': '计算槽与内存均不足'}


def adjust(document, query):
    """Compare retiming the competitor in its pool against moving it to another."""
    scenario, graph = parse_document(document)
    state, _ = run_schedule(scenario, graph)
    return _Probe(scenario, graph, state, _parse_query(query, state)).report()


def _parse_query(value, state):
    obj = object_fields(value, 'query', ('step', 'attempt', 'target_start', 'competitor'))
    comp = object_fields(obj['competitor'], 'query.competitor', ('step', 'attempt', 'latest_end'))
    query = {
        'step': identifier(obj['step'], 'query.step'),
        'attempt': integer(obj['attempt'], 'query.attempt', 1, 10),
        'target_start': integer(obj['target_start'], 'query.target_start', 0, 100_000),
        'competitor': {
            'step': identifier(comp['step'], 'query.competitor.step'),
            'attempt': integer(comp['attempt'], 'query.competitor.attempt', 1, 10),
            'latest_end': integer(comp['latest_end'], 'query.competitor.latest_end', 1, 1_000_000),
        },
    }
    for role, step_id, attempt in (('目标尝试', query['step'], query['attempt']),
                                   ('竞争尝试', query['competitor']['step'], query['competitor']['attempt'])):
        if step_id not in state.attempts:
            raise InputError('query', f'{role}的任务 {step_id} 不在报告中')
        if attempt > len(state.attempts[step_id]):
            raise InputError('query', f'{role} {step_id} 没有第 {attempt} 次尝试')
    if (query['step'], query['attempt']) == (query['competitor']['step'], query['competitor']['attempt']):
        raise InputError('query', '目标尝试与竞争尝试需要是两次不同的尝试')
    start = state.attempts[query['step']][query['attempt'] - 1]['start']
    if query['target_start'] >= start:
        raise InputError('query.target_start', f'目标开工刻度需要早于原报告中的开工刻度 {start}')
    return query


class _Probe:
    def __init__(self, scenario, graph, state, query):
        self.scenario = scenario
        self.graph = graph
        self.state = state
        self.query = query
        self.pools = {pool.id: pool for pool in scenario.pools}
        self.x_key = (query['step'], query['attempt'])
        self.y_key = (query['competitor']['step'], query['competitor']['attempt'])
        self.x_step = graph.steps[self.x_key[0]]
        self.y_step = graph.steps[self.y_key[0]]
        self.x_row = state.attempts[self.x_key[0]][self.x_key[1] - 1]
        self.y_row = state.attempts[self.y_key[0]][self.y_key[1] - 1]
        self.x_pool = self.x_row['pool']
        self.y_pool = self.y_row['pool']
        self.target = query['target_start']
        self.latest = query['competitor']['latest_end']
        self.x_length = duration(self.x_step.work, self.pools[self.x_pool].rate)
        self.x_end = self.target + self.x_length
        moved = {self.x_key, self.y_key}
        self.fixed_allocs = {pid: [row for row in rows if (row.step, row.attempt) not in moved]
                             for pid, rows in state.allocations.items()}
        self.fixed_ingress = {pid: [move for move in rows if (move.step, move.attempt) not in moved]
                              for pid, rows in state.ingress.items()}
        self.x_publishes = self._publishes(self.x_key)
        self.y_publishes = self._publishes(self.y_key)
        self.x_consumes_y = self.y_publishes and any(edge.source == self.y_key[0] for edge in self.x_step.inputs)
        self.finish_before = max((row.end for rows in state.allocations.values() for row in rows), default=0)

    def _publishes(self, key):
        row = self.state.publications.get(key[0])
        return row is not None and (row.step, row.attempt) == key

    def _release(self, key):
        step = self.graph.steps[key[0]]
        if key[1] == 1:
            return step.release, f'场景释放刻度 {step.release}'
        previous = self.state.attempts[key[0]][key[1] - 2]
        return previous['end'] + step.backoff, f'第 {key[1] - 1} 次尝试 {previous["end"]} 结束加退避 {step.backoff}'

    def _publications(self, y_pool=None, y_end=None):
        pubs = dict(self.state.publications)
        if self.x_publishes:
            pubs[self.x_key[0]] = Allocation(*self.x_key, self.x_pool, self.target, self.x_end,
                                             self.x_step.cpu, self.x_step.memory, 'succeeded')
        if self.y_publishes and y_pool is not None:
            pubs[self.y_key[0]] = Allocation(*self.y_key, y_pool, y_end, y_end,
                                             self.y_step.cpu, self.y_step.memory, 'succeeded')
        return pubs

    def report(self):
        stay = self._option('stay', self.y_pool)
        move = self._move_option()
        return {
            'query': self.query,
            'target': self._brief(self.x_row),
            'competitor': {**self._brief(self.y_row), 'latest_end': self.latest},
            'options': [stay, move],
            'verdict': self._verdict(stay, move),
        }

    @staticmethod
    def _brief(row):
        return {'step': row['step'], 'attempt': row['attempt'], 'pool': row['pool'],
                'start': row['start'], 'end': row['end'], 'outcome': row['outcome']}

    def _option(self, kind, pool_id):
        plan, blockers, candidate = self._evaluate(pool_id)
        option = {'kind': kind, 'pool': pool_id, 'feasible': plan is not None}
        if plan is not None:
            option['plan'] = plan
        else:
            option['blockers'] = blockers
            if candidate is not None:
                option['candidate'] = candidate
        return option

    def _move_option(self):
        others = [pool.id for pool in eligible(self.scenario.pools, self.y_step) if pool.id != self.y_pool]
        if not others:
            return {'kind': 'move', 'feasible': False, 'pools': [],
                    'blockers': ['除原池外没有能承载竞争尝试的合格池']}
        trials = []
        for pool_id in others:
            plan, blockers, candidate = self._evaluate(pool_id)
            trials.append({'pool': pool_id, 'plan': plan, 'blockers': blockers, 'candidate': candidate})
        pools_summary = [{'pool': trial['pool'], 'feasible': trial['plan'] is not None,
                          **({'end': trial['plan']['competitor']['end']} if trial['plan'] is not None
                             else {'blockers': trial['blockers']})}
                         for trial in trials]
        feasible = [trial for trial in trials if trial['plan'] is not None]
        if not feasible:
            return {'kind': 'move', 'feasible': False, 'pools': pools_summary,
                    'blockers': [f'池 {trial["pool"]}：{trial["blockers"][0]}' for trial in trials]}
        best = min(feasible,
                   key=lambda trial: (trial['plan']['competitor']['end'], trial['plan']['competitor']['start'],
                                      trial['pool']))
        return {'kind': 'move', 'feasible': True, 'pool': best['pool'], 'plan': best['plan'],
                'pools': pools_summary}

    def _evaluate(self, pool_id):
        """Place the competitor in pool_id while the target starts at the target tick."""
        if pool_id == self.x_pool:
            orders = ('target', 'competitor')
            attempts = [self._place(pool_id, order) for order in orders]
            for plan, blockers, candidate in attempts:
                if plan is not None:
                    return plan, blockers, candidate
            if attempts[0][1] == attempts[1][1]:
                return None, attempts[0][1], attempts[0][2]
            labels = {'target': '目标尝试优先搬运', 'competitor': '竞争尝试优先搬运'}
            merged = list(dict.fromkeys(
                f'{labels[order]}：{blocker}'
                for (plan, blockers, candidate), order in zip(attempts, orders) for blocker in blockers))
            return None, merged, attempts[0][2]
        return self._place(pool_id, None)

    def _place(self, pool_id, order):
        pool = self.pools[pool_id]
        y_length = duration(self.y_step.work, pool.rate)
        y_release = (self.x_end + self.y_step.backoff
                     if (self.y_key[0], self.y_key[1] - 1) == self.x_key else self._release(self.y_key)[0])
        x_alloc = Allocation(*self.x_key, self.x_pool, self.target, self.x_end,
                             self.x_step.cpu, self.x_step.memory, self.x_row['outcome'])
        pubs_y = self._publications()
        if pool_id == self.x_pool:
            # Shared ingress channel: try staging the target's transfers first, then the competitor's.
            placeholder = self._publications(pool_id, 0)
            base = list(self.fixed_ingress[pool_id])
            if order == 'target':
                arrivals_x, x_transfers = stage_edges(self.x_step, self.x_key[1], pool, placeholder, base)
                arrivals_y, y_transfers = stage_edges(self.y_step, self.y_key[1], pool, pubs_y,
                                                      base + list(x_transfers))
            else:
                arrivals_y, y_transfers = stage_edges(self.y_step, self.y_key[1], pool, pubs_y, base)
                arrivals_x, x_transfers = stage_edges(self.x_step, self.x_key[1], pool, placeholder,
                                                      base + list(y_transfers))
            y_landing = max(arrivals_y.values(), default=0)
            forbid_y = forbidden_spans(pool, self.y_step, [*self.fixed_allocs[pool_id], x_alloc])
            y_start, y_causes = open_interval(max(y_release, y_landing), y_length, forbid_y)
            y_end = y_start + y_length
            if self.x_consumes_y:
                # The edge is local to the shared pool; only its publication tick was pending.
                arrivals_x[self.y_key[0]] = y_end
            x_landing = max(arrivals_x.values(), default=0)
            y_alloc = Allocation(*self.y_key, pool_id, y_start, y_end,
                                 self.y_step.cpu, self.y_step.memory, self.y_row['outcome'])
            forbid_x = forbidden_spans(pool, self.x_step, [*self.fixed_allocs[pool_id], y_alloc])
            x_start, x_causes = open_interval(self.target, self.x_length, forbid_x)
        else:
            arrivals_y, y_transfers = stage_edges(self.y_step, self.y_key[1], pool, pubs_y,
                                                  self.fixed_ingress[pool_id])
            y_landing = max(arrivals_y.values(), default=0)
            forbid_y = forbidden_spans(pool, self.y_step, self.fixed_allocs[pool_id])
            y_start, y_causes = open_interval(max(y_release, y_landing), y_length, forbid_y)
            y_end = y_start + y_length
            pubs_x = self._publications(pool_id, y_end)
            arrivals_x, x_transfers = stage_edges(self.x_step, self.x_key[1], self.pools[self.x_pool],
                                                  pubs_x, self.fixed_ingress[self.x_pool])
            x_landing = max(arrivals_x.values(), default=0)
            forbid_x = forbidden_spans(self.pools[self.x_pool], self.x_step, self.fixed_allocs[self.x_pool])
            x_start, x_causes = open_interval(self.target, self.x_length, forbid_x)
        return self._judge(pool_id, y_start, y_end, y_causes, y_transfers, y_release, y_landing,
                           arrivals_x, x_landing, x_transfers, x_start, x_causes, order)

    def _judge(self, pool_id, y_start, y_end, y_causes, y_transfers, y_release, y_landing,
               arrivals_x, x_landing, x_transfers, x_start, x_causes, order):
        blockers = []
        if (self.x_key[0], self.x_key[1] - 1) != self.y_key:
            release, source = self._release(self.x_key)
            if release > self.target:
                blockers.append(f'目标尝试的释放刻度为 {release}（{source}），无法在 {self.target} 开工')
        if x_start != self.target:
            for reason, start, end in x_causes:
                blockers.append(f'目标尝试在池 {self.x_pool} 的开工被{CAPACITY_LABELS[reason]}从 {start} 推到 {end}')
        if x_landing > self.target:
            for source, arrival in sorted(arrivals_x.items()):
                if arrival > self.target:
                    blockers.append(f'目标尝试的输入 {source} 最早 {arrival} 落地，晚于目标开工 {self.target}')
        if y_end > self.latest:
            blockers.append(f'竞争尝试在池 {pool_id} 最早 {y_end} 收尾（开工 {y_start}），超过最晚收尾 {self.latest}')
        blockers.extend(self._retry_blockers(y_end))
        if self.y_publishes:
            blockers.extend(self._consumer_blockers(self.y_key[0], pool_id, y_end))
        if self.x_publishes:
            blockers.extend(self._consumer_blockers(self.x_key[0], self.x_pool, self.x_end))
        candidate = {'pool': pool_id, 'start': y_start, 'end': y_end}
        if blockers:
            return None, blockers, candidate
        return self._plan(pool_id, y_start, y_end, y_causes, y_transfers, y_release, y_landing,
                          x_landing, x_transfers, order), [], candidate

    def _retry_blockers(self, y_end):
        blockers = []
        y_next = (self.y_key[0], self.y_key[1] + 1)
        if y_next[1] <= len(self.state.attempts[y_next[0]]):
            if y_next == self.x_key:
                if y_end + self.y_step.backoff > self.target:
                    blockers.append(f'目标尝试是 {self.y_key[0]} 的第 {y_next[1]} 次尝试，按退避规则竞争尝试需在 '
                                    f'{self.target - self.y_step.backoff} 前收尾（目标开工 {self.target} 减退避 '
                                    f'{self.y_step.backoff}），调整后为 {y_end}')
            else:
                next_start = self.state.attempts[y_next[0]][y_next[1] - 1]['start']
                if y_end + self.y_step.backoff > next_start:
                    blockers.append(f'{self.y_key[0]} 的第 {y_next[1]} 次尝试已承诺于 {next_start} 开工，'
                                    f'按退避规则竞争尝试需在 {next_start - self.y_step.backoff} 前收尾，调整后为 {y_end}')
        x_next = (self.x_key[0], self.x_key[1] + 1)
        if x_next != self.y_key and x_next[1] <= len(self.state.attempts[x_next[0]]):
            next_start = self.state.attempts[x_next[0]][x_next[1] - 1]['start']
            if self.x_end + self.x_step.backoff > next_start:
                blockers.append(f'{self.x_key[0]} 的第 {x_next[1]} 次尝试已承诺于 {next_start} 开工，'
                                f'按退避规则目标尝试需在 {next_start - self.x_step.backoff} 前收尾，调整后为 {self.x_end}')
        return blockers

    def _consumer_blockers(self, step_id, new_pool, new_end):
        blockers = []
        for succ_id in self.graph.successors[step_id]:
            edge = next(edge for edge in self.graph.steps[succ_id].inputs if edge.source == step_id)
            for row in self.state.attempts[succ_id]:
                if (succ_id, row['attempt']) in (self.x_key, self.y_key):
                    continue
                transfer = next((move for move in row['placement']['transfers'] if move['source'] == step_id), None)
                if transfer is not None:
                    if transfer['origin'] != new_pool:
                        blockers.append(f'已承诺的搬运（{step_id} → {succ_id} 第 {row["attempt"]} 次）按原报告从池 '
                                        f'{transfer["origin"]} 取货，调整后输出在池 {new_pool}')
                    elif transfer['start'] < new_end:
                        blockers.append(f'已承诺的搬运（{step_id} → {succ_id} 第 {row["attempt"]} 次）须在刻度 '
                                        f'{transfer["start"]} 从池 {new_pool} 取到输出，调整后 {new_end} 才收尾')
                elif edge.size and row['pool'] != new_pool:
                    blockers.append(f'已承诺的下游 {succ_id} 第 {row["attempt"]} 次在池 {row["pool"]} 开工，'
                                    f'输出改到池 {new_pool} 后没有已承诺的搬运可运送输入')
                elif row['start'] < new_end:
                    blockers.append(f'已承诺的下游 {succ_id} 第 {row["attempt"]} 次于 {row["start"]} 开工，'
                                    f'等不到调整后 {new_end} 才收尾的输入')
        return blockers

    def _plan(self, pool_id, y_start, y_end, y_causes, y_transfers, y_release, y_landing,
              x_landing, x_transfers, order):
        if (self.x_key[0], self.x_key[1] - 1) == self.y_key:
            x_release = y_end + self.x_step.backoff
        else:
            x_release = self._release(self.x_key)[0]
        new_transfers = [asdict(move) for move in (*x_transfers, *y_transfers)]
        original = [move for row in (self.x_row, self.y_row) for move in row['placement']['transfers']]

        def route(move):
            return (move['step'], move['attempt'], move['source'], move['origin'], move['destination'], move['size'])

        added = [move for move in new_transfers if route(move) not in {route(old) for old in original}]
        removed = [old for old in original if route(old) not in {route(move) for move in new_transfers}]
        ticks_before = sum(old['end'] - old['start'] for old in original)
        ticks_after = sum(move['end'] - move['start'] for move in new_transfers)
        finish_after = max(self.x_end, y_end,
                           *(row.end for rows in self.fixed_allocs.values() for row in rows))
        plan = {
            'target': {'pool': self.x_pool, 'start': self.target, 'end': self.x_end,
                       'release': x_release, 'landing': x_landing,
                       'transfers': [asdict(move) for move in x_transfers]},
            'competitor': {'pool': pool_id, 'start': y_start, 'end': y_end,
                           'release': y_release, 'landing': y_landing,
                           'constraints': [{'reason': reason, 'from': start, 'to': end}
                                           for reason, start, end in y_causes],
                           'transfers': [asdict(move) for move in y_transfers]},
            'deltas': {'target_end_before': self.x_row['end'], 'target_end_after': self.x_end,
                       'competitor_end_before': self.y_row['end'], 'competitor_end_after': y_end,
                       'finish_before': self.finish_before, 'finish_after': finish_after,
                       'competitor_slack': self.latest - y_end,
                       'deadline_slack': self.scenario.deadline - finish_after},
            'transfers': {'added': added, 'removed': removed,
                          'added_size': sum(move['size'] for move in added),
                          'removed_size': sum(old['size'] for old in removed),
                          'ticks_before': ticks_before, 'ticks_after': ticks_after,
                          'ticks_delta': ticks_after - ticks_before},
        }
        if order is not None:
            plan['transfer_order'] = order
        return plan

    def _verdict(self, stay, move):
        verdict = {'less_ingress': None, 'more_slack': None, 'summary': []}
        if stay['feasible'] and move['feasible']:
            s_plan, m_plan = stay['plan'], move['plan']
            s_ticks, m_ticks = s_plan['transfers']['ticks_delta'], m_plan['transfers']['ticks_delta']
            s_slack = s_plan['deltas']['competitor_slack']
            m_slack = m_plan['deltas']['competitor_slack']
            verdict['less_ingress'] = 'stay' if s_ticks < m_ticks else 'move' if m_ticks < s_ticks else 'tie'
            verdict['more_slack'] = 'stay' if s_slack > m_slack else 'move' if m_slack > s_slack else 'tie'
            labels = {'stay': '原池改时刻', 'move': f'转到池 {move["pool"]}'}
            verdict['summary'] = [
                f'原池改时刻：竞争尝试改到池 {stay["pool"]} '
                f'[{s_plan["competitor"]["start"]}, {s_plan["competitor"]["end"]})，'
                f'收尾余量 {s_slack}，入口占用变化 {s_ticks:+} 刻度',
                f'转到池 {move["pool"]}：竞争尝试改到 '
                f'[{m_plan["competitor"]["start"]}, {m_plan["competitor"]["end"]})，'
                f'收尾余量 {m_slack}，入口占用变化 {m_ticks:+} 刻度',
            ]
            ingress = '两种处理入口占用相同' if verdict['less_ingress'] == 'tie' \
                else f'少占入口的是{labels[verdict["less_ingress"]]}'
            slack = '两种处理收尾余量相同' if verdict['more_slack'] == 'tie' \
                else f'保留更多收尾余量的是{labels[verdict["more_slack"]]}'
            verdict['summary'].append(f'{ingress}；{slack}')
        elif stay['feasible'] or move['feasible']:
            feasible, other = (stay, move) if stay['feasible'] else (move, stay)
            label = '原池改时刻' if feasible is stay else f'转到池 {feasible["pool"]}'
            other_label = '原池改时刻' if other is stay else '转到其他合格池'
            reason = other.get('blockers', [''])[0]
            verdict['summary'] = [f'只有{label}可行，{other_label}不可行。{reason}']
        else:
            verdict['summary'] = ['两种处理都不可行，需要更大的调整或更晚的目标开工刻度']
        return verdict
