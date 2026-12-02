from .bounds import dependency_bound
from .candidates import propose_placements
from .groups import readiness, resolve_selections, validate_pins
from .state import ScheduleState

POLICY = 'earliest-start/1'


def run_schedule(scenario, graph, pins=None):
    """Construct a deterministic non-preemptive schedule, without wall-clock I/O."""
    pins = validate_pins(scenario, pins or {})
    bound = dependency_bound(scenario, graph)
    state = ScheduleState(scenario)
    waiting = {step.id: step.release for step in scenario.steps}
    while waiting:
        contest = []
        for key in graph.order:
            if key not in waiting:
                continue
            step = graph.steps[key]
            state_step, detail = readiness(step, state.publications, state.terminal, pins)
            if state_step == 'blocked':
                state.block(key, 'blocked', detail)
                waiting.pop(key)
                continue
            if state_step == 'short':
                state.block(key, 'short', detail)
                waiting.pop(key)
                continue
            if state_step == 'waiting':
                continue
            chosen = resolve_selections(step, state.publications, pins)
            number = len(state.attempts[key]) + 1
            placements = tuple(propose_placements(scenario, step, number, waiting[key], state, chosen))
            if not placements:
                state.block(key, 'ineligible', ())
                waiting.pop(key)
                continue
            choice = min(placements, key=lambda item: item.order_key())
            order = (choice.start, -bound['rank'][key], choice.end, key)
            contest.append((order, step, number, choice, placements, chosen))
        if not contest:
            if waiting:
                raise RuntimeError('validated graph lost its ready frontier')
            break
        _, step, number, choice, placements, chosen = min(contest, key=lambda entry: entry[0])
        retry_release = state.reserve(step, number, choice, placements, chosen)
        if retry_release is None:
            waiting.pop(step.id)
        else:
            waiting[step.id] = retry_release
    return state, bound
