from ..engine import plans
from ..engine.scheduler import POLICY, run_schedule
from ..model.document import normalize, parse_document
from ..model.errors import InputError
from ..views.summary import summarize
from ..views.timeline import event_log, pool_lanes
from ..views.wait import explain_steps
from .identity import digest

FORMAT = 'stacktide/1'
MODE = 'deadline-first'


def calculate(document):
    scenario, graph = parse_document(document)
    state, bound = run_schedule(scenario, graph)
    inputs = normalize(scenario)
    report = {'format': FORMAT, 'policy': POLICY, 'scenario': inputs, 'input_id': digest(inputs),
              'summary': summarize(scenario, state, bound), 'bound': bound, 'lanes': pool_lanes(scenario, state),
              'steps': explain_steps(graph, state), 'events': event_log(state)}
    return {**report, 'report_id': digest(report)}


def validate_options(options):
    if not isinstance(options, dict) or set(options) != {'mode', 'budget'}:
        raise InputError('options', '需要 mode 与 budget 两个字段')
    if options['mode'] != MODE:
        raise InputError('options.mode', f'需要 {MODE}')
    if type(options['budget']) is not int or not 1 <= options['budget'] <= plans.LIMIT:
        raise InputError('options.budget', f'需要 1 到 {plans.LIMIT} 之间的整数')
    return dict(options)


def _with_options(document, options):
    options = validate_options(options)
    scenario, graph = parse_document(document)
    trial, (state, bound), _ = plans.search(scenario, graph, options['budget'])
    inputs = normalize(scenario)
    report = {'format': FORMAT, 'policy': POLICY, 'scenario': inputs, 'input_id': digest(inputs),
              'options': options, 'trial': trial, 'summary': summarize(scenario, state, bound), 'bound': bound,
              'lanes': pool_lanes(scenario, state), 'steps': explain_steps(graph, state),
              'events': event_log(state)}
    return {**report, 'report_id': digest(report)}


def calculate_with(document, options=None):
    """Legacy earliest-start calculation, or the optional deadline-first trial."""
    return calculate(document) if options is None else _with_options(document, options)


def split_request(body):
    """A schedule request is a bare scenario or that scenario with an ``options`` sibling."""
    if not isinstance(body, dict):
        return body, None
    options = body.get('options')
    if options is not None:
        validate_options(options)
    document = {key: value for key, value in body.items() if key != 'options'}
    return document, options
