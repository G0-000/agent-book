# 第 05.3 章　巩固、冲突与治理

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 05.3](./学习卡-05.3.md)** · 上一章：[05.2 召回、快照与注入](../02-召回、快照与注入/README.md) · 下一章：[05.4 异步抽取与更新队列](../04-异步抽取与更新队列/README.md)

**一句话**：近似重复按优先级合并；冲突时输家降权、取消置顶但不删；每次结算只算「上次结算以来新增的闲置时间」，两轮之间被用过的不衰减；活力不高于 0.25 归档。

本章**新建 1 个模块**，收口线从 150 涨到 **153 passed**。

## 0. 前置与目录结构

**前置**：05.1 `MemoryStore`；05.2 `touch()`。

**本章结束后你能**：

- 用二元组 Jaccard 判断两条记忆是否近似重复
- 说出 `resolve_conflict` 为什么「降权不删除」
- 解释 `settled_at` 和 `last_accessed_at` 两个时间戳各管什么

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/memory/
└── ⏩ consolidate.py              jaccard / merge_duplicates / resolve_conflict / settle_decay / archived_atoms
tests/memory/
└── ⏩ test_ch05_03_consolidate.py 3 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `consolidate.py` | 合并近似重复、冲突降权、增量衰减与归档 | `memory/consolidate.py:55 _char_bigrams`、`:62 _jaccard` |
| 2 | `test_ch05_03_consolidate.py` | 3 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 字符二元组 | 中文没有空格，相邻两字是最小语义单元 | 整段比对太严，单字太松 |
| 降权不删除 | `resolve_conflict` 只改 priority / pin | 删除会丢信息；降权让它排到后面，仍可追溯 |
| 增量衰减 | 闲置天数 = now − settled_at | 每轮只算新增闲置，不会重复衰减 |
| 用过不衰减 | `last_accessed_at > settled_at` 则只推进 settled_at | 刚用过的记忆是热的 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 半衰期 30 天 | 固定 | 不同种类记忆节奏不同 | 按 layer 配置 |
| 归档线 0.25 | 两次半衰期 | 保守 | 可调 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `_bigrams` / `jaccard` | 「用户喜欢极简回复」和加句号的版本相似度 > 0.6 | `memory/consolidate.py:55、62` |
| 2 | `merge_duplicates` | 保留 priority 高的 | — |
| 3 | `resolve_conflict` | 输家 priority=0、pin=False，仍可查到 | — |
| 4 | `settle_decay` | 30 天减半；用过不衰减；≤0.25 归档 | — |
| 5 | 3 个用例 | 153 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `consolidate.py` | [01 巩固与衰减](./01-巩固与衰减.md) | `jaccard`、`merge_duplicates`、`resolve_conflict`、`settle_decay`、`archived_atoms`、`DEFAULT_SIMILARITY`、`DEFAULT_HALF_LIFE_DAYS`、`ARCHIVE_FLOOR` |
| `test_ch05_03_consolidate.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_merge_duplicates_keeps_higher_priority` | 合并保留了低优先级那条 | 被删的是 dup；保留 priority=90 的 |
| 2 | `test_conflict_loser_is_demoted_not_deleted` | 冲突直接删除了输家 | 输家仍在，priority=0、pin=False |
| 3 | `test_decay_settles_incremental_idle_time_and_archives` | 重复衰减；用过仍衰减；归档阈值 | a：0.5 → 归档；b：0.5 保持 |

**150 + 3 = 153 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（05.3 收口时 153）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `_bigrams` / `jaccard` | ✅ | 「用户喜欢极简回复」和加句号的版本相似度 > 0.6 |
| 2 `merge_duplicates` | ✅ | 保留 priority 高的 |
| 3 `resolve_conflict` | ✅ | 输家 priority=0、pin=False，仍可查到 |
| 4 `settle_decay` | ✅ | 30 天减半；用过不衰减；≤0.25 归档 |
| 5 3 个用例 | ✅ | 153 passed |

## 5. 完整化与边界

### 5.1 坑：「用过」判断写成 `>=`

新建时 `last_accessed_at == settled_at`，`>=` 会把所有新记忆都当成「刚用过」，永远不衰减。**规则**：用 `>`。另一个坑：测试里用假时钟时不要用 `store.touch()`，它写的是真实当前时间。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 按 layer 的半衰期 | 统一 30 天 | 按需 |
| 自动冲突检测 | 冲突由调用方指定输家 | 接模型后做 |

### 5.3 下一章依赖

05.4 的 worker 在 `tick()` 里调 extractor 写入 atom；合并与衰减可作为抽取后的巩固步骤。
