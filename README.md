# 栈汐 · 计算排程试算台

在浏览器里判断一批有依赖的计算任务何时完成，查看每个工作池何时被计算、搬运和维护占用。技术栈为 Python 3.10+ 标准库、HTML、CSS 和原生 JavaScript。

## 启动

```bash
python3 -m stacktide --port 8755
```

打开 `http://127.0.0.1:8755/stacktide/`。服务监听回环地址，本机使用，无需安装第三方包或连接外部服务。场景和当前基准在打开的浏览器页面中保留。需要跨会话使用时导出 JSON 报告。

## 操作

1. 工作台打开后自动试算「分片合并与维护窗」。时间轴可点击尝试或搬运，查看所属任务、池候选和等待原因。资源占用视图提供两维用量与入口预留表。
2. 选择其他内置样例或修改 JSON，再执行试算。在「运行对照」固定当前运行作为基准，再试算另一份输入并生成对照。
3. 导出报告后可以用「复算报告」重新打开。程序校验内容标识并按原始场景重新推导排程。

## 输入和结果

- `pools` 中的 `cpu` 与 `memory` 定义容量，`rate` 定义单任务每刻度的工作量，`bandwidth` 定义每刻度的入口搬运量。`blackouts` 使用 `[开始, 结束)`。
- `steps` 中的 `work`、`cpu` 与 `memory` 定义任务耗时和资源。`pools` 为空时可使用任何能承载任务的池。`inputs` 中的 `source` 是上游任务 ID，`size` 是搬运量，0 表示仅等待上游成功。可选 `release`、`failures`、`retries` 与 `backoff` 刻画已知释放、失败和重试。所有时间和资源单位都是整数。
- `examples/merge-window.json` 展示成功重试与错过期限；其中 `pack` 第一次尝试按输入条件失败、零退避重试一次并换池成功，只依赖 `pack` 成功的零尺寸下游 `pack-tail` 在可用池做一个刻度的工作，用于核对择局提交边界与同刻交接。`examples/pressure.json` 展示早开始池与提早结束池之间的差异。`examples/stalled.json` 展示重试耗尽、内存等待与下游阻塞。
- API 前缀为 `/stacktide/api/`。使用 `GET examples` 或 `GET examples/{id}` 浏览输入，使用 `POST schedule` 计算、`POST replay` 验证和 `POST compare` 对照。对照请求使用 `{"left": 报告, "right": 报告}`。排查入口 `POST inspect` 使用 `{"report": 报告, "commit": 引擎提交次序, "step": 可选任务 id}`，先复算核验报告，再复原第 `commit` 次择局刚提交时的计算与入口占用（只应用已选中的放置），并以当时已发布的输入试算下一放置。响应包含中文错误定位或 JSON 结果。请求体上限 16 MiB。

## 报告边界与择局复原

试算在引擎内部先形成一份按**引擎提交次序**编号的已提交择局台账（每次 `reserve` 一条 `Commit`）：每条记录只包含唯一选中的放置（计算区间与该尝试自己的搬运）和当次全部候选摘要。报告（`stacktide/records/report.py`）是这份冻结结果的纯投影，因此排程用的临时日历索引在试算结束后即可丢弃；报告字段与 `report_id` 规则保持不变，重构前导出的旧报告仍可直接「复算报告」核验（回归夹具在 `tests/fixtures/old-reports/`）。

排查时用同一份台账按提交次序定位（不是模拟刻度或事件顺序）：`stacktide/engine/restore.py` 的 `restore_state/occupancy_at` 只回放前 `seq` 次已选中的放置，`trial_next_placement` 用复原后的日历与当时已发布的结果调用现有 `propose_placements` 试算下一次放置；落选候选始终只保留在 `steps[*].attempts[*].candidates` 里。HTTP 入口为 `POST /stacktide/api/inspect`。

## 构建与工作流核验

`python3 -m compileall -q stacktide examples tests` 编译本地源码。`python3 -m examples.walkthrough --help` 列出各个工作流。该入口短暂启动回环 HTTP 服务，输出真实请求的观察值，结束后关闭服务。例如 `python3 -m examples.walkthrough transfer` 查看入口预留表；`python3 -m examples.walkthrough boundary` 用 `merge-window` 与 `stalled` 场景带断言核对第一次 `pack` 提交后的两个候选池占用、重建索引得到的重试候选、刻度 34/37 的同刻结束与开工事件，以及未开工步骤的原始终态和直接阻塞原因。`python3 -m unittest discover -s tests` 运行报告身份、旧报告复算与择局边界回归。
