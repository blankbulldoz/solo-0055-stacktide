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
3. 勾选「期限优先试算」并设置预算后执行试算，会在原计划之外比较备选放置方案，并在「方案比较」视图列出每个方案的完成刻度、入口占用刻度和入选结果。
4. 导出报告后可以用「复算报告」重新打开。程序校验内容标识并按原始场景和选项重新推导排程。

## 期限优先试算

默认规则仍是按最早开工挑选池。勾选期限优先后，请求在场景文档旁附加 `options`：

```json
{"mode": "deadline-first", "budget": 8}
```

- 候选包含原计划、两种全局放置规则，以及单步改放和两步联动改放的方案。预算按完整试算次数计，原计划也算一次；预算为 1 时只试算原计划并保留它。
- 先看全图任务能否成功且按期。达标的方案先选入口总占用刻度较少的，再比完工刻度；若达标方案都超期，取其中完工最早的；没有全图成功的方案则保留原计划。
- `trial` 记录 `compared`（已比较）、`listed`（本次列出）、`budget_exhausted` 与 `remaining`，并给出 `selected`、`reason` 和每个候选的指标，因此能看出预算用完时是否还有备选，还是本次列出的备选已比完。
- 同一输入与预算下候选顺序和选择固定，报告可复算。不附带 `options` 的请求继续使用最早开工规则，旧报告仍可复算。
- `examples/pressure.json` 用原样 `pressure` 验证按期；`examples/branch-merge.json` 展示单步最早结束的选池拖慢最终合流；`examples/linked-placement.json` 只在联动两次放置后达标；`examples/ingress-tie.json` 展示同为达标时入口占用决定选择。

## 输入和结果

- `pools` 中的 `cpu` 与 `memory` 定义容量，`rate` 定义单任务每刻度的工作量，`bandwidth` 定义每刻度的入口搬运量。`blackouts` 使用 `[开始, 结束)`。
- `steps` 中的 `work`、`cpu` 与 `memory` 定义任务耗时和资源。`pools` 为空时可使用任何能承载任务的池。`inputs` 中的 `source` 是上游任务 ID，`size` 是搬运量，0 表示仅等待上游成功。可选 `release`、`failures`、`retries` 与 `backoff` 刻画已知释放、失败和重试。所有时间和资源单位都是整数。
- `examples/merge-window.json` 展示成功重试与错过期限。`examples/pressure.json` 展示早开始池与提早结束池之间的差异。`examples/stalled.json` 展示重试耗尽、内存等待与下游阻塞。`examples/branch-merge.json`、`examples/linked-placement.json` 与 `examples/ingress-tie.json` 分别展示合流选池、联动改放与入口占用取舍。
- API 前缀为 `/stacktide/api/`。使用 `GET examples` 或 `GET examples/{id}` 浏览输入，使用 `POST schedule` 计算、`POST replay` 验证和 `POST compare` 对照。`POST schedule` 接受场景文档本身，或附加 `options` 的 `{...场景, "options": {"mode": "deadline-first", "budget": 8}}`。对照请求使用 `{"left": 报告, "right": 报告}`。响应包含中文错误定位或 JSON 结果。请求体上限 16 MiB。

## 构建与工作流核验

`python3 -m compileall -q stacktide examples` 编译本地源码。`python3 -m examples.walkthrough --help` 列出各个工作流。该入口短暂启动回环 HTTP 服务，输出真实请求的观察值，结束后关闭服务。例如 `python3 -m examples.walkthrough transfer` 查看入口预留表，`python3 -m examples.walkthrough trial` 查看期限优先试算的方案比较。自动化测试延后。
