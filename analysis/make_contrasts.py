#!/usr/bin/env python3
"""生成交接所需的精选可复算场景、完整报告、事件对照与答案 JSON。

前置：无（本脚本直接调用 run_analysis.sweep() 做全量枚举，并用引擎自身的
calculate/replay/compare_results 产出证据）。

运行：

    python3 analysis/make_contrasts.py

产物：
- analysis/scenarios/<slug>.scenario.json      可直接 POST 到 /stacktide/api/schedule 的场景
- analysis/contrasts/<slug>.report.json       引擎完整报告（含 report_id，可被 replay 复算）
- analysis/contrasts/frontier_trace.json      决定性竞争轮的提案/中选插桩记录
- analysis/contrasts/pair_*.compare.json     用项目自带 compare_results 生成的两轮差异
- analysis/contrasts/event_contrast.md        人工复核用事件/等待/占用对照
- analysis/out/answers.json                   全部结论的机器可读汇总 + 回归断言

断言失败会以非零码退出，防止结论与引擎行为漂移。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from stacktide.records.replay import replay  # noqa: E402
from stacktide.views.comparison import compare_results  # noqa: E402
from run_analysis import (  # noqa: E402
    CONTR, E_PRECOMMIT, E_TICKS, SCEN, OUT, make_doc, per_e_table,
    precommit_table, run, sweep,
)
from frontier import trace_case  # noqa: E402

# slug -> (e, b, k, 中文标题, 用途标签)
CASES = {
    "window_e14_b5_k0": (14, 5, 0, "e=14（取消维护）最低带宽方案，最小退避", "modeA-e14-minb"),
    "window_e14_b5_k1": (14, 5, 1, "e=14 最低带宽下另一可行退避 k=1", "modeA-e14-minb"),
    "commit_e14_b6_k6": (14, 6, 6, "预承诺 (b=6,k=6) 在 e=14 的表现", "precommit"),
    "window_e15_b6_k6": (15, 6, 6, "e=15 最低带宽方案 (b=6,k=6)", "modeA-e15-minb"),
    "window_e16_b6_k6": (16, 6, 6, "e=16 最低带宽方案 (b=6,k=6)", "modeA-e16-minb"),
    "window_e17_b6_k6": (17, 6, 6, "e=17 最低带宽 / 预承诺代表 (b=6,k=6)", "modeA-e17-minb;precommit-canonical"),
    "commit_e17_b6_k7": (17, 6, 7, "预承诺同带宽可用退避 k=7", "precommit-backoff"),
    "commit_e17_b6_k8": (17, 6, 8, "预承诺同带宽可用退避 k=8", "precommit-backoff"),
    "window_e18_best_b5_k7": (18, 5, 7, "e=18 全域最优之一：最早完工 30（仍超期 1）", "modeA-e18-best"),
    "window_e18_best_b5_k8": (18, 5, 8, "e=18 全域最优之一 k=8", "modeA-e18-best"),
    "original_e18_b4_k2": (18, 4, 2, "仓库原样例 merge-window（b=4,e=18,k=2）", "baseline-original"),
    "contrast_c1_bw_b4_k7": (18, 4, 7, "C1 对照下限：b=4 时落地跨过维护端，竞争翻转，finish=35", "C1-bandwidth-threshold"),
    "contrast_c1_bw_b12_k7": (18, 12, 7, "C1 对照上限：b=12 搬运大幅提前但 merge 仍被维护钉在 18", "C1-bandwidth-landing-only"),
    "contrast_c2_k2": (16, 8, 2, "C2 对照：原退避 k=2，同刻并列被秩规则判给 calibrate，finish=32", "C2-backoff-order-bad"),
    "contrast_c2_k4_edge": (16, 8, 4, "C2 阈值前一点 k=4：仍是 16/16 并列，finish=32", "C2-backoff-order-edge"),
    "contrast_c2_k5": (16, 8, 5, "C2 翻转点 k=5：cal 提案起点 17>merge 16，merge 先占，finish=28", "C2-backoff-order-good"),
    "contrast_c2_k8": (16, 8, 8, "C2 平台 k=8：最终区间与 k=5 相同，finish=28", "C2-backoff-order-plateau"),
    "trap_k2_e14_b12": (14, 12, 2, "k=2 陷阱：维护取消且带宽拉满仍 finish=30", "k2-impossible"),
    "trap_k2_e17_b6": (17, 6, 2, "k=2 陷阱：与预承诺同带宽 b=6，仅退避改回 2 即 finish=33", "k2-impossible"),
}

# 事件/报告对照对：(左 slug, 右 slug, 对照名, 结论要点)
PAIRS = [
    ("window_e18_best_b5_k7", "contrast_c1_bw_b12_k7",
     "C1 带宽只提前落地",
     "固定 e=18、k=7；b 5→12 使 merge 入料落地 18→14，但维护窗 [14,18) 把 merge 开工钉在 18，"
     "cal-retry→pack 整条下游不变，pack 开工均为 27、完工均为 30。"),
    ("contrast_c1_bw_b4_k7", "window_e18_best_b5_k7",
     "C1b 带宽越过维护端才改变排序",
     "同一 e/k 下 b=4 时 merge 落地 19、提案开工 19，与 cal 提案 19 并列并被秩规则判给 cal；"
     "b=5 时落地 18（=维护结束），merge 提案 18 严格更早而先占。说明带宽的首个有效约束是搬运落地，"
     "只有当落地越过维护端、改变竞争起点时才会传播。"),
    ("contrast_c2_k2", "contrast_c2_k5",
     "C2 延长退避反提早完工",
     "固定 e=16、b=8；k 2→5 使 cal 重试释放 14→17，其提案起点从被维护钉住的 16 变为释放下界 17；"
     "第 5 轮竞争中 merge 提案仍为 16，于是中选顺序由 calibrate 翻转为 merge。"
     "birch 上 cal(4cpu×5 刻度) 与 merge(5cpu×4 刻度) 因 4+5>8 不能重叠，"
     "顺序互换使 merge 结束 25→20：坏顺序下 merge 25 才发布，pack 经 moss 2 刻度搬运后 27 开工、[27,32) 完工；"
     "好顺序下 merge 20 发布，其发往 silt 的 10 单位搬运 [20,24) 落在 calibrate 零搬运边发布(25)之前，"
     "pack 改选 silt 快车道，25 开工、[25,28) 完工。"),
    ("contrast_c2_k4_edge", "contrast_c2_k5",
     "C2b 翻转阈值定位",
     "k=4 时 cal 释放 16 仍与维护端 e=16 重合，提案起点 16 与 merge 并列，秩规则仍判 cal；"
     "k=5（释放 17>e=16）是首个翻转点。"),
    ("trap_k2_e17_b6", "window_e17_b6_k6",
     "C3 原退避 2 与预承诺设置",
     "e=17、b=6 不变，k=2→6 把 finish 33→29；k=2 时 cal 重试被 [14,17) 钉在 17 并在并列中先占，"
     "merge 被挤到 [22,26)，pack 尾链延到 33。"),
    ("original_e18_b4_k2", "window_e17_b6_k6",
     "C4 原样例 vs 推荐承诺（三参数同改的端到端对照）",
     "原样 (18,4,2) finish=34 超期 5；推荐承诺 (17,6,6) finish=29 刚好达标。"
     "本对照含三个变量，机理拆分见 C1/C2 受控对照。"),
]


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def milestone_lines(slug: str, case: tuple, flat: dict) -> list[str]:
    e, b, k, title, _tag = case
    cr = flat["cal_retry"]
    m = flat["merge"]
    p = flat["pack"]
    window = "无维护窗（e=14 表示取消维护）" if e == 14 else f"birch 维护 [{14},{e})"
    lines = [f"### {slug} — {title}", "",
             f"参数 e={e}；{window}；b={b}，k={k}；"
             f"**finish={flat['finish']}（{flat['status']}，期限 {flat['deadline']}）**", ""]
    lines += ["| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |", "|---|---|---|",
              f"| gather | birch [0,4) 成功发布@4 | — |",
              f"| calibrate 首次失败 | birch [{flat['cal_fail']['start']},{flat['cal_fail']['end']}) "
              f"（{flat['cal_fail']['outcome']}），重试释放={flat['cal_fail']['end']}+{k}={12 + k} | — |"]
    if cr:
        waits = "；".join(f"{w['reason']} [{w['from']},{w['to']})={w['ticks']}" for w in cr["wait"]) or "无"
        lines.append(f"| calibrate 重试成功 | birch [{cr['start']},{cr['end']})，release={cr['release']} | {waits} |")
    mx = "；".join(f"{t['source']} {t['size']}量 [{t['start']},{t['end']})（ready {t['ready']}）"
                   for t in m["transfers"]) or "无"
    mw = "；".join(f"{w['reason']} [{w['from']},{w['to']})={w['ticks']}" for w in m["wait"]) or "无"
    lines.append(f"| merge | birch [{m['start']},{m['end']})，数据落地 data_ready={m['data_ready']} | {mw} |")
    lines.append(f"| merge 入料搬运 | {mx} | 目标池 birch 单通道，带宽 b={b} |")
    px = "；".join(f"{t['source']} {t['size']}量 [{t['start']},{t['end']})（ready {t['ready']}）"
                   for t in p["transfers"]) or "无（calibrate 为 0 搬运边，仅等成功）"
    pw = "；".join(f"{w['reason']} [{w['from']},{w['to']})={w['ticks']}" for w in p["wait"]) or "无"
    lines.append(f"| pack | {p['pool']} [{p['start']},{p['end']}) | {pw} |")
    lines.append(f"| pack 入料搬运 | {px} | 目标池 {p['pool']} 入口 |")
    lines.append("")
    return lines


def build_event_contrast(artifacts: dict, traces: dict, comparisons: list[dict]) -> None:
    md = ["# 关键场景事件对照（由 analysis/make_contrasts.py 自动生成）", "",
          "区间均为半开 `[start,end)`，单位刻度；全部数字来自 stacktide 引擎实算报告。",
          "复算：`python3 analysis/run_analysis.py && python3 analysis/make_contrasts.py`。", ""]
    for left, right, name, note in PAIRS:
        lf = artifacts[left]["flat"]
        rf = artifacts[right]["flat"]
        md += [f"## 对照 {name}", "", f"**机理**：{note}", "",
               "| 指标 | 左：" + left + " | 右：" + right + " | 差值(右-左) |",
               "|---|---|---|---|"]
        rows = [
            ("finish（末次结束）", lf["finish"], rf["finish"]),
            ("deadline_status", lf["status"], rf["status"]),
            ("calibrate 重试 [起,止)", f"[{lf['cal_retry']['start']},{lf['cal_retry']['end']})",
             f"[{rf['cal_retry']['start']},{rf['cal_retry']['end']})"),
            ("merge [起,止)", f"[{lf['merge']['start']},{lf['merge']['end']})",
             f"[{rf['merge']['start']},{rf['merge']['end']})"),
            ("merge 数据落地", lf["merge"]["data_ready"], rf["merge"]["data_ready"]),
            ("pack 池/[起,止)", f"{lf['pack']['pool']} [{lf['pack']['start']},{lf['pack']['end']})",
             f"{rf['pack']['pool']} [{rf['pack']['start']},{rf['pack']['end']})"),
            ("pack 开工", lf["pack"]["start"], rf["pack"]["start"]),
        ]
        for label, lv, rv in rows:
            delta = ""
            if isinstance(lv, int) and isinstance(rv, int):
                delta = f"{rv - lv:+d}"
            md.append(f"| {label} | {lv} | {rv} | {delta} |")
        for slug in (left, right):
            tr = traces.get(slug)
            if tr and tr.get("decisive"):
                d = tr["decisive"]
                md += ["", f"**{slug} 决定性竞争轮（第 {d['round_index']} 轮预留）**："
                       f"中选={d['winner']['step']} [{d['winner']['start']},{d['winner']['end']})。",
                       "",
                       "| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |",
                       "|---|---|---|---|---|"]
                for c in d["contestants"]:
                    bst = c["best"]
                    md.append(f"| {c['step']}#attempt{c['attempt']} | {c['release']} | "
                              f"[{bst['start']},{bst['end']}) | {bst['data_ready']} | "
                              f"`{c['scheduler_order_tuple']}` |")
                md.append("")
        cmp_path = f"pair_{left}__vs__{right}.compare.json"
        md.append(f"项目自带同名任务对照（compare_results）见 `analysis/contrasts/{cmp_path}`。")
        md.append("")
    md += ["---", "", "## 全部精选场景链", ""]
    for slug, case in CASES.items():
        md += milestone_lines(slug, case, artifacts[slug]["flat"])
    (CONTR / "event_contrast.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def main() -> int:
    for d in (OUT, SCEN, CONTR):
        d.mkdir(parents=True, exist_ok=True)

    rows, _reports = sweep()
    per_e = per_e_table(rows)
    pre = precommit_table(rows)

    artifacts: dict[str, dict] = {}
    traces: dict[str, dict] = {}
    for slug, (e, b, k, title, _tag) in CASES.items():
        doc, report, flat = run(e, b, k)
        # 用项目自己的复算入口校验报告身份与重算一致性。
        restored = replay(report)
        assert restored["report_id"] == report["report_id"], f"{slug} replay 失败"
        write_json(SCEN / f"{slug}.scenario.json", doc)
        write_json(CONTR / f"{slug}.report.json", report)
        write_json(CONTR / f"{slug}.chain.json", {"slug": slug, "title": title,
                                                  "e": e, "b": b, "k": k, "flat": flat})
        artifacts[slug] = {"doc": doc, "report": report, "flat": flat}
        tr = trace_case(e, b, k)
        traces[slug] = tr
    write_json(CONTR / "frontier_trace.json", traces)

    comparisons = []
    for left, right, name, note in PAIRS:
        cmp = compare_results(replay(artifacts[left]["report"]),
                              replay(artifacts[right]["report"]))
        cmp["pair"] = {"left_slug": left, "right_slug": right, "name": name, "note": note}
        comparisons.append(cmp)
        write_json(CONTR / f"pair_{left}__vs__{right}.compare.json", cmp)

    build_event_contrast(artifacts, traces, comparisons)

    # ---- 汇总答案 + 回归断言 -------------------------------------------------
    k2_rows = {}
    for e in E_TICKS:
        k2 = [r for r in rows if r["e"] == e and r["k"] == 2]
        best = min(k2, key=lambda r: (r["finish"], r["b"]))
        k2_rows[str(e)] = {"min_finish": best["finish"], "b": best["b"],
                           "all_finishes_by_b": {str(r["b"]): r["finish"] for r in sorted(k2, key=lambda r: r["b"])}}

    e18_earliest = per_e["18"]["earliest"]
    e18_best_settings = [{"b": r["b"], "k": r["k"], "finish": r["finish"]}
                         for r in rows if r["e"] == 18 and r["finish"] == e18_earliest["finish"]]
    answers = {
        "deadline": 29,
        "domains": {"e_maintenance_end": list(E_TICKS), "e_precommit_known_range": list(E_PRECOMMIT),
                    "birch_bandwidth": [4, 12], "calibrate_backoff": [0, 8]},
        "commit_A_confirmed_window": {
            e: {
                "min_bandwidth": per_e[e]["min_bandwidth"],
                "backoffs_at_min_bandwidth": per_e[e]["k_at_min_b"],
                "canonical_setting": (
                    None if per_e[e]["min_bandwidth"] is None
                    else {"e": int(e), "b": per_e[e]["min_bandwidth"],
                          "k": per_e[e]["k_at_min_b"][0],
                          "finish": next(x["finish"] for x in per_e[e]["min_bandwidth_settings"]
                                         if x["k"] == per_e[e]["k_at_min_b"][0])}),
                "feasible": per_e[e]["min_bandwidth"] is not None,
                "earliest_when_infeasible": None if per_e[e]["min_bandwidth"] is not None else {
                    "earliest_finish": e18_earliest["finish"],
                    "representative": {"e": 18, "b": e18_earliest["b"], "k": e18_earliest["k"]},
                    "all_earliest_settings": e18_best_settings},
            } for e in map(str, E_TICKS)
        },
        "commit_B_precommit": {
            "known_e_range": list(E_PRECOMMIT),
            "min_bandwidth": pre["min_bandwidth"],
            "backoffs_at_min_bandwidth": pre["k_at_min_b"],
            "canonical": {"b": pre["min_bandwidth"], "k": pre["k_at_min_b"][0]},
            "common_pair_count": len(pre["all_common"]),
            "common_pairs": [{"b": c["b"], "k": c["k"], "worst_finish": c["worst_finish"]}
                             for c in pre["all_common"]],
        },
        "original_backoff_k2": {"retainable_anywhere": any(
            r["status"] == "met" for r in rows if r["k"] == 2),
            "retainable_in_precommit": bool(pre["k2_works"]),
            "per_e_best": k2_rows},
        "diagnostic_contrasts": {
            "C1_bandwidth_landing_only": {
                "pair": ["window_e18_best_b5_k7", "contrast_c1_bw_b12_k7"],
                "left_finish": artifacts["window_e18_best_b5_k7"]["flat"]["finish"],
                "right_finish": artifacts["contrast_c1_bw_b12_k7"]["flat"]["finish"],
                "left_merge_data_ready": artifacts["window_e18_best_b5_k7"]["flat"]["merge"]["data_ready"],
                "right_merge_data_ready": artifacts["contrast_c1_bw_b12_k7"]["flat"]["merge"]["data_ready"],
                "left_pack_start": artifacts["window_e18_best_b5_k7"]["flat"]["pack"]["start"],
                "right_pack_start": artifacts["contrast_c1_bw_b12_k7"]["flat"]["pack"]["start"],
            },
            "C2_backoff_reorder": {
                "pair": ["contrast_c2_k2", "contrast_c2_k5"],
                "left_finish": artifacts["contrast_c2_k2"]["flat"]["finish"],
                "right_finish": artifacts["contrast_c2_k5"]["flat"]["finish"],
                "left_cal_retry": artifacts["contrast_c2_k2"]["flat"]["cal_retry"],
                "right_cal_retry": artifacts["contrast_c2_k5"]["flat"]["cal_retry"],
                "left_merge": {k: artifacts["contrast_c2_k2"]["flat"]["merge"][k]
                               for k in ("start", "end", "data_ready")},
                "right_merge": {k: artifacts["contrast_c2_k5"]["flat"]["merge"][k]
                                 for k in ("start", "end", "data_ready")},
                "left_pack_start": artifacts["contrast_c2_k2"]["flat"]["pack"]["start"],
                "right_pack_start": artifacts["contrast_c2_k5"]["flat"]["pack"]["start"],
            },
        },
        "artifacts": {
            "sweep_csv": "analysis/out/sweep.csv",
            "sweep_json": "analysis/out/sweep.json",
            "tables": "analysis/out/table.md",
            "event_contrast": "analysis/contrasts/event_contrast.md",
            "frontier_trace": "analysis/contrasts/frontier_trace.json",
        },
    }
    write_json(OUT / "answers.json", answers)

    # ---- 回归断言（与全量枚举结果互相锁定） ----------------------------------
    A = answers["commit_A_confirmed_window"]
    assert A["14"]["min_bandwidth"] == 5 and A["14"]["backoffs_at_min_bandwidth"] == [0, 1]
    for e in ("15", "16", "17"):
        assert A[e]["min_bandwidth"] == 6 and A[e]["backoffs_at_min_bandwidth"] == [6, 7, 8], e
    assert A["18"]["feasible"] is False
    assert A["18"]["earliest_when_infeasible"]["earliest_finish"] == 30
    assert len(e18_best_settings) == 16
    B = answers["commit_B_precommit"]
    assert B["min_bandwidth"] == 6 and B["backoffs_at_min_bandwidth"] == [6, 7, 8]
    assert B["common_pair_count"] == 21
    assert answers["original_backoff_k2"]["retainable_anywhere"] is False
    assert answers["original_backoff_k2"]["retainable_in_precommit"] is False
    c1 = answers["diagnostic_contrasts"]["C1_bandwidth_landing_only"]
    assert (c1["left_finish"], c1["right_finish"]) == (30, 30)
    assert (c1["left_merge_data_ready"], c1["right_merge_data_ready"]) == (18, 14)
    assert c1["left_pack_start"] == c1["right_pack_start"] == 27
    c2 = answers["diagnostic_contrasts"]["C2_backoff_reorder"]
    assert (c2["left_finish"], c2["right_finish"]) == (32, 28)
    assert c2["left_pack_start"] == 27 and c2["right_pack_start"] == 25
    print("make_contrasts OK：", len(CASES), "个精选场景，", len(PAIRS), "组对照；")
    print("answers -> analysis/out/answers.json；事件对照 -> analysis/contrasts/event_contrast.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
