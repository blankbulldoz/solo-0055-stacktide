from pathlib import Path

from ..model.document import decode
from ..model.errors import InputError
from ..records.replay import replay
from ..records.report import calculate
from ..views.comparison import compare_results
from ..views.graph_match import match_graph
from .assets import ASSETS, asset

PREFIX = '/stacktide/'
EXAMPLES = Path(__file__).resolve().parents[2] / 'examples'
SCENARIOS = {'merge-window': '分片合并与维护窗', 'pressure': '入口争用与快速池', 'stalled': '耗尽重试后的阻塞'}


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


def post(path, raw):
    body = decode(raw)
    if path == PREFIX + 'api/schedule':
        return calculate(body)
    if path == PREFIX + 'api/replay':
        return replay(body)
    if path == PREFIX + 'api/compare':
        if not isinstance(body, dict) or not {'left', 'right'} <= set(body):
            raise InputError('对照', '需要 left 与 right 两份报告')
        allowed = {'left', 'right', 'mode', 'confirmations'}
        if set(body) - allowed:
            raise InputError('对照', '对照请求只支持 left、right、mode 与 confirmations')
        mode = body.get('mode', 'id')
        if mode == 'graph':
            confirmations = body.get('confirmations', [])
            if not isinstance(confirmations, list):
                raise InputError('确认对应', 'confirmations 需要是确认对数组')
            return match_graph(replay(body['left']), replay(body['right']), confirmations)
        if mode != 'id':
            raise InputError('对照', 'mode 只支持 "id"（按任务 ID）或 "graph"（按计算图）')
        if 'confirmations' in body:
            raise InputError('对照', '按 ID 对照不接受 confirmations；图对应请使用 mode="graph"')
        return compare_results(replay(body['left']), replay(body['right']))
    if path in (PREFIX + 'api/match', PREFIX + 'api/graph-compare'):
        if not isinstance(body, dict) or not {'left', 'right'} <= set(body):
            raise InputError('图对照', '需要 left 与 right 两份报告')
        if set(body) - {'left', 'right', 'confirmations'}:
            raise InputError('图对照', '只支持 left、right 与 confirmations 字段')
        confirmations = body.get('confirmations', [])
        if not isinstance(confirmations, list):
            raise InputError('确认对应', 'confirmations 需要是确认对数组')
        return match_graph(replay(body['left']), replay(body['right']), confirmations)
    raise KeyError(path)
