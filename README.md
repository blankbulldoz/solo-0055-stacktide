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
- `examples/merge-window.json` 展示成功重试与错过期限。`examples/pressure.json` 展示早开始池与提早结束池之间的差异。`examples/stalled.json` 展示重试耗尽、内存等待与下游阻塞。
- API 前缀为 `/stacktide/api/`。使用 `GET examples` 或 `GET examples/{id}` 浏览输入，使用 `POST schedule` 计算、`POST replay` 验证和 `POST compare` 对照。对照请求使用 `{"left": 报告, "right": 报告}`。响应包含中文错误定位或 JSON 结果。请求体上限 16 MiB。

## 构建与工作流核验

`python3 -m compileall -q stacktide examples` 编译本地源码。`python3 -m examples.walkthrough --help` 列出各个工作流。该入口短暂启动回环 HTTP 服务，输出真实请求的观察值，结束后关闭服务。例如 `python3 -m examples.walkthrough transfer` 查看入口预留表。自动化测试延后。

## 交接推演：merge-window 期限（r009）

`analysis/` 留存了针对 `examples/merge-window.json`（期限 29，原样例 finish=34 超期）的参数域推演与诊断：枚举 birch 带宽 4..12、维护结束刻度 14..18（14 为取消维护）、calibrate 退避 0..8 共 405 个场景，给出逐刻度最低带宽与退避、预先承诺 `(b=6,k=6)`（覆盖 e=14..17，均 finish=29）、原退避 2 不可保留、e=18 最早仅 30 的占用限制链，以及“带宽只提前落地 vs 延长退避反提早完工”的受控事件对照。入口与结论见 `analysis/HANDOFF.md`，复算：

```bash
python3 analysis/run_analysis.py && python3 analysis/make_contrasts.py && python3 analysis/model_check.py
```
