"""图对应匹配的验收测试（Python 标准库 unittest，无需第三方依赖）。

覆盖发布审核需求中的关键性质：

* 同规格两条支路、一条中途插步且全部改名后，给定少数确认对即可认出
  已确认支路、插点两侧的旧任务，插步只算新增；
* 完全对称时改名或调整输入顺序都不能消除歧义，候选必须保留；
* 同一任务被确认到两个对象时显式上报冲突；
* 已确认对在规格/依赖/输入量/尝试结果变化后仍保留对应，并给出三类变化；
* 老的按 ID 对照与 HTTP 接口仍然可用；
* /api/match 端到端可用。

运行：``python3 -m unittest discover -s tests -v``
"""

import json
import unittest
from copy import deepcopy
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from stacktide.model.errors import InputError
from stacktide.records.report import calculate
from stacktide.views.comparison import compare_results
from stacktide.views.graph_match import match_graph
from stacktide.web.server import create_server

POOL = [{'id': 'pool-a', 'cpu': 32, 'memory': 128, 'rate': 1, 'bandwidth': 1000}]


def task(task_id, work=10, cpu=2, memory=4, inputs=None, pools=('pool-a',), **extra):
    step = {'id': task_id, 'work': work, 'cpu': cpu, 'memory': memory}
    if pools is not None:
        step['pools'] = list(pools)
    if inputs is not None:
        step['inputs'] = [dict(edge) for edge in inputs]
    step.update(extra)
    return step


def scenario(name, steps, deadline=1000):
    return {'name': name, 'deadline': deadline, 'pools': deepcopy(POOL), 'steps': steps}


def twin_baseline():
    """两条完全同规格的三任务支路 + 一个汇合任务。"""
    return scenario('同规格双支路基准', [
        task('alpha-head'),
        task('alpha-mid', work=20, inputs=[{'source': 'alpha-head', 'size': 7}]),
        task('alpha-tail', inputs=[{'source': 'alpha-mid', 'size': 7}]),
        task('beta-head'),
        task('beta-mid', work=20, inputs=[{'source': 'beta-head', 'size': 7}]),
        task('beta-tail', inputs=[{'source': 'beta-mid', 'size': 7}]),
        task('join', work=6, cpu=1, memory=2,
             inputs=[{'source': 'alpha-tail', 'size': 3},
                     {'source': 'beta-tail', 'size': 3}]),
    ])


def twin_inserted():
    """新方案：全部改名；beta 支路在 mid 与 tail 之间插入 n-bstep。"""
    return scenario('改名并在一条支路插步', [
        task('n-ahead'),
        task('n-amid', work=20, inputs=[{'source': 'n-ahead', 'size': 7}]),
        task('n-atail', inputs=[{'source': 'n-amid', 'size': 7}]),
        task('n-bhead'),
        task('n-bmid', work=20, inputs=[{'source': 'n-bhead', 'size': 7}]),
        task('n-bstep', work=5, cpu=1, memory=2,
             inputs=[{'source': 'n-bmid', 'size': 7}]),
        task('n-btail', inputs=[{'source': 'n-bstep', 'size': 7}]),
        task('n-join', work=6, cpu=1, memory=2,
             inputs=[{'source': 'n-atail', 'size': 3},
                     {'source': 'n-btail', 'size': 3}]),
    ])


def twin_symmetric(shuffle_inputs=False):
    """无插步的完全对称改名版；可打乱任务数组与汇合边顺序。"""
    steps = [
        task('c-head'),
        task('c-mid', work=20, inputs=[{'source': 'c-head', 'size': 7}]),
        task('c-tail', inputs=[{'source': 'c-mid', 'size': 7}]),
        task('d-head'),
        task('d-mid', work=20, inputs=[{'source': 'd-head', 'size': 7}]),
        task('d-tail', inputs=[{'source': 'd-mid', 'size': 7}]),
        task('z-join', work=6, cpu=1, memory=2,
             inputs=[{'source': 'c-tail', 'size': 3},
                     {'source': 'd-tail', 'size': 3}]),
    ]
    if shuffle_inputs:
        for step in steps:
            if step['id'] == 'z-join':
                step['inputs'].reverse()
        steps.reverse()
    return scenario('完全对称改名', steps)


ALPHA_SEEDS = [
    {'left': 'alpha-head', 'right': 'n-ahead'},
    {'left': 'alpha-mid', 'right': 'n-amid'},
    {'left': 'alpha-tail', 'right': 'n-atail'},
]

EXPECTED_INSERT_MAPPING = {
    'alpha-head': 'n-ahead',
    'alpha-mid': 'n-amid',
    'alpha-tail': 'n-atail',
    'beta-head': 'n-bhead',
    'beta-mid': 'n-bmid',
    'beta-tail': 'n-btail',
    'join': 'n-join',
}


class InsertionRecognitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.left = calculate(twin_baseline())
        cls.right = calculate(twin_inserted())

    def test_confirmed_branch_and_both_flanks_of_insert(self):
        result = match_graph(self.left, self.right, ALPHA_SEEDS)
        self.assertEqual(result['counts']['conflicts'], 0)
        mapping = {row['left']: row['right'] for row in result['matches']}
        self.assertEqual(mapping, EXPECTED_INSERT_MAPPING)

        status = {row['left']: row['status'] for row in result['matches']}
        for seed in ALPHA_SEEDS:
            self.assertEqual(status[seed['left']], 'confirmed')
        # 插点两侧的旧任务与另一支路全部由传播推断认出。
        for left_id in ('beta-head', 'beta-mid', 'beta-tail', 'join'):
            self.assertEqual(status[left_id], 'inferred')
        flank = next(row for row in result['matches'] if row['left'] == 'beta-tail')
        self.assertGreaterEqual(flank['score'], 0.8)

        self.assertEqual([row['id'] for row in result['added']], ['n-bstep'])
        self.assertEqual(result['removed'], [])
        self.assertEqual(result['pending'], [])
        self.assertNotIn('n-bstep', mapping.values())
        # 结果必须可 JSON 序列化（HTTP 层直接 json.dumps）。
        json.dumps(result, ensure_ascii=False)

    def test_single_seed_also_propagates_across_insertion(self):
        result = match_graph(self.left, self.right, [ALPHA_SEEDS[0]])
        mapping = {row['left']: row['right'] for row in result['matches']}
        self.assertEqual(mapping, EXPECTED_INSERT_MAPPING)
        self.assertEqual([row['id'] for row in result['added']], ['n-bstep'])

    def test_insertion_edges_are_visible_in_dependency_changes(self):
        result = match_graph(self.left, self.right, ALPHA_SEEDS)
        by_left = {row['left']: row for row in result['matches']}
        tail_dep = by_left['beta-tail']['changes']['dependencies']['incoming']['edges']
        self.assertTrue(any(e['kind'] == 'added' and e['after_source'] == 'n-bstep'
                            and e['after_size'] == 7 for e in tail_dep))
        self.assertTrue(any(e['kind'] == 'removed' and e['before_source'] == 'beta-mid'
                            and e['before_size'] == 7 for e in tail_dep))
        mid_out = by_left['beta-mid']['changes']['dependencies']['outgoing']['edges']
        self.assertTrue(any(e['after_source'] == 'n-bstep' for e in mid_out))


class SymmetryAmbiguityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.left = calculate(twin_baseline())

    def test_fully_symmetric_rename_keeps_every_branch_task_ambiguous(self):
        right = calculate(twin_symmetric())
        result = match_graph(self.left, right, [])
        pending = {row['left']: row for row in result['pending']}
        for left_id in ('alpha-head', 'alpha-mid', 'alpha-tail',
                        'beta-head', 'beta-mid', 'beta-tail'):
            self.assertIn(left_id, pending, f'{left_id} 不应被自动定论')
            candidates = pending[left_id]['candidates']
            self.assertGreaterEqual(len(candidates), 2)
            top_scores = [c['score'] for c in candidates[:2]]
            self.assertEqual(top_scores[0], top_scores[1],
                             f'{left_id} 的对称候选必须同分，不能伪造唯一对应')
        # 每个支路角色的两个同规格跨支路候选必须并列前两名且同分。
        top_rights = {
            'alpha-head': ('c-head', 'd-head'),
            'alpha-mid': ('c-mid', 'd-mid'),
            'alpha-tail': ('c-tail', 'd-tail'),
            'beta-head': ('c-head', 'd-head'),
            'beta-mid': ('c-mid', 'd-mid'),
            'beta-tail': ('c-tail', 'd-tail'),
        }
        for left_id, (first, second) in top_rights.items():
            rights = [c['right'] for c in pending[left_id]['candidates'][:2]]
            self.assertEqual(set(rights), {first, second}, left_id)
            scores = [c['score'] for c in pending[left_id]['candidates'][:2]]
            self.assertEqual(scores[0], scores[1],
                             f'{left_id} 的对称候选必须同分，不能伪造唯一对应')
        # 对称情形下没有任何支路任务被自动配对，也没有新增/移除。
        self.assertEqual([m for m in result['matches']
                          if m['left'].startswith(('alpha', 'beta'))], [])
        self.assertEqual(result['added'], [])
        self.assertEqual(result['removed'], [])

    def test_input_order_and_array_order_do_not_change_result(self):
        normal = match_graph(self.left, calculate(twin_symmetric()), [])
        shuffled = match_graph(self.left, calculate(twin_symmetric(shuffle_inputs=True)), [])

        def shape(result):
            pending = {row['left']: [(c['right'], c['score'])
                                     for c in row['candidates']]
                       for row in result['pending']}
            matches = {m['left']: (m['right'], m['score']) for m in result['matches']}
            return pending, matches, [r['id'] for r in result['added']], \
                [r['id'] for r in result['removed']]

        self.assertEqual(shape(normal), shape(shuffled))


class ConflictTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.left = calculate(twin_baseline())
        cls.right = calculate(twin_inserted())

    def test_same_right_confirmed_by_two_lefts_is_reported(self):
        confirmations = [
            {'left': 'alpha-head', 'right': 'n-ahead'},
            {'left': 'beta-head', 'right': 'n-ahead'},
        ]
        result = match_graph(self.left, self.right, confirmations)
        self.assertEqual(result['counts']['conflicts'], 1)
        conflict = result['conflicts'][0]
        self.assertEqual(conflict['type'], 'right_multiple')
        self.assertEqual(conflict['id'], 'n-ahead')
        self.assertIn('n-ahead', conflict['message'])
        statuses = {(e['left'], e['right']): e['status']
                    for e in result['confirmations']}
        self.assertEqual(statuses[('alpha-head', 'n-ahead')], 'conflict')
        self.assertEqual(statuses[('beta-head', 'n-ahead')], 'conflict')
        # 涉事确认不生效，不能悄悄绑定。
        for row in result['matches']:
            self.assertFalse((row['left'] == 'alpha-head' and row['right'] == 'n-ahead')
                             or (row['left'] == 'beta-head' and row['right'] == 'n-ahead'))
        json.dumps(result, ensure_ascii=False)

    def test_same_left_confirmed_to_two_rights_is_reported(self):
        confirmations = [
            {'left': 'alpha-head', 'right': 'n-ahead'},
            {'left': 'alpha-head', 'right': 'n-bhead'},
        ]
        result = match_graph(self.left, self.right, confirmations)
        self.assertEqual(len(result['conflicts']), 1)
        self.assertEqual(result['conflicts'][0]['type'], 'left_multiple')
        self.assertEqual(result['conflicts'][0]['id'], 'alpha-head')

    def test_unknown_task_in_confirmation_is_rejected(self):
        with self.assertRaises(InputError):
            match_graph(self.left, self.right, [{'left': 'ghost', 'right': 'n-ahead'}])
        with self.assertRaises(InputError):
            match_graph(self.left, self.right, [{'left': 'alpha-head', 'right': 'ghost'}])


class ConfirmedPairChangePersistenceTests(unittest.TestCase):
    def test_confirmed_pair_kept_with_spec_dependency_and_schedule_changes(self):
        right_doc = twin_inserted()
        amid = next(step for step in right_doc['steps'] if step['id'] == 'n-amid')
        amid['work'] = 25
        amid['inputs'] = [
            {'source': 'n-ahead', 'size': 9},
            {'source': 'n-source', 'size': 2},
        ]
        amid['failures'] = 1
        amid['retries'] = 1
        amid['backoff'] = 2
        right_doc['steps'].append(task('n-source', work=3, cpu=1, memory=1))

        left = calculate(twin_baseline())
        right = calculate(right_doc)
        result = match_graph(left, right, ALPHA_SEEDS)

        pair = next(row for row in result['matches']
                    if row['left'] == 'alpha-mid' and row['right'] == 'n-amid')
        self.assertEqual(pair['status'], 'confirmed')  # 变化不影响已确认对应

        spec_fields = {change['field']: change for change in pair['changes']['spec']}
        self.assertIn('work', spec_fields)
        self.assertEqual((spec_fields['work']['before'], spec_fields['work']['after']),
                         (20, 25))

        incoming = pair['changes']['dependencies']['incoming']['edges']
        resized = next(e for e in incoming if e['kind'] == 'resized'
                       and e['before_source'] == 'alpha-head')
        self.assertEqual((resized['before_size'], resized['after_size']), (7, 9))
        self.assertTrue(any(e['kind'] == 'added' and e['after_source'] == 'n-source'
                            and e['after_size'] == 2 for e in incoming))

        schedule = pair['changes']['schedule']
        conditions = {c['field']: c for c in schedule['conditions']}
        self.assertEqual((conditions['failures']['before'],
                          conditions['failures']['after']), (0, 1))
        self.assertEqual(schedule['attempt_count_before'], 1)
        self.assertEqual(schedule['attempt_count_after'], 2)
        self.assertTrue(schedule['signature_changed'])
        self.assertGreater(schedule['finish_delta'], 0)

        # 新增加的独立源任务仍然只算新增，没有被强行对应。
        self.assertIn('n-source', [row['id'] for row in result['added']])


class IdModeRegressionTests(unittest.TestCase):
    def test_id_compare_still_reports_rename_as_remove_and_add(self):
        left = calculate(twin_baseline())
        right = calculate(twin_inserted())
        result = compare_results(left, right)
        kinds = {row['step']: row['kind'] for row in result['steps']}
        removed = [key for key, kind in kinds.items() if kind == 'removed']
        added = [key for key, kind in kinds.items() if kind == 'added']
        self.assertEqual(len(removed), 7)
        self.assertEqual(len(added), 8)
        self.assertIn('alpha-head', removed)
        self.assertIn('n-bstep', added)

    def test_id_compare_identical_reports_unchanged(self):
        report = calculate(twin_baseline())
        result = compare_results(report, report)
        self.assertTrue(all(row['kind'] == 'unchanged' for row in result['steps']))


class HttpApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server('127.0.0.1', 0)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}/stacktide/api/'
        cls.left = calculate(twin_baseline())
        cls.right = calculate(twin_inserted())

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()

    def call(self, route, payload):
        request = Request(self.base + route,
                           data=json.dumps(payload).encode('utf-8'),
                           headers={'Content-Type': 'application/json'})
        with urlopen(request, timeout=10) as response:
            return response.status, json.load(response)

    def test_match_endpoint_with_seeds(self):
        status, data = self.call('match', {'left': self.left, 'right': self.right,
                                           'confirmations': ALPHA_SEEDS})
        self.assertEqual(status, 200)
        self.assertEqual(data['counts']['added'], 1)
        self.assertEqual(data['counts']['removed'], 0)
        mapping = {m['left']: m['right'] for m in data['matches']}
        self.assertEqual(mapping['beta-tail'], 'n-btail')

    def test_match_endpoint_reports_conflict(self):
        status, data = self.call('match', {'left': self.left, 'right': self.right,
                                           'confirmations': [
                                               {'left': 'alpha-head', 'right': 'n-ahead'},
                                               {'left': 'beta-head', 'right': 'n-ahead'}]})
        self.assertEqual(status, 200)
        self.assertEqual(data['counts']['conflicts'], 1)

    def test_legacy_compare_endpoint_still_works(self):
        status, data = self.call('compare', {'left': self.left, 'right': self.right})
        self.assertEqual(status, 200)
        self.assertEqual(len(data['steps']), 15)
        self.assertTrue(any(row['kind'] == 'removed' for row in data['steps']))
        self.assertTrue(any(row['kind'] == 'added' for row in data['steps']))

    def test_compare_endpoint_mode_dispatch(self):
        status, graph = self.call('compare', {'left': self.left, 'right': self.right,
                                             'mode': 'graph', 'confirmations': ALPHA_SEEDS})
        self.assertEqual(status, 200)
        self.assertEqual(graph['mode'], 'graph')
        self.assertEqual(graph['counts']['added'], 1)
        status, id_mode = self.call('compare', {'left': self.left, 'right': self.right,
                                                'mode': 'id'})
        self.assertEqual(status, 200)
        self.assertIn('steps', id_mode)
        self.assertNotIn('matches', id_mode)

    def test_match_endpoint_rejects_bad_body(self):
        request = Request(self.base + 'match', data=json.dumps({'left': self.left}).encode(),
                          headers={'Content-Type': 'application/json'})
        try:
            urlopen(request, timeout=10)
        except HTTPError as error:
            self.assertEqual(error.code, 422)
            json.load(error)
        else:
            self.fail('缺少 right 应被拒绝')

    def test_graph_compare_alias_works(self):
        status, data = self.call('graph-compare', {'left': self.left, 'right': self.right})
        self.assertEqual(status, 200)
        self.assertEqual(data['mode'], 'graph')
        self.assertEqual(data['counts']['added'], 1)

    def test_graph_ui_assets_served(self):
        port = self.server.server_port
        with urlopen(f'http://127.0.0.1:{port}/stacktide/static/compare.js', timeout=10) as response:
            compare_js = response.read().decode('utf-8')
        self.assertEqual(response.status, 200)
        self.assertIn('按计算图', compare_js)
        self.assertIn('candidate-btn', compare_js)
        with urlopen(f'http://127.0.0.1:{port}/stacktide/static/workbench.js', timeout=10) as response:
            workbench_js = response.read().decode('utf-8')
        self.assertEqual(response.status, 200)
        self.assertIn("request('match'", workbench_js)
        with urlopen(f'http://127.0.0.1:{port}/stacktide/static/vocabulary.js', timeout=10) as response:
            vocabulary_js = response.read().decode('utf-8')
        self.assertIn('inferred', vocabulary_js)


if __name__ == '__main__':
    unittest.main(verbosity=2)
