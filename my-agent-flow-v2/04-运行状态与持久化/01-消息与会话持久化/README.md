# 第 04.1 章　消息与会话持久化

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 04.1](./学习卡-04.1.md)** · 上一章：[03.8 工具搜索与按轮绑定](../../03-工具与行动/08-工具搜索与按轮绑定/README.md) · 下一章：[04.2 Checkpoint 与恢复](../02-Checkpoint%20与恢复/README.md)

**把同一个临时库文件交给下一个解释器，检查它能接着哪一条消息写。** 01.2 已经实现会话与消息仓储。本章增加一个测试文件，先观察连接关闭，再让写方真正退出。在 03.8 的 143 项基础上新增 3 项，本章累计 146 项。

## 0. 前置与目录结构

`get_db()` 在当前解释器内缓存一个连接。`close_db()` 关闭它并清空缓存，调用它的 Python 程序还可以执行下一行。文件的生命周期更长。写入函数在返回前执行 `commit()`，后来连接同一文件的读方才能看到这些已提交的行。`:memory:` 则把库的生命周期限定在这个连接上。

```text
backend/
├── packages/harness/agentflowbot/persistence/
│   ├── __init__.py                  沿用，init_schema 负责建表
│   ├── db.py                        沿用，选路径、缓存和关闭连接
│   ├── chat_message_repositories.py  沿用，追加消息、提交、按 seq 排序读回
│   └── session_repositories.py       沿用，保存会话标题、列出会话
└── tests/persistence/test_ch04_01_restart.py  本章新增，组织三个对照
```

库路径按以下顺序选择：`AGENTFLOWBOT_DB_PATH` 指定文件，`AGENTFLOWBOT_DATA_DIR` 指定存放默认文件的目录，最后才用用户目录。测试采用第一项。`check_same_thread=False` 允许线程共享进程内连接，`db_connection_lock()` 用于同一进程内的互斥。每个新解释器都有自己的锁和连接缓存。

## 1. 功能与知识点

先读 EvoFlow 的 `backend/packages/harness/evoflow/persistence/chat_message_repositories.py`。从 `append_message` 的默认写入分支进入 `db.run_db_transaction`，找到最外层事务中的 `db.commit()`，再看 `list_messages` 从连接查询哪些行。教学工程的 `append_message` 直接在方法内提交，`upsert_session_row` 另外提交会话标题；两条消息和标题分别写入。本实验观察三次业务写入均已提交后的状态。[上游消息仓储](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/chat_message_repositories.py#L889) · [上游事务提交](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/db.py#L441)

读 [agent-learning 的《短期记忆：对话历史管理》](../../../agent-learning/chapter_memory/02_short_term_memory.md)“策略一：全量保留”一节。该示例用历史数组维持对话顺序。若解释器已结束，原数组也随之消失。这里把顺序记为文件中的 `(thread_id, seq)`，新建连接便能查回同一段对话。

## 2. 最小实现 {#implementation}

1. 读 [01 库连接](./01-库连接.md)。实验给每个子进程传入明确的临时文件路径。比较一次 `close_db()` 前后哪个对象消失、哪个文件还在。
2. 读 [02 消息表](./02-消息表.md) 和 [03 会话表](./03-会话表.md)。跟读 `INSERT … SELECT … RETURNING seq → commit → 返回序号`，再找按 `thread_id` 查询并按 `seq` 排序的位置。
3. 按 [04 连接与进程测试](./04-测试-2个用例.md#process-restart) 写入完整测试文件。父测试顺次启动写方、读方和空库对照。只有写方已退出且退出码为 0，才让读方打开原文件。

## 3. 内嵌测试

| 观察 | 动作 | 可以据此判定 |
|---|---|---|
| 同 PID、同文件 | 原用例写两条，关闭并重新取得连接 | 标题与两条消息可回读，追加得到 3 |
| 同 PID、新内存连接 | 关闭第一个 `:memory:`，在第二个连接查询原表 | 查询抛出 `no such table`，表本身已消失 |
| 不同 PID、同文件 | 写方退出，读方先读后写 | 会话 ID、标题、两个序号、角色和正文均匹配，第三条序号为 3 |
| 同一套接口、不同文件 | 第三个子进程仅初始化新文件的表，再查询同一会话 | 会话列表和该会话的消息列表都为空 |

## 4. 验收

在读者工程 `AgentFlowBot/backend` 运行本章三个测试，`-s` 会展示父测试取得的退出码和子进程返回的观测值。

```bash
uv run pytest tests/persistence/test_ch04_01_restart.py -q -s
```

在同一目录运行阶段累计测试。止于 04.1 时应为 146 项。

```bash
make test
```

## 5. 完整化与边界

若同一进程换路径后仍读到旧行，先检查旧连接是否已经 `close_db()`。若跨进程读回空列表，先比较写方和读方的数据库文件，再核对写方退出码、会话 ID 及写入方法的提交点。`updated_at` 会随写入时间变化，验收比较稳定的 ID、标题、消息内容和序号。

本实验使用本机文件、顺序执行和正常退出，只覆盖已成功提交的归档。写入途中崩溃、突然断电、两个进程并发争写都需要另外的故障或并发证据。04.2 将单独观察图的检查点和下一步执行位置。
