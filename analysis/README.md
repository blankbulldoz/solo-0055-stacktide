# analysis/ — merge-window 期限处置推演与诊断证据（r009）

本目录是针对 `examples/merge-window.json`（期限 29，原样例 b=4/e=18/k=2 实算
finish=34 超期）的参数域推演与交接诊断。所有数字均由 `stacktide` 引擎自身的
`calculate()` 产出，分析脚本只读取引擎结果或用引擎同款规则做闭式核对，
**没有改动 `stacktide/` 与 `examples/` 的任何源码或样例**。

## 一键复算

```bash
# 在仓库根目录（脚本也可从任意目录运行，路径按脚本位置解析）
python3 analysis/run_analysis.py     # 枚举 e∈14..18 × b∈4..12 × k∈0..8 = 405 格
python3 analysis/make_contrasts.py   # 精选场景报告、事件对照、竞争轮插桩、answers.json 与断言
python3 analysis/model_check.py       # 闭式机理模型与 405 格引擎结果逐格核对（应 405/405）
```

`make_contrasts.py` 末尾的断言锁定全部结论（最低带宽、k=2 不可保留、
C1/C2 对照刻度等），结论若与引擎行为漂移会以非零码退出。

## 先读哪份

- **`HANDOFF.md`** — 交接主文档：两种承诺的答案表、e=18 无解的限制链、
  窗口设置冲突、k=2 能否保留、以及“带宽只提前落地 / 延长退避反提早完工”
  的受控对照诊断与向 `pack` 开工的传播链。
- `out/answers.json` — 全部结论的机器可读汇总（含断言依据的数字）。
- `out/table.md` / `out/per_e.json` / `out/precommit.json` — 逐刻度与预承诺表。
- `out/sweep.csv` / `out/sweep.json` — 405 格完整扫描（CSV 可直接排序复核）。
- `out/model_check.json` — 闭式模型逐格核对结果。
- `contrasts/event_contrast.md` — 6 组对照的指标表、第 4 轮竞争序键与 19 个
  精选场景的逐任务等待/搬运/占用链（自动生成）。
- `contrasts/frontier_trace.json` — 对引擎候选择局循环的只读插桩记录
  （每轮提案、序键、中选者；插桩代码见 `frontier.py`）。
- `contrasts/pair_*.compare.json` — 用项目自带 `stacktide.views.comparison.compare_results`
  生成的同名任务两轮差异（报告均通过 `stacktide.records.replay.replay` 复算校验）。
- `scenarios/*.scenario.json` — 19 个可直接 POST 到 `/stacktide/api/schedule`
  或粘贴进工作台的场景；`contrasts/<slug>.report.json` 是对应完整报告。

## 参数口径

- `e`：birch 维护结束刻度，授权域 14..18，维护固定为 `[14,e)`；`e=14` 按任务
  约定表示取消维护。严格解析器要求黑窗 `end >= start+1`，故 `e=14` 的派生场景
  使用空 `blackouts`（语义等同 `[14,14)`）。
- `b`：birch 入口带宽，整数 4..12（只影响 merge 两条跨池入料在 birch 单通道上
  的搬运时长；本场景中 birch 入口的搬运只有 merge 的两条入边）。
- `k`：`calibrate` 重试退避，整数 0..8；其首次失败尝试固定占用 birch `[7,12)`，
  重试释放刻度 = 12 + k。
- 达标口径与产品一致：6 个任务全部成功发布且 `summary.finish <= deadline(29)`，
  即报告 `deadline_status == "met"`；半开区间端点可交接。
