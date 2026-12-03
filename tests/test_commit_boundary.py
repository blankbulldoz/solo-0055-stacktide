"""择局提交边界的回归核验。

覆盖本次重构的合同：

- 重构前导出的报告仍能经 ``replay`` 核验，且不变场景的报告标识不变；
- 报告由冻结的提交结果投影生成，提交次序按引擎 reserve 次序编号；
- 前缀复原只应用已选中的放置，候选摘要留在尝试明细中；
- 重建索引后的重试试算与引擎实际下一次提交一致；
- 同刻结束/开工的事件顺序，以及 stalled 中未开工步骤的终态与直接阻塞原因。
"""
import json
import unittest
from pathlib import Path

from stacktide.engine.restore import occupancy_at, trial_next_placement
from stacktide.engine.scheduler import submit_schedule
from stacktide.model.document import decode, parse_document
from stacktide.model.errors import InputError
from stacktide.records.boundary import inspect_request
from stacktide.records.report import calculate
from stacktide.records.replay import replay

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / 'examples'
FIXTURES = Path(__file__).resolve().parent / 'fixtures' / 'old-reports'

BASELINE_IDS = {
    'merge-window-baseline': '443487865a07148cd8dc810b240ef2c3f72c7bc9067fbcfbdfce4f0c76eedb79',
    'pressure-baseline': '1d385f840d267120c9adabea066ad213e9b8f39388309f2ee8568d9b6774bce3',
    'stalled-baseline': '6a5a7a7b7eb4438ea9d1144f380cf6bb19eae0a3275a2faad05d498c38506b64',
}
NEW_MERGE_ID = '4441c1322bcea3840c92791fb0eeb5e5ee910d663e91e447b82fe61d6bc96c5e'


def load_example(key):
    return decode((EXAMPLES / f'{key}.json').read_text(encoding='utf-8'))


class OldReportVerificationTests(unittest.TestCase):
    def test_baseline_reports_keep_identity_and_replay(self):
        for name, expected_id in BASELINE_IDS.items():
            with self.subTest(report=name):
                report = json.loads((FIXTURES / f'{name}.json').read_text(encoding='utf-8'))
                self.assertEqual(report['report_id'], expected_id)
                restored = replay(report)
                self.assertEqual(restored['report_id'], expected_id)

    def test_unchanged_examples_still_produce_baseline_ids(self):
        for key, expected_id in (('pressure', BASELINE_IDS['pressure-baseline']),
                                ('stalled', BASELINE_IDS['stalled-baseline'])):
            with self.subTest(example=key):
                self.assertEqual(calculate(load_example(key))['report_id'], expected_id)


class MergeWindowBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = load_example('merge-window')
        cls.report = calculate(cls.document)
        cls.scenario, cls.graph = parse_document(cls.document)
        cls.result = submit_schedule(cls.scenario, cls.graph)

    def test_scenario_contract_and_report_identity(self):
        pack = next(step for step in self.scenario.steps if step.id == 'pack')
        tail = next(step for step in self.scenario.steps if step.id == 'pack-tail')
        self.assertEqual((pack.failures, pack.retries, pack.backoff), (1, 1, 0))
        self.assertEqual((tail.work, tail.cpu, tail.memory), (1, 1, 1))
        self.assertEqual([(edge.source, edge.size) for edge in tail.inputs], [('pack', 0)])
        self.assertEqual(self.report['report_id'], NEW_MERGE_ID)
        self.assertEqual(self.report['summary']['completed'], 7)
        self.assertEqual(self.report['summary']['attempts'], 9)
        self.assertEqual(self.report['summary']['finish'], 38)

    def test_submission_order_is_engine_commit_order(self):
        self.assertEqual(
            [(c.seq, c.step, c.attempt, c.outcome, c.row.pool, c.row.start, c.row.end)
             for c in self.result.commits],
            [(1, 'gather', 1, 'succeeded', 'birch', 0, 4),
             (2, 'parcel-east', 1, 'succeeded', 'moss', 6, 13),
             (3, 'parcel-west', 1, 'succeeded', 'silt', 7, 11),
             (4, 'calibrate', 1, 'retry', 'birch', 7, 12),
             (5, 'calibrate', 2, 'succeeded', 'birch', 18, 23),
             (6, 'merge', 1, 'succeeded', 'birch', 23, 27),
             (7, 'pack', 1, 'retry', 'moss', 29, 34),
             (8, 'pack', 2, 'succeeded', 'silt', 34, 37),
             (9, 'pack-tail', 1, 'succeeded', 'birch', 37, 38)])

    def test_occupancy_after_first_pack_commit_applies_only_selected(self):
        occupancy = occupancy_at(self.result, 7)
        self.assertEqual(occupancy['current']['step'], 'pack')
        self.assertEqual(occupancy['current']['attempt'], 1)
        moss = occupancy['pools']['moss']
        silt = occupancy['pools']['silt']
        self.assertEqual([(row['step'], row['attempt'], row['start'], row['end'], row['outcome'])
                          for row in moss['compute']],
                         [('parcel-east', 1, 6, 13, 'succeeded'),
                          ('pack', 1, 29, 34, 'retry')])
        self.assertEqual([(row['step'], row['attempt'], row['start'], row['end'])
                          for row in silt['compute']],
                         [('parcel-west', 1, 7, 11)])
        self.assertEqual([(row['step'], row['attempt'], row['start'], row['end'])
                          for row in moss['ingress']],
                         [('parcel-east', 1, 4, 6), ('pack', 1, 27, 29)])
        # The unselected silt preview transfer [27,31) must not be restored.
        self.assertEqual([(row['step'], row['attempt'], row['start'], row['end'])
                          for row in silt['ingress']],
                         [('parcel-west', 1, 4, 7)])
        self.assertEqual(set(occupancy['publications']),
                         {'gather', 'parcel-east', 'parcel-west', 'calibrate', 'merge'})

    def test_candidate_summaries_remain_in_attempt_detail(self):
        first = self.report['steps']['pack']['attempts'][0]
        self.assertEqual(first['pool'], 'moss')
        self.assertEqual(first['candidates'], [
            {'pool': 'moss', 'start': 29, 'end': 34, 'data_ready': 29},
            {'pool': 'silt', 'start': 31, 'end': 34, 'data_ready': 31}])
        second = self.report['steps']['pack']['attempts'][1]
        self.assertEqual(second['candidates'], [
            {'pool': 'moss', 'start': 34, 'end': 39, 'data_ready': 31},
            {'pool': 'silt', 'start': 34, 'end': 37, 'data_ready': 31}])

    def test_retry_trial_from_rebuilt_index_matches_commit_eight(self):
        trial = trial_next_placement(self.result, 7)
        self.assertEqual((trial['step'], trial['attempt'], trial['release']), ('pack', 2, 34))
        self.assertEqual(trial['candidates'], [
            {'pool': 'moss', 'start': 34, 'end': 39, 'data_ready': 31},
            {'pool': 'silt', 'start': 34, 'end': 37, 'data_ready': 31}])
        self.assertEqual(trial['selected'],
                         {'pool': 'silt', 'start': 34, 'end': 37, 'data_ready': 31})
        actual = self.result.commit(8)
        self.assertEqual((actual.step, actual.attempt, actual.row.pool,
                          actual.row.start, actual.row.end, actual.outcome),
                         ('pack', 2, 'silt', 34, 37, 'succeeded'))

    def test_downstream_trial_at_pack_publication_matches_commit_nine(self):
        trial = trial_next_placement(self.result, 8, 'pack-tail')
        self.assertEqual(trial['attempt'], 1)
        self.assertEqual([c['pool'] for c in trial['candidates']], ['birch', 'moss', 'silt'])
        self.assertTrue(all(c['start'] == 37 and c['end'] == 38 for c in trial['candidates']))
        self.assertEqual(trial['selected'],
                         {'pool': 'birch', 'start': 37, 'end': 38, 'data_ready': 37})
        actual = self.result.commit(9)
        self.assertEqual((actual.step, actual.row.pool, actual.row.start, actual.row.end),
                         ('pack-tail', 'birch', 37, 38))

    def test_same_tick_end_before_start_events(self):
        by_tick = {}
        for event in self.report['events']:
            by_tick.setdefault(event['at'], []).append(
                (event['event'], event['step'], event['attempt']))
        self.assertEqual(by_tick[34], [('retry', 'pack', 1), ('start', 'pack', 2)])
        self.assertEqual(by_tick[37], [('succeeded', 'pack', 2), ('start', 'pack-tail', 1)])

    def test_restoration_is_read_only_on_frozen_result(self):
        before = {pool: len(rows) for pool, rows in self.result.allocations.items()}
        trial_next_placement(self.result, 7)
        occupancy_at(self.result, 8)
        trial_next_placement(self.result, 8, 'pack-tail')
        after = {pool: len(rows) for pool, rows in self.result.allocations.items()}
        self.assertEqual(before, after)

    def test_inspect_request_entry(self):
        response = inspect_request({'report': self.report, 'commit': 7})
        self.assertEqual(response['report_id'], self.report['report_id'])
        self.assertEqual(response['current']['seq'], 7)
        self.assertEqual(response['trial']['selected']['pool'], 'silt')
        self.assertEqual(response['following_commit']['seq'], 8)
        tail = inspect_request({'report': self.report, 'commit': 8, 'step': 'pack-tail'})
        self.assertEqual(tail['trial']['selected']['pool'], 'birch')
        with self.assertRaises(InputError):
            inspect_request({'report': self.report, 'commit': 99})
        tampered = json.loads(json.dumps(self.report))
        tampered['summary']['finish'] += 1
        with self.assertRaises(InputError):
            inspect_request({'report': tampered, 'commit': 7})
        with self.assertRaises(InputError):
            inspect_request({'report': self.report, 'commit': 7, 'step': 'ghost'})


class StalledTerminalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = calculate(load_example('stalled'))

    def test_report_identity_unchanged(self):
        self.assertEqual(self.report['report_id'], BASELINE_IDS['stalled-baseline'])

    def test_never_started_steps_keep_terminal_and_direct_causes(self):
        steps = self.report['steps']
        self.assertEqual(steps['narrow']['status'], 'ineligible')
        self.assertEqual(steps['narrow']['causes'], [])
        self.assertEqual(steps['narrow']['attempts'], [])
        self.assertEqual(steps['audit']['status'], 'blocked')
        self.assertEqual(steps['audit']['causes'], ['drill'])
        self.assertEqual(steps['audit']['attempts'], [])
        self.assertEqual(steps['catalog']['status'], 'blocked')
        self.assertEqual(steps['catalog']['causes'], ['narrow'])
        self.assertEqual(steps['catalog']['attempts'], [])
        self.assertEqual(steps['drill']['status'], 'failed')
        self.assertEqual(steps['drill']['causes'], [])
        self.assertEqual(len(steps['drill']['attempts']), 2)
        self.assertEqual(steps['count']['status'], 'succeeded')


if __name__ == '__main__':
    unittest.main()
