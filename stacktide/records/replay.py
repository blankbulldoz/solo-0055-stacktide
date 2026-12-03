from ..engine.scheduler import POLICY
from ..model.errors import InputError
from .identity import digest
from .report import FORMAT, calculate_with


def replay(report):
    if not isinstance(report, dict) or report.get('format') != FORMAT or report.get('policy') != POLICY:
        raise InputError('报告', '这份报告的格式或排程规则不受支持')
    recorded = {key: value for key, value in report.items() if key != 'report_id'}
    try:
        intact = digest(recorded) == report.get('report_id')
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise InputError('报告', '无法规范化报告内容') from exc
    if not intact:
        raise InputError('report_id', '报告内容与标识不匹配')
    result = calculate_with(report.get('scenario'), report.get('options'))
    if result['report_id'] != report['report_id']:
        raise InputError('报告', '报告标识成立，但按所附场景复算后的结果不一致')
    return result
