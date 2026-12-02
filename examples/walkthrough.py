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


def _twin_task(task_id, work=10, cpu=2, memory=4, inputs=None, pools=('pool-a',), **extra):
    step = {'id': task_id, 'work': work, 'cpu': cpu, 'memory': memory}
    if pools is not None:
        step['pools'] = list(pools)
    if inputs is not None:
        step['inputs'] = inputs
    step.update(extra)
    return step


def _twin_documents():
    """同规格双支路：基准两条三任务链汇合；新方案全改名并在 beta 链插一步。"""
    pool = [{'id': 'pool-a', 'cpu': 32, 'memory': 128, 'rate': 1, 'bandwidth': 1000}]
    baseline = {'name': '同规格双支路基准', 'deadline': 1000, 'pools': pool, 'steps': [
        _twin_task('alpha-head'),
        _twin_task('alpha-mid', work=20, inputs=[{'source': 'alpha-head', 'size': 7}]),
        _twin_task('alpha-tail', inputs=[{'source': 'alpha-mid', 'size': 7}]),
        _twin_task('beta-head'),
        _twin_task('beta-mid', work=20, inputs=[{'source': 'beta-head', 'size': 7}]),
        _twin_task('beta-tail', inputs=[{'source': 'beta-mid', 'size': 7}]),
        _twin_task('join', work=6, cpu=1, memory=2,
                   inputs=[{'source': 'alpha-tail', 'size': 3}, {'source': 'beta-tail', 'size': 3}])]}
    inserted = {'name': '改名并在一条支路插步', 'deadline': 1000, 'pools': pool, 'steps': [
        _twin_task('n-ahead'),
        _twin_task('n-amid', work=20, inputs=[{'source': 'n-ahead', 'size': 7}]),
        _twin_task('n-atail', inputs=[{'source': 'n-amid', 'size': 7}]),
        _twin_task('n-bhead'),
        _twin_task('n-bmid', work=20, inputs=[{'source': 'n-bhead', 'size': 7}]),
        _twin_task('n-bstep', work=5, cpu=1, memory=2, inputs=[{'source': 'n-bmid', 'size': 7}]),
        _twin_task('n-btail', inputs=[{'source': 'n-bstep', 'size': 7}]),
        _twin_task('n-join', work=6, cpu=1, memory=2,
                   inputs=[{'source': 'n-atail', 'size': 3}, {'source': 'n-btail', 'size': 3}])]}
    symmetric = {'name': '完全对称改名', 'deadline': 1000, 'pools': pool, 'steps': [
        _twin_task('c-head'),
        _twin_task('c-mid', work=20, inputs=[{'source': 'c-head', 'size': 7}]),
        _twin_task('c-tail', inputs=[{'source': 'c-mid', 'size': 7}]),
        _twin_task('d-head'),
        _twin_task('d-mid', work=20, inputs=[{'source': 'd-head', 'size': 7}]),
        _twin_task('d-tail', inputs=[{'source': 'd-mid', 'size': 7}]),
        _twin_task('z-join', work=6, cpu=1, memory=2,
                   inputs=[{'source': 'd-tail', 'size': 3}, {'source': 'c-tail', 'size': 3}])]}
    seeds = [{'left': f'alpha-{role}', 'right': f'n-a{role}'}
             for role in ('head', 'mid', 'tail')]
    return baseline, inserted, symmetric, seeds


def graph_match(client):
    baseline_doc, inserted_doc, symmetric_doc, seeds = _twin_documents()
    baseline = client.call('schedule', baseline_doc)
    inserted = client.call('schedule', inserted_doc)
    symmetric = client.call('schedule', symmetric_doc)

    seeded = client.call('match', {'left': baseline, 'right': inserted, 'confirmations': seeds})
    ambiguous = client.call('match', {'left': baseline, 'right': symmetric, 'confirmations': []})
    conflicted = client.call('match', {'left': baseline, 'right': inserted, 'confirmations': [
        {'left': 'alpha-head', 'right': 'n-ahead'},
        {'left': 'beta-head', 'right': 'n-ahead'}]})
    legacy = client.call('compare', {'left': baseline, 'right': inserted})
    return {
        'insertion_after_confirming_branch': {
            'mapping': {row['left']: {'right': row['right'], 'status': row['status'],
                                      'score': row['score']} for row in seeded['matches']},
            'added': [row['id'] for row in seeded['added']],
            'removed': [row['id'] for row in seeded['removed']],
            'pending': seeded['counts']['pending'],
        },
        'fully_symmetric_without_seeds': {
            'top_candidates': {row['left']: [candidate['right'] for candidate in row['candidates'][:2]]
                               for row in ambiguous['pending']},
            'inferred': [[row['left'], row['right']] for row in ambiguous['matches']],
            'added': [row['id'] for row in ambiguous['added']],
            'removed': [row['id'] for row in ambiguous['removed']],
        },
        'conflict_report': [item['message'] for item in conflicted['conflicts']],
        'legacy_id_compare_kinds': {row['step']: row['kind'] for row in legacy['steps']},
    }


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


WORKFLOWS = {'import': import_graph, 'bound': bound, 'plan': plan, 'transfer': transfer,
             'retry': retries, 'resources': resources, 'wait': wait, 'compare': compare,
             'graph-match': graph_match, 'export': export, 'replay': replay}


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
