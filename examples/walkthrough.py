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


def sweep_window(client):
    """Middle workload tier finishes latest because of the maintenance window."""
    request_doc = client.call('sweep-examples/window-tiers')
    result = client.call('sweep', request_doc)
    return {
        'coverage': result['coverage'],
        'extremes': result['extremes'],
        'rows': [{'signature': [item['tier'] for item in row['signature']],
                  'finish': row['finish'], 'floor': row['dependency_floor'],
                  'verdict': row['deadline_status']} for row in result['combinations']],
        'claims': result['claims'],
    }


def sweep_budget(client):
    """Budget stops full enumeration; the dependency floor still proves the range."""
    request_doc = client.call('sweep-examples/stalled-tiers')
    result = client.call('sweep', request_doc)
    return {
        'coverage': result['coverage'],
        'budget': result['budget'], 'range_size': result['range_size'],
        'scheduled': result['scheduled'],
        'observed': result['observed'],
        'floor': result['floor'],
        'unscheduled_count': len(result['unscheduled']),
        'unscheduled': result['unscheduled'],
        'claims': result['claims'],
    }


def sweep_recheck(client):
    """A swept combination is reproducible through the unchanged single schedule API."""
    request_doc = client.call('sweep-examples/window-tiers')
    result = client.call('sweep', request_doc)
    target = next(row for row in result['combinations']
                  if any(item['tier'] == 'middle' for item in row['signature']))
    scenario = deepcopy(request_doc)
    for change in target['workloads']:
        step = next(item for item in scenario['steps'] if item['id'] == change['step'])
        step['work'] = change['work']
    for key in ('tier_groups', 'budget'):
        scenario.pop(key, None)
    single = client.call('schedule', scenario)
    return {'swept_signature': target['signature'], 'swept_finish': target['finish'],
            'single_finish': single['summary']['finish'],
            'single_status': single['summary']['deadline_status']}


WORKFLOWS = {'import': import_graph, 'bound': bound, 'plan': plan, 'transfer': transfer,
             'retry': retries, 'resources': resources, 'wait': wait, 'compare': compare,
             'export': export, 'replay': replay,
             'sweep-window': sweep_window, 'sweep-budget': sweep_budget,
             'sweep-recheck': sweep_recheck}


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
