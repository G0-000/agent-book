# 第 04.1 章　消息与会话持久化

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 04.1](./学习卡-04.1.md)** · 上一章：[03.8 工具搜索与按轮绑定](../../03-工具与行动/08-工具搜索与按轮绑定/README.md) · 下一章：[04.2 Checkpoint 与恢复](../02-Checkpoint%20与恢复/README.md)

**一句话**：进程重启后历史还在：靠的不是内存，是落盘的 SQLite 文件；本节不写新代码，用测试证明「换进程仍能回读」。

本章**0 个新代码文件；1 个测试文件**，收口线从 132 涨到 **134 passed**。

## 0. 前置与目录结构

**前置**：01.2 的 `init_schema` / `append_message` / `list_messages` / `upsert_session_row`。

**本章结束后你能**：

- 说出库路径优先级：`AGENTFLOWBOT_DB_PATH` → `AGENTFLOWBOT_DATA_DIR` → `~/.agentflowbot/agentflowbot.db`
- 解释 `check_same_thread=False` 和 `db_connection_lock()` 为什么同时存在
- 用 `close_db()` 模拟进程退出

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/persistence/
├── ✅ db.py                              get_db / close_db / db_connection_lock
├── ✅ chat_message_repositories.py       append_message / list_messages
├── ✅ session_repositories.py             upsert_session_row / list_sessions_for_ui
tests/persistence/
└── ⏩ test_ch04_01_restart.py            2 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `db.py` | 唯一的连接入口：按环境变量定路径、单连接、线程锁 | `persistence/` 下的连接管理 |
| 02 | `chat_message_repositories.py` | `chat_messages(thread_id, seq, role, content, created_at)` 的读写 | `persistence/` 消息仓储 |
| 03 | `session_repositories.py` | `sessions` 的 upsert 与 UI 列表 | `persistence/` 会话仓储 |
| 4 | `test_ch04_01_restart.py` | 2 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 内存库 vs 文件库 | `sqlite3.connect(":memory:")` vs 路径 | 练习用内存库避免留文件；真实项目要落盘 |
| seq 接续 | `MAX(seq)+1` | 重启后计数靠查询，不靠内存变量 |
| 线程锁 | `db_connection_lock()` 包住写操作 | 多线程共享单连接时 `check_same_thread=False` 不负责互斥 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 单连接 + 锁 vs 每线程一连接 | 单连接 | 并发写串行 | 高并发换连接池 |
| SQLite vs Postgres | SQLite | 单机 | 多实例时换 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | 设置 `AGENTFLOWBOT_DB_PATH` 指向临时文件 | `get_db()` 打开的是文件 | `persistence/` |
| 2 | 写 2 条 → `close_db()` → 再 `get_db()` | seq 从 3 接续 | — |
| 3 | 对照内存库 | `:memory:` 关闭即丢 | — |
| 4 | 2 个用例 | 134 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `db.py` | [01 库连接](./01-库连接.md) | `get_db`、`close_db`、`db_connection_lock` |
| `chat_message_repositories.py` | [02 消息表](./02-消息表.md) | `init_schema`、`append_message`、`list_messages` |
| `session_repositories.py` | [03 会话表](./03-会话表.md) | `upsert_session_row`、`list_sessions_for_ui` |
| `test_ch04_01_restart.py` | [04 测试-2个用例](./04-测试-2个用例.md) | 2 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（2 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_restart_keeps_messages_and_session` | 重启后历史丢了或 seq 重排 | 2 条仍在；新写入 seq=3 |
| 2 | `test_in_memory_db_is_lost_on_close` | 把内存库当持久化 | 关闭后 0 条 |

**132 + 2 = 134 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（04.1 收口时 134）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 设置 `AGENTFLOWBOT_DB_PATH` 指向临时文件 | ✅ | `get_db()` 打开的是文件 |
| 2 写 2 条 → `close_db()` → 再 `get_db()` | ✅ | seq 从 3 接续 |
| 3 对照内存库 | ✅ | `:memory:` 关闭即丢 |
| 4 2 个用例 | ✅ | 134 passed |

## 5. 完整化与边界

### 5.1 坑：测试间共用全局连接

测试 A 把连接指向临时文件，没 `close_db()`，测试 B 拿到 A 的连接。**规则**：每个改了库路径的测试在结尾调 `close_db()`，并还原环境变量。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 迁移脚本 | 表结构固定 | 09 篇 |
| 连接池 | 单连接够用 | 按需 |

### 5.3 下一章依赖

04.2 的 `TurnStateStore(conn)` 和本章共用同一个连接；05 篇的表也建在同一个库里。
