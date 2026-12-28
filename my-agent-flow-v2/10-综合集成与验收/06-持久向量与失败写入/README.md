# 第 10.6 章　持久向量与失败写入

[学习卡 10.6](%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.6.md)

[第十篇目录](../README.md) · [上一章：离线逐题回归](../05-离线逐题回归/README.md) · [第一工程 06.2 向量检索](../../06-知识库与代码理解/02-Embedding%20与向量检索/README.md) · [下一章：数据集身份与旧库迁移](../07-数据集身份与旧库迁移/README.md)

假设块 d 已写入 [1,0]，同方向查询得 1。新模型产出 [NaN,0]，覆盖后即使查询仍然正常，也可能得到 NaN。此章的验收结果是拒绝这次写入，关闭连接后仍能读到 d 原来的八个字节，查询仍得 1。

## 批量写入的提交点

将一批写入按校验、编码、声明维度、执行 SQL、提交五步展开。第一行成功执行 SQL 仅对本事务可见；后续行失败时整批应撤销。查询旧行能验证已有数据未被覆盖，再查询新行才能发现意外留下的半批结果。

## 先理解写入路径

在 EvoFlow 的 `VectorStore.init` 里先看数据集维度从哪里取得，再跟到 `insert_many` 和 `recall`。上游使用 sqlite-vec 虚表；本课程项目把 float32 存入普通 SQLite 表，在 Python 中算余弦。旧数据的宽度推断、数值拒绝、整批失败回滚与读坏行时报告 ID，是可在标准 SQLite 上验证的要求。查阅日期 2026-12-28。[EvoFlow 建表](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L107) · [批量入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L184) · [召回入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L245)

回看《向量嵌入模型选择》：同维的不同模型也可能用不同的坐标轴。为块保留可重读的原文与模型版本，才能在换模型时重建。06.2 的内存索引在进程内保存数值；这里还需定义落盘宽度、舍入、维度登记和故障后的可见性。[旧笔记的模型选择](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/03_embeddings_vectordb.md#向量嵌入模型选择)

### 数据怎样走

1. 嵌入提供者产生一维实数序列。VectorStore 核对目标维度并转换成 float32。
2. 合法批次共用数据库事务。提交之前，其他连接仍只能读到旧行。
3. 请求召回时，逐行核对宽度与有限值，将文档和查询归一化，用点积得到排序分数。
4. 数据库连接关闭后，新的 VectorStore 从持久记录读维度。损坏数据的报错提供行标识，恢复需要可信的原文或备份。

## 按依赖写入 {#implementation}

工作目录为第二工程 `my-agent-flow/backend/`。从空目录开始时，先按[第二工程基线](../../03-工具与行动/03-stage-baseline.md)建包，从 [07.1](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project) 到 10.5 保留全部代码与测试。本章复用 `config.paths.get_paths` 及 `reset_paths_cache`。第一工程的文件和虚拟环境仍在自己的目录。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/
│   ├── config/paths.py                       已有
│   └── knowledge/
│       ├── __init__.py
│       ├── owned/{__init__.py,db.py}         连接和事务
│       └── vector/{__init__.py,sqlite_vec.py} 维度、BLOB、召回
└── tests/chapters/test_persistent_vector_contract.py
```

1. [连接与提交](./01-连接与提交.md)：先让回滚和重开可观察。
2. [字节与持久维度](./02-字节与持久维度.md)：建表、验证 BLOB，重开空表也能读到登记的维度。
3. [写入、召回与故障验证](./03-写入召回与故障验证.md)：接入整批替换、零向量与坏行检查，再运行公开接口测试。

## 验收与排查

**步骤 1 · 定向验证**　预计 16 项，覆盖两种写入失败位置、旧行、浮点边界、重开与独立进程。

```bash
uv run pytest tests/chapters/test_persistent_vector_contract.py -q
```

**步骤 2 · 累计回归**　保留 10.5 的逐题比较，再验证重开后的向量和批次回滚。

```bash
uv run pytest -q
```

| 观察到的结果 | 下一步核对 |
|---|---|
| 第一次打开旧库就报 mixed legacy dimensions | 用只读连接核对各行 BLOB 字节数和源文档版本，保留旧库现场 |
| 补写失败后结果变化 | 先查旧 ID 的原始 BLOB，再查批次中是否提前提交 |
| 召回报告 non-finite stored component | 记录数据集与块 ID，由可信原文重新编码到新索引 |
| 数值正常但换模型后不相关 | 确认整个库和查询使用相同模型与预处理版本，验证新库后再切换 |
