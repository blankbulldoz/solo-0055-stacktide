from ..engine.scheduler import POLICY, submit_schedule
from ..model.document import normalize, parse_document
from ..views.summary import summarize
from ..views.timeline import event_log, pool_lanes
from ..views.wait import explain_steps
from .identity import digest

FORMAT = 'stacktide/1'


def project_report(scenario, graph, result):
    """Project the public report from one frozen submitted schedule result.

    The report schema and content are the contracted identity surface: adding
    internal ledger fields here would change ``report_id`` and break older
    reports, so the submission ledger stays an engine-side boundary.
    """
    inputs = normalize(scenario)
    report = {'format': FORMAT, 'policy': POLICY, 'scenario': inputs, 'input_id': digest(inputs),
              'summary': summarize(scenario, result, result.bound),
              'bound': result.bound,
              'lanes': pool_lanes(scenario, result),
              'steps': explain_steps(graph, result),
              'events': event_log(result)}
    return {**report, 'report_id': digest(report)}


def calculate(document):
    scenario, graph = parse_document(document)
    result = submit_schedule(scenario, graph)
    return project_report(scenario, graph, result)
