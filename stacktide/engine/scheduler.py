from .bounds import dependency_bound
from .candidates import propose_placements
from .result import freeze_result
from .state import ScheduleState

POLICY = 'earliest-start/1'


def run_schedule(scenario, graph):
    """Construct a deterministic non-preemptive schedule, without wall-clock I/O.

    Returns the mutable scheduling index and the relaxed bound. Callers that
    only need the frozen submitted result should use :func:`submit_schedule`.
    """
    bound = dependency_bound(scenario, graph)
    state = ScheduleState(scenario)
    waiting = {step.id: step.release for step in scenario.steps}
    while waiting:
        contest = []
        for key in graph.order:
            if key not in waiting:
                continue
            step = graph.steps[key]
            upstream = tuple(edge.source for edge in step.inputs)
            blocked = [source for source in upstream if source in state.terminal and source not in state.publications]
            if blocked:
                state.block(key, 'blocked', blocked)
                waiting.pop(key)
                continue
            if any(source not in state.publications for source in upstream):
                continue
            number = len(state.attempts[key]) + 1
            placements = tuple(propose_placements(scenario, step, number, waiting[key], state))
            if not placements:
                state.block(key, 'ineligible', ())
                waiting.pop(key)
                continue
            choice = min(placements, key=lambda item: item.order_key())
            order = (choice.start, -bound['rank'][key], choice.end, key)
            contest.append((order, step, number, choice, placements))
        if not contest:
            if waiting:
                raise RuntimeError('validated graph lost its ready frontier')
            break
        _, step, number, choice, placements = min(contest, key=lambda entry: entry[0])
        retry_release = state.reserve(step, number, choice, placements)
        if retry_release is None:
            waiting.pop(step.id)
        else:
            waiting[step.id] = retry_release
    return state, bound


def submit_schedule(scenario, graph):
    """Run the contest and freeze the ordered submitted result.

    The temporary :class:`ScheduleState` calendars are owned by the run and can
    be dropped afterwards; the returned ``SubmittedResult`` is the single source
    for report projection and commit-prefix restoration.
    """
    state, bound = run_schedule(scenario, graph)
    return freeze_result(scenario, state, bound, POLICY)
