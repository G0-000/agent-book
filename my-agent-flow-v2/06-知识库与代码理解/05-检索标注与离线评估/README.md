# 第 06.5 章　检索标注与离线评估

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 06.5](./学习卡-06.5.md)** · 上一章：[06.4 Workspace 代码索引](../04-Workspace 代码索引/README.md) · 下一章：[06.6 双路召回与名次融合](../06-双路召回与名次融合/README.md)

**一句话**：先写标准答案（哪条文档相关），再给检索结果打分：Hit@k 看找没找到，MRR 看排得多靠前。

本章**新建 1 个包 `eval/`、1 个模块**，收口线从 172 涨到 **175 passed**。

## 0. 前置与目录结构

**前置**：06.2 / 06.6 的检索结果格式 `[(doc_id, score)]`。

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
└── ⏩ test_ch06_05_retrieval_eval.py  3 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `retrieval_eval.py` | Hit@k、MRR、Precision@k 与逐题明细 | EvoFlow 无独立模块；对照总览 06.5 |
| 2 | `test_ch06_05_retrieval_eval.py` | 3 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| Hit@k 对名次不敏感 | 第 1 和第 k 都算 1 | 所以还要 MRR |
| MRR | `1/rank` | 排得越靠前越接近 1 |
| 无结果按 0 | `results.get(qid, [])` | 没找到不能从分母里消失 |

### 两个取舍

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
| 5 | 3 个用例 | 175 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `retrieval_eval.py` | [01 离线评估](./01-离线评估.md) | `hit_at_k`、`mrr`、`precision_at_k`、`evaluate` |
| `test_ch06_05_retrieval_eval.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_hit_at_k_and_rank_sensitivity` | k 变化不影响结果 | k=1 → 1/3，k=2 → 2/3 |
| 2 | `test_mrr_and_precision` | MRR 算错 | (0.5+1+0)/3 |
| 3 | `test_evaluate_gives_per_query_detail` | 无明细 | q1 rank=2；q3 rank=None |

**172 + 3 = 175 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（06.5 收口时 175）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `hit_at_k` | ✅ | 只看前 k |
| 2 `mrr` | ✅ | 第一条命中的倒数 |
| 3 `precision_at_k` | ✅ | 相关比例 |
| 4 `evaluate` 明细 | ✅ | 每题 rank |
| 5 3 个用例 | ✅ | 175 passed |

## 5. 完整化与边界

### 5.1 坑：分母用 results 的长度

q3 没有结果就被排除，指标虚高。**规则**：分母永远是 qrels 的问题数。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| NDCG | Hit/MRR 够用 | 按需 |
| 在线 A/B | 离线 | 09 篇 |

### 5.3 下一章依赖

06.6 用本章 `evaluate()` 比较单路与双路。
