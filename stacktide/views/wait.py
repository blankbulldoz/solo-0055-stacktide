def waiting_chain(placement):
    """Report gates on the observed placement from left to right, avoiding overlap."""
    released = placement['release']
    upstream = max(released, placement['upstream'])
    landed = max(upstream, placement['data_ready'])
    gates = [('upstream', released, upstream), ('transport', upstream, landed)]
    gates.extend(placement['constraints'])
    return [{'reason': reason, 'from': start, 'to': end, 'ticks': end - start}
            for reason, start, end in gates if end > start]


def explain_steps(graph, state):
    rows = {}
    for key in graph.order:
        attempts = [{**row, 'wait': waiting_chain(row['placement'])} for row in state.attempts[key]]
        rows[key] = {**state.terminal[key], 'attempts': attempts}
    return rows
