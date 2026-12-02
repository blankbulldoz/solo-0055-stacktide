from dataclasses import asdict

from .types import Allocation


class ScheduleState:
    def __init__(self, scenario, floor=0):
        # floor: nothing new may start before this tick (0 for a fresh schedule).
        self.floor = floor
        # landed: (step, source, destination) -> tick a kept transfer makes input usable.
        self.landed = {}
        self.allocations = {pool.id: [] for pool in scenario.pools}
        self.ingress = {pool.id: [] for pool in scenario.pools}
        self.publications = {}
        self.terminal = {}
        self.attempts = {step.id: [] for step in scenario.steps}
        self.events = []

    def block(self, key, status, causes):
        self.terminal[key] = {'status': status, 'causes': list(causes)}

    def reserve(self, step, number, placement, candidates):
        success = number > step.failures
        can_retry = not success and number <= step.retries
        outcome = 'succeeded' if success else 'retry' if can_retry else 'failed'
        row = Allocation(step.id, number, placement.pool, placement.start, placement.end,
                         step.cpu, step.memory, outcome)
        self.allocations[row.pool].append(row)
        self.ingress[row.pool].extend(placement.transfers)
        decision = asdict(row)
        decision['placement'] = asdict(placement)
        decision['candidates'] = [
            {'pool': item.pool, 'start': item.start, 'end': item.end, 'data_ready': item.data_ready}
            for item in candidates
        ]
        self.attempts[step.id].append(decision)
        self.events.append((row.start, 'start', step.id, number))
        self.events.append((row.end, outcome, step.id, number))
        if success:
            self.publications[step.id] = row
        if not can_retry:
            self.block(step.id, outcome, ())
        return row.end + step.backoff if can_retry else None
