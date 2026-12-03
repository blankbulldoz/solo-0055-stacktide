#!/usr/bin/env python3
"""merge-window 窗口/带宽/退避全参数扫描与交接证据生成。

用法（在仓库根目录或任意目录均可）：

    python3 analysis/run_analysis.py

它会：
1. 以 examples/merge-window.json 为唯一基线，只改动 birch.bandwidth、
   birch.blackouts 结束刻度与 calibrate.backoff 三个参数；
2. 直接调用 stacktide 自己的 calculate()（与 HTTP /stacktide/api/schedule
   同一条代码路径）枚举 e∈{14..18}、b∈{4..12}、k∈{0..8} 共 405 个场景；
3. 写出 analysis/out/sweep.csv、analysis/out/sweep.json 与
   analysis/out/table.md（逐刻度结论）；
4. 导出关键对照场景 JSON 与完整报告到 analysis/scenarios、
   analysis/contrasts，供 HANDOFF.md 复核。

所有时间单位为刻度，区间半开 [start, end)，与项目领域规则一致。
e=14 按任务约定表示取消 birch 维护（解析器要求黑窗 end>=start+1，
因此该刻度直接使用空 blackouts，语义等同 [14,14)）。
"""
from __future__ import annotations

import copy
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stacktide.records.report import calculate  # noqa: E402

BASE_DOC = json.loads((ROOT / "examples" / "merge-window.json").read_text(encoding="utf-8"))

E_TICKS = (14, 15, 16, 17, 18)          # 维护结束刻度允许范围（14 = 取消维护）
E_PRECOMMIT = (14, 15, 16, 17)          # 预先承诺时只知道的收尾范围
BANDWIDTHS = tuple(range(4, 13))        # birch 入口带宽 4..12
BACKOFFS = tuple(range(0, 9))           # calibrate 退避 0..8
DEADLINE = int(BASE_DOC["deadline"])    # 29

OUT = ROOT / "analysis" / "out"
SCEN = ROOT / "analysis" / "scenarios"
CONTR = ROOT / "analysis" / "contrasts"


def make_doc(e: int, b: int, k: int) -> dict:
    """从基线派生只改三个授权参数的场景文档。"""
    doc = copy.deepcopy(BASE_DOC)
    doc["name"] = f"merge-window 变体 e{e} b{b} k{k}"
    for pool in doc["pools"]:
        if pool["id"] == "birch":
            pool["bandwidth"] = b
            # e==14 表示 [14,14) 空窗 -> 取消维护；其余为 [14,e)。
            pool["blackouts"] = [] if e == 14 else [[14, e]]
    for step in doc["steps"]:
        if step["id"] == "calibrate":
            step["backoff"] = k
    return doc


def _attempt_row(report: dict, step_id: str, attempt: int = 1) -> dict:
    row = report["steps"][step_id]["attempts"][attempt - 1]
    p = row["placement"]
    return {
        "attempt": row["attempt"],
        "outcome": row["outcome"],
        "pool": row["pool"],
        "start": row["start"],
        "end": row["end"],
        "release": p["release"],
        "upstream": p["upstream"],
        "data_ready": p["data_ready"],
        "wait": [dict(w) for w in row["wait"]],
        "constraints": [list(c) for c in p["constraints"]],
        "transfers": [dict(t) for t in p["transfers"]],
    }


def summarize_run(report: dict) -> dict:
    """从完整报告抽取因果链关键刻度。"""
    cal = report["steps"]["calibrate"]["attempts"]
    cal_fail = _attempt_row(report, "calibrate", 1)
    cal_retry = _attempt_row(report, "calibrate", 2) if len(cal) >= 2 else None
    merge = _attempt_row(report, "merge", 1)
    pack = _attempt_row(report, "pack", 1)
    return {
        "finish": report["summary"]["finish"],
        "status": report["summary"]["deadline_status"],
        "completed": report["summary"]["completed"],
        "deadline": report["summary"]["deadline"],
        "cal_fail": {"start": cal_fail["start"], "end": cal_fail["end"], "outcome": cal_fail["outcome"]},
        "cal_retry": None if cal_retry is None else {
            "pool": cal_retry["pool"], "start": cal_retry["start"], "end": cal_retry["end"],
            "release": cal_retry["release"], "wait": cal_retry["wait"],
            "constraints": cal_retry["constraints"],
        },
        "merge": {
            "pool": merge["pool"], "start": merge["start"], "end": merge["end"],
            "data_ready": merge["data_ready"], "release": merge["release"],
            "wait": merge["wait"], "constraints": merge["constraints"],
            "transfers": [
                {"source": t["source"], "size": t["size"], "ready": t["ready"],
                 "start": t["start"], "end": t["end"]}
                for t in merge["transfers"]
            ],
        },
        "pack": {
            "pool": pack["pool"], "start": pack["start"], "end": pack["end"],
            "data_ready": pack["data_ready"], "release": pack["release"],
            "wait": pack["wait"], "constraints": pack["constraints"],
            "transfers": [
                {"source": t["source"], "size": t["size"], "ready": t["ready"],
                 "start": t["start"], "end": t["end"]}
                for t in pack["transfers"]
            ],
        },
        "events": report["events"],
        "report_id": report["report_id"],
    }


def run(e: int, b: int, k: int):
    doc = make_doc(e, b, k)
    report = calculate(doc)
    return doc, report, summarize_run(report)


def sweep() -> list[dict]:
    rows = []
    reports = {}
    for e in E_TICKS:
        for b in BANDWIDTHS:
            for k in BACKOFFS:
                doc, report, flat = run(e, b, k)
                rows.append({"e": e, "b": b, "k": k, **{
                    key: flat[key] for key in ("finish", "status", "completed", "report_id")
                }, "flat": flat})
                reports[(e, b, k)] = (doc, report, flat)
    return rows, reports


def feasible(rows, e, b=None, k=None):
    """返回满足期限的 (b,k) 组合（可加过滤）。"""
    out = []
    for r in rows:
        if r["e"] != e or r["status"] != "met":
            continue
        if b is not None and r["b"] != b:
            continue
        if k is not None and r["k"] != k:
            continue
        out.append((r["b"], r["k"], r["finish"]))
    return sorted(out)


def per_e_table(rows) -> dict:
    table = {}
    for e in E_TICKS:
        ok = feasible(rows, e)
        best_overall = min((r for r in rows if r["e"] == e), key=lambda r: (r["finish"], r["b"], r["k"]))
        mb = min((b for b, _k, _f in ok), default=None)
        entry = {
            "e": e,
            "feasible_pairs": [{"b": b, "k": k, "finish": f} for b, k, f in ok],
            "min_bandwidth": mb,
            "k_at_min_b": sorted({k for b, k, _f in ok if b == mb}) if mb is not None else [],
            "k2_feasible_b": sorted({b for b, k, _f in ok if k == 2}),
            "earliest": {"finish": best_overall["finish"], "b": best_overall["b"], "k": best_overall["k"],
                         "status": best_overall["status"]},
        }
        if mb is not None:
            entry["min_bandwidth_settings"] = [
                {"k": k, "finish": f} for b, k, f in ok if b == mb
            ]
        table[str(e)] = entry
    return table


def precommit_table(rows) -> dict:
    """固定 (b,k)，要求 e∈14..17 全部达标。"""
    common = []
    for b in BANDWIDTHS:
        for k in BACKOFFS:
            per_e = {}
            all_met = True
            worst = 0
            for e in E_PRECOMMIT:
                r = next(r for r in rows if r["e"] == e and r["b"] == b and r["k"] == k)
                per_e[str(e)] = {"finish": r["finish"], "status": r["status"]}
                worst = max(worst, r["finish"])
                all_met &= r["status"] == "met"
            if all_met:
                common.append({"b": b, "k": k, "worst_finish": worst, "per_e": per_e})
    min_b = min((c["b"] for c in common), default=None)
    return {
        "e_range": list(E_PRECOMMIT),
        "all_common": common,
        "min_bandwidth": min_b,
        "k_at_min_b": sorted({c["k"] for c in common if c["b"] == min_b}),
        "k2_works": [c for c in common if c["k"] == 2],
    }


def write_csv(rows, path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["e", "b", "k", "finish", "status", "completed", "report_id",
                         "cal_retry_start", "cal_retry_end", "merge_start", "merge_end",
                         "merge_data_ready", "pack_pool", "pack_start", "pack_end"])
        for r in rows:
            f = r["flat"]
            cr = f["cal_retry"] or {}
            writer.writerow([r["e"], r["b"], r["k"], r["finish"], r["status"], r["completed"],
                             r["report_id"], cr.get("start", ""), cr.get("end", ""),
                             f["merge"]["start"], f["merge"]["end"], f["merge"]["data_ready"],
                             f["pack"]["pool"], f["pack"]["start"], f["pack"]["end"]])


def write_markdown(per_e: dict, pre: dict, path: Path) -> None:
    lines = ["# merge-window 扫描结果（自动生成，勿手改）", "",
             f"期限 deadline={DEADLINE}；达标 = 6 个任务全部成功且末次结束 ≤ {DEADLINE}。",
             f"域：e∈{E_TICKS}（14=取消维护），b∈{BANDWIDTHS[0]}..{BANDWIDTHS[-1]}，k∈{BACKOFFS[0]}..{BACKOFFS[-1]}。", ""]
    lines += ["## 逐维护结束刻度（承诺方式 A：e 已确认，可按当天窗口选 b/k）", "",
              "| e | 最低达标带宽 b_min | 该 b 下可行退避 k | k=2 可行的 b | 找不到达标时的最早完工 (b,k,finish) |",
              "|---|---|---|---|---|"]
    for e in map(str, E_TICKS):
        t = per_e[e]
        mb = t["min_bandwidth"]
        if mb is None:
            km = "—"
        else:
            km = ", ".join(str(x["k"]) for x in t["min_bandwidth_settings"])
        k2 = ", ".join(map(str, t["k2_feasible_b"])) or "无"
        ea = t["earliest"]
        earliest_cell = f"无达标设置；最早 finish={ea['finish']} @ b={ea['b']},k={ea['k']}（{ea['status']}）" if mb is None \
            else f"达标（最早 finish={ea['finish']} @ b={ea['b']},k={ea['k']}）"
        lines.append(f"| {e} | {mb if mb is not None else '不存在'} | {km} | {k2} | {earliest_cell} |")
    lines += ["", "## 预先承诺（方式 B：固定 b,k，仅知 e∈14..17）", "",
              f"- 全范围达标的 (b,k) 组合数：{len(pre['all_common'])}",
              f"- 最低带宽：b_min = {pre['min_bandwidth'] if pre['min_bandwidth'] is not None else '不存在'}",
              f"- 该带宽下可用退避：{pre['k_at_min_b']}",
              f"- 原退避 k=2 能否全范围保留：{'能' if pre['k2_works'] else '不能'}"]
    if pre["k2_works"]:
        for c in pre["k2_works"]:
            lines.append(f"  - b={c['b']}, k=2, 最坏 finish={c['worst_finish']}")
    lines += ["", "### 全部全范围达标组合", "",
              "| b | k | 最坏 finish | e14 | e15 | e16 | e17 |", "|---|---|---|---|---|---|---|"]
    for c in pre["all_common"]:
        cells = [c["per_e"][str(e)]["finish"] for e in E_PRECOMMIT]
        lines.append(f"| {c['b']} | {c['k']} | {c['worst_finish']} | " + " | ".join(map(str, cells)) + " |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def dump_contrast(key: str, e: int, b: int, k: int, doc, report, flat) -> None:
    (SCEN / f"{key}.scenario.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (CONTR / f"{key}.report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (CONTR / f"{key}.flat.json").write_text(
        json.dumps({"e": e, "b": b, "k": k, **flat}, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    SCEN.mkdir(parents=True, exist_ok=True)
    CONTR.mkdir(parents=True, exist_ok=True)
    rows, reports = sweep()

    (OUT / "sweep.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    write_csv(rows, OUT / "sweep.csv")
    per_e = per_e_table(rows)
    pre = precommit_table(rows)
    (OUT / "per_e.json").write_text(json.dumps(per_e, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "precommit.json").write_text(json.dumps(pre, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(per_e, pre, OUT / "table.md")

    print(f"swept {len(rows)} scenarios")
    print(json.dumps({e: {"min_b": per_e[e]["min_bandwidth"],
                          "k_at_min_b": per_e[e]["k_at_min_b"],
                          "k2_b": per_e[e]["k2_feasible_b"],
                          "earliest": per_e[e]["earliest"]}
                      for e in map(str, E_TICKS)}, ensure_ascii=False, indent=2))
    print("precommit min_b:", pre["min_bandwidth"], "k:", pre["k_at_min_b"],
          "k2 works:", bool(pre["k2_works"]), "common pairs:", len(pre["all_common"]))


if __name__ == "__main__":
    main()
