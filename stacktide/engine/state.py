from dataclasses import asdict

from .types import Allocation


def transfer_dict(move):
    row = asdict(move)
    if row['group'] is None:
        row.pop('group')
    return row


class ScheduleState:
    def __init__(self, scenario):
        self.allocations = {pool.id: [] for pool in scenario.pools}
        self.ingress = {pool.id: [] for pool in scenario.pools}
        self.publications = {}
        self.terminal = {}
        self.attempts = {step.id: [] for step in scenario.steps}
        self.events = []
        self.selections = {}

    def block(self, key, status, causes):
        self.terminal[key] = {'status': status, 'causes': list(causes)}

    def reserve(self, step, number, placement, candidates, chosen):
        success = number > step.failures
        can_retry = not success and number <= step.retries
        outcome = 'succeeded' if success else 'retry' if can_retry else 'failed'
        row = Allocation(step.id, number, placement.pool, placement.start, placement.end,
                         step.cpu, step.memory, outcome)
        self.allocations[row.pool].append(row)
        self.ingress[row.pool].extend(placement.transfers)
        decision = asdict(row)
        decision['placement'] = asdict(placement)
        decision['placement']['transfers'] = [transfer_dict(move) for move in placement.transfers]
        decision['candidates'] = [
            {'pool': item.pool, 'start': item.start, 'end': item.end, 'data_ready': item.data_ready}
            for item in candidates
        ]
        if step.groups:
            decision['selections'] = {group_id: list(sources) for group_id, sources in chosen.items()}
            self.selections[step.id] = {group_id: list(sources) for group_id, sources in chosen.items()}
        self.attempts[step.id].append(decision)
        self.events.append((row.start, 'start', step.id, number))
        self.events.append((row.end, outcome, step.id, number))
        if success:
            self.publications[step.id] = row
        if not can_retry:
            self.block(step.id, outcome, ())
        return row.end + step.backoff if can_retry else None
