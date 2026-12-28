# 第 10.8 章　共享连接与嵌套事务

[学习卡 10.8](%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.8.md)

[第十篇目录](../README.md) · [上章：数据集身份与旧库迁移](../07-数据集身份与旧库迁移/README.md) · [10.4 一致快照](../04-SQLite备份与恢复/README.md) · [10.9 知识库删除与活动索引](../09-知识库删除与活动索引/README.md#implementation)

一次操作登记资料库并写入第一个向量。任一步失败，另一连接应继续看到原来的目录和向量。上章保证一批向量写入会回滚；组合两个已经能单独提交的函数时，须再确定谁有权提交。基线中，外层写入 `outer-before`、内层插入 `vector-before`、外层抛异常后，两行仍能从独立连接读回。

## 谁拥有最后一次提交权

外层持有连接和事务，内层保存点允许局部恢复。释放内层保存点后，外层仍可回滚所有修改。分别用当前连接、新连接观察，然后用进程中断代替正常退出；这三种读取时机解释了为什么内部缓存不能提前记住未提交的维度。

## 先读调用链与提交点

EvoFlow 的 `run_db_transaction` 区分最外层和内层。根调用取得写事务，在函数返回后提交；嵌套调用建立保存点，失败时回到该点并释放。上游用深度和回调管理事务，还提供重试策略。my-agent-flow 练习沿用这一分层，在 Owned Knowledge 的同步上下文上实现，同时验证 Python 取消和实例状态。查阅于 2026-12-28。[EvoFlow 提交及保存点](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/db.py#L441) · [SQLite 保存点与嵌套规则](https://www.sqlite.org/lang_savepoint.html)

从实际仿写项目的 `knowledge/owned/service.py` 跟读 `create_base → db → get_base → db`；向量路径是 `VectorStore.insert → insert_many → dim → init`，随后批量写入又取得同一连接。这解释了为什么一个可重入锁仍不足以保证组合调用的原子性：锁决定谁能用连接，事务决定谁能发布更改。课程在 10.7 的小型连接模块上练习，真实项目另外验证目录服务的组合调用。回看 10.4 的 WAL 快照，用另一连接观察已提交结果，同样适用于本章。

| 离开哪一层 | 正常返回 | 发生异常或取消 |
|---|---|---|
| 根事务 | COMMIT；其他连接新开的读事务能看到全部写入 | ROLLBACK；先前已提交的内容保留 |
| 内层保存点 | RELEASE；根仍可撤销这些行及表结构 | ROLLBACK TO，再 RELEASE；调用方若捕获异常，可以从该点继续写 |
| 首次向量初始化 | 根提交后实例可以缓存维度；内层只把本次维度返回给调用方 | 重新使用同一实例时按库中当前登记决定维度 |

## 顺序实现 {#implementation}

工作目录是第二工程 `my-agent-flow/backend/`。从空目录起步先建[第二工程基线](../../03-工具与行动/03-stage-baseline.md)，再从 07.1 顺序做到 10.7。先确认 10.7 的数据集身份与旧库迁移用例通过。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/knowledge/
│   ├── owned/db.py          共享锁、根事务、保存点
│   └── vector/sqlite_vec.py 初始化的维度何时可缓存
└── tests/chapters/test_owned_transactions.py
```

1. [根事务与保存点](./01-根事务与保存点.md)把事务控制放到连接所有者，先验证内层失败可捕获。
2. [初始化与实例状态](./02-初始化与实例状态.md)让第一次建表也服从外层提交；回滚后复用同一个向量实例。
3. [可见性与中断](./03-可见性与中断.md)从另一个连接读原始行和向量字节，再测试线程、任务取消与进程退出。

## 运行与验收

1. 运行本章 13 项定向回归。

```bash
uv run pytest tests/chapters/test_owned_transactions.py -q
```

2. 在同一工程累计验证旧库迁移、嵌套事务和失败回滚。

```bash
uv run pytest -q
```

提交前能从新连接看到未完成写入时，先检查内部调用是否直接执行了 commit。回滚后复用实例报缺表时，检查是否把内层 RELEASE 当作持久化成功。在 WAL 模式下，另一个已经开始的读事务可能继续看到旧快照；验收每次打开新的只读连接。
