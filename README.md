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
4. 含冗余来源分组的任务可在「候选试算」页回答两类问题：这个任务最早什么时候能开工；给定最迟开工时刻，哪种择源能赶上且入口占用最少。试算受上限约束，已找到可复算方案、已证不可行与未判定组合分区显示。

## 输入和结果

- `pools` 中的 `cpu` 与 `memory` 定义容量，`rate` 定义单任务每刻度的工作量，`bandwidth` 定义每刻度的入口搬运量。`blackouts` 使用 `[开始, 结束)`。
- `steps` 中的 `work`、`cpu` 与 `memory` 定义任务耗时和资源。`pools` 为空时可使用任何能承载任务的池。`inputs` 中的 `source` 是上游任务 ID，`size` 是搬运量，0 表示仅等待上游成功。可选 `release`、`failures`、`retries` 与 `backoff` 刻画已知释放、失败和重试。所有时间和资源单位都是整数。
- 可选的 `groups` 声明冗余来源分组：每个分组给出 `id`、`need` 和 `sources`，任务凑齐每组 `need` 个不同的成功来源即可开工，`inputs` 中的必需输入仍然全部要到齐。同一任务内来源不能在必需输入和各分组间重复，所有引用共同参与无环校验；同一分组重复选同一来源不计两次。默认按最早成功的来源确定性择源，报告记录实际择源并可据此复算。
- `examples/merge-window.json` 展示成功重试与错过期限。`examples/pressure.json` 展示早开始池与提早结束池之间的差异。`examples/stalled.json` 展示重试耗尽、内存等待与下游阻塞。`examples/redundant-ingress.json` 展示两组分片争用同一入口时，最早开工路径与更省入口路径不同。`examples/group-shortage.json` 展示部分来源失败仍够数与终态成功来源不足。
- API 前缀为 `/stacktide/api/`。使用 `GET examples` 或 `GET examples/{id}` 浏览输入，使用 `POST schedule` 计算、`POST replay` 验证和 `POST compare` 对照。对照请求使用 `{"left": 报告, "right": 报告}`。`POST probe` 接收 `{"scenario", "target", "mode", "by", "cap"}`，`mode` 为 `earliest` 或 `latest`，后者需要整数 `by`，`cap` 限定 1 到 256 个试算（默认 64）。`POST plan` 接收 `{"scenario", "selections"}` 输出固定择源的完整报告。响应包含中文错误定位或 JSON 结果。请求体上限 16 MiB。

## 构建与工作流核验

`python3 -m compileall -q stacktide examples` 编译本地源码。`python3 -m examples.walkthrough --help` 列出各个工作流。该入口短暂启动回环 HTTP 服务，输出真实请求的观察值，结束后关闭服务。例如 `python3 -m examples.walkthrough transfer` 查看入口预留表。自动化测试延后。
