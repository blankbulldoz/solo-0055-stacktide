"""已提交排程结果：按引擎提交次序记录的择局台账。

调度循环里的 :class:`~stacktide.engine.state.ScheduleState` 是排程期间使用的
临时日历索引；一次试算结束后，真正“已提交”的是这里的 ``Commit`` 序列：

- ``seq`` 是引擎调用 ``reserve`` 的先后次序（从 1 开始），不是模拟刻度次序，
  也不是事件时间线的排序；同刻的提交与回放顺序可能不同。
- 每个 :class:`Commit` 只携带**唯一被选中**的放置（计算预留与该尝试自己的
  搬运），以及当次全部候选的摘要。落选候选只作为尝试明细里的证据存在，
  从不进入资源日历。

报告由这份结果独立投影生成；排查时也可以用同一份台账重建任意提交前缀的
计算与入口占用，再沿用当前的候选试算入口推算下一次放置。
"""
from dataclasses import dataclass

from .types import Allocation, Placement


def candidate_summary(placement):
    """候选摘要的公共形状，与报告 ``attempts[].candidates`` 保持一致。"""
    return {'pool': placement.pool, 'start': placement.start,
            'end': placement.end, 'data_ready': placement.data_ready}


@dataclass(frozen=True)
class Commit:
    """一次择局提交：一个任务的一次尝试选定了一个放置。"""

    seq: int
    step: str
    attempt: int
    outcome: str  # succeeded | retry | failed
    row: Allocation          # 唯一选中的计算占用（含终态结果）
    placement: Placement     # 选中放置的完整证据（释放、上游、落地、搬运、等待门槛）
    candidates: tuple[dict, ...]  # 当次参与比较的全部候选摘要（含落选池）
    detail: dict             # 与报告 steps[step].attempts[i] 同形的尝试明细行


class SubmittedResult:
    """冻结的已提交排程结果，也是报告与排查复原的唯一数据源。

    它刻意保持与调度状态相同的只读投影属性（``allocations``、``ingress``、
    ``attempts``、``terminal``、``events``、``publications``），使观察视图
    可以直接从冻结结果渲染，而不再依赖调度用的临时索引对象。
    """

    def __init__(self, scenario, bound, commits, terminals, publications, events, policy):
        self.scenario = scenario
        self.bound = bound
        self.policy = policy
        self.commits = tuple(commits)
        self.terminal = dict(terminals)
        self.publications = dict(publications)
        self.events = list(events)
        self.allocations = {pool.id: [] for pool in scenario.pools}
        self.ingress = {pool.id: [] for pool in scenario.pools}
        self.attempts = {step.id: [] for step in scenario.steps}
        for commit in self.commits:
            self.allocations[commit.row.pool].append(commit.row)
            self.ingress[commit.row.pool].extend(commit.placement.transfers)
            self.attempts[commit.step].append(commit.detail)

    def commit(self, seq):
        """按引擎提交次序取第 ``seq`` 次提交（``seq`` 从 1 开始）。"""
        return self.commits[seq - 1]

    def ledger(self):
        """JSON 友好的提交次序摘要，供排查入口定位。"""
        return [{'seq': commit.seq, 'step': commit.step, 'attempt': commit.attempt,
                 'outcome': commit.outcome, 'pool': commit.row.pool,
                 'start': commit.row.start, 'end': commit.row.end}
                for commit in self.commits]


def freeze_result(scenario, state, bound, policy):
    """把调度结束时的临时索引冻结为已提交结果；之后 ``state`` 即可丢弃。"""
    return SubmittedResult(scenario, bound, state.commit_log, state.terminal,
                           state.publications, state.events, policy)
