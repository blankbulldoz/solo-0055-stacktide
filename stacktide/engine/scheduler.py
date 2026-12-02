from .bounds import dependency_bound
from .candidates import propose_placements
from .state import ScheduleState

POLICY = 'earliest-start/1'


def run_schedule(scenario, graph, state=None, waiting=None):
    """Construct a deterministic non-preemptive schedule, without wall-clock I/O.

    A pre-seeded state and waiting map continue an earlier schedule; by default
    the run starts empty with every step released at its own release tick.
    """
    bound = dependency_bound(scenario, graph)
    state = state if state is not None else ScheduleState(scenario)
    waiting = dict(waiting) if waiting is not None else {step.id: step.release for step in scenario.steps}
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
