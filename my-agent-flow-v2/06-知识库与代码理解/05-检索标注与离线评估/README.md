# 第 06.5 章　检索标注与离线评估

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 06.5](./学习卡-06.5.md)** · 上一章：[06.4 Workspace 代码索引](../04-Workspace%20代码索引/README.md) · 下一章：[06.6 双路召回与名次融合](../06-双路召回与名次融合/README.md)

**一句话**：先标注哪些块与题目相关，再给检索结果打分：Hit@k 看找没找到，MRR 看排得多靠前。

本章**新建 1 个包 `eval/`、1 个模块**，定向 12 项。固定版累计从 236 到 248 项，保留 [06.4 补充测试](../04-Workspace%20代码索引/02-测试-2个用例.md#freshness-test)时从 237 到 249 项。按当前正文累建从 306 到 318 项。

## 0. 前置与目录结构

**前置**：读过 06.1 的块 ID 和 06.2 的排序结果。本章只传按名次排好的 ID 列表；06.6 的融合器在下一章实现。

**本章结束后你能**：

- 写出 qrels 和 results 两种数据结构
- 手算 3 道题的 Hit@k 与 MRR 并和 `evaluate()` 对照
- 说出 Hit@k 和 MRR 的区别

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
| 01 | `retrieval_eval.py` | Hit@k、MRR、Precision@k 与逐题明细 | EvoFlow 无独立模块；对照总览 06.5 |
| 2 | `test_ch06_05_retrieval_eval.py` | 12 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| Hit@k 对名次不敏感 | 第 1 和第 k 都算 1 | 所以还要 MRR |
| MRR | `1/rank` | 排得越靠前越接近 1 |
| 无结果按 0 | `results.get(qid, [])` | 没找到不能从分母里消失 |

### 从排名走到证据

[两段必要证据练习](./02-测试-3个用例.md#required-evidence)先比较三个相同的满分报告，再按题目核对缺块。检索报告由 `evaluate` 调用三个评分函数并生成逐题名次；测试在报告旁计算前 k 个位置里不同必要块的覆盖率。

### 标注取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 单一相关答案 vs 多级相关度 | 支持相关度 > 0 | 没做 NDCG | 按需 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `hit_at_k` | 只看前 k | — |
| 2 | `mrr` | 第一条命中的倒数 | — |
| 3 | `precision_at_k` | 相关比例 | — |
| 4 | `evaluate` 明细 | 每题 rank | — |
| 5 | 12 个用例 | 定向 12 项 | — |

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
| 在线 A/B | 离线 | 09 篇 |

### 5.3 下一章依赖

06.6 的测试会直接断言融合排名。想比较单路与双路时，可提取各自排好序的块 ID，分别传入本章的 `evaluate()`，再用同一题的必要清单核对缺块。
