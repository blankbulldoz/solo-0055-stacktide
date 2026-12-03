# 关键场景事件对照（由 analysis/make_contrasts.py 自动生成）

区间均为半开 `[start,end)`，单位刻度；全部数字来自 stacktide 引擎实算报告。
复算：`python3 analysis/run_analysis.py && python3 analysis/make_contrasts.py`。

## 对照 C1 带宽只提前落地

**机理**：固定 e=18、k=7；b 5→12 使 merge 入料落地 18→14，但维护窗 [14,18) 把 merge 开工钉在 18，cal-retry→pack 整条下游不变，pack 开工均为 27、完工均为 30。

| 指标 | 左：window_e18_best_b5_k7 | 右：contrast_c1_bw_b12_k7 | 差值(右-左) |
|---|---|---|---|
| finish（末次结束） | 30 | 30 | +0 |
| deadline_status | missed | missed |  |
| calibrate 重试 [起,止) | [22,27) | [22,27) |  |
| merge [起,止) | [18,22) | [18,22) |  |
| merge 数据落地 | 18 | 14 | -4 |
| pack 池/[起,止) | silt [27,30) | silt [27,30) |  |
| pack 开工 | 27 | 27 | +0 |

**window_e18_best_b5_k7 决定性竞争轮（第 4 轮预留）**：中选=merge [18,22)。

| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |
|---|---|---|---|---|
| calibrate#attempt2 | 19 | [19,24) | 0 | `[19, -8, 24, 'calibrate']` |
| merge#attempt1 | 0 | [18,22) | 18 | `[18, -7, 22, 'merge']` |


**contrast_c1_bw_b12_k7 决定性竞争轮（第 4 轮预留）**：中选=merge [18,22)。

| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |
|---|---|---|---|---|
| calibrate#attempt2 | 19 | [19,24) | 0 | `[19, -8, 24, 'calibrate']` |
| merge#attempt1 | 0 | [18,22) | 14 | `[18, -7, 22, 'merge']` |

项目自带同名任务对照（compare_results）见 `analysis/contrasts/pair_window_e18_best_b5_k7__vs__contrast_c1_bw_b12_k7.compare.json`。

## 对照 C1b 带宽越过维护端才改变排序

**机理**：同一 e/k 下 b=4 时 merge 落地 19、提案开工 19，与 cal 提案 19 并列并被秩规则判给 cal；b=5 时落地 18（=维护结束），merge 提案 18 严格更早而先占。说明带宽的首个有效约束是搬运落地，只有当落地越过维护端、改变竞争起点时才会传播。

| 指标 | 左：contrast_c1_bw_b4_k7 | 右：window_e18_best_b5_k7 | 差值(右-左) |
|---|---|---|---|
| finish（末次结束） | 35 | 30 | -5 |
| deadline_status | missed | missed |  |
| calibrate 重试 [起,止) | [19,24) | [22,27) |  |
| merge [起,止) | [24,28) | [18,22) |  |
| merge 数据落地 | 19 | 18 | -1 |
| pack 池/[起,止) | moss [30,35) | silt [27,30) |  |
| pack 开工 | 30 | 27 | -3 |

**contrast_c1_bw_b4_k7 决定性竞争轮（第 4 轮预留）**：中选=calibrate [19,24)。

| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |
|---|---|---|---|---|
| calibrate#attempt2 | 19 | [19,24) | 0 | `[19, -8, 24, 'calibrate']` |
| merge#attempt1 | 0 | [19,23) | 19 | `[19, -7, 23, 'merge']` |


**window_e18_best_b5_k7 决定性竞争轮（第 4 轮预留）**：中选=merge [18,22)。

| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |
|---|---|---|---|---|
| calibrate#attempt2 | 19 | [19,24) | 0 | `[19, -8, 24, 'calibrate']` |
| merge#attempt1 | 0 | [18,22) | 18 | `[18, -7, 22, 'merge']` |

项目自带同名任务对照（compare_results）见 `analysis/contrasts/pair_contrast_c1_bw_b4_k7__vs__window_e18_best_b5_k7.compare.json`。

## 对照 C2 延长退避反提早完工

**机理**：固定 e=16、b=8；k 2→5 使 cal 重试释放 14→17，其提案起点从被维护钉住的 16 变为释放下界 17；第 5 轮竞争中 merge 提案仍为 16，于是中选顺序由 calibrate 翻转为 merge。birch 上 cal(4cpu×5 刻度) 与 merge(5cpu×4 刻度) 因 4+5>8 不能重叠，顺序互换使 merge 结束 25→20：坏顺序下 merge 25 才发布，pack 经 moss 2 刻度搬运后 27 开工、[27,32) 完工；好顺序下 merge 20 发布，其发往 silt 的 10 单位搬运 [20,24) 落在 calibrate 零搬运边发布(25)之前，pack 改选 silt 快车道，25 开工、[25,28) 完工。

| 指标 | 左：contrast_c2_k2 | 右：contrast_c2_k5 | 差值(右-左) |
|---|---|---|---|
| finish（末次结束） | 32 | 28 | -4 |
| deadline_status | missed | met |  |
| calibrate 重试 [起,止) | [16,21) | [20,25) |  |
| merge [起,止) | [21,25) | [16,20) |  |
| merge 数据落地 | 15 | 15 | +0 |
| pack 池/[起,止) | moss [27,32) | silt [25,28) |  |
| pack 开工 | 27 | 25 | -2 |

**contrast_c2_k2 决定性竞争轮（第 4 轮预留）**：中选=calibrate [16,21)。

| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |
|---|---|---|---|---|
| calibrate#attempt2 | 14 | [16,21) | 0 | `[16, -8, 21, 'calibrate']` |
| merge#attempt1 | 0 | [16,20) | 15 | `[16, -7, 20, 'merge']` |


**contrast_c2_k5 决定性竞争轮（第 4 轮预留）**：中选=merge [16,20)。

| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |
|---|---|---|---|---|
| calibrate#attempt2 | 17 | [17,22) | 0 | `[17, -8, 22, 'calibrate']` |
| merge#attempt1 | 0 | [16,20) | 15 | `[16, -7, 20, 'merge']` |

项目自带同名任务对照（compare_results）见 `analysis/contrasts/pair_contrast_c2_k2__vs__contrast_c2_k5.compare.json`。

## 对照 C2b 翻转阈值定位

**机理**：k=4 时 cal 释放 16 仍与维护端 e=16 重合，提案起点 16 与 merge 并列，秩规则仍判 cal；k=5（释放 17>e=16）是首个翻转点。

| 指标 | 左：contrast_c2_k4_edge | 右：contrast_c2_k5 | 差值(右-左) |
|---|---|---|---|
| finish（末次结束） | 32 | 28 | -4 |
| deadline_status | missed | met |  |
| calibrate 重试 [起,止) | [16,21) | [20,25) |  |
| merge [起,止) | [21,25) | [16,20) |  |
| merge 数据落地 | 15 | 15 | +0 |
| pack 池/[起,止) | moss [27,32) | silt [25,28) |  |
| pack 开工 | 27 | 25 | -2 |

**contrast_c2_k4_edge 决定性竞争轮（第 4 轮预留）**：中选=calibrate [16,21)。

| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |
|---|---|---|---|---|
| calibrate#attempt2 | 16 | [16,21) | 0 | `[16, -8, 21, 'calibrate']` |
| merge#attempt1 | 0 | [16,20) | 15 | `[16, -7, 20, 'merge']` |


**contrast_c2_k5 决定性竞争轮（第 4 轮预留）**：中选=merge [16,20)。

| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |
|---|---|---|---|---|
| calibrate#attempt2 | 17 | [17,22) | 0 | `[17, -8, 22, 'calibrate']` |
| merge#attempt1 | 0 | [16,20) | 15 | `[16, -7, 20, 'merge']` |

项目自带同名任务对照（compare_results）见 `analysis/contrasts/pair_contrast_c2_k4_edge__vs__contrast_c2_k5.compare.json`。

## 对照 C3 原退避 2 与预承诺设置

**机理**：e=17、b=6 不变，k=2→6 把 finish 33→29；k=2 时 cal 重试被 [14,17) 钉在 17 并在并列中先占，merge 被挤到 [22,26)，pack 尾链延到 33。

| 指标 | 左：trap_k2_e17_b6 | 右：window_e17_b6_k6 | 差值(右-左) |
|---|---|---|---|
| finish（末次结束） | 33 | 29 | -4 |
| deadline_status | missed | met |  |
| calibrate 重试 [起,止) | [17,22) | [21,26) |  |
| merge [起,止) | [22,26) | [17,21) |  |
| merge 数据落地 | 17 | 17 | +0 |
| pack 池/[起,止) | moss [28,33) | silt [26,29) |  |
| pack 开工 | 28 | 26 | -2 |

**trap_k2_e17_b6 决定性竞争轮（第 4 轮预留）**：中选=calibrate [17,22)。

| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |
|---|---|---|---|---|
| calibrate#attempt2 | 14 | [17,22) | 0 | `[17, -8, 22, 'calibrate']` |
| merge#attempt1 | 0 | [17,21) | 17 | `[17, -7, 21, 'merge']` |


**window_e17_b6_k6 决定性竞争轮（第 4 轮预留）**：中选=merge [17,21)。

| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |
|---|---|---|---|---|
| calibrate#attempt2 | 18 | [18,23) | 0 | `[18, -8, 23, 'calibrate']` |
| merge#attempt1 | 0 | [17,21) | 17 | `[17, -7, 21, 'merge']` |

项目自带同名任务对照（compare_results）见 `analysis/contrasts/pair_trap_k2_e17_b6__vs__window_e17_b6_k6.compare.json`。

## 对照 C4 原样例 vs 推荐承诺（三参数同改的端到端对照）

**机理**：原样 (18,4,2) finish=34 超期 5；推荐承诺 (17,6,6) finish=29 刚好达标。本对照含三个变量，机理拆分见 C1/C2 受控对照。

| 指标 | 左：original_e18_b4_k2 | 右：window_e17_b6_k6 | 差值(右-左) |
|---|---|---|---|
| finish（末次结束） | 34 | 29 | -5 |
| deadline_status | missed | met |  |
| calibrate 重试 [起,止) | [18,23) | [21,26) |  |
| merge [起,止) | [23,27) | [17,21) |  |
| merge 数据落地 | 19 | 17 | -2 |
| pack 池/[起,止) | moss [29,34) | silt [26,29) |  |
| pack 开工 | 29 | 26 | -3 |

**original_e18_b4_k2 决定性竞争轮（第 4 轮预留）**：中选=calibrate [18,23)。

| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |
|---|---|---|---|---|
| calibrate#attempt2 | 14 | [18,23) | 0 | `[18, -8, 23, 'calibrate']` |
| merge#attempt1 | 0 | [19,23) | 19 | `[19, -7, 23, 'merge']` |


**window_e17_b6_k6 决定性竞争轮（第 4 轮预留）**：中选=merge [17,21)。

| 同场候选 | release | 提案[起,止) | data_ready | 调度序键 (start,-rank,end,id) |
|---|---|---|---|---|
| calibrate#attempt2 | 18 | [18,23) | 0 | `[18, -8, 23, 'calibrate']` |
| merge#attempt1 | 0 | [17,21) | 17 | `[17, -7, 21, 'merge']` |

项目自带同名任务对照（compare_results）见 `analysis/contrasts/pair_original_e18_b4_k2__vs__window_e17_b6_k6.compare.json`。

---

## 全部精选场景链

### window_e14_b5_k0 — e=14（取消维护）最低带宽方案，最小退避

参数 e=14；无维护窗（e=14 表示取消维护）；b=5，k=0；**finish=29（met，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+0=12 | — |
| calibrate 重试成功 | birch [12,17)，release=12 | 无 |
| merge | birch [18,22)，数据落地 data_ready=18 | upstream [0,13)=13；transport [13,18)=5 |
| merge 入料搬运 | parcel-west 24量 [11,16)（ready 11）；parcel-east 8量 [16,18)（ready 13） | 目标池 birch 单通道，带宽 b=5 |
| pack | moss [24,29) | upstream [0,22)=22；transport [22,24)=2 |
| pack 入料搬运 | merge 10量 [22,24)（ready 22） | 目标池 moss 入口 |

### window_e14_b5_k1 — e=14 最低带宽下另一可行退避 k=1

参数 e=14；无维护窗（e=14 表示取消维护）；b=5，k=1；**finish=29（met，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+1=13 | — |
| calibrate 重试成功 | birch [13,18)，release=13 | 无 |
| merge | birch [18,22)，数据落地 data_ready=18 | upstream [0,13)=13；transport [13,18)=5 |
| merge 入料搬运 | parcel-west 24量 [11,16)（ready 11）；parcel-east 8量 [16,18)（ready 13） | 目标池 birch 单通道，带宽 b=5 |
| pack | moss [24,29) | upstream [0,22)=22；transport [22,24)=2 |
| pack 入料搬运 | merge 10量 [22,24)（ready 22） | 目标池 moss 入口 |

### commit_e14_b6_k6 — 预承诺 (b=6,k=6) 在 e=14 的表现

参数 e=14；无维护窗（e=14 表示取消维护）；b=6，k=6；**finish=29（met，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+6=18 | — |
| calibrate 重试成功 | birch [21,26)，release=18 | cpu [18,21)=3 |
| merge | birch [17,21)，数据落地 data_ready=17 | upstream [0,13)=13；transport [13,17)=4 |
| merge 入料搬运 | parcel-west 24量 [11,15)（ready 11）；parcel-east 8量 [15,17)（ready 13） | 目标池 birch 单通道，带宽 b=6 |
| pack | silt [26,29) | upstream [0,26)=26 |
| pack 入料搬运 | merge 10量 [21,25)（ready 21） | 目标池 silt 入口 |

### window_e15_b6_k6 — e=15 最低带宽方案 (b=6,k=6)

参数 e=15；birch 维护 [14,15)；b=6，k=6；**finish=29（met，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+6=18 | — |
| calibrate 重试成功 | birch [21,26)，release=18 | cpu [18,21)=3 |
| merge | birch [17,21)，数据落地 data_ready=17 | upstream [0,13)=13；transport [13,17)=4 |
| merge 入料搬运 | parcel-west 24量 [11,15)（ready 11）；parcel-east 8量 [15,17)（ready 13） | 目标池 birch 单通道，带宽 b=6 |
| pack | silt [26,29) | upstream [0,26)=26 |
| pack 入料搬运 | merge 10量 [21,25)（ready 21） | 目标池 silt 入口 |

### window_e16_b6_k6 — e=16 最低带宽方案 (b=6,k=6)

参数 e=16；birch 维护 [14,16)；b=6，k=6；**finish=29（met，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+6=18 | — |
| calibrate 重试成功 | birch [21,26)，release=18 | cpu [18,21)=3 |
| merge | birch [17,21)，数据落地 data_ready=17 | upstream [0,13)=13；transport [13,17)=4 |
| merge 入料搬运 | parcel-west 24量 [11,15)（ready 11）；parcel-east 8量 [15,17)（ready 13） | 目标池 birch 单通道，带宽 b=6 |
| pack | silt [26,29) | upstream [0,26)=26 |
| pack 入料搬运 | merge 10量 [21,25)（ready 21） | 目标池 silt 入口 |

### window_e17_b6_k6 — e=17 最低带宽 / 预承诺代表 (b=6,k=6)

参数 e=17；birch 维护 [14,17)；b=6，k=6；**finish=29（met，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+6=18 | — |
| calibrate 重试成功 | birch [21,26)，release=18 | cpu [18,21)=3 |
| merge | birch [17,21)，数据落地 data_ready=17 | upstream [0,13)=13；transport [13,17)=4 |
| merge 入料搬运 | parcel-west 24量 [11,15)（ready 11）；parcel-east 8量 [15,17)（ready 13） | 目标池 birch 单通道，带宽 b=6 |
| pack | silt [26,29) | upstream [0,26)=26 |
| pack 入料搬运 | merge 10量 [21,25)（ready 21） | 目标池 silt 入口 |

### commit_e17_b6_k7 — 预承诺同带宽可用退避 k=7

参数 e=17；birch 维护 [14,17)；b=6，k=7；**finish=29（met，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+7=19 | — |
| calibrate 重试成功 | birch [21,26)，release=19 | cpu [19,21)=2 |
| merge | birch [17,21)，数据落地 data_ready=17 | upstream [0,13)=13；transport [13,17)=4 |
| merge 入料搬运 | parcel-west 24量 [11,15)（ready 11）；parcel-east 8量 [15,17)（ready 13） | 目标池 birch 单通道，带宽 b=6 |
| pack | silt [26,29) | upstream [0,26)=26 |
| pack 入料搬运 | merge 10量 [21,25)（ready 21） | 目标池 silt 入口 |

### commit_e17_b6_k8 — 预承诺同带宽可用退避 k=8

参数 e=17；birch 维护 [14,17)；b=6，k=8；**finish=29（met，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+8=20 | — |
| calibrate 重试成功 | birch [21,26)，release=20 | cpu [20,21)=1 |
| merge | birch [17,21)，数据落地 data_ready=17 | upstream [0,13)=13；transport [13,17)=4 |
| merge 入料搬运 | parcel-west 24量 [11,15)（ready 11）；parcel-east 8量 [15,17)（ready 13） | 目标池 birch 单通道，带宽 b=6 |
| pack | silt [26,29) | upstream [0,26)=26 |
| pack 入料搬运 | merge 10量 [21,25)（ready 21） | 目标池 silt 入口 |

### window_e18_best_b5_k7 — e=18 全域最优之一：最早完工 30（仍超期 1）

参数 e=18；birch 维护 [14,18)；b=5，k=7；**finish=30（missed，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+7=19 | — |
| calibrate 重试成功 | birch [22,27)，release=19 | cpu [19,22)=3 |
| merge | birch [18,22)，数据落地 data_ready=18 | upstream [0,13)=13；transport [13,18)=5 |
| merge 入料搬运 | parcel-west 24量 [11,16)（ready 11）；parcel-east 8量 [16,18)（ready 13） | 目标池 birch 单通道，带宽 b=5 |
| pack | silt [27,30) | upstream [0,27)=27 |
| pack 入料搬运 | merge 10量 [22,26)（ready 22） | 目标池 silt 入口 |

### window_e18_best_b5_k8 — e=18 全域最优之一 k=8

参数 e=18；birch 维护 [14,18)；b=5，k=8；**finish=30（missed，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+8=20 | — |
| calibrate 重试成功 | birch [22,27)，release=20 | cpu [20,22)=2 |
| merge | birch [18,22)，数据落地 data_ready=18 | upstream [0,13)=13；transport [13,18)=5 |
| merge 入料搬运 | parcel-west 24量 [11,16)（ready 11）；parcel-east 8量 [16,18)（ready 13） | 目标池 birch 单通道，带宽 b=5 |
| pack | silt [27,30) | upstream [0,27)=27 |
| pack 入料搬运 | merge 10量 [22,26)（ready 22） | 目标池 silt 入口 |

### original_e18_b4_k2 — 仓库原样例 merge-window（b=4,e=18,k=2）

参数 e=18；birch 维护 [14,18)；b=4，k=2；**finish=34（missed，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+2=14 | — |
| calibrate 重试成功 | birch [18,23)，release=14 | maintenance [14,18)=4 |
| merge | birch [23,27)，数据落地 data_ready=19 | upstream [0,13)=13；transport [13,19)=6；cpu [19,23)=4 |
| merge 入料搬运 | parcel-west 24量 [11,17)（ready 11）；parcel-east 8量 [17,19)（ready 13） | 目标池 birch 单通道，带宽 b=4 |
| pack | moss [29,34) | upstream [0,27)=27；transport [27,29)=2 |
| pack 入料搬运 | merge 10量 [27,29)（ready 27） | 目标池 moss 入口 |

### contrast_c1_bw_b4_k7 — C1 对照下限：b=4 时落地跨过维护端，竞争翻转，finish=35

参数 e=18；birch 维护 [14,18)；b=4，k=7；**finish=35（missed，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+7=19 | — |
| calibrate 重试成功 | birch [19,24)，release=19 | 无 |
| merge | birch [24,28)，数据落地 data_ready=19 | upstream [0,13)=13；transport [13,19)=6；cpu [19,24)=5 |
| merge 入料搬运 | parcel-west 24量 [11,17)（ready 11）；parcel-east 8量 [17,19)（ready 13） | 目标池 birch 单通道，带宽 b=4 |
| pack | moss [30,35) | upstream [0,28)=28；transport [28,30)=2 |
| pack 入料搬运 | merge 10量 [28,30)（ready 28） | 目标池 moss 入口 |

### contrast_c1_bw_b12_k7 — C1 对照上限：b=12 搬运大幅提前但 merge 仍被维护钉在 18

参数 e=18；birch 维护 [14,18)；b=12，k=7；**finish=30（missed，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+7=19 | — |
| calibrate 重试成功 | birch [22,27)，release=19 | cpu [19,22)=3 |
| merge | birch [18,22)，数据落地 data_ready=14 | upstream [0,13)=13；transport [13,14)=1；maintenance [14,18)=4 |
| merge 入料搬运 | parcel-west 24量 [11,13)（ready 11）；parcel-east 8量 [13,14)（ready 13） | 目标池 birch 单通道，带宽 b=12 |
| pack | silt [27,30) | upstream [0,27)=27 |
| pack 入料搬运 | merge 10量 [22,26)（ready 22） | 目标池 silt 入口 |

### contrast_c2_k2 — C2 对照：原退避 k=2，同刻并列被秩规则判给 calibrate，finish=32

参数 e=16；birch 维护 [14,16)；b=8，k=2；**finish=32（missed，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+2=14 | — |
| calibrate 重试成功 | birch [16,21)，release=14 | maintenance [14,16)=2 |
| merge | birch [21,25)，数据落地 data_ready=15 | upstream [0,13)=13；transport [13,15)=2；maintenance [15,16)=1；cpu [16,21)=5 |
| merge 入料搬运 | parcel-west 24量 [11,14)（ready 11）；parcel-east 8量 [14,15)（ready 13） | 目标池 birch 单通道，带宽 b=8 |
| pack | moss [27,32) | upstream [0,25)=25；transport [25,27)=2 |
| pack 入料搬运 | merge 10量 [25,27)（ready 25） | 目标池 moss 入口 |

### contrast_c2_k4_edge — C2 阈值前一点 k=4：仍是 16/16 并列，finish=32

参数 e=16；birch 维护 [14,16)；b=8，k=4；**finish=32（missed，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+4=16 | — |
| calibrate 重试成功 | birch [16,21)，release=16 | 无 |
| merge | birch [21,25)，数据落地 data_ready=15 | upstream [0,13)=13；transport [13,15)=2；maintenance [15,16)=1；cpu [16,21)=5 |
| merge 入料搬运 | parcel-west 24量 [11,14)（ready 11）；parcel-east 8量 [14,15)（ready 13） | 目标池 birch 单通道，带宽 b=8 |
| pack | moss [27,32) | upstream [0,25)=25；transport [25,27)=2 |
| pack 入料搬运 | merge 10量 [25,27)（ready 25） | 目标池 moss 入口 |

### contrast_c2_k5 — C2 翻转点 k=5：cal 提案起点 17>merge 16，merge 先占，finish=28

参数 e=16；birch 维护 [14,16)；b=8，k=5；**finish=28（met，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+5=17 | — |
| calibrate 重试成功 | birch [20,25)，release=17 | cpu [17,20)=3 |
| merge | birch [16,20)，数据落地 data_ready=15 | upstream [0,13)=13；transport [13,15)=2；maintenance [15,16)=1 |
| merge 入料搬运 | parcel-west 24量 [11,14)（ready 11）；parcel-east 8量 [14,15)（ready 13） | 目标池 birch 单通道，带宽 b=8 |
| pack | silt [25,28) | upstream [0,25)=25 |
| pack 入料搬运 | merge 10量 [20,24)（ready 20） | 目标池 silt 入口 |

### contrast_c2_k8 — C2 平台 k=8：最终区间与 k=5 相同，finish=28

参数 e=16；birch 维护 [14,16)；b=8，k=8；**finish=28（met，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+8=20 | — |
| calibrate 重试成功 | birch [20,25)，release=20 | 无 |
| merge | birch [16,20)，数据落地 data_ready=15 | upstream [0,13)=13；transport [13,15)=2；maintenance [15,16)=1 |
| merge 入料搬运 | parcel-west 24量 [11,14)（ready 11）；parcel-east 8量 [14,15)（ready 13） | 目标池 birch 单通道，带宽 b=8 |
| pack | silt [25,28) | upstream [0,25)=25 |
| pack 入料搬运 | merge 10量 [20,24)（ready 20） | 目标池 silt 入口 |

### trap_k2_e14_b12 — k=2 陷阱：维护取消且带宽拉满仍 finish=30

参数 e=14；无维护窗（e=14 表示取消维护）；b=12，k=2；**finish=30（missed，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+2=14 | — |
| calibrate 重试成功 | birch [14,19)，release=14 | 无 |
| merge | birch [19,23)，数据落地 data_ready=14 | upstream [0,13)=13；transport [13,14)=1；cpu [14,19)=5 |
| merge 入料搬运 | parcel-west 24量 [11,13)（ready 11）；parcel-east 8量 [13,14)（ready 13） | 目标池 birch 单通道，带宽 b=12 |
| pack | moss [25,30) | upstream [0,23)=23；transport [23,25)=2 |
| pack 入料搬运 | merge 10量 [23,25)（ready 23） | 目标池 moss 入口 |

### trap_k2_e17_b6 — k=2 陷阱：与预承诺同带宽 b=6，仅退避改回 2 即 finish=33

参数 e=17；birch 维护 [14,17)；b=6，k=2；**finish=33（missed，期限 29）**

| 环节 | 关键区间/刻度 | 等待门槛（报告 wait 链） |
|---|---|---|
| gather | birch [0,4) 成功发布@4 | — |
| calibrate 首次失败 | birch [7,12) （retry），重试释放=12+2=14 | — |
| calibrate 重试成功 | birch [17,22)，release=14 | maintenance [14,17)=3 |
| merge | birch [22,26)，数据落地 data_ready=17 | upstream [0,13)=13；transport [13,17)=4；cpu [17,22)=5 |
| merge 入料搬运 | parcel-west 24量 [11,15)（ready 11）；parcel-east 8量 [15,17)（ready 13） | 目标池 birch 单通道，带宽 b=6 |
| pack | moss [28,33) | upstream [0,26)=26；transport [26,28)=2 |
| pack 入料搬运 | merge 10量 [26,28)（ready 26） | 目标池 moss 入口 |

