from pathlib import Path

from ..engine.probe import DEFAULT_CAP, MAX_CAP, run_probe
from ..model.document import decode
from ..model.errors import InputError
from ..model.fields import integer
from ..records.replay import replay
from ..records.report import calculate, calculate_parsed
from ..views.comparison import compare_results
from .assets import ASSETS, asset

PREFIX = '/stacktide/'
EXAMPLES = Path(__file__).resolve().parents[2] / 'examples'
SCENARIOS = {'merge-window': '分片合并与维护窗', 'pressure': '入口争用与快速池', 'stalled': '耗尽重试后的阻塞',
             'redundant-ingress': '双路分片与入口让路', 'group-shortage': '分片来源不足'}


def sample(key):
    if key not in SCENARIOS:
        raise InputError('样例', '请选择一个存在的样例')
    return decode((EXAMPLES / f'{key}.json').read_bytes())


def get(path):
    if path == PREFIX:
        return asset('templates/workbench.html')
    relative = path.removeprefix(PREFIX)
    if path.startswith(PREFIX) and relative.startswith('static/') and relative in ASSETS:
        return asset(relative)
    if path == PREFIX + 'api/examples':
        return [{'id': key, 'name': name} for key, name in SCENARIOS.items()]
    if path.startswith(PREFIX + 'api/examples/'):
        return sample(path.rsplit('/', 1)[1])
    raise KeyError(path)


def probe_request(body):
    if not isinstance(body, dict) or 'scenario' not in body or 'target' not in body or 'mode' not in body:
        raise InputError('试算', '需要 scenario、target 与 mode 字段')
    from ..model.document import parse_document
    scenario, graph = parse_document(body['scenario'])
    cap = integer(body.get('cap', DEFAULT_CAP), 'cap', 1, MAX_CAP)
    latest_by = body.get('by') if body['mode'] == 'latest' else None
    if body['mode'] == 'latest' and latest_by is not None:
        latest_by = integer(latest_by, 'by', 1, 1_000_000)
    return run_probe(scenario, graph, body['target'], body['mode'], latest_by, cap,
                     report_builder=lambda pins: calculate_parsed(scenario, graph, pins))


def plan_request(body):
    if not isinstance(body, dict) or set(body) != {'scenario', 'selections'}:
        raise InputError('方案', '需要且仅需要 scenario 与 selections 字段')
    return calculate(body['scenario'], body['selections'])


def post(path, raw):
    body = decode(raw)
    if path == PREFIX + 'api/schedule':
        return calculate(body)
    if path == PREFIX + 'api/replay':
        return replay(body)
    if path == PREFIX + 'api/probe':
        return probe_request(body)
    if path == PREFIX + 'api/plan':
        return plan_request(body)
    if path == PREFIX + 'api/compare':
        if not isinstance(body, dict) or set(body) != {'left', 'right'}:
            raise InputError('对照', '需要 left 与 right 两份报告')
        return compare_results(replay(body['left']), replay(body['right']))
    raise KeyError(path)
