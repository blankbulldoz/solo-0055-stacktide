from ..engine.scheduler import POLICY, run_schedule
from ..model.document import normalize, parse_document
from ..views.summary import summarize
from ..views.timeline import event_log, pool_lanes
from ..views.wait import explain_steps
from .identity import digest

FORMAT = 'stacktide/1'


def calculate(document):
    scenario, graph = parse_document(document)
    state, bound = run_schedule(scenario, graph)
    inputs = normalize(scenario)
    report = {'format': FORMAT, 'policy': POLICY, 'scenario': inputs, 'input_id': digest(inputs),
              'summary': summarize(scenario, state, bound), 'bound': bound, 'lanes': pool_lanes(scenario, state),
              'steps': explain_steps(graph, state), 'events': event_log(state)}
    return {**report, 'report_id': digest(report)}
