# 栈汐 · 计算排程试算台

在浏览器里判断一批有依赖的计算任务何时完成，查看每个工作池何时被计算、搬运和维护占用。技术栈为 Python 3.10+ 标准库、HTML、CSS 和原生 JavaScript。

## 启动

```bash
python3 -m stacktide --port 8755
```

打开 `http://127.0.0.1:8755/stacktide/`。服务监听回环地址，本机使用，无需安装第三方包或连接外部服务。场景和当前基准在打开的浏览器页面中保留。需要跨会话使用时导出 JSON 报告。

## 操作

1. 工作台打开后自动试算「分片合并与维护窗」。时间轴可点击尝试或搬运，查看所属任务、池候选和等待原因。资源占用视图提供两维用量与入口预留表。
2. 选择其他内置样例或修改 JSON，再执行试算。在「运行对照」固定当前运行作为基准，再试算另一份输入并生成对照。对照提供两种模式：「按任务 ID」沿用同名匹配，直接给出增删与变化；「按计算图」面向批量改名、支路插步——先在候选中确认几对任务，再按计算规格、依赖方向与输入量传播出其余一对一关系，多个合理对应会保留为候选；确认对即使规格、依赖或尝试结果变化也保留，并分别展示规格、依赖、排程变化；同一任务被确认到两个对象会明确报冲突。
3. 导出报告后可以用「复算报告」重新打开。程序校验内容标识并按原始场景重新推导排程。

## 输入和结果

- `pools` 中的 `cpu` 与 `memory` 定义容量，`rate` 定义单任务每刻度的工作量，`bandwidth` 定义每刻度的入口搬运量。`blackouts` 使用 `[开始, 结束)`。
- `steps` 中的 `work`、`cpu` 与 `memory` 定义任务耗时和资源。`pools` 为空时可使用任何能承载任务的池。`inputs` 中的 `source` 是上游任务 ID，`size` 是搬运量，0 表示仅等待上游成功。可选 `release`、`failures`、`retries` 与 `backoff` 刻画已知释放、失败和重试。所有时间和资源单位都是整数。
- `examples/merge-window.json` 展示成功重试与错过期限。`examples/pressure.json` 展示早开始池与提早结束池之间的差异。`examples/stalled.json` 展示重试耗尽、内存等待与下游阻塞。
- API 前缀为 `/stacktide/api/`。使用 `GET examples` 或 `GET examples/{id}` 浏览输入，使用 `POST schedule` 计算、`POST replay` 验证和 `POST compare` 对照。对照请求使用 `{"left": 报告, "right": 报告}`，保持按同名 ID 的原行为；`POST compare` 也接受可选 `"mode": "graph"` 与 `confirmations` 直接走计算图对应。计算图对应专用入口为 `POST match`（别名 `POST graph-compare`），请求为 `{"left": 报告, "right": 报告, "confirmations": [{"left": 基准任务, "right": 当前任务}, ...]}`，返回已确认/推断对应、待确认候选、冲突、新增与移除及每对的规格/依赖/排程变化。响应包含中文错误定位或 JSON 结果。请求体上限 16 MiB。

## 构建与工作流核验

`python3 -m compileall -q stacktide examples` 编译本地源码。`python3 -m examples.walkthrough --help` 列出各个工作流。该入口短暂启动回环 HTTP 服务，输出真实请求的观察值，结束后关闭服务。例如 `python3 -m examples.walkthrough transfer` 查看入口预留表，`python3 -m examples.walkthrough graph-match` 用同规格双支路验证插步后仍认出已确认支路与插点两侧旧任务、完全对称时候选不收敛、确认冲突可见，同时输出老 ID 对照结果。图对应验收测试在 `tests/test_graph_match.py`，运行 `python3 -m unittest discover -s tests -v`。自动化测试套件其余部分延后。
