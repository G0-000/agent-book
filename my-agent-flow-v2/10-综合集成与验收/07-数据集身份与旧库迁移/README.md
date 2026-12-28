# 第 10.7 章　数据集身份与旧库迁移

[学习卡 10.7](%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.7.md)

[第十篇目录](../README.md) · [上章：持久向量与失败写入](../06-持久向量与失败写入/README.md) · [10.4 SQLite 一致快照](../04-SQLite备份与恢复/README.md) · [10.8 共享连接与嵌套事务](../08-共享连接与嵌套事务/README.md#implementation)

10.6 让一个块的坏输入无法覆盖原字节。现在考虑两个独立资料集都有一条名为 `intro` 的块。它们可以选用不同的维度，也要能分别替换、查询、清空。程序重启后，这两个名字还要指回原来的两份记录。

## 迁移为什么要求归属清单

旧表的物理列可以相同，行却未必属于同一个逻辑数据集。先核对清单覆盖的 ID、归属和旧维度，再在同一事务写入新布局。故意删掉一条证明，验收失败后旧库应仍可检查，不应由工具猜测缺失的所有者。

## 读源码，再定义身份

沿 EvoFlow 的 `_vectors_table_for → VectorStore.init → insert_many / recall` 阅读。上游按 dataset 选择 sqlite-vec 虚表，维度属于该表。这条路径解释了为什么调用方要绑定一个数据集。此处的 SQLite 普通表、可逆名称和离线迁移是 my-agent-flow 的扩展。回看旧笔记 ChromaDB 一节：先以 collection 名打开集合，再在集合内给文档编号。这正是这里要保留的两级身份。查阅于 2026-12-28。[EvoFlow 表选择](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L51) · [EvoFlow 初始化](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L107) · [旧笔记的 collection 示例](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/03_embeddings_vectordb.md#L112)

| 需要判定什么 | 依据 | 判错的后果 |
|---|---|---|
| 本次操作属于哪个集合 | 调用者给出的完整 Unicode 字符串；大小写、组合字符、标点都是身份的一部分 | 另一集合的同名块可能受影响 |
| 同一 ID 重开后用哪张表 | UTF-8 原字节的小写十六进制，固定版本前缀，维度另有持久登记 | SQL 标识符折叠或手工清洗会丢失原名差异 |
| 旧库某行应当归谁 | 独立可信的原始索引清单，逐行匹配 dataset、chunk ID 与原向量摘要，再核对块、文档和知识库目录 | 目录只说明块的归属，无法单独识别旧向量的最后一次写入 |
| 哪一次切换已经完成 | 同一事务原样复制字节、归档旧表、占住旧名并写收据 | 新旧进程可能各自继续写到不同位置 |

## 依次实现 {#implementation}

以第二工程 10.6 已通过的持久向量回归为起点，工作目录为 `my-agent-flow/backend/`。从空目录起步时先走[第二工程基线](../../03-工具与行动/03-stage-baseline.md)，依次完成 07.1 至 10.6。已有的 `owned/db.py` 提供事务，`sqlite_vec.py` 提供 float32 解码和余弦。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/knowledge/owned/{db.py,wal.py}  并发首次连接
├── packages/harness/myagentflow/knowledge/vector/
│   ├── dataset_layout.py       逻辑 ID、物理表名与旧入口
│   ├── sqlite_vec.py           VectorStore 对外读写
│   └── migrate_dataset.py      操作者显式指定库与清单
└── tests/chapters/
    ├── test_persistent_vector_contract.py   原有数值与事务回归
    └── test_vector_dataset_identity.py     目录证明、独立回读与中断恢复
```

1. [标识与公开操作](./01-标识与公开操作.md)给每个数据集绑定稳定表名，再让所有公开操作沿同一身份工作。
2. [归属证据与迁移](./02-归属证据与迁移.md)把旧目录、独立来源和一次提交连起来。旧表存在时，普通打开会留下诊断。
3. [回滚、重开与验收](./03-回滚重开与验收.md)从教学用输入制作旧库和独立清单，运行命令行迁移，再从第二条连接检查归档、维度和目标行。

## 验收与排查

1. 运行身份隔离与迁移的 19 项回归。其中一个子进程在收据写入时硬退出 29；父进程从头打开数据库并重试。

```bash
uv run pytest tests/chapters/test_vector_dataset_identity.py -q
```

2. 从第二工程目录运行累计回归，确认身份隔离与前章持久化用例一起通过。

```bash
uv run pytest -q
```

看到 `offline ownership migration required` 时，先保存一致快照并盘点仍在使用旧程序的进程。看到 `original bytes unverified` 或 `unproven catalogue ownership` 时，应向原始文档、索引导出或版本化备份取证。在缺少可信资料或同一旧块已被覆盖时，保留原库，另建隔离新库从已确认的原文重建。哈希校验本身不证明是谁生成了清单。
