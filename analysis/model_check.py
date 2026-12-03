#!/usr/bin/env python3
"""闭环机理模型 vs 引擎全量枚举的逐格核对。

analysis/run_analysis.py 用引擎实算 405 个场景并写出 out/sweep.csv。
本脚本不调用排程器，只用规格中的同一组规则（向上取整时长、半开区间
open_interval、全局序键 (start,-rank,end,id)、birch 上 cal 重试 4cpu×5
与 merge 5cpu×4 不能并行）写出第 4 轮决定性竞争的闭式预测，然后与
sweep.csv 的真实结果逐格比对 finish、各关键区间与 pack 选池。

若 405/405 全部一致，则 HANDOFF.md 中的因果链不是事后挑例，而是对
整个授权参数域成立的解释。运行：

    python3 analysis/model_check.py
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stacktide.engine.capacity import open_interval  # noqa: E402

OUT = ROOT / "analysis" / "out"


def ceil_div(x: int, y: int) -> int:
    return (x + y - 1) // y


def merge_landing(b: int) -> int:
    """merge 两条入料在 birch 单通道串行暂排后的 data_ready。

    parcel-west 24 量（发布@11，dW=ceil(24/b)）先占 [11,11+dW)；
    parcel-east 8 量（发布@13，dE=ceil(8/b)）在其后或就绪点开始。
    b∈4..12 时统一为 11+dW+dE。
    """
    return 11 + ceil_div(24, b) + ceil_div(8, b)


def predict(e: int, b: int, k: int) -> dict:
    L = merge_landing(b)
    r_cal = 12 + k

    # 第 4 轮：calibrate 重试#2 与 merge 首次同场，基于前 4 个预留
    # （gather[0,4)、parcel-east on moss、parcel-west on silt、cal#1[7,12)）。
    blackout = [(14, e, "maintenance")] if e >= 15 else []
    m0, _ = open_interval(L, 4, tuple(sorted(
        [(0, 4, "cpu"), (7, 12, "cpu")] + blackout)))
    c0, _ = open_interval(r_cal, 5, tuple(sorted(
        [(0, 4, "cpu")] + blackout)))

    # 序键：calibrate rank=8 -> -8；merge rank=7 -> -7；起点相等时 cal 胜。
    cal_wins_round4 = c0 <= m0
    if cal_wins_round4:
        c_start, c_end = c0, c0 + 5
        # merge 第 5 轮重提：新增 cal 重试的 cpu 占用 span（4+5>8）。
        spans = [(0, 4, "cpu"), (7, 12, "cpu")] + blackout + [(c_start, c_end, "cpu")]
        m_start, _ = open_interval(L, 4, tuple(sorted(spans)))
        m_end = m_start + 4
        winner = "calibrate"
    else:
        m_start, m_end = m0, m0 + 4
        # cal 第 5 轮重提：新增 merge 的 cpu 占用 span（5+4>8）。
        spans = [(0, 4, "cpu")] + blackout + [(m_start, m_end, "cpu")]
        c_start, _ = open_interval(r_cal, 5, tuple(sorted(spans)))
        c_end = c_start + 5
        winner = "merge"

    # pack：merge 10 量按目标池入口带宽搬运；calibrate 为 size=0 边，
    # 不占通道但其成功发布刻度 c_end 仍是 data_ready 的一部分。
    # moss：入口已有 parcel-east 搬运 [4,6)，带宽 5 -> 2 刻度；计算 9/2 上取整=5。
    moss_xfer_end = m_end + ceil_div(10, 5)  # M_end 远晚于 [4,6)，通道直接可用
    d_moss = max(c_end, moss_xfer_end)
    moss_start, moss_end = d_moss, d_moss + 5
    # silt：入口已有 parcel-west 搬运 [4,7)，带宽 3 -> 4 刻度；计算 9/4 上取整=3；
    # 另有维护 [19,23) 与 parcel-west 计算 [7,11) 的两维满 span。
    silt_xfer_ready = m_end + ceil_div(10, 3)
    d_silt = max(c_end, silt_xfer_ready)
    silt_start, _ = open_interval(d_silt, 3,
                                  ((7, 11, "cpu-memory"), (19, 23, "maintenance")))
    silt_end = silt_start + 3

    candidates = [(moss_start, moss_end, "moss"), (silt_start, silt_end, "silt")]
    p_start, p_end, p_pool = min(candidates, key=lambda t: (t[0], t[1], t[2]))
    return {
        "winner_round4": winner, "L": L, "m0": m0, "c0": c0,
        "cal_start": c_start, "cal_end": c_end,
        "merge_start": m_start, "merge_end": m_end,
        "pack_pool": p_pool, "pack_start": p_start, "pack_end": p_end,
        "finish": p_end,
    }


def main() -> int:
    with (OUT / "sweep.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    mismatches = []
    checked = 0
    for r in rows:
        e, b, k = int(r["e"]), int(r["b"]), int(r["k"])
        p = predict(e, b, k)
        checked += 1
        actual = {
            "finish": int(r["finish"]),
            "cal_start": int(r["cal_retry_start"]),
            "cal_end": int(r["cal_retry_end"]),
            "merge_start": int(r["merge_start"]),
            "merge_end": int(r["merge_end"]),
            "L": int(r["merge_data_ready"]),
            "pack_pool": r["pack_pool"],
            "pack_start": int(r["pack_start"]),
            "pack_end": int(r["pack_end"]),
        }
        predicted = {
            "finish": p["finish"], "cal_start": p["cal_start"], "cal_end": p["cal_end"],
            "merge_start": p["merge_start"], "merge_end": p["merge_end"], "L": p["L"],
            "pack_pool": p["pack_pool"], "pack_start": p["pack_start"], "pack_end": p["pack_end"],
        }
        if actual != predicted:
            mismatches.append({"e": e, "b": b, "k": k, "actual": actual, "predicted": predicted,
                               "winner": p["winner_round4"]})
    result = {"checked": checked, "matched": checked - len(mismatches),
              "mismatch_count": len(mismatches), "mismatches": mismatches[:20]}
    (OUT / "model_check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
    print(f"model_check: {result['matched']}/{checked} 格与引擎一致；mismatches={len(mismatches)}")
    if mismatches:
        print(json.dumps(mismatches[:5], ensure_ascii=False, indent=2))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
