# merge-window 期限处置与诊断交接（任务 r009）

> 场景：`examples/merge-window.json`「分片合并与维护窗」，期限 **29**。
> 原样例设置 birch 带宽 `b=4`、birch 维护 `[14,18)`（结束刻度 `e=18`）、
> `calibrate` 退避 `k=2`，引擎实算 **finish=34、`deadline_status=missed`**
> （超期 5；6 个任务最终都成功，是排程时间不够，不是失败耗尽）。
>
> 本次只被授权改动三个整数参数：`b∈[4,12]`、`e∈[14,18]`（`e=14` 取消维护）、
> `k∈[0,8]`；其余场景与排程策略 `earliest-start/1` 一律照旧。
> 全部结论由 `stacktide` 引擎实算 405 个组合得到，并用闭式模型逐格核对
> （405/405 一致，见 `out/model_check.json`）。复算方法见文末。

## 一、结论速览

### 承诺方式 A：维护结束刻度 e 已确认，按当天窗口选设置

| 确认的 e | 能达标的最低带宽 b_min | 该 b 下可行的退避 k | 规范推荐设置（均 finish=29，踩线达标） | 该窗口全域最优完工（不限 b） |
|---|---|---|---|---|
| **14**（维护取消） | **5** | **0、1** | `(b=5, k=0)`（`k=1` 等价） | 26（`b=12,k=3/4/5/6`） |
| **15** | **6** | **6、7、8** | `(b=6, k=6)`（`k=7/8` 等价） | 27（`b≥8,k=4/5/6/7`） |
| **16** | **6** | **6、7、8** | `(b=6, k=6)`（`k=7/8` 等价） | 28（`b≥8,k=5/6/7/8`） |
| **17** | **6** | **6、7、8** | `(b=6, k=6)`（`k=7/8` 等价） | 29（授权域内无更早） |
| **18** | **域内不存在达标设置** | — | 无；尽力设置 `(b=5,k=7)` → **最早完工 30**（仍超期 1） | 30（`b∈5..12, k∈{7,8}` 共 16 格） |

完整可行对清单见 `out/per_e.json` 与 `out/table.md`；405 格明细见 `out/sweep.csv`。

### 承诺方式 B：b、k 必须预先定死，只知道维护在 14..17 收尾

- **可以提前承诺全范围达标**：最低带宽 **b_min = 6**；在 b=6 下可用退避
  **k ∈ {6, 7, 8}**（三者在 e=14..17 产生完全相同的最终区间，推荐取最小的
  **`(b=6, k=6)`**）。四个窗口的 finish 全部恰为 **29**。
- 全范围达标组合共 **21 对**：`b ∈ {6..12}` × `k ∈ {6,7,8}`，最坏 finish=29
  （见 `out/precommit.json`）。即承诺方案**全部踩期限线、没有余量**。
- **原退避 k=2 不能保留**：整个授权域 405 格中没有任何一格 `k=2` 达标；
  对每个 e，`k=2` 时 finish 与 b 完全无关——e=14→30、e=15→31、e=16→32、
  e=17→33、e=18→34，带宽拉到 12 也一样（`out/answers.json` 的
  `original_backoff_k2`；证据场景 `trap_k2_e14_b12`、`trap_k2_e17_b6`、
  `original_e18_b4_k2`）。
- 若把不确定性扩大到 e=18，**不存在**任何全范围达标的 `(b,k)`，因为 e=18
  全域最早只能到 30。

### 窗口设置为何不能直接互相承诺

逐窗“最低带宽方案”分属两种互不相容的排程原型：

1. **e=14 的最便宜方案 `(b=5,k=0/1)` 是“早重试先占”原型**：维护取消后
   calibrate 重试在 `[12,17)`/`[13,18)` 就跑完，赶在 merge 入料落地（@18）前
   让出 birch。把它用到 e=15/16/17，finish 分别是 31/32/33（`sweep.csv`
   中 `e=15,b=5,k=0/1` 等行），全部超期。
2. **e=15/16/17 的最低带宽方案 `(b=6,k=6/7/8)` 是“让 merge 先占”原型**：
   它对 e=14 同样给出 29（`commit_e14_b6_k6` 报告与 e=15..17 推荐报告的最终
   区间逐格相同）。因此全局交集非空，预承诺成立；但 e=14 的 **b=5** 省钱
   方案无法兼顾另外三个窗口，而所有窗口都无法兼顾 **k=2**。

---

## 二、方式 A 各刻度的排程证据

公共前段在所有 405 个变体中不变（参数只影响 e≥14 的 birch 尾段与 merge
入料）：

| 活动 | 区间/刻度 | 说明 |
|---|---|---|
| gather（birch，work12/rate3=4） | `[0,4)` 成功，发布@4 | cpu5/mem6，birch 容量 8/24 |
| parcel-east（moss，14/2=7） | 搬运 gather→moss 10 量，moss bw5 → 2 刻度 `[4,6)`；计算 `[6,13)` | 发布@13 |
| parcel-west（silt，16/4=4） | 搬运 9 量，silt bw3 → 3 刻度 `[4,7)`；计算 `[7,11)` | 发布@11 |
| calibrate 首次尝试（birch，15/3=5） | release=7 → `[7,12)`；已知失败（failures=1），占用照算 | 结果 outcome=retry；重试释放 = 12+k |

第 4 轮预留（0 基轮次，见 `contrasts/frontier_trace.json`）起，**calibrate
重试#2 与 merge 第一次同场竞争 birch**——这是全部差异的发源地（机理见第四节）。

### e=14：取消维护，最低 `(b=5,k=0)` → 29

- merge 两条入料在 birch 单通道串行：west 24 量 / b5 → 5 刻度 `[11,16)`；
  east 8 量 / b5 → 2 刻度，被通道挤到 `[16,18)`；数据落地 `L=18`。
- cal#2 释放@12，提案 `[12,17)`，第 4 轮序键起点 12 < merge 提案 18，
  **cal 先占**并于 17 成功；merge 第 5 轮重提时 cal 段 `[12,17)` 已在其
  落地@18 之前结束（半开端点可交接），故 merge 仍为 `[18,22)`。
- pack：merge@22 发布；merge→moss 10 量搬运 2 刻度 `[22,24)`；cal 零搬运
  边发布@17 不构成更晚门槛；moss 候选 `[24,29)`（5 刻度）早于 silt 候选
  `[26,29)`（搬运 4 刻度 + 计算 3），选 **moss `[24,29)`**，finish=29。
- `k=1` 时 cal#2 为 `[13,18)`（@18 恰好与 merge 开工端点相接），其余完全
  相同，同为 29。报告：`contrasts/window_e14_b5_k0.report.json`、
  `window_e14_b5_k1.report.json`；事件链见 `event_contrast.md` 末节。

### e=15 / 16 / 17：最低 `(b=6,k=6)` → 29，且四个 e 的最终排程相同

以 e=17 为代表（e=14/15/16 同构，维护端都早于或等于关键刻度 17）：

- b=6 时 merge 入料：west `ceil(24/6)=4` → `[11,15)`；east
  `ceil(8/6)=2` 被串行到 `[15,17)`；`L=17`。
- 第 4 轮：merge 提案 `[17,21)`（e=17 的维护 `[14,17)` 恰在起点结束）；
  cal#2 释放 `12+6=18`，提案 `[18,23)`。序键首项 17 < 18，**merge 先占**
  `[17,21)`。
- cal#2 第 5 轮重提：merge 的 cpu 占用（5）与 cal（4）合计 9 > birch cpu=8，
  容量约束把它从释放@18 推到 merge 结束@21 → **cal `[21,26)`**，等待链记录
  `cpu [18,21)=3`（`window_e17_b6_k6.report.json` 中
  `steps.calibrate.attempts[1].wait`）。
- pack 同时等 merge（@21）与 calibrate 的 **size=0 边**（@26 才发布）：
  merge→silt 10 量（silt bw3 → 4 刻度）搬运 `[21,25)`，但数据就绪门槛被
  cal@26 抬到 26；silt 计算 9/4 上取整=3 → **pack silt `[26,29)`**；
  moss 候选为 `[26,31)`，同起点按结束刻度选 silt。finish=29。
- `k=7/8` 只改变 cal 等待记录的起算点（释放 19/20），容量推送后最终区间
  仍是 `[21,26)`，故结果相同。四套报告（`commit_e14_b6_k6`、
  `window_e15_b6_k6`、`window_e16_b6_k6`、`window_e17_b6_k6`）的
  `lanes` 计算区间与事件序列一致。

### e=18：授权域无解；最早完工 30 的限制链

对 e=18 的全部 9×9=81 个 `(b,k)` 枚举（其中 b 域 9 × k 域 9），没有一格
finish≤29；最优 30 出现在 **b∈{5..12} 且 k∈{7,8}**（16 格），规范代表
`(b=5,k=7)`（报告 `window_e18_best_b5_k7.report.json`）。其限制链为：

1. **birch 是 gather、calibrate、merge 三个任务的唯一池**（`pools` 白名单），
   且 birch 只有 cpu=8、内存 24；cal#2 要 cpu4/mem12，merge 要 cpu5/mem9，
   **cpu 合计 9>8 不能并行**（内存合计 21≤24，内存维从不绑定）——18 之后
   这两段共 5+4=9 刻度必须串行。
2. 维护 `[14,18)` 是硬禁止区间：非抢占尝试无法在窗内安放，任何在 18 前释放
   的 cal#2 都会被 `open_interval` 跳到 18（证据：原样例 cal 等待
   `maintenance [14,18)=4`）。
3. 要拿到对期限有利的顺序（4 刻度的 merge 先、5 刻度的 cal 后），第 4 轮
   必须满足 merge 提案起点严格早于 cal：`M*=max(L(b),18)`、
   `C*=max(12+k,18)`。故需要 `L(b)≤18`（**b≥5**：b=4 时 L=19）且
   `12+k≥19`（**k≥7**）。此域内 merge 被维护钉在 **`[18,22)`** 先占，
   cal#2 被 cpu 容量推到 **`[22,27)`**（等待记录 `cpu [19,22)=3`）。
4. pack 的 calibrate 边搬运量为 0 但**仍要求上游成功**，pack 开工被 cal 发布
   @27 卡住；merge→silt 搬运 `[22,26)` 已提前落地。pack 两候选：
   silt `[27,30)`（3 刻度，silt 自身维护 `[19,23)` 已过）、
   moss `[27,32)`（5 刻度）→ 选 silt，**finish=30**。
5. 与 e=17 的达标链相比，e=18 把维护端后移 1，整条尾链 `merge[17,21) →
   cal[21,26) → pack[26,29)` 整体平移 +1 成 `[18,22) → [22,27) →
   [27,30)`，这正是差的那 1 刻度。若顺序反过来（k≤6 时 cal 与 merge 在 18
   并列并被秩规则判给 cal；或 b=4/k=7 在 19 并列败诉），结果更差：
   finish=34（多数 k）、35（`(b=4,k=7)` 的并列秩败诉）、31（`(b=4,k=8)`）。

等待/占用复核入口：上述报告的 `steps.calibrate.attempts[1].wait`、
`steps.merge.attempts[0].wait`、`steps.pack.attempts[0].wait`，以及
`lanes` 中 `birch.compute`（`[14,18)` 黑窗 + 三段计算）、
`birch.ingress`（merge 两条搬运）、`silt.compute`/`silt.ingress`。

---

## 三、方式 B 预承诺：推荐固化 `(b=6, k=6)`

- 枚举固定 `(b,k)` 对 e=14..17 四个刻度全部达标的交集：**21 对**
  （`b=6..12` 且 `k=6..8`），最低带宽 **6**，该带宽下退避 **6/7/8**。
- 推荐 **b=6、k=6**：它是最低带宽与最小可行退避的交点，且对四个 e 的实算
  排程完全相同（cal 释放@18 晚于最大维护端 17，维护窗在该原型中不再绑定；
  真正绑定 merge 起点的是 b=6 的入料落地@17，对 e=17 恰好等于维护端）。
- 值班含义：**当天若拿不到维护结束的确认刻度，就把 birch 带宽设 6、
  calibrate 退避设 6**，无论维护 14/15/16/17 收尾，报告均为
  finish=29 `met`。代价是零余量：任何超出授权域的扰动（例如 e 实际为 18、
  或另有任务/占用变化）都会破线；e=18 时同设置实算 finish=34（顺序在 18
  并列败诉，见 `window_e18` 对比），所以“只知道 14..17”这个信息边界必须
  在交接中保留。
- 若当天已确认 e，则不必使用预承诺的保守组合：e=14 可降到 b=5（k=0/1），
  e=15..17 的最低带宽仍是 b=6 但退避同样取 6/7/8。

### 原退避 2 的核查结论

**不能保留。** 三层证据：

1. 全量扫描：k=2 的 45 格（e 5 × b 9）`deadline_status` 无一为 `met`；
   `make_contrasts.py` 的断言 `retainable_anywhere is False` 已锁定。
2. 机理：k=2 使 cal#2 重试释放=14——正好落在 birch 维护起点（e≥15）或
   取消日的 14 点（e=14）。该释放点把第 4 轮竞争带入“cal 提案与 merge
   提案同起点、秩规则判 cal 先占”或“cal 更早先占”的坏顺序；cal 的 5 刻度
   段占据 birch 尾段后，merge 的 4 刻度被 cpu 容量串行后移，pack 最快尾链
   （silt：merge 后 4 刻度搬运 + 3 刻度计算；moss：2+5）最终落在
   `e+16` 之类的固定刻度：e=14→30、e=15→31、e=16→32、e=17→33、
   e=18→34。因为瓶颈在计算串行顺序而非入料搬运，**b 从 4 加到 12 对 k=2
   完全无效**（`answers.json.original_backoff_k2.per_e_best` 中每个 e 的
   9 个 b  finish 全等）。
3. 对照证据：`pair_trap_k2_e17_b6__vs__window_e17_b6_k6.compare.json`
   显示同 e=17、同 b=6，仅 k 2→6，finish 33→29，calibrate/merge/pack
   三个同名任务签名全部 `changed`；`trap_k2_e14_b12` 证明维护取消且带宽
   拉满仍只有 30。

---

## 四、诊断：为什么“入口提速有时只提前落地”，“延长退避有时却提早完工”

两种现象来自**同一个调度器结构**，但第一个被改变的有效约束不同。调度循环
（`stacktide/engine/scheduler.py:13-45`）每一轮对所有就绪任务用
`propose_placements` 求各自最优放置（`candidates.py:9-15`，放置内依次经过
上游发布、搬运落地 `landing`、`open_interval` 的维护/容量禁止段），
再按全局序键

```python
(order = (choice.start, -bound['rank'][key], choice.end, key))   # scheduler.py:34
```

选一个中选者**立即预留未来区间**（`state.py:18-39`）；失败尝试也占满计算
区间，重试释放=`失败段结束 + backoff`。本场景的关键前沿在第 4 轮：
`calibrate#2`（rank=8：5 刻度自身 + pack 最短 3）与 `merge`（rank=7：
4 + 3）竞争唯一的 birch 尾段。**起点相等时秩规则偏向 calibrate**；而
birch cpu 维使两段不能重叠，落选者下一轮被 `forbidden_spans` 生成的
cpu 段推到胜者结束（`capacity.py:19-40`）。`model_check.py` 把这条链路
写成闭式预测，对全部 405 格的 finish、cal/merge 区间、data_ready、
pack 选池与开工**逐格命中**，说明该解释覆盖整个参数域而非个别例子。

### 对照 C1（区分“带宽原因”）：`(e=18,k=7)` 固定，b=5 vs b=12

产物：`contrasts/pair_window_e18_best_b5_k7__vs__contrast_c1_bw_b12_k7.compare.json`
与 `event_contrast.md` 的 C1 节、`frontier_trace.json`。

| 量 | b=5（左） | b=12（右） |
|---|---|---|
| merge 入料搬运 | west `[11,16)`、east `[16,18)` | west `[11,13)`、east `[13,14)` |
| merge 数据落地 L | **18** | **14**（提前 4） |
| 第 4 轮 merge 提案 | `[18,22)`（维护 `[14,18)` 把起点从 18 维持；b=12 候选 `[14,18)` 整段被黑窗覆盖，`open_interval` 跳到 18） | `[18,22)`（同上） |
| 第 4 轮序键 | merge `[18,-7,22,'merge']`；cal `[19,-8,24,'calibrate']` | **完全相同**（仅 merge 的 data_ready 18→14） |
| 中选/后续 | merge 先占 `[18,22)` → cal 被 cpu 推到 `[22,27)` → pack silt `[27,30)` | **逐区间相同** |
| finish / 项目对照 | 30 missed | 30 missed；`compare_results`：6 个任务全部 `unchanged`、`finish_delta=0` |

- **首先变化的有效约束**：`transfers.stage_inputs`（`transfers.py:6-22`）
  中 birch 单通道上两条入料的串行时长与 `Placement.data_ready`——即运输
  约束的“落地刻度”。
- **为什么传不到 pack**：在该参数点，merge 计算开工的首个绑定门槛不是
  运输落地，而是**未被参数改变的维护窗 `[14,18)`**（`capacity.py:20` 的
  maintenance span）；L 从 18 降到 14 仍被黑窗吸收，第 4 轮序键与中选
  不变，birch 尾段串行顺序不变，cal 发布@27 与 pack 开工@27 都不动。
  这就是“入口提速只提前落地”。
- **带宽何时才传播（C1b 反例）**：同 e/k 下把 b 降到 4，L=19 越过维护端，
  merge 提案变成 `[19,23)`，与 cal 提案 `[19,24)` 起点并列，秩规则判 cal
  先占 → 坏顺序 → finish 35、pack 变成 moss `[30,35)`
  （`pair_contrast_c1_bw_b4_k7__vs__window_e18_best_b5_k7.compare.json`）。
  所以带宽旋钮的作用边界是：**只有当搬运落地移动到足以改变竞争提案起点
  （越过维护端/容量段）时，提速才会经序键→预留顺序向下游传播**。

### 对照 C2（区分“退避原因”）：`(e=16,b=8)` 固定，k=2 vs k=5（阈值 k=4→5）

产物：`pair_contrast_c2_k2__vs__contrast_c2_k5.compare.json`、
`pair_contrast_c2_k4_edge__vs__contrast_c2_k5.compare.json`、
`event_contrast.md` C2/C2b 节与 `frontier_trace.json`。

| 量 | k=2（原退避，坏顺序） | k=4（阈值前，仍坏） | k=5（首个翻转点，好顺序） | k=8（平台） |
|---|---|---|---|---|
| cal#2 释放 `12+k` | 14 | 16 | **17** | 20 |
| 第 4 轮 cal 提案 | 维护 `[14,16)` 跳到 **`[16,21)`**，序键 `[16,-8,21]` | `[16,21)`（释放=e，边界） | 释放下界生效 **`[17,22)`**，序键 `[17,-8,22]` | `[20,25)`（第 4 轮提案；终段见下） |
| 第 4 轮 merge 提案 | `[16,20)`（L=15 被维护跳到 16），序键 `[16,-7,20]` | 同左 | `[16,20)` | `[16,20)` |
| 第 4 轮中选 | **cal**（同起点，秩 -8<-7） | **cal** | **merge**（16<17） | **merge** |
| merge 最终 | 第 5 轮被 cal cpu 段推到 `[21,25)`（等待 maint 1 + cpu 5） | 同 k=2 | **`[16,20)`**（仅维护等待 1） | `[16,20)` |
| cal#2 最终 | `[16,21)` 成功@21（释放=维护端，无附加等待） | `[16,21)` | 被 merge cpu 段推到 **`[20,25)`**（cpu 等待 `[17,20)=3`） | `[20,25)`（释放@20 与 merge 结束端点相接，无等待） |
| pack 候选/选择 | moss `[27,32)`（搬运[25,27]，start27）；silt `[29,32)` → **moss** | 同 k=2 | moss `[25,30)`；silt `[25,28)` → 同起点选 **silt `[25,28)`** | 同 k=5 |
| finish | **32 missed** | 32 | **28 met（−4）** | 28 |

传播链（逐跳对应报告中的 wait/候选记录）：

1. **首先变化的有效约束是重试释放下界**（`state.py:39` 的
   `row.end + step.backoff` → 下一轮 `waiting[calibrate]` →
   `candidates.py:14` 的 `max(release, landing)`）：k 从 2 增到 5 时，
   释放 14→17，越过维护端 e=16，cal 提案的首个绑定段由 maintenance 切换为
   release，C* 16→17。
2. 于是 `scheduler.py:34` 序键首项的**起点相等关系被打破**：k≤4 时
   C*=M*=16，秩 tiebreak（cal rank 8 优先于 merge rank 7）让 cal 先预留；
   k=5 时 M*=16 < C*=17，merge 凭更早起点直接中选。**中选顺序翻转**是
   第二个、也是真正改变占用的事件。
3. **随后变化的资源有效约束是 birch 的 cpu 维容量**：落选者在下一轮重提时，
   `capacity.forbidden_spans` 把胜者 `[start,end)` 生成 cpu-full 段
   （4+5>8；内存 12+9≤24 不触发），`open_interval` 把落选者推到胜者结束。
   顺序互换使 merge 发布刻度 **25→20**（cal 反而 21→25，但两段总跨度不变，
   改变的是“谁的结束更早、谁的下游搬运能藏进另一条等待”）。
4. **传到 pack 开工**：pack 的两条边中，merge 带 10 量搬运（到 moss 2 刻度/
   到 silt 4 刻度），calibrate 是 size=0 边但把 cal 发布刻度纳入
   `data_ready`（`transfers.py:21` 的 `landed=max(landed,arrival)` 对零
   尺寸源仍取 `arrival=ready`）。坏顺序下 merge@25 才发布，pack 的 merge
   搬运必须串行在发布之后，moss 候选 start=27、silt start=29；好顺序下
   merge@20，其 silt 搬运 `[20,24)` 在 cal@25 的零边门槛之前落地，
   两个池候选 start 都变成 25，`Placement.order_key` 再按 end 选了更快的
   silt（3 刻度 vs moss 5），**pack.start 27→25、finish 32→28**。

- 这解释了“延长退避有时提早完工”：退避本身不缩短任何工作，它通过移动
  重试释放改变贪心调度在共享 birch 上的**预留顺序**，把 4 刻度的 merge
  排到 5 刻度 cal 之前，并让 merge→pack 的搬运藏入 calibrate 零边等待；
  这是确定性策略下的顺序红利，且只在阈值附近出现（k=5..8 平台）。
  退避并非越大越好：e=14、b=12 时 finish 随 k=3..8 为 26/26/26/26/27/28
  （`sweep.csv`），k 过大把 cal 释放推过新的竞争点后会再次改变序键。
- **如何在交接中区分两种原因**：固定其余参数只动一个旋钮，先看
  `frontier_trace.json` 第 4 轮的序键与中选者——
  动 b 而序键/中选不变、只有 transfer 区间和 `data_ready` 变（C1），
  是“运输落地被更晚的维护/容量门槛吸收”；动 k 使序键起点关系或并列
  裁决翻转、中选者换人（C2），是“重试释放→竞争顺序→cpu 串行→pack
  选池/开工”的传播。`model_check.py` 已证明该判据对 405 格全部成立。

---

## 五、交接操作建议

1. **值班时若 e 已确认**：直接查第一节 A 表设置并在工作台/API 试算对应
   `analysis/scenarios/window_e<e>_b<b>_k<k>.scenario.json` 复核
   （文件即合法场景文档，`name` 已标注参数）。e=14 用 `(5,0)` 或
   `(5,1)`；e=15/16/17 用 `(6,6)`（或 7/8）；**e=18 授权域内无法达标**，
   按 `(5,7)` 或 `(5,8)` 执行可得最早 30，需向上说明：差 1 刻度且 405 格
   枚举无解；若要把 e=18 也压进 29，必须动用本次授权之外的改动（例如维护
   起点提前、birch 扩容 cpu/rate、允许 merge/calibrate 使用其他池、增加
   重试次数等），应另开场景评估，不能在本次三参数承诺内解决。
2. **若只能预先承诺（信息边界 e∈14..17）**：固化 **birch bandwidth=6、
   calibrate backoff=6**（k=7/8 等效）；不要保留 k=2，不要采用 b=5。
   预期四个窗口均 finish=29；该承诺零余量，注意保留“e 可能为 18”的升级
   路径。
3. **复核手段**：
   - 命令行全量复算：`python3 analysis/run_analysis.py && python3
     analysis/make_contrasts.py && python3 analysis/model_check.py`
     （预期：405 格扫描、19 场景/6 对照生成且断言通过、`405/405` 一致）。
   - Web 工作台：`python3 -m stacktide --port 8755`，打开
     `http://127.0.0.1:8755/stacktide/`，把 `scenarios/` 下 JSON 贴入
     输入编辑后试算；导出的报告可用「复算报告」校验。
   - HTTP 复核示例：
     ```bash
     python3 -m stacktide --port 8755 &
     curl -s -X POST http://127.0.0.1:8755/stacktide/api/schedule \
       -H 'Content-Type: application/json' \
       --data @analysis/scenarios/window_e17_b6_k6.scenario.json \
       | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["summary"])'
     ```
   - 已验证：`python3 -m compileall -q stacktide examples analysis` 通过；
     `examples.walkthrough` 的 plan/transfer/replay 工作流通过；19 份精选
     报告均通过 `stacktide.records.replay.replay`；精选场景与报告也经
     真实 HTTP `/api/schedule`、`/api/replay`、`/api/compare` 端到端验证
     （commit 场景返回 29 met；C2 对照 delta=-4）。

## 六、产物清单

| 路径 | 内容 |
|---|---|
| `analysis/HANDOFF.md` | 本交接与诊断文档 |
| `analysis/README.md` | 目录说明与一键复算 |
| `analysis/run_analysis.py` | 405 格扫描 + 逐刻度/预承诺表 + CSV/JSON/Markdown |
| `analysis/make_contrasts.py` | 19 个精选场景、6 组对照、answers.json 与结论断言 |
| `analysis/frontier.py` | 引擎竞争轮只读插桩（不修改 stacktide 源码） |
| `analysis/model_check.py` | 闭式机理模型 vs 405 格引擎结果逐格核对 |
| `analysis/out/sweep.csv` / `sweep.json` | 全量扫描明细 |
| `analysis/out/per_e.json` / `precommit.json` / `table.md` | 方式 A/B 结论表 |
| `analysis/out/answers.json` | 机器可读最终答案 |
| `analysis/out/model_check.json` | 405/405 核对结果 |
| `analysis/scenarios/*.scenario.json` | 19 个可直接试算的派生场景 |
| `analysis/contrasts/*.report.json` | 19 份引擎完整报告（含 report_id，可复算） |
| `analysis/contrasts/*.chain.json` | 每场景关键刻度/等待/搬运抽取 |
| `analysis/contrasts/frontier_trace.json` | 决定性竞争轮序键与中选记录 |
| `analysis/contrasts/pair_*.compare.json` | 项目自带 compare_results 的 6 组两轮差异 |
| `analysis/contrasts/event_contrast.md` | 人工复核用事件/等待/占用对照总表 |
