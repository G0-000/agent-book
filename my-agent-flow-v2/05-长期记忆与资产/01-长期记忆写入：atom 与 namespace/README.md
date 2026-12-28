# 第 05.1 章　长期记忆写入：atom 与 namespace

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 05.1](./学习卡-05.1.md)** · 上一章：[04.4 分享、导出与一致性](../../04-运行状态与持久化/04-分享、导出与一致性/README.md) · 下一章：[05.2 召回、快照与注入](../02-召回、快照与注入/README.md)

**一句话**：一条记忆 = 一行 atom：内容、摘要、抽屉（namespace）、层级、种类、置顶、优先级、活力；同抽屉同内容只存一条。

本章定向 7 项，从空目录累建至此共 159 项。

先区分三个问题。`layer=user` 回答记忆属于哪一层，`source=message:m1` 回答首次写入依据哪个外部记录，合并事件的 `reason` 将在 05.3 解释保留方如何选出。调用者只应传入自己确实持有的消息或笔记引用。旧行缺证据时保留 SQL NULL，后续重述不会改写首次来源。出处字段本身不能证明内容真实。

按顺序完成事务页、存储页、原测试和来源测试。先看连接上谁决定提交，再迁移表、实现 upsert。向相同 namespace 重述同一事实时核对两件事：摘要可以更新，首次来源仍是入库时的值。 [写事务与保存点](./00-写事务与保存点.md) · [验证原始来源与旧库](./03-验证原始来源与旧库.md)

2026-12-28 源码对照：EvoFlow `remember` 把调用者的 source 传给 `upsert_atom`。本章将可空来源保存在首次插入的行。无来源的旧文本继续标为未知。[remember](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/memory/facade.py#L22) · [upsert_atom](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/memory/store.py#L178)

## 0. 前置与目录结构

**前置**：04.1 的连接；02.4 的 `format_atoms_block(atoms)`。

**本章结束后你能**：

- 用 `upsert_atom()` 写入并说清返回值是 atom_id
- 解释 namespace 为什么是「抽屉」而不是「标签」
- 说出 `list_atoms()` 的排序：置顶优先、priority 降序

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/memory/
├── ⏩ transaction.py
├── ✅ facade.py                   02.4 已有
└── ⏩ store.py                    atoms 表 / MemoryStore
tests/memory/
├── ⏩ test_ch05_01_store.py       3 个用例
└── ⏩ test_memory_source.py
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `store.py` | `atoms` 表与 `MemoryStore`：写入、去重、读取、置顶排序、touch | `memory/store.py:178 upsert_atom`、`:85 ensure_namespace` |
| 2 | `test_ch05_01_store.py` | 3 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 抽屉隔离 | `namespace` 参与去重键 | 「用户偏好」和「项目事实」里的同一句话是两条记忆，召回时按抽屉取 |
| 去重键 = namespace + content | `SELECT atom_id ... WHERE namespace=? AND content=?` | 重复写入不应该堆出十条一样的 |
| 排序规则 | `ORDER BY pin DESC, priority DESC` | 置顶的永远先被看到，预算不够时先丢低优先级 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| SQLite vs 向量库 | SQLite 关键词 | 不懂语义 | 06 篇 |
| 硬删除 vs 归档 | `delete_atom` 硬删，归档在 05.3 | 05.3 用独立事件保存合并前正文 | — |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | 建表 `atoms` | 含 settled_at | `memory/store.py:85` |
| 2 | `upsert_atom` | 同 namespace 同内容返回已有 id 并更新字段 | `memory/store.py:178` |
| 3 | `list_atoms` 排序 + `touch` | pin 优先、priority 降序 | — |
| 4 | 原 3 项与新增 4 项 | 159 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `transaction.py` | [写事务与保存点](./00-写事务与保存点.md) | 写事务与保存点 |
| `store.py` | [01 记忆存储](./01-记忆存储.md) | `atom_row_to_dict`、`MemoryStore`、`upsert_atom`、`get_atom`、`list_atoms`、`delete_atom`、`touch`、`namespaces` |
| `test_ch05_01_store.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |
| `test_memory_source.py` | [验证原始来源与旧库](./03-验证原始来源与旧库.md) | 验证原始来源与旧库 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_atom_has_namespace_and_fields` | atom 缺字段 | namespace、layer、kind、pin 与 vitality 符合写入 |
| 2 | `test_same_content_is_deduplicated_and_updated` | 重复内容堆了两条 | 返回同 id；summary 被更新 |
| 3 | `test_pin_and_priority_order_and_delete` | 排序错；删除返回值 | 置顶在前；`delete_atom` 返回 True/False |

原 3 项与新增 4 项一起验收，当前工程累计 159 项。

## 4. 验收

1. 在读者工程 `AgentFlowBot/backend` 运行定向用例。

```bash
uv run pytest tests/memory/test_ch05_01_store.py tests/memory/test_memory_source.py -q
```

2. 在同目录运行累计回归。

```bash
make test
```

3. 检查代码。

```bash
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 建表 `atoms` | ✅ | 含 settled_at |
| 2 `upsert_atom` | ✅ | 同 namespace 同内容返回已有 id 并更新字段 |
| 3 `list_atoms` 排序 + `touch` | ✅ | pin 优先、priority 降序 |
| 4 原 3 项与新增 4 项 | ✅ | 159 passed |

## 5. 完整化与边界

### 5.1 坑：去重只看 content

两个 namespace 写入同一句话被合成一条，召回时抽屉过滤就漏了。**规则**：去重键必须包含 namespace。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 语义去重 | 完全相同才去重 | 05.3 合并近似重复 |
| 标签 | 只有 namespace | 按需 |

### 5.3 下一章依赖

05.2 的 `MemoryRecall(store, conn)` 直接读本章的 `list_atoms()`；05.3 的 `settle_decay()` 改写 `vitality` / `settled_at` 两列。
