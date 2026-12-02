from dataclasses import asdict

from ..engine.capacity import event_profile
from ..engine.state import transfer_dict


def pool_lanes(scenario, state):
    lanes = []
    for pool in scenario.pools:
        allocations = sorted(state.allocations[pool.id], key=lambda row: (row.start, row.end, row.step))
        lanes.append({
            'pool': pool.id, 'cpu': pool.cpu, 'memory': pool.memory, 'blackouts': pool.blackouts,
            'compute': [asdict(row) for row in allocations],
            'ingress': [transfer_dict(row) for row in sorted(state.ingress[pool.id], key=lambda row: row.start)],
            'load': [{'from': lo, 'to': hi, 'cpu': cpu, 'memory': memory}
                     for lo, hi, cpu, memory in event_profile(allocations) if cpu or memory],
        })
    return lanes


def event_log(state):
    # At a boundary a preceding result is visible before a new allocation starts.
    order = sorted(state.events, key=lambda row: (row[0], row[1] == 'start', row[2], row[3]))
    return [{'at': tick, 'event': kind, 'step': step, 'attempt': attempt} for tick, kind, step, attempt in order]
