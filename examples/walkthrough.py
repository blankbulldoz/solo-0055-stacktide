"""Run a bounded public API example and print the corresponding evidence."""
import argparse
import json
from copy import deepcopy
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from stacktide.web.server import create_server


class Client:
    def __init__(self, port):
        self.base = f'http://127.0.0.1:{port}/stacktide/api/'

    def call(self, route, data=None):
        request = Request(self.base + route, data=None if data is None else json.dumps(data).encode(),
                          headers={'Content-Type': 'application/json'})
        with urlopen(request, timeout=8) as response:
            return json.load(response)

    def example(self, key='merge-window'):
        return self.call(f'examples/{key}')

    def schedule(self, key='merge-window'):
        return self.call('schedule', self.example(key))


def rejected(client, route, document):
    try:
        client.call(route, document)
    except HTTPError as error:
        with error:
            if error.code != 422:
                raise
            return json.load(error)['error']
    raise RuntimeError('未获得输入拒绝结果')


def import_graph(client):
    scenario = client.example()
    report = client.call('schedule', scenario)
    invalid = deepcopy(scenario)
    next(step for step in invalid['steps'] if step['id'] == 'gather')['inputs'] = [{'source': 'pack', 'size': 0}]
    return {'samples': client.call('examples'), 'sorted': list(report['steps']),
            'cycle_error': rejected(client, 'schedule', invalid)}


def bound(client):
    return {'reachable': client.schedule()['bound'], 'ineligible': client.schedule('stalled')['bound']}


def plan(client):
    report = client.schedule()
    return {'summary': report['summary'], 'pools': [{k: lane[k] for k in ('pool', 'blackouts', 'compute')}
                                                  for lane in report['lanes']]}


def transfer(client):
    report = client.schedule()
    return {lane['pool']: lane['ingress'] for lane in report['lanes']}


def retries(client):
    stalled = client.schedule('stalled')
    good = client.schedule()
    return {'recoverable': good['steps']['calibrate'],
            'exhausted': {key: stalled['steps'][key] for key in ('drill', 'audit', 'narrow', 'catalog', 'count')}}


def resources(client):
    report = client.schedule('stalled')
    return {lane['pool']: {'cpu': lane['cpu'], 'memory': lane['memory'], 'load': lane['load']}
            for lane in report['lanes']}


def wait(client):
    report = client.schedule()
    alternate = client.schedule('pressure')
    return {'merge': report['steps']['merge']['attempts'][0],
            'derive': alternate['steps']['derive']['attempts'][0]}


def compare(client):
    original = client.schedule()
    edited = client.example()
    edited['name'] = '取消桦池维护的对照'
    edited['pools'][0]['blackouts'] = []
    edited['steps'].append({'id': 'verify', 'work': 4, 'cpu': 1, 'memory': 2, 'pools': ['moss']})
    return client.call('compare', {'left': original, 'right': client.call('schedule', edited)})


def export(client):
    original = client.example()
    equivalent = deepcopy(original)
    equivalent['steps'].reverse()
    equivalent['pools'][0]['blackouts'] = [[16, 18], [14, 16]]
    report = client.call('schedule', original)
    twin = client.call('schedule', equivalent)
    return {'report': report, 'equivalent_report_id': twin['report_id']}


def replay(client):
    report = client.schedule()
    restored = client.call('replay', report)
    invalid = deepcopy(report)
    invalid['summary']['finish'] += 1
    return {'original': report['report_id'], 'restored': restored['report_id'],
            'altered': rejected(client, 'replay', invalid)}


def boundary(client):
    """核对择局提交边界：前缀占用复原、重建索引的重试候选与同刻事件。

    全部断言对应本次任务的验收点；任一不符都会以非零状态退出。
    """
    def expect(condition, message):
        if not condition:
            raise AssertionError(f'边界核对失败：{message}')

    document = client.example('merge-window')
    report = client.call('schedule', document)
    expect(client.call('replay', report)['report_id'] == report['report_id'],
           '修改后的 merge-window 报告必须能经复算入口核验')

    first = client.call('inspect', {'report': report, 'commit': 7})
    expect([row['seq'] for row in first['commits']] == list(range(1, 10)),
           '提交台账必须按引擎提交次序给出 1..9')
    expect(first['current'] == {'seq': 7, 'step': 'pack', 'attempt': 1, 'outcome': 'retry',
                                'pool': 'moss', 'start': 29, 'end': 34},
           '第 7 次提交应是 pack 第一次失败（零退避待重试）并选中 moss')

    moss = first['occupancy']['moss']
    silt = first['occupancy']['silt']
    expect([(row['step'], row['attempt'], row['start'], row['end'], row['outcome'])
            for row in moss['compute']]
           == [('parcel-east', 1, 6, 13, 'succeeded'), ('pack', 1, 29, 34, 'retry')],
           '第一次 pack 提交后的 moss 占用只能包含已选中的 pack#1')
    expect([(row['step'], row['attempt'], row['start'], row['end']) for row in silt['compute']]
           == [('parcel-west', 1, 7, 11)],
           '落选的 silt 候选放置不得被复原进占用')
    expect([(row['step'], row['attempt'], row['start'], row['end']) for row in moss['ingress']]
           == [('parcel-east', 1, 4, 6), ('pack', 1, 27, 29)],
           'moss 入口预留应包含 pack#1 自己提交的搬运')
    expect([(row['step'], row['attempt'], row['start'], row['end']) for row in silt['ingress']]
           == [('parcel-west', 1, 4, 7)],
           'silt 入口不得包含 pack#1 落选候选的预览搬运')

    pack_first = report['steps']['pack']['attempts'][0]
    expect(pack_first['candidates'] == [
        {'pool': 'moss', 'start': 29, 'end': 34, 'data_ready': 29},
        {'pool': 'silt', 'start': 31, 'end': 34, 'data_ready': 31}],
        '两个候选池的摘要必须仍留在 pack 第一次尝试明细里')

    trial = first['trial']
    expect((trial['step'], trial['attempt'], trial['release']) == ('pack', 2, 34),
           '零退避时 pack 重试的释放刻度应为首次结束 34')
    expect(trial['candidates'] == [
        {'pool': 'moss', 'start': 34, 'end': 39, 'data_ready': 31},
        {'pool': 'silt', 'start': 34, 'end': 37, 'data_ready': 31}],
        '重建日历索引后应得到 pack 重试的两个候选')
    expect(trial['selected'] == {'pool': 'silt', 'start': 34, 'end': 37, 'data_ready': 31},
           '重建索引后的试算选择必须与引擎第 8 次提交一致')
    expect(first['following_commit'] == {'seq': 8, 'step': 'pack', 'attempt': 2,
                                         'outcome': 'succeeded', 'pool': 'silt',
                                         'start': 34, 'end': 37},
           '第 8 次提交应是 pack 重试成功落在 silt [34,37)')

    tail_view = client.call('inspect', {'report': report, 'commit': 8, 'step': 'pack-tail'})
    expect(tail_view['trial']['attempt'] == 1
           and tail_view['trial']['selected']
           == {'pool': 'birch', 'start': 37, 'end': 38, 'data_ready': 37},
           'pack-tail 应在 pack 发布后于可用池做一个刻度的工作')
    expect(tail_view['following_commit'] == {'seq': 9, 'step': 'pack-tail', 'attempt': 1,
                                             'outcome': 'succeeded', 'pool': 'birch',
                                             'start': 37, 'end': 38},
           '第 9 次提交应是 pack-tail [37,38)')

    same_tick = {}
    for event in report['events']:
        same_tick.setdefault(event['at'], []).append(
            (event['event'], event['step'], event['attempt']))
    expect(same_tick[34] == [('retry', 'pack', 1), ('start', 'pack', 2)],
           '刻度 34：pack 首次失败结束与零退避重试开工同刻，结束事件在前')
    expect(same_tick[37] == [('succeeded', 'pack', 2), ('start', 'pack-tail', 1)],
           '刻度 37：pack 重试结束与下游 pack-tail 开工同刻，结束事件在前')

    stalled = client.schedule('stalled')
    stalled_steps = stalled['steps']
    expect(stalled_steps['narrow']['status'] == 'ineligible'
           and stalled_steps['narrow']['causes'] == []
           and stalled_steps['narrow']['attempts'] == [],
           'stalled 的 narrow 从未获准开工，应保留 ineligible 终态与空原因')
    expect(stalled_steps['audit']['status'] == 'blocked'
           and stalled_steps['audit']['causes'] == ['drill']
           and stalled_steps['audit']['attempts'] == [],
           'stalled 的 audit 应保留 blocked 终态与直接阻塞原因 drill')
    expect(stalled_steps['catalog']['status'] == 'blocked'
           and stalled_steps['catalog']['causes'] == ['narrow']
           and stalled_steps['catalog']['attempts'] == [],
           'stalled 的 catalog 应保留 blocked 终态与直接阻塞原因 narrow')
    expect(stalled_steps['drill']['status'] == 'failed'
           and stalled_steps['drill']['causes'] == [],
           'stalled 的 drill 重试耗尽后应保留 failed 终态')

    tampered = {'report': deepcopy(report), 'commit': 7}
    tampered['report']['summary']['finish'] += 1
    tamper_error = rejected(client, 'inspect', tampered)
    expect('标识' in tamper_error or '复算' in tamper_error,
           '被篡改的报告不得用于排查复原')
    bad_commit_error = rejected(client, 'inspect', {'report': report, 'commit': 99})
    expect('提交次序' in bad_commit_error, '越界提交次序应给出中文定位错误')

    return {
        'merge_report_id': report['report_id'],
        'summary': report['summary'],
        'submission_order': first['commits'],
        'pack_first_commit': first['current'],
        'occupancy_after_pack_first': {
            pool_id: {'compute': pool['compute'], 'ingress': pool['ingress']}
            for pool_id, pool in first['occupancy'].items()},
        'pack_first_candidates': pack_first['candidates'],
        'retry_trial_after_rebuild': trial,
        'tail_trial_after_pack_retry': tail_view['trial'],
        'same_tick_events': {'34': same_tick[34], '37': same_tick[37]},
        'stalled_terminal': {
            key: {'status': stalled_steps[key]['status'], 'causes': stalled_steps[key]['causes'],
                  'attempts': len(stalled_steps[key]['attempts'])}
            for key in ('drill', 'narrow', 'audit', 'catalog')},
        'tampered_report_rejected': tamper_error,
        'out_of_range_commit_rejected': bad_commit_error,
    }


WORKFLOWS = {'import': import_graph, 'bound': bound, 'plan': plan, 'transfer': transfer,
             'retry': retries, 'resources': resources, 'wait': wait, 'compare': compare,
             'export': export, 'replay': replay, 'boundary': boundary}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workflow', choices=WORKFLOWS)
    key = parser.parse_args().workflow
    with create_server('127.0.0.1', 0) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = WORKFLOWS[key](Client(server.server_port))
            print(json.dumps(result, ensure_ascii=False, indent=2))
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
