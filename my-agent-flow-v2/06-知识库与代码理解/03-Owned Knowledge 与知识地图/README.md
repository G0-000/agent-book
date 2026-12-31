# 第 06.3 章　Owned Knowledge 与知识地图

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 06.3](./学习卡-06.3.md)** · 上一章：[06.2 Embedding 与向量检索](../02-Embedding%20与向量检索/README.md) · 下一章：[06.4 Workspace 代码索引](../04-Workspace%20代码索引/README.md)

先登记一个待办“核实依赖”，再写入已经存在的事实 `agent uses uv`。写入返回 `False`。如果这时取消整轮，待办还在吗？能否撤销，取决于这两次写入之间有没有人提交同一条连接上的事务。

## 0. 前置与目录结构

沿用自己的 `AgentFlowBot/backend/`，以下路径都从这里算起。先读 [04.1 的 SQLite 连接](../../04-运行状态与持久化/01-消息与会话持久化/README.md)、[05.1 的写事务与保存点](../../05-长期记忆与资产/01-长期记忆写入：atom%20与%20namespace/00-写事务与保存点.md)和 [05.5 的事项](../../05-长期记忆与资产/05-产物、事项与反思/README.md)。06.1、06.2 帮你理解文本召回，本章可以直接录入事实。

```text
packages/harness/agentflowbot/
├── memory/transaction.py          已有 write_scope
├── memory/assets.py               已有 AssetStore.open_item，练习用
└── knowledge/owned.py             新建 TripleStore
tests/knowledge/test_ch06_03_owned.py  新建 7 个测试函数，收集 17 项
```

## 1. 功能与知识点

### 从 EvoFlow 的一次查询往回读 {#source}

2027-01-01 按本地官方仓库提交 `c09c3b8cc9b534807cafaf8a2670eebb60324157` 核对。先找输入和输出，再看数据从哪里来。

1. [路由登记](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/router_registry.py#L168)指向 [search](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/knowledge_owned.py#L596-L606)。它检查知识库可见性，把库 ID、问题和模式等交给 [service.search](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/service.py#L3137)。[启用图且模式匹配时](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/service.py#L3285-L3305)，服务尝试补充已有候选中缺少的块。
2. [kg.search_graph_chunks](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/kg.py#L257-L280) 先找实体，再由 [neighbor_chunk_ids](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/kg.py#L215-L254) 收集种子和一跳邻居关联的块 ID，回查启用的文本块。这里返回检索候选。`retrieve.py` 的 [search_keyword](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/retrieve.py#L118) 做关键词搜索，`vector_index.py` 的 [recall_ids](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/vector_index.py#L100) 做向量召回。
3. 再回到写入端。[kg_rebuild](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/knowledge_owned.py#L835-L845) 提交任务，[工作进程](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/worker.py#L118-L122) 调用 [run_kg_extract](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/kg_pipeline.py#L120-L134)。可选模型抽取，未得到三元组时再用启发式规则。[kg.add_triples](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/kg.py#L153-L172) 通过 `upsert_node`、`upsert_edge` 写[节点和边](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/schema.py#L282-L305)，由 [_kg_conn](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/kg.py#L23-L36) 选库。

### 把问题缩到一条事实

教学工程只建一张表。手写 `agent uses uv` 和 `uv type package manager`，按宾语查 `uv` 只命中第一条，按邻居查 `uv` 能从两条记录取到对端。做完[一跳演示](./学习卡-06.3.md#demo)再读 [agent-learning 的 GraphRAG 小节](../../../agent-learning/chapter_rag/06_paper_readings.md#graphrag-知识图谱增强的-rag)。想一想，手里已有两条关系时，为什么可以先省去模型抽取？换成跨文档的全局问题，一跳结果又缺了哪些证据？

### 谁能决定提交 {#ownership}

调用者提供并关闭连接。事务由开启它的一层负责。复合主键只比较主语、谓语、宾语。对正常字符串输入，`upsert` 返回 `True` 表示本次确实插入了一行，重复返回 `False` 并保留最早的 `source`。两种返回值都不能单独证明提交结果。

| 进入写方法时 | 成功退出 | 可恢复异常退出 |
|---|---|---|
| 没有活动事务 | `write_scope` 执行 `BEGIN IMMEDIATE`，成功后提交本次操作 | 回滚本次事务并抛出异常 |
| 调用者已经 `BEGIN` | 建立并释放本次保存点，外层继续 | 回到保存点并释放，再把异常交给调用者 |

注意构造也会写库。即使表已存在或插入被忽略，直接调用 `conn.commit()` 也会提交整条连接上此前的事项。外层回滚只能撤销仍在事务中的修改。

## 2. 最小实现 {#implementation}

1. 按 [01 三元组存储](./01-三元组存储.md) 先建表和索引，再写入并核对首来源，最后填上组合查询和一跳邻居。
2. 跑[同一文件的两条连接](./学习卡-06.3.md#observe)，先预测回滚后能看到的待办和事实，再改成提交。
3. 按 [02 去重与事务测试](./02-测试-4个用例.md) 写测试，观察内层出错之后，调用者还能否继续这轮工作。

## 3. 内嵌测试

| 分组 | 项数 | 能观察到什么 |
|---|---:|---|
| 原内存用例 | 4 | 重复返回 False、首来源 doc-1、组合查询、双向邻居、建表幂等 |
| 独立调用 | 1 | 关闭重开能找到空表，写入后重开仍只有第一条事实 |
| 外层决定 | 8 | 首建、重复建、新增、重复分别配合提交和回滚，先前的事项不会提前可见 |
| 失败后重试 | 4 | 拒绝建索引或插入后保留先前事项，重试后仍由外层决定 |

## 4. 验收

1. 在自己的 `AgentFlowBot/backend/` 运行定向测试。应有 17 项通过。

```bash
.venv/bin/python3.12 -m pytest tests/knowledge/test_ch06_03_owned.py -q
```

2. 回归整个练习工程。按当前正文从 01.1 写到这里应有 303 项通过。

```bash
make test
```

3. 检查代码风格。应看到 `All checks passed!`。

```bash
make lint
```

[固定版](../README.md#本篇对应的代码)保留原 4 项，累计 230 → 234。上一轮正文为 286 → 290。本版增加 13 项文件库测试，累计 286 → 303。练习时要同时使用本章两份文件和前置章节的当前实现。

## 5. 完整化与边界

`source` 只记首来源，无法回答另一个文档是否也支持这条事实。删除原文不会自动撤回事实。本章没有鉴权、多跳推理或第三路接线，06.6 仍只融合词项和向量。下章用同样的精确查找思路定位代码符号，并观察索引何时过期。
