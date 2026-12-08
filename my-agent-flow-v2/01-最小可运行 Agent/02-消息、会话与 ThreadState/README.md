# 第 01.2 章　消息、会话与 ThreadState

[章节目录](../README.md#章节) · [agent_learning · 消息角色与状态合并](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/02_core_concepts.md)

**知识点**　角色描述消息的语义，线程键决定状态的归属，Reducer 决定新消息如何合并。

**动手观察**　用两个独立 thread 运行同一句问题，在测试里找出两组状态键。检查同线程合并后消息顺序是否仍正确。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 01.1 章建好 `backend/packages/harness/myagentflow/(未找到相对目标路径)`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── persistence/
    │               └── chat_message_repositories.py    ← 本章新建/修改
    └── tests/
        └── test_messages_minimal.py    ← 本章测试
```

## 1. 功能与知识点

### 功能

一次聊天会产生三份状态，各自解决不同问题：

1. **消息表**（`chat_messages`）：给人看、给审计看的事实记录；只追加、有 `seq`、可回读。
2. **会话表**（`sessions`）：会话列表与标题；`updated_at` 决定排序。
3. **ThreadState**（checkpointer）：给模型看的对话状态；`thread_id` 是键，图恢复时用它。

目标调用链是：先写 user 消息 → 跑图（带 checkpointer）→ 成功后写 assistant 消息。本章空目录练习只实现消息表仓储；没有实现 `/api/chat` 路由、双写、会话仓储或图检查点接线，不能把这些目标流程当成本章已完成代码。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 消息只追加 | 没有 UPDATE 消息正文的接口；修正靠插新消息 | 仓储只有 `append_message` |
| seq 必须由库算 | `MAX(seq)+1` 与插入在同一把锁里 | 并发插入不重号 |
| 「最近 N 条」要先倒序 | `ORDER BY seq DESC LIMIT ?` 再翻转 | `list_messages(limit=2)` 是最新两条 |
| 会话标题不覆盖 | `title` 只在非空时更新 | 第二轮不把标题改成第二句 |
| 两份事实源要分清 | 检查点给模型，消息表给人 | 本章只实现消息表读写；检查点快照为后续接线说明 |

**本章验收**：同 thread 追加三条 → `seq` 为 1/2/3，`list_messages(limit=2)` 返回第 2、3 条；图历史接线不属于本章已实现验收。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`ThreadState`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/thread_state.py#L77) → [`h:persistence/chat_message_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/chat_message_repositories.py)

先修知识与实验：[agent_learning · 消息角色与状态合并](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/02_core_concepts.md) · [篇级代码](../../01-%E6%9C%80%E5%B0%8F%E5%8F%AF%E8%BF%90%E8%A1%8C%20Agent/README.md#章节)

**与 EvoFlow 的差异**：

本章只实现消息表的追加、读取、计数和删除；会话列表与检查点重建留待对应章节接线，不将目标架构误写成本章已经完成的功能。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[/api/chat] --> B[upsert_session_row title=前40字]
    B --> C[append_message user]
    C --> D[build_graph + checkpointer]
    D --> E[模型回复]
    E --> F[append_message assistant]
    F --> G[list_messages 供前端/审计]
    D --> H[read_thread_state 只读快照]
    H --> I[checkpoint_id / values / metadata]
```

### 3.1 追加与读取

my-agent-flow/backend/packages/harness/myagentflow/persistence/chat_message_repositories.py
```python
# 文件：myagentflow/persistence/chat_message_repositories.py
# 作用：把一个 thread（会话）的消息按到达顺序存进 SQLite，供回读、计数、删除。
# 设计要点：
#   - (thread_id, seq) 是主键：同一会话内 seq 单调递增，天然保证顺序，不需要时间戳排序。
#   - 模块级 _db 是默认连接（内存库，仅用于练习）；测试可通过 conn= 参数传入自己的连接。
#   - SQLite 连接默认不允许跨线程使用，这里用 check_same_thread=False + 一把可重入锁自己保证串行。
import sqlite3
import threading
import time

# 默认连接：内存库，进程退出即消失。真实项目换成文件库或 Postgres。
_db = sqlite3.connect(":memory:", check_same_thread=False)
# 建表语句：thread_id 会话 id，seq 会话内序号，role 角色，content 文本，created_at 写入时间（秒）。
_db.execute("CREATE TABLE chat_messages (thread_id TEXT, seq INTEGER, role TEXT, content TEXT, created_at REAL, PRIMARY KEY(thread_id, seq))")
_db.commit()
# 可重入锁：append/delete 这类「读最大 seq 再写入」的两步操作必须在锁内完成，否则并发会拿到同一个 seq。
_lock = threading.RLock()

def create_message_table(db: sqlite3.Connection) -> None:
    """在给定连接上建消息表（已存在则跳过）。测试里对临时连接调用它。"""
    db.execute("CREATE TABLE IF NOT EXISTS chat_messages (thread_id TEXT, seq INTEGER, role TEXT, content TEXT, created_at REAL, PRIMARY KEY(thread_id, seq))")
    db.commit()

def get_db() -> sqlite3.Connection:
    """返回模块默认连接。调用方不传 conn 时都用它。"""
    return _db

def db_connection_lock():
    """返回全局写锁；对外暴露是为了让 append/delete 共用同一把锁。"""
    return _lock

def _next_seq(db: sqlite3.Connection, thread_id: str) -> int:
    """查当前会话最大 seq 并加 1；没有消息时从 1 开始。"""
    row = db.execute("SELECT COALESCE(MAX(seq), 0) FROM chat_messages WHERE thread_id = ?", (thread_id,)).fetchone()
    return int(row[0]) + 1
```

### 3.2 本章实现步骤

接续 01.1 初始化的练习根目录，不要重新建项目。创建仓储和测试目录，再按下方代码块顺序追加到同一个仓储文件；最后保存本章测试。测试验证不同 thread 的 seq 独立、limit 取最近消息以及删除只影响目标 thread。

```bash
mkdir -p backend/packages/harness/myagentflow/persistence backend/tests
touch backend/packages/harness/myagentflow/persistence/__init__.py
```

my-agent-flow/backend/packages/harness/myagentflow/persistence/chat_message_repositories.py

```python
def append_message(
    thread_id: str,
    role: str,
    content: str,
    *,
    conn: sqlite3.Connection | None = None,
) -> int:
    """追加一条消息并返回它的 seq；role 只允许 user/assistant/tool（由调用方保证）。"""
    db = conn or get_db()          # 没传连接就用模块默认连接
    with db_connection_lock():     # 「取 seq → 插入」必须原子，锁内完成
        seq = _next_seq(db, thread_id)
        db.execute(
            "INSERT INTO chat_messages (thread_id, seq, role, content, created_at) VALUES (?, ?, ?, ?, ?)",
            (thread_id, seq, role, content, time.time()),  # created_at 用 Unix 秒，便于排序和展示
        )
        db.commit()                # 立即提交：练习里不做事务合并
        return seq
```

读取、计数和删除也放在同一模块：

my-agent-flow/backend/packages/harness/myagentflow/persistence/chat_message_repositories.py
```python
def list_messages(thread_id: str, limit: int | None = None, *, conn: sqlite3.Connection | None = None) -> list[dict]:
    """按 seq 升序返回消息字典列表；给了 limit 就只取最后 limit 条（但仍按升序返回）。

    limit 的实现是「子查询倒序取 N 条，再外层正序排回来」：SQLite 没有 BOTTOM N 语法。
    """
    db = conn or get_db()
    sql = "SELECT seq, role, content, created_at FROM chat_messages WHERE thread_id = ? ORDER BY seq"
    params: tuple = (thread_id,)
    if limit is not None:
        sql = "SELECT seq, role, content, created_at FROM (SELECT seq, role, content, created_at FROM chat_messages WHERE thread_id = ? ORDER BY seq DESC LIMIT ?) ORDER BY seq"
        params = (thread_id, limit)
    rows = db.execute(sql, params).fetchall()
    # 行 -> 字典：上层只认字段名，不认列位置
    return [dict(zip(("seq", "role", "content", "created_at"), row)) for row in rows]

def count_messages(thread_id: str, *, conn: sqlite3.Connection | None = None) -> int:
    """返回会话的消息条数（做预算/统计用）。"""
    db = conn or get_db()
    row = db.execute("SELECT COUNT(*) FROM chat_messages WHERE thread_id = ?", (thread_id,)).fetchone()
    return int(row[0])

def delete_messages_for_session(thread_id: str, *, conn: sqlite3.Connection | None = None) -> int:
    """删除整个会话的消息，返回删掉的行数。"""
    db = conn or get_db()
    with db_connection_lock():
        cur = db.execute("DELETE FROM chat_messages WHERE thread_id = ?", (thread_id,))
        db.commit()
        return cur.rowcount
```

my-agent-flow/backend/tests/test_messages_minimal.py
```python
# 文件：backend/tests/test_messages_minimal.py
# 验证点：消息按 thread 隔离、seq 连续、limit 取最后 N 条、计数与整会话删除。
import sqlite3

from myagentflow.persistence.chat_message_repositories import (
    append_message, count_messages, create_message_table,
    delete_messages_for_session, list_messages,
)

def test_message_repository_is_scoped_by_thread():
    db = sqlite3.connect(":memory:")     # 每个测试自己的临时库，互不影响
    create_message_table(db)
    assert append_message("a", "user", "one", conn=db) == 1       # 第一条 seq=1
    assert append_message("a", "assistant", "two", conn=db) == 2  # 同会话递增
    assert append_message("b", "user", "other", conn=db) == 1     # 另一会话从 1 开始 → 按 thread 隔离
    assert [m["content"] for m in list_messages("a", conn=db)] == ["one", "two"]  # 升序
    assert [m["content"] for m in list_messages("a", limit=1, conn=db)] == ["two"]  # limit 取最后一条
    assert count_messages("a", conn=db) == 2
    assert delete_messages_for_session("a", conn=db) == 2         # 删 a 不影响 b
    assert list_messages("b", conn=db)[0]["content"] == "other"
```

锁 + `MAX(seq)+1` 一起做：两个请求同时追加同 thread 时，第二个会等第一个提交，不会都拿到 2。

### 3.3 标题只更新一次

my-agent-flow/backend/packages/harness/myagentflow/persistence/session_repositories.py
```python
# 会话表的「有则更新标题、无则新建」：row 是已查到的会话行（None 表示不存在）。
if row is None:
    INSERT(title or "", now, now)      # 新会话：标题为空就用空串，创建时间=更新时间
else:
    new_title = title if title else row[0]   # 已存在：没传新标题就保留旧标题
```

首条消息决定标题；后续消息只刷新 `updated_at`。否则会话列表会随最后一句乱跳。

### 3.4 检查点快照刻意收窄

my-agent-flow/backend/packages/harness/myagentflow/agents/checkpointer/thread_state_reader.py
```python
# 从 LangGraph checkpoint 里只取回读需要的三个字段：检查点 id、图状态各 channel 的值、元数据。
return {
    "checkpoint_id": checkpoint.get("id"),
    "values": checkpoint.get("channel_values", {}),   # 例如 messages 列表就放在这里
    "metadata": dict(tup.metadata or {}),              # metadata 可能为 None，统一成 dict
}
```

检查点里没有完整对话，这是设计选择：要正文去消息表。读路径不 compile 图，避免刷新页面变成秒级。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `persistence/db.py` | 单连接 + 事务锁 | `get_db`、`db_connection_lock` |
| 2 | `persistence/chat_message_repositories.py` | 建表、追加/读取/计数/清理 | `create_message_table`、`append_message`、`list_messages`、`count_messages`、`delete_messages_for_session` |
| 3 | `persistence/session_repositories.py` | 会话列表与标题 | `upsert_session_row`、`list_sessions_for_ui` |
| 4 | `agents/checkpointer/thread_state_reader.py` | 只读线程快照 | `read_thread_state` |
| 5 | `app/gateway/routers/chat.py` | 生产路由的双写接线（本章未在空目录实现） | `_safe_append` |
| 6 | `backend/tests/test_messages_minimal.py` | 仓储行为 | 1 个用例，代码见 2.1 |

### 3.5 失败隔离

my-agent-flow/backend/app/gateway/routers/chat.py
```python
# 网关层的兜底：写消息表失败不能让聊天请求整体失败，所以只记日志不抛出。
def _safe_append(thread_id: str, role: str, content: str) -> None:
    try:
        ...
        append_message(thread_id, role, content)
    except Exception:
        logger.exception("append_message failed")   # exception() 会带堆栈，便于排查是哪一步坏了
```

归档失败只记日志：回答已经生成，不能因为落库挂了就把整轮判成失败。代价是「消息表可能缺一条」，要靠审计日志补。

### 3.6 两份事实源的对齐方式

- 目标写路径：`/api/chat` 先追加 user/assistant 消息，图运行时由 checkpointer 保存状态；本章练习没有此路由。
- 目标读路径：前端会话列表读 `sessions` + `list_messages`；图恢复读检查点。本章练习只提供 `list_messages`。
- 不做：以消息表为唯一事实源重建图状态；这需要「消息 → 图状态」的投影，本章没有实现。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_message_repository_is_scoped_by_thread` | seq 连续、不同会话从 1 开始、limit 取最近、计数与按会话删除 |

### 4.2 运行

从与 01.1 相同的练习根目录运行：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/test_messages_minimal.py -q
```

该练习只测试本节创建的消息表，不依赖尚未教学的会话仓储或图检查点。

### 4.3 历史编号说明

测试文件名沿用早期章号（`test_ch01_03_messages.py` 是「消息仓储」，不是 v2 的 01.3 Prompt）。读文档时以本章 §4 给出的完整路径为准。

### 4.4 完整测试文件（可直接保存后运行）

`backend/tests/test_messages_minimal.py` 不在 my-agent-flow 仓库中（审计登记的是练习目录里的最小测试，正文 §4 已给出代码）。

## 5. 验收

### 5.1 验收

从与 01.1 相同的练习根目录运行：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/test_messages_minimal.py -q
```

预期：`1 passed`。失败时先查是否按顺序粘贴了同一路径下的多个代码块，以及 `limit` 是否按最新 N 条读取后再恢复正序。

### 5.2 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/test_messages_minimal.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

1. **聊天回读消息表**：`/api/chat` 第二轮应从消息表拼历史，再与检查点比对；现在是「图自己记，消息表只写」。
2. **会话列表 API**：`list_sessions_for_ui` 有仓储，没有路由；前端拿不到列表。
3. **消息角色校验**：仓储信任调用方；应在 DB 层加 `role in ('user','assistant','tool','system')` 约束。
4. **写失败重试与补偿**：现在只记日志；应进 outbox，后台补写。
5. **分叉与重放**：从第 N 条消息分叉出新 thread，需要「消息 → 图状态」投影。
6. **大消息体**：单条超长文本要不要落盘引用而不是入库，需要配额策略。

每项都要有独立测试；当前空目录练习只完成消息仓储用例。

### 6.1 本章不做什么

- 不做消息表 → 图状态的重建；检查点仍是图恢复的唯一来源。
- 不做会话列表路由、不做导出；04.4 才谈分享导出。
- 不校验 `role` 合法性；由调用方保证。
- 不做写失败补偿，缺消息只体现在审计日志。

### 6.2 下一章依赖

01.3 的 system prompt 要在本轮消息前面临时插入；它不能写进消息表，也不能写进检查点历史，否则第二轮会多出一条 system 事实。
