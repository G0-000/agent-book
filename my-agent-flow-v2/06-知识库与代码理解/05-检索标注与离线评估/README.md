# 第 06.5 章　检索标注与离线评估

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 06.5](./学习卡-06.5.md)** · 上一章：[06.4 Workspace 代码索引](../04-Workspace%20代码索引/README.md) · 下一章：[06.6 双路召回与名次融合](../06-双路召回与名次融合/README.md)

先给一张排好序的块 ID 表打分，再查回答问题需要的原文是否齐全。两次检查共用一份排名。

本章**新建 1 个包 `eval/`、1 个模块**，定向 12 项。固定版累计从 236 到 248 项，保留 [06.4 补充测试](../04-Workspace%20代码索引/02-测试-2个用例.md#freshness-test)时从 237 到 249 项。按当前正文累建从 306 到 318 项。

## 0. 前置与目录结构

**前置**　读过 06.1 的原文区间和 06.2 的排序结果。练习直接给出块 ID 排名，等 06.6 写好融合器，再换入它的输出。

**本章结束后你能**：

- 写出 qrels 和 results 两种数据结构
- 手算 3 道题的 Hit@k 与 MRR 并和 `evaluate()` 对照
- 解释为什么场景通过、排名满分和必要证据齐备要分开验收

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/eval/
├── ⏩ __init__.py
└── ⏩ retrieval_eval.py           hit_at_k / mrr / precision_at_k / evaluate
tests/eval/
└── ⏩ test_ch06_05_retrieval_eval.py  12 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `retrieval_eval.py` | Hit@k、MRR、Precision@k 与逐题明细 | [`eval/eval_engine.py`](#source) 管理场景运行。本章另写排名评分函数 |
| 02 | `test_ch06_05_retrieval_eval.py` | 3 个原用例和 9 组必要证据对照 | [`knowledge_recall_negative.py`](#source) 检查异常。本章自行标注相关块和必要块 |

## 1. 功能与知识点

### 接口响应、检索排名和证据齐备分别怎么看 {#source}

问“什么时候可以重试，哪些写入要例外处理？”假设排在前两位的都是重试条件 A，例外 B 排第三。检索器确实找到了相关块，但只读前两位的人仍会漏掉 B。先保留原排名，再分别检查相关性和证据是否齐备。

| 要回答的问题 | 输入与动作 | 输出和分母 |
|---|---|---|
| EvoFlow 的知识接口按约定响应了吗？ | 选定场景，由处理器建临时库、调用接口、核对返回或异常 | 下面两个知识场景按断言计分，整次运行按选中用例统计通过率 |
| 本章的相关块排在哪里？ | 测试给 `evaluate` 传每题的相关度标注 `qrels`、已排序的块 ID 列表 `results` 和截点 `k` | 三项指标按标注题数平均，`per_query` 列出每题是否命中及首个相关名次 |
| 本题要求的两段都在前两位吗？ | 测试另取前两个位置，去重后与必要清单 A、B 求交 | 找到 1 个，共需 2 个，覆盖 ½，缺 B。`evaluate` 的返回值里没有这项 |

#### 沿一个知识负例读 EvoFlow

2027-01-01 在本机核对 EvoFlow `c09c3b8cc9b534807cafaf8a2670eebb60324157`。下面只读源码，做本章练习无须启动上游服务。

1. **选题。** [Gateway 的 `eval_run_start`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/eval.py#L288-L319) 把名称、模式、`case_ids` 等传给 [`run_eval`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L549-L576)。引擎从 [`eval_cases` 表读取启用用例](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L64-L127)，[优先按非空题号列表筛选](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L130-L154)。要看这个负例，找 [`sc_knowledge_recall_negative`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/case_spec.py#L184-L201)。目录里有定义，运行时还要核对它是否入选。
2. **执行。** [`_execute_run`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L425-L475) 逐题调用 [`_run_case`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L208-L239)。这个场景默认由子进程按 [`HANDLER_MAP`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/scenarios/__init__.py#L99-L100) 找到 [`knowledge_recall_negative.run`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/scenarios/knowledge_recall_negative.py#L69-L82)，再由 [`run_scenario`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/scenarios/_harness.py#L291-L311) 在临时环境执行 `_run`。这里直接调用知识管理接口，全程无需模型作答。
3. **判定。** [负例的两次 `recall`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/scenarios/knowledge_recall_negative.py#L18-L69) 都传 `mode="fulltext"` 和 `limit=5`。空查询预期 `ValidationError`，查不存在的库预期 `NotFoundError`。先预测 `vault_does_not_exist_eval_xx` 会走哪一支，再读 [`admin.knowledge.recall`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/admin/knowledge.py#L266-L292)。它对非空查询先检查指定库 ID 的 `kb_` 前缀，原样例会触发 `ValidationError`，所以 `unknown_vault_not_found` 失败。用格式正确且不存在的 `kb_does_not_exist_eval_xx` 对照，才会查库并抛出 `NotFoundError`。
4. **读报告。** [`finalize`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/scenarios/_harness.py#L127-L189) 按通过的断言占比打百分制分数，须有断言且全部通过才算成功。本机在空白测试库登记并只选上述一题，同步调用引擎。建库、空查询和[持久化核对](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/scenarios/_knowledge_fixture.py#L79-L122)通过，四项过三项，`results[0].score` 为 75，`results[0].status` 为 `failed`。[运行汇总](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L488-L545)里 `summary.pass_rate` 是 0/1，运行状态为 `completed_with_failures`。[异步启动](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L606-L636)先返回运行标识和进行中状态。

**通过了场景，就一定找到原文了吗？** 上游另一个[全文召回场景](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/scenarios/knowledge_health.py#L17-L64)检查返回总数是否为正，或整个回包里是否含检索词。[回包本身带有 `query`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/admin/knowledge.py#L316-L327)。本机在临时环境设置 `EVOFLOW_OWNED_KB_WORKER=0`，写入一条合成笔记后立即检索。结果为 `total=0`、`entries=[]`，查询词却出现在 `query` 里，`recall_hit` 仍通过，场景得 100 分。若要知道 A、B 是否真的出现，请核对结果条目中的块 ID，再用本章标注评分。上述两个场景都没有计算本章的三项排名指标或必要证据覆盖。

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| Hit@k 对名次不敏感 | 第 1 和第 k 都算 1 | 所以还要 MRR |
| MRR | 每题用传入列表中首个相关名次的倒数，未找到取 0 | 第 k 名之后仍可能得分 |
| Precision@k | 前 k 个位置里相关的位置数除以实际位置数，空列表记 0 | 重复块也占位置 |
| 无结果按 0 | `results.get(qid, [])` | 没找到不能从分母里消失 |

### 从排名走到证据

[两段必要证据练习](./02-测试-3个用例.md#required-evidence)先比较三个相同的满分报告，再按题目核对缺块。检索报告由 `evaluate` 调用三个评分函数并生成逐题名次；测试在报告旁计算前 k 个位置里不同必要块的覆盖率。

### 标注取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 如何使用相关度 | 大于 0 都算相关 | 同一题里标 2 和标 1 的块权重相同 | 需要奖励高相关块优先时，再考虑分级指标 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 |
|---|---|---|
| 1 | `hit_at_k` | 改 k 时，哪些题从未命中变为命中 |
| 2 | `mrr` | 首个相关块排第三时，这题贡献 1/3 |
| 3 | `precision_at_k` | 只返回一个相关块时，前二精度仍是 1 |
| 4 | `evaluate` | 从 `per_query` 找到未命中或相关块排得太后的题 |
| 5 | 定向 12 项 | 复算三项均值，检查重复块、缺块和齐备三种结果 |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `retrieval_eval.py` | [01 离线评估](./01-离线评估.md) | `hit_at_k`、`mrr`、`precision_at_k`、`evaluate` |
| `test_ch06_05_retrieval_eval.py` | [02 排名指标与必要证据测试](./02-测试-3个用例.md) | 12 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（12 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_hit_at_k_and_rank_sensitivity` | k 变化不影响结果 | k=1 → 1/3，k=2 → 2/3 |
| 2 | `test_mrr_and_precision` | MRR 算错 | (0.5+1+0)/3 |
| 3 | `test_evaluate_gives_per_query_detail` | 无明细 | q1 rank=2；q3 rank=None |
| 4–12 | `test_required_evidence_in_top_two` | 缺块或重复块误计为齐备 | A,A,B 的前两位缺 B，X,Y,B 的首个相关排名为 3 |

本章新增 12 项，三种累计数见[篇末验收](../README.md#_2-运行与验收)。

## 4. 验收

**步骤 1 · 回归当前工程的所有用例**

```bash
make test
```

**步骤 2 · 检查代码风格**

```bash
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `hit_at_k` | ✅ | 只看前 k |
| 2 `mrr` | ✅ | 第一条命中的倒数 |
| 3 `precision_at_k` | ✅ | 相关比例 |
| 4 `evaluate` 明细 | ✅ | 每题 rank |
| 5 12 个用例 | ✅ | 定向 12 项 |

## 5. 完整化与边界

### 5.1 坑：分母用 results 的长度

q3 没有结果就被排除，指标虚高。三项指标对问题求平均时，分母都是 qrels 的题数。题内 Precision 用实际返回的前 k 个位置数；必要证据覆盖另用本题必要 ID 数。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| NDCG | Hit/MRR 够用 | 按需 |
| 在线 A/B | 离线固定排名没有流量分组 | [09.6](../../09-产品化与治理/06-Trace、Eval%20与成本/README.md#implementation) 练习固定输出规则，[10.5](../../10-综合集成与验收/05-离线逐题回归/README.md#implementation) 按题号比较两个版本。两者均为离线练习 |

### 5.3 下一章依赖

06.6 的测试直接断言融合排名。要另做比较，按返回顺序从单路的 `(doc_id, score)` 取第一项，从融合结果取 `id`，分别组成同题的 `results`。固定题目、标注、候选深度和评估截点，分别调用 `evaluate`，再检查缺块。融合器的 `k` 是名次平滑常数，和评估截点各自设定。
