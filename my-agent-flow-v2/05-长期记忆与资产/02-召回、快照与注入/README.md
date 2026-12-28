# 第 05.2 章　召回、快照与注入

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 05.2](./学习卡-05.2.md)** · 上一章：[05.1 长期记忆写入：atom 与 namespace](../01-长期记忆写入：atom 与 namespace/README.md) · 下一章：[05.3 巩固、冲突与治理](../03-巩固、冲突与治理/README.md)

**一句话**：用本轮问题去记忆里打分，取 top_k；装进预算时从末尾丢非置顶；每一次注入都记一张快照，供事后对照「模型当时看到了什么」。

本章**新建 1 个模块**，收口线从 147 涨到 **150 passed**。

## 0. 前置与目录结构

**前置**：05.1 `MemoryStore.list_atoms()`；02.4 `format_atoms_block()`。

**本章结束后你能**：

- 用 `recall()` 拿到按分数、再按优先级排的命中
- 说出「零分不召回，置顶例外」
- 用 `memory_block()` 看到预算裁剪和 `last_snapshot.dropped_ids`

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/memory/
└── ⏩ recall.py                   recall_snapshots 表 / RecallHit / RecallSnapshot / MemoryRecall
tests/memory/
└── ⏩ test_ch05_02_recall.py      3 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `recall.py` | 关键词打分召回、预算裁剪、注入快照记录 | `memory/store.py:33 _keyword_search_terms`、`memory/recall_snapshot.py:27 record_thread_recall`、`memory/facade.py:317 format_atoms_block` |
| 2 | `test_ch05_02_recall.py` | 3 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 零分不召回 | `score > 0 or pin` | 和问题无关的记忆不该占预算 |
| 从末尾丢 | 候选已按分数排好，末尾最不相关 | 预算裁剪不能丢掉最相关的 |
| 快照可追溯 | `RecallSnapshot.atom_ids / dropped_ids` | 回答出错时能对照「模型当时看到了哪些记忆」 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 关键词 vs 向量 | 关键词 | 同义改写查不到 | 06 篇 |
| 预算 600 字符 | 固定 | 长记忆只能放一两条 | 按模型窗口调 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `_terms` 分词 | 中文二元组 | `memory/store.py:33` |
| 2 | `recall()` | 零分排除，置顶例外；分数相同按 priority | `memory/store.py:178` |
| 3 | `memory_block` 预算 | 装不下从末尾丢非置顶 | `memory/facade.py:317` |
| 4 | 快照表 | 记 atom_ids / dropped_ids / seq | `memory/recall_snapshot.py:27` |
| 5 | 3 个用例 | 150 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `recall.py` | [01 召回与快照](./01-召回与快照.md) | `RecallHit`、`RecallSnapshot`、`MemoryRecall.recall`、`memory_block`、`snapshots`、`last_snapshot` |
| `test_ch05_02_recall.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_recall_ranks_by_match_then_priority` | 分数相同时顺序乱 | 按 priority 降序；零分不出现 |
| 2 | `test_block_respects_budget_and_records_snapshot` | 超预算；快照没记 | 块 ≤ 预算；dropped_ids 记录；seq=1 |
| 3 | `test_no_match_returns_empty_block` | 没命中却注入了东西 | 返回空串 |

**147 + 3 = 150 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（05.2 收口时 150）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `_terms` 分词 | ✅ | 中文二元组 |
| 2 `recall()` | ✅ | 零分排除，置顶例外；分数相同按 priority |
| 3 `memory_block` 预算 | ✅ | 装不下从末尾丢非置顶 |
| 4 快照表 | ✅ | 记 atom_ids / dropped_ids / seq |
| 5 3 个用例 | ✅ | 150 passed |

## 5. 完整化与边界

### 5.1 坑：测试里期待 4 条全召回

「项目用 uv」和「用户喜欢什么风格」一个词都不重合，零分被排除是正确行为。**规则**：写断言前先算词项重合，别用「写进去的都应该出来」当预期。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 按时间衰减召回权重 | 05.3 衰减在活力上 | 05.3 |
| 多轮查询改写 | 只用本轮问题 | 按需 |

### 5.3 下一章依赖

05.3 的 `settle_decay()` 用 `touch()` 更新的 `last_accessed_at` 判断「两轮结算之间被用过」；本章召回命中后会 `touch`。
