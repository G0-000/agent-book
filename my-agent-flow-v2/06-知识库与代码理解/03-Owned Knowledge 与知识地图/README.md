# 第 06.3 章　Owned Knowledge 与知识地图

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 06.3](./学习卡-06.3.md)** · 上一章：[06.2 Embedding 与向量检索](../02-Embedding%20与向量检索/README.md) · 下一章：[06.4 Workspace 代码索引](../04-Workspace%20代码索引/README.md)

**一句话**：事实存成（主语，谓语，宾语）：可精确查、可扩展邻居；向量与词项找不到的「精确关系」由它回答。

本章**新建 1 个模块**，固定版累计从 230 到 234 项，按当前正文累建从 286 到 290 项。

## 0. 前置与目录结构

**前置**：04.1 的连接。

**本章结束后你能**：

- 写入三元组并看到重复不重复写、来源保留最早
- 按 subject / predicate / object 任意组合查询
- 用 `neighbors()` 做一跳扩展

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/knowledge/
└── ⏩ owned.py                    triples 表 / TripleStore
tests/knowledge/
└── ⏩ test_ch06_03_owned.py       4 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `owned.py` | `triples` 表与 `TripleStore` | `knowledge/owned/{kg,kg_pipeline,retrieve,vector_index}.py` |
| 2 | `test_ch06_03_owned.py` | 4 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 主键即去重 | `PRIMARY KEY (subject, predicate, object)` | 重复事实不重复存 |
| 来源 | `source` 列 | 可追溯、可撤回 |
| 双向邻居 | `subject = ? OR object = ?` | uv 既是「被使用」的宾语，也是「类型」的主语 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| SQLite vs 图数据库 | SQLite | 多跳查询要递归 | 需要时换 |
| 模型抽取 | 手工写入 | 规模小 | 接 `kg_pipeline` 思路 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | 建表 | 三元组主键、object 索引 | `knowledge/owned/kg.py` |
| 2 | `upsert` | `INSERT OR IGNORE` | `kg_pipeline.py` |
| 3 | `query` | 任意组合 | `retrieve.py` |
| 4 | `neighbors` | 双向 | `vector_index.py` |
| 5 | 4 个用例 | 当前正文累计 290 项 | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `owned.py` | [01 三元组存储](./01-三元组存储.md) | `init_triples_table`、`TripleStore.upsert/query/neighbors/count` |
| `test_ch06_03_owned.py` | [02 测试-4个用例](./02-测试-4个用例.md) | 4 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（4 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_upsert_dedups_and_keeps_first_source` | 重复写；来源被覆盖 | False；doc-1 |
| 2 | `test_query_by_any_combination` | 组合查询漏条件 | 各组合条数正确 |
| 3 | `test_neighbors_expand_both_directions` | 只查了一个方向 | 两个对端都到 |
| 4 | `test_init_table_idempotent` | 重复建表报错 | 不报错 |

当前正文累计 **286 + 4 = 290 项**。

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
| 1 建表 | ✅ | 三元组主键、object 索引 |
| 2 `upsert` | ✅ | `INSERT OR IGNORE` |
| 3 `query` | ✅ | 任意组合 |
| 4 `neighbors` | ✅ | 双向 |
| 5 4 个用例 | ✅ | 当前正文累计 290 项 |

## 5. 完整化与边界

### 5.1 坑：以为 `query(obj='uv')` 返回两条

`uv 类型 包管理器` 里 uv 是主语。**规则**：写断言前先分清每条三元组里节点在哪一端。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 多跳推理 | 一跳邻居 | 按需递归 |
| 抽取 | 手工 | 接模型 |

### 5.3 下一章依赖

06.4 用 ast 给代码建「符号 → 位置」的索引，和本章一样是精确查找。
