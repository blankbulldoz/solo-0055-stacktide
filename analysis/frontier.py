#!/usr/bin/env python3
"""只读插桩：记录 stacktide 排程器每一轮候选择局的提案与中选者。

不修改 stacktide 任何源码：通过替换 scheduler 模块内引用的
``propose_placements`` 名字与 ``ScheduleState.reserve`` 方法，把
``run_schedule`` 内部每一轮的竞争现场录下来。所有计算仍由引擎原函数完成，
因此 trace 与正式报告必然同构（同输入、同策略 POLICY='earliest-start/1'）。

用法（被 make_contrasts.py 调用，也可单独运行打印某个场景的关键轮次）：

    python3 analysis/frontier.py 16 8 2
"""
from __future__ import annotations

import sys
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stacktide.engine import scheduler as scheduler_mod  # noqa: E402
from stacktide.engine import state as state_mod  # noqa: E402
from stacktide.model.document import parse_document  # noqa: E402
from run_analysis import make_doc  # noqa: E402


@contextmanager
def traced_schedule(e: int, b: int, k: int):
    """返回一个惰性采集器；退出时给出 (state, bound, rounds)。"""
    rounds: list[dict] = []
    buffer: list[dict] = []
    orig_propose = scheduler_mod.propose_placements
    orig_reserve = state_mod.ScheduleState.reserve

    def wrapped_propose(scenario, step, attempt, release, state):
        items = tuple(orig_propose(scenario, step, attempt, release, state))
        best = min(items, key=lambda item: item.order_key()) if items else None
        buffer.append({
            "step": step.id,
            "attempt": attempt,
            "release": release,
            "best": None if best is None else {
                "pool": best.pool, "start": best.start, "end": best.end,
                "data_ready": best.data_ready,
                "order_key": list(best.order_key()),
            },
            "pools": [{"pool": p.pool, "start": p.start, "end": p.end,
                       "data_ready": p.data_ready} for p in items],
        })
        return items

    def wrapped_reserve(self, step, number, choice, placements):
        retry_release = orig_reserve(self, step, number, choice, placements)
        rounds.append({
            "winner": {"step": step.id, "attempt": number, "pool": choice.pool,
                       "start": choice.start, "end": choice.end,
                       "order_key": list(choice.order_key()),
                       "retry_release": retry_release},
            "contestants": buffer.copy(),
        })
        buffer.clear()
        return retry_release

    scheduler_mod.propose_placements = wrapped_propose
    state_mod.ScheduleState.reserve = wrapped_reserve
    try:
        doc = make_doc(e, b, k)
        scenario, graph = parse_document(doc)
        state, bound = scheduler_mod.run_schedule(scenario, graph)
        yield state, bound, rounds
    finally:
        scheduler_mod.propose_placements = orig_propose
        state_mod.ScheduleState.reserve = orig_reserve


def decisive_round(rounds: list[dict]):
    """找到 calibrate 第 2 次尝试与 merge 同场竞争的那一轮（决定性前沿）。"""
    for index, rnd in enumerate(rounds):
        steps = {c["step"]: c for c in rnd["contestants"]}
        cal = steps.get("calibrate")
        merge = steps.get("merge")
        if cal and merge and cal["attempt"] == 2:
            return index, rnd
    return None, None


def trace_case(e: int, b: int, k: int) -> dict:
    with traced_schedule(e, b, k) as (state, bound, rounds):
        rank = dict(bound["rank"])
        di, decisive = decisive_round(rounds)
        enriched = None
        if decisive is not None:
            contestants = []
            for c in decisive["contestants"]:
                best = c["best"]
                order = [best["start"], -rank[c["step"]], best["end"], c["step"]] if best else None
                contestants.append({**c, "scheduler_order_tuple": order})
            enriched = {"round_index": di, "winner": decisive["winner"],
                        "contestants": contestants}
        return {"e": e, "b": b, "k": k, "rank": rank,
                "rounds": rounds, "decisive": enriched}


def main(argv: list[str]) -> int:
    e, b, k = (int(x) for x in argv[1:4])
    import json
    trace = trace_case(e, b, k)
    print(json.dumps(trace["decisive"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
