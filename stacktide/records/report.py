from ..engine.scheduler import POLICY, run_schedule
from ..model.document import normalize, parse_document
from ..views.summary import summarize
from ..views.timeline import event_log, pool_lanes
from ..views.wait import explain_steps
from .identity import digest

FORMAT = 'stacktide/1'


def build_report(scenario, graph, state, bound, pins=None):
    inputs = normalize(scenario)
    report = {'format': FORMAT, 'policy': POLICY, 'scenario': inputs, 'input_id': digest(inputs),
              'summary': summarize(scenario, state, bound), 'bound': bound, 'lanes': pool_lanes(scenario, state),
              'steps': explain_steps(graph, state), 'events': event_log(state)}
    if state.selections:
        report['selections'] = state.selections
    return {**report, 'report_id': digest(report)}


def calculate(document, pins=None):
    scenario, graph = parse_document(document)
    state, bound = run_schedule(scenario, graph, pins)
    return build_report(scenario, graph, state, bound, pins)


def calculate_parsed(scenario, graph, pins=None):
    state, bound = run_schedule(scenario, graph, pins)
    return build_report(scenario, graph, state, bound, pins)
