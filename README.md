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
- `inputs` 中可选 `key` 声明物料内容键。同一批计算分两轮先后进行时，第二轮可复用第一轮已搬到目标池的物料：内容键和大小都相符且副本在预算内驻留的输入边省去入口搬运，但仍等待本轮上游成功。任务允许重新命名，复用只认内容键与大小。
- `examples/merge-window.json` 展示成功重试与错过期限。`examples/pressure.json` 展示早开始池与提早结束池之间的差异。`examples/stalled.json` 展示重试耗尽、内存等待与下游阻塞。`examples/reuse-rounds.json` 是两轮复用样例：驻留预算只够留一份副本，留下较大的物料与留下被多个任务消费的物料给出不同结果。
- API 前缀为 `/stacktide/api/`。使用 `GET examples` 或 `GET examples/{id}` 浏览输入，使用 `POST schedule` 计算、`POST replay` 验证和 `POST compare` 对照。对照请求使用 `{"left": 报告, "right": 报告}`。响应包含中文错误定位或 JSON 结果。请求体上限 16 MiB。
- `POST plan` 制定第二轮复用计划，请求为 `{"previous": 上一轮报告, "scenario": 第二轮场景, "budgets": {"池": 字节}}`。上一轮报告先按复算核验；`budgets` 按池单独给定驻留预算，同一物料在同一池只计一次。响应给出预算内实际选择的驻留物料、每个池的命中与搬运原因、相对全冷启动少占的入口刻度与完工时间，以及试算覆盖范围。组合空间不超过 128 时逐一精确比较，选择标准为按期优先、再尽早完工；更大的输入有界试算（上限 256 次评估的逐步增益），不保证穷尽。

## 构建与工作流核验

`python3 -m compileall -q stacktide examples` 编译本地源码。`python3 -m examples.walkthrough --help` 列出各个工作流。该入口短暂启动回环 HTTP 服务，输出真实请求的观察值，结束后关闭服务。例如 `python3 -m examples.walkthrough transfer` 查看入口预留表，`python3 -m examples.walkthrough reuse` 查看两轮复用计划：第一轮报告经复算核验后，在只够留一份副本的预算下比较驻留选择。自动化测试延后。
