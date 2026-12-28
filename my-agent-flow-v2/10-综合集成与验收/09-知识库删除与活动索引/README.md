# 第 10.9 章　知识库删除与活动索引

[学习卡 10.9](%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.9.md)

下一章用检查点里的工具回执核对用户轮边界。[10.10 每个用户请求的工具批次](../10-每个用户请求的工具批次/README.md#implementation)

[第十篇目录](../README.md) · [上章：共享连接与嵌套事务](../08-共享连接与嵌套事务/README.md) · [10.7 数据集身份与旧库迁移](../07-数据集身份与旧库迁移/README.md)

删除一本手册后，目录显示空，但相似度查询还能找到它的段落。打开另一条连接也能读到原来的字节。同 ID 重建手册，原来的 2 维登记又挡住了新选的 3 维。本章的成功条件是目录、活动向量和维度在同一个提交点退出，另一库仍能召回自己的块。

## 相同名称的两代索引

删除先处理目录、块、图、活动向量以及维度登记，再提交整次变更。重建后 ID 可以相同，但生命周期已经改变；旧实例仍握有此前的编码结果，只有写入时核对代际才能挡住迟到数据。另开连接检查可见状态，可以排除只清了本实例缓存的假象。

## 从删除入口理解数据的寿命

EvoFlow 的 `delete_base` 在中央数据库标记目录删除，随后在资料库自己的连接上调用 `_purge_base_documents`。逐文档的 `purge_document_index` 先取块 ID，清理全文和向量索引，再删块。入口还取消任务、清理 blob。这条链跨资源。第二工程沿用“从所有者找到派生数据”的设计，只处理同一个 SQLite 文件，采用物理删除活动表和单个写事务。查阅于 2026-12-29。[EvoFlow 删除入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/service.py#L1419) · [文档索引清理](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/retrieve.py#L61)

回看旧笔记“核心概念”中的块与 Embedding。分块和向量是为检索生成的副本，仅检查资料库列表无法判定检索结果。10.7 的归档则用来核对迁移历史，不应出现在召回路径。[RAG 的概念与工作原理](../../../agent-learning/chapter_rag/01_rag_concepts.md)

| 数据 | 删除成功后另一连接应看到的状态 |
|---|---|
| 目录、文档、文件夹、块、图节点及边 | 此 kb_id 的活动行都消失 |
| 精确编码的向量表及其维度登记 | 两者都消失。相似名字各自保有原表和原字节 |
| 库的代号 | 留下退役标记。重建时产生新代号，旧实例不能写入新库 |
| 别名守卫、迁移收据、旧归档与备份 | 保留作核对；归档没有召回入口 |

SQLite 同时只允许一个写事务。根层先申请写者，删除期间另一条读连接仍看见完整的旧版本。根提交后，新读事务才能看见完整的新版本。若调用方已经持有事务，10.8 的保存点把最终决定留给外层。[SQLite 事务与可见性](https://www.sqlite.org/lang_transaction.html)

## 顺序实现 {#implementation}

工作目录为 `my-agent-flow/backend/`。第一次学习请从[第二工程基线](../../03-工具与行动/03-stage-baseline.md)建空目录，再按 07.1 至 10.8 累加，先确认上一章共享连接的提交与回滚用例通过。课程精简上传按段落建块，便于用同一篇短文观察删除。实际项目另有 Markdown 标题、token 预算与索引文本。两个实现在活动索引、删除事务和回归断言上采用相同代码。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/knowledge/
│   ├── owned/{schema.py,ids.py,db.py,service.py,kg.py}
│   └── vector/{dataset_layout.py,lifecycle.py,sqlite_vec.py}
└── tests/chapters/test_knowledge_lifecycle.py
```

1. [目录与块](./01-目录与块.md)
2. [索引身份与退役](./02-索引身份与退役.md)
3. [向量读写的有效期](./03-向量读写的有效期.md)
4. [文档和图的删除入口](./04-文档和图的删除入口.md)
5. [回滚与重建](./05-回滚与重建.md)

## 运行与验收

1. 定向运行本章 12 项，观察旧实例、旧表归属和独立连接读回。

```bash
uv run pytest tests/chapters/test_knowledge_lifecycle.py -q
```

2. 累计验证共享连接、旧实例迟到写入和数据集重建。测试创建临时 SQLite 文件，只使用样本向量。

```bash
uv run pytest -q
```

遇到 `retired`，先核对目录是否已删。遇到 `stale`，先确认工作属于新目录，再用新实例重新取输入；迟到的结果应丢弃。出现 `offline ownership migration required` 或 `without catalogue owner` 时，保留原库与备份，在副本逐行核对来源。10.7 的迁移只接收有目录证据和独立清单的旧表。已有无主 v2 表不会自动收编；可以选新 ID 从原文重建。

本协议要求同一文件的读写进程同时升级。旧二进制、直接 SQL、跨文件 blob 和外部任务不受本代号约束。备份、旧归档及文件空闲页可能仍含历史字节，本章验证的是活动召回和事务恢复。
