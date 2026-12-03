from pathlib import Path

from ..model.document import decode
from ..model.errors import InputError
from ..records.replay import replay
from ..records.report import calculate_with, split_request
from ..views.comparison import compare_results
from .assets import ASSETS, asset

PREFIX = '/stacktide/'
EXAMPLES = Path(__file__).resolve().parents[2] / 'examples'
SCENARIOS = {'merge-window': '分片合并与维护窗', 'pressure': '入口争用与快速池',
             'branch-merge': '分支合流与先结束的选池', 'linked-placement': '联动两次放置才按期',
             'ingress-tie': '同完工下比较入口占用', 'stalled': '耗尽重试后的阻塞'}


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
        document, options = split_request(body)
        return calculate_with(document, options)
    if path == PREFIX + 'api/replay':
        return replay(body)
    if path == PREFIX + 'api/compare':
        if not isinstance(body, dict) or set(body) != {'left', 'right'}:
            raise InputError('对照', '需要 left 与 right 两份报告')
        return compare_results(replay(body['left']), replay(body['right']))
    raise KeyError(path)
