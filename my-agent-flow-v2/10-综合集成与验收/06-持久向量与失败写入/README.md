# 第 10.6 章　持久向量与失败写入

[学习卡 10.6](%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.6.md)

[第十篇目录](../README.md) · [上一章：离线逐题回归](../05-离线逐题回归/README.md) · [第一工程 06.2 向量检索](../../06-知识库与代码理解/02-Embedding%20与向量检索/README.md) · [下一章：数据集身份与旧库迁移](../07-数据集身份与旧库迁移/README.md)

假设块 d 已写入 [1,0]，同方向查询得 1。新模型产出 [NaN,0]，覆盖后即使查询仍然正常，也可能得到 NaN。此章的验收结果是拒绝这次写入，关闭连接后仍能读到 d 原来的八个字节，查询仍得 1。

## 第一次写入失败，为什么空表还记得维度？ {#first-batch}

换一个全新的库，创建 `VectorStore("notes", 2)`，第一批依次给出 `[0, 1]` 和 `[NaN, 0]`。第二项会被拒绝。若断定“零行就能改用三维”，重开后的第一次重试就会失败。

下面跟踪课程版的首次调用。假设**没有外层事务**，也没有其他写者。分别看维度表里的登记和向量表里的行。

| 执行到哪里 | 新开的只读连接能看到什么 |
|---|---|
| 只构造实例 | 此时尚未创建库文件，先检查文件是否存在 |
| `insert_many → self.dim → init()` | 初始化建表、登记并提交。生成器第一次 `yield` 前已是二维、零行 |
| 逐项调用 `_pack_vector`，第二项含 NaN | 第一项仅编码到内存，行写入还没开始。关连接再开仍是二维、零行 |
| 同名改三维，再按原二维重试 | 三维请求与登记冲突。二维合法批次才执行 `executemany`，提交后读到一行 |
| 另用 `control` 写入同一组三维分量 | 这个名字对应另一张新表，可以登记三维并成功写入 |

**整批回滚保护的是本批向量行。** 若整批都能编码，最后一条 SQL 却失败，同一事务里先前执行的更新和新增也要撤销。先查旧块原始字节，再查新块是否残留。首批遇到 NaN 时根本没执行行替换，之前提交的维度会保留。

本章只练习独立调用。到 [10.8 根事务与保存点](../08-共享连接与嵌套事务/README.md#implementation) 再把多个操作放进同一个外层事务。那时内层释放保存点后，外层仍可回滚登记和行写入，其他连接要等根事务提交后才能读到这些变化。

## 先理解写入路径

EvoFlow [创建数据集](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/service.py#L209) 时先写入数据集记录，再显式调用 `VectorStore.init`。它经 `_resolve_or_create_dataset` 取得宽度，再由 `_ensure_vectors_table` 建 sqlite-vec 虚表。后续[导入文档](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/processor.py#L393) 时，处理器将块 ID 和嵌入结果配成列表交给 `insert_many`。

上游 [dim 属性](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L101) 只取已知维度，未知时提示先初始化。课程版让首次读取 `dim` 触发初始化，把 float32 存入普通 SQLite 表，在 Python 中算余弦。旧数据的宽度推断、数值拒绝、整批失败回滚与读坏行时报告 ID，是可在标准 SQLite 上验证的要求。源码核对日期 2026-12-31。[EvoFlow 建表](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L107) · [批量入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L184) · [召回入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L245)

回看《向量嵌入模型选择》：同维的不同模型也可能用不同的坐标轴。为块保留可重读的原文与模型版本，才能在换模型时重建。06.2 的内存索引在第一次 `add` 成功后固定维度。这里的持久索引需要先知道每行应占多少字节，才能检查输入。因此两者在首次失败后留下的状态不同。[旧笔记的模型选择](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/03_embeddings_vectordb.md#向量嵌入模型选择)

### 数据怎样走

1. 写入入口先确定目标维度，再取出嵌入提供者生成的序列，逐项检查长度和有限值并编码成 float32。
2. 非空批次全部编码成功后才进入行写入事务。提交前其他连接仍只能读到此前已提交的行。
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
3. [写入、召回与故障验证](./03-写入召回与故障验证.md)：接入整批替换、零向量与坏行检查，再做[首批坏输入实验](./03-写入召回与故障验证.md#first-batch-test)。

## 验收与排查

**步骤 1 · 定向验证**　预计 17 项，覆盖首次登记、输入与 SQL 两种失败、旧行、浮点边界和跨进程重试。

```bash
uv run pytest tests/chapters/test_persistent_vector_contract.py -q
```

**步骤 2 · 累计回归**　按当前第二工程正文从基线累建到本章，10.5 预计 461 项（含 08.2 新增 13 项、09.3 新增 2 项与 09.4 新增 10 项），加上本章 17 项，预计 478 项通过。

```bash
uv run pytest -q
```

| 观察到的结果 | 下一步核对 |
|---|---|
| 空表重开报 `stored 2, requested 3` | 只读查询该表在 `kb_vector_dimensions` 的登记。按原宽度重试，换模型则另建索引并从原文重算 |
| 第一次打开旧库就报 mixed legacy dimensions | 用只读连接核对各行 BLOB 字节数和源文档版本，保留旧库现场 |
| 补写失败后结果变化 | 先查旧 ID 的原始 BLOB，再查批次中是否提前提交 |
| 召回报告 non-finite stored component | 记录数据集与块 ID，由可信原文重新编码到新索引 |
| 数值正常但换模型后不相关 | 确认整个库和查询使用相同模型与预处理版本，验证新库后再切换 |
