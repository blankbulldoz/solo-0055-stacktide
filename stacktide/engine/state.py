from dataclasses import asdict

from .result import Commit, candidate_summary
from .types import Allocation


class ScheduleState:
    """Mutable calendar index used while the deterministic contest runs.

    This is the scheduling-only temporary index. Every selected reservation is
    also appended to ``commit_log`` in engine submission order; freezing that
    log yields the :class:`~stacktide.engine.result.SubmittedResult` that the
    report and the prefix-restoration diagnostics are built from.
    """

    def __init__(self, scenario):
        self.allocations = {pool.id: [] for pool in scenario.pools}
        self.ingress = {pool.id: [] for pool in scenario.pools}
        self.publications = {}
        self.terminal = {}
        self.attempts = {step.id: [] for step in scenario.steps}
        self.events = []
        self.commit_log = []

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
        decision['candidates'] = [candidate_summary(item) for item in candidates]
        self.attempts[step.id].append(decision)
        self.events.append((row.start, 'start', step.id, number))
        self.events.append((row.end, outcome, step.id, number))
        self.commit_log.append(Commit(
            seq=len(self.commit_log) + 1, step=step.id, attempt=number, outcome=outcome,
            row=row, placement=placement, candidates=tuple(decision['candidates']),
            detail=decision))
        if success:
            self.publications[step.id] = row
        if not can_retry:
            self.block(step.id, outcome, ())
        return row.end + step.backoff if can_retry else None
