def summarize(scenario, state, bound):
    finish = max((row.end for group in state.allocations.values() for row in group), default=0)
    total = len(scenario.steps)
    complete = len(state.publications)
    return {
        'steps': total,
        'completed': complete,
        'attempts': sum(map(len, state.attempts.values())),
        'finish': finish,
        'dependency_floor': bound['end'],
        'deadline': scenario.deadline,
        'deadline_status': 'incomplete' if complete < total else 'met' if finish <= scenario.deadline else 'missed',
        'moved': sum(move.size for group in state.ingress.values() for move in group),
    }
