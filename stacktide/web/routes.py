from pathlib import Path

from ..model.document import decode
from ..model.errors import InputError
from ..records.continuation import continue_request, verify
from ..records.report import calculate
from ..views.comparison import compare_results
from .assets import ASSETS, asset

PREFIX = '/stacktide/'
EXAMPLES = Path(__file__).resolve().parents[2] / 'examples'
SCENARIOS = {'merge-window': '分片合并与维护窗', 'pressure': '入口争用与快速池', 'stalled': '耗尽重试后的阻塞',
             'resume': '维护变更后的接续'}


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
        return verify(body)
    if path == PREFIX + 'api/continue':
        return continue_request(body)
    if path == PREFIX + 'api/compare':
        if not isinstance(body, dict) or set(body) != {'left', 'right'}:
            raise InputError('对照', '需要 left 与 right 两份报告')
        return compare_results(verify(body['left']), verify(body['right']))
    raise KeyError(path)
