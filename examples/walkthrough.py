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


def continuation(client):
    base = client.schedule('resume')
    result = client.call('continue', {'report': base, 'cutoff': 7, 'maintenance': {'target': [[9, 10]]}})
    lanes = {lane['pool']: lane for lane in result['lanes']}
    consumer = result['steps']['consumer']['attempts']
    return {'cutoff': result['cutoff'],
            'kept_transfers': lanes['target']['ingress'],
            'retry_after_history': [{key: row.get(key) for key in ('attempt', 'start', 'end', 'outcome', 'kept')}
                                    for row in consumer],
            'in_flight_reuse': {'third_ingress': lanes['third']['ingress'],
                                'other_start': result['steps']['other']['attempts'][0]['start']},
            'finish': result['summary']['finish'],
            'conflict_rejected': rejected(client, 'continue',
                                          {'report': base, 'cutoff': 7, 'maintenance': {'origin': [[7, 9]]}}),
            'continuation_verified': client.call('replay', result)['report_id'] == result['report_id'],
            'base_report_replays': client.call('replay', base)['report_id'] == base['report_id']}


WORKFLOWS = {'import': import_graph, 'bound': bound, 'plan': plan, 'transfer': transfer,
             'retry': retries, 'resources': resources, 'wait': wait, 'compare': compare,
             'export': export, 'replay': replay, 'continue': continuation}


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
