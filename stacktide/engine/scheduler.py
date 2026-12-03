from .bounds import dependency_bound
from .candidates import propose_placements
from .state import ScheduleState

POLICY = 'earliest-start/1'

PLACEMENTS = {
    'earliest-start': lambda item: item.order_key(),
    'earliest-finish': lambda item: (item.end, item.start, item.pool),
    'ingress-first': lambda item: (sum(move.end - move.start for move in item.transfers),
                                   item.end, item.start, item.pool),
}


def run_schedule(scenario, graph, placement='earliest-start', pins=()):
    """Construct a deterministic non-preemptive schedule, without wall-clock I/O."""
    if placement not in PLACEMENTS:
        raise ValueError(f'unknown placement policy {placement}')
    preference = PLACEMENTS[placement]
    pinned = dict(pins)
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
            choices = placements
            if key in pinned:
                narrowed = tuple(item for item in placements if item.pool == pinned[key])
                if narrowed:
                    choices = narrowed
            choice = min(choices, key=preference)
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
