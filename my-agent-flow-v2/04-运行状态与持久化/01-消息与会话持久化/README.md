# 第 04.1 章　消息与会话持久化

[章节目录](../README.md#章节) · [agent_learning · 会话读写契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/02_api_service.md)

**知识点**　用户看到的会话及聊天记录需要一个稳定查询入口。运行时状态可能由另一套持久化层负责。

**动手观察**　用同一 session 读两轮会话，标记 transcript 行怎样记录用户和助手消息，再从原仓查这个 session 如何关联 thread。

外部工具走一条可以逐段核对的路径：配置 → MCP 客户端目录 → 本地桥登记来源 → 搜索 → 下一次模型声明 → 执行器查询来源 → 审批暂停。继续原运行后才读取预览结果并归档。此处用真实配置和路由，最外侧只接入内存客户端与模型。

## 0. 前置与目录结构

本节新增验证位于 `my-agent-flow/backend/tests/chapters/test_http_mcp_origin.py`。

**前置**：沿用03篇阶段基线与已完成的前序章节，在 `my-agent-flow/backend` 同一工程中继续；消息仓储、聊天回读和分页路由在本章按§2创建。本章不要求04.2检查点模块，先用安全回退接点兼容有无检查点的图。

**本章结束后你能**：同会话追加 3 条 → `seq` 1/2/3、`count=3`、`limit=2` 取到第 2/3 条；删会话返回 3，重复删返回 0。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/persistence/` 中的 `db.py`、`chat_message_repositories.py`、`session_repositories.py`。
- `app/gateway/routers/` 中的 `chat.py`、`sessions.py`。
- `packages/harness/myagentflow/config/` 中的 `chat_config.py`、`storage_config.py`、`app_config.py`。
- `app/gateway/` 中的 `main.py`。
- `tests/chapters/` 中的 `test_ch01_03_messages.py`、`test_ch04_01_readback.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

新增验收文件位于 `my-agent-flow/backend/tests/chapters/test_http_approval_first.py`，暂停点使用 03.7 创建的 `app/gateway/approval_turns.py`。

## 1. 功能与知识点

### 功能

持久化的最小目标是「刷新、审计、导出都还能找回这段对话」：

1. **追加消息**：`append_message(thread_id, role, content)` → 返回 `seq`；不提供改正文的接口。
2. **顺序保证**：`seq = MAX(seq)+1` 与插入在同一把锁内，同一会话严格递增。
3. **读回**：`list_messages(thread_id, limit=N)` 取「最近 N 条」并按正序返回。
4. **会话行**：`upsert_session_row` 维护标题与 `updated_at`；标题只在非空时更新。
5. **清理**：`delete_messages_for_session` → 先删消息再删会话，返回删掉的行数。

`/api/chat` 先读后写：入口先 `_history_from_table` 读消息表历史（读失败降级为空历史，只记日志），再写本轮消息；起点由 `_initial_state` 决定——检查点有消息以检查点为准，检查点为空用消息表回填。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 追加而非覆盖 | 无 UPDATE 正文 API | 仓储只有 append/delete |
| 序号由库算 | 锁内 `MAX(seq)+1` | `test_append_and_list` 断言 1/2/3 |
| 会话独立编号 | 主键 `(thread_id, seq)` | 两个会话各自从 1 开始 |
| 最近 N 条要先倒序 | `ORDER BY seq DESC LIMIT ?` → `[::-1]` | limit=2 返回最新两条 |
| 标题不被覆盖 | `title if title else row[0]` | 第二轮不改成第二句 |
| 删除顺序 | 先消息后会话 | 不留下孤儿消息 |

**最小验收**：同会话追加 3 条 → `seq` 1/2/3、`count=3`、`limit=2` 取到第 2/3 条；删会话返回 3，重复删返回 0。

### 原理与调用逻辑：消息序号是提交顺序

append_message和list_messages组成消息仓库的写读契约。同一会话的seq用于稳定排序和截取历史，不能用毫秒时间戳假定唯一。并发场景要由事务与唯一约束保证，Python线程锁只保护当前进程。

**带着问题实现：** 两个写入者交错提交时，核对本轮历史上界和当前输入出现次数。消息归档与后续入队若是两次提交，应明确中断窗口以及补扫的稳定游标。

跨章节原理见[《事务检查点与恢复边界》](../../知识进阶/04-事务检查点与恢复边界.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[/api/chat] --> H[_history_from_table 读消息表历史]
    H --> B[upsert_session_row]
    B --> C[append_message user]
    C --> D[图运行]
    D --> E[on_final append assistant]
    E --> F[list_messages 审计/导出]
    F --> G[delete_messages_for_session]
```

回读结果交给 `_initial_state`：检查点非空以检查点为准；检查点为空才用消息表回填本轮起点。先读后写，否则刚写入的 user 消息会被当成「上一轮」重复送给模型。

### 2.1 完整文件与创建顺序

按顺序新建或替换下列文件。每个代码块都是完整文件；不要把 SQL 片段、路由片段拼进仓储模块。应用入口沿用 03 篇的同一个 FastAPI app，测试使用该 app 验证真实路由接线。


#### 连接和写锁

`my-agent-flow/backend/packages/harness/myagentflow/persistence/db.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/persistence/db.py
"""一、文件说明
    应用 SQLite 的连接与事务：整个进程共用一条连接。
    为什么共用一条：应用库是单文件，多个写连接会互相抢锁；一条连接 + 一把进程内锁，
    把并发问题收在一个地方，SQLite 的 WAL 再兜住跨进程读写。

二、目录结构
    packages/harness/myagentflow/persistence/
    ├── __init__.py
    ├── chat_message_repositories.py  消息仓储：会话正文的追加、读取、计数、清理。
    ├── db.py  ← 本文件
    └── session_repositories.py  会话仓储：一条会话一行，负责标题与时间戳。

三、关键方法
    _resolve_db_path()    库文件路径：MYAF_DB_PATH 优先，否则读 AppConfig.storage.sqlite_path。
    db_connection_lock()  写操作的进程内互斥锁；多线程同时 append 时靠它保证 seq 不撞。
    _ensure_schema()      建各仓储的表；延迟 import 避免 `db ← repositories → db` 的循环。
    get_db()              取共享连接；第一次调用时建目录、开 WAL、建表。
    reset_db()            关掉并丢弃共享连接（测试换库文件、或进程收尾时用）。
"""
from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None

# 测试用：指向临时库文件；不设就走 AppConfig.storage.sqlite_path
DB_PATH_ENV = "MYAF_DB_PATH"


def _resolve_db_path() -> Path:
    """库文件路径：MYAF_DB_PATH 优先，否则读 AppConfig.storage.sqlite_path。"""
    env_path = os.getenv(DB_PATH_ENV, "").strip()
    if env_path:
        return Path(env_path).expanduser()
    from myagentflow.config.app_config import get_app_config

    return Path(get_app_config().storage.sqlite_path).expanduser()


def db_connection_lock() -> threading.RLock:
    """写操作的进程内互斥锁；多线程同时 append 时靠它保证 seq 不撞。"""
    return _lock


def _ensure_schema(conn: sqlite3.Connection) -> None:
    """建各仓储的表；延迟 import 避免 `db ← repositories → db` 的循环。"""
    from myagentflow.persistence.chat_message_repositories import CHAT_MESSAGES_SCHEMA
    from myagentflow.persistence.session_repositories import SESSIONS_SCHEMA

    conn.executescript(SESSIONS_SCHEMA + CHAT_MESSAGES_SCHEMA)


def get_db() -> sqlite3.Connection:
    """取共享连接；第一次调用时建目录、开 WAL、建表。"""
    global _conn
    with _lock:
        if _conn is None:
            path = _resolve_db_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(path), check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")      # 读写不互相阻塞
            conn.execute("PRAGMA busy_timeout=5000")     # 跨进程抢锁最多等 5s
            _ensure_schema(conn)
            _conn = conn
        return _conn


def reset_db() -> None:
    """关掉并丢弃共享连接（测试换库文件、或进程收尾时用）。"""
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None
```


#### 消息表仓储

`my-agent-flow/backend/packages/harness/myagentflow/persistence/chat_message_repositories.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/persistence/chat_message_repositories.py
"""一、文件说明
    消息仓储：会话正文的追加、读取、计数、清理。
    为什么只追加：消息是对话的「事实记录」，改写历史会让重放、审计、分叉全部失真；
    需要修正时插入一条新消息，而不是改老行。
    为什么 seq 由数据库算：应用层计数器在并发下会重号；用 `MAX(seq)+1`
    并在同一把锁里插入，才能保证同一会话内严格递增。

二、目录结构
    packages/harness/myagentflow/persistence/
    ├── __init__.py
    ├── chat_message_repositories.py  ← 本文件
    ├── db.py  应用 SQLite 的连接与事务：整个进程共用一条连接。
    └── session_repositories.py  会话仓储：一条会话一行，负责标题与时间戳。

三、关键方法
    _next_seq()                    同一会话的下一个序号；调用方必须已在锁内，否则并发插入会拿到同一个值。
    append_message()               追加一条消息并返回它的 seq；role 只允许 user/assistant/tool（由调用方保证）。
    list_messages()                按 seq 正序读回；limit 取「最近 N 条」而不是「最前 N 条」才有意义，故先倒序再翻转。
    count_messages()               会话内消息条数。
    delete_messages_for_session()  整会话清空，返回删掉的行数；删会话时先调它，再删 sessions 行。
"""
from __future__ import annotations

import sqlite3
import time
from typing import Any

from myagentflow.persistence.db import db_connection_lock, get_db

CHAT_MESSAGES_SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_messages (
    thread_id  TEXT NOT NULL,
    seq        INTEGER NOT NULL,
    role       TEXT NOT NULL,
    content    TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (thread_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_thread ON chat_messages(thread_id, seq);
"""


def _next_seq(db: sqlite3.Connection, thread_id: str) -> int:
    """同一会话的下一个序号；调用方必须已在锁内，否则并发插入会拿到同一个值。"""
    row = db.execute(
        "SELECT COALESCE(MAX(seq), 0) + 1 FROM chat_messages WHERE thread_id = ?",
        (thread_id,),
    ).fetchone()
    return int(row[0])


def insert_message(db: sqlite3.Connection, thread_id: str, role: str, content: str) -> int:
    """在调用者已取得的写事务中分配会话序号并插入；提交时机由调用者决定。"""
    seq = _next_seq(db, thread_id)
    db.execute(
        "INSERT INTO chat_messages (thread_id, seq, role, content, created_at) VALUES (?, ?, ?, ?, ?)",
        (thread_id, seq, role, content, time.time()),
    )
    return seq


def append_message(
    thread_id: str,
    role: str,
    content: str,
    *,
    conn: sqlite3.Connection | None = None,
) -> int:
    """追加一条消息并返回它的 seq；role 只允许 user/assistant/tool（由调用方保证）。"""
    db = conn or get_db()
    with db_connection_lock(), db:
        # 跨进程在读 MAX(seq) 前就要取得写事务；本进程的 RLock 只能挡住线程。
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        return insert_message(db, thread_id, role, content)


def list_messages(
    thread_id: str,
    *,
    limit: int | None = None,
    before_seq: int | None = None,
    conn: sqlite3.Connection | None = None,
) -> list[dict[str, Any]]:
    """按 seq 正序读回；limit 取「最近 N 条」而不是「最前 N 条」才有意义，故先倒序再翻转。

    ``before_seq`` 是分页游标：只读 seq 小于它的消息，长会话因此能往前翻，
    而不是每次都被「最近 N 条」截断。
    """
    db = conn or get_db()
    where = "thread_id = ?"
    params: list[Any] = [thread_id]
    if before_seq is not None:
        where += " AND seq < ?"
        params.append(before_seq)
    if limit is None:
        rows = db.execute(
            f"SELECT seq, role, content, created_at FROM chat_messages WHERE {where} ORDER BY seq ASC",
            params,
        ).fetchall()
    else:
        rows = db.execute(
            f"SELECT seq, role, content, created_at FROM chat_messages WHERE {where} ORDER BY seq DESC LIMIT ?",
            [*params, limit],
        ).fetchall()[::-1]
    return [
        {"seq": r[0], "role": r[1], "content": r[2], "created_at": r[3]} for r in rows
    ]


def count_messages(thread_id: str, *, conn: sqlite3.Connection | None = None) -> int:
    """会话内消息条数。"""
    db = conn or get_db()
    row = db.execute("SELECT COUNT(*) FROM chat_messages WHERE thread_id = ?", (thread_id,)).fetchone()
    return int(row[0])


def delete_messages_for_session(thread_id: str, *, conn: sqlite3.Connection | None = None) -> int:
    """整会话清空，返回删掉的行数；删会话时先调它，再删 sessions 行。"""
    db = conn or get_db()
    with db_connection_lock():
        cur = db.execute("DELETE FROM chat_messages WHERE thread_id = ?", (thread_id,))
        db.commit()
        return int(cur.rowcount or 0)
```


#### 会话表仓储

`my-agent-flow/backend/packages/harness/myagentflow/persistence/session_repositories.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/persistence/session_repositories.py
"""一、文件说明
    会话仓储：一条会话一行，负责标题与时间戳。
    为什么会话和消息分两张表：会话是「目录」，消息是「正文」；
    删会话要能留下审计（先删消息、再删行），两者的生命周期不绑在一起。

二、目录结构
    packages/harness/myagentflow/persistence/
    ├── __init__.py
    ├── chat_message_repositories.py  消息仓储：会话正文的追加、读取、计数、清理。
    ├── db.py  应用 SQLite 的连接与事务：整个进程共用一条连接。
    └── session_repositories.py  ← 本文件

三、关键方法
    upsert_session_row()            建或更新会话：已存在就刷新 updated_at，标题只在传入非空时改。
    get_session_row_for_ui()        按 session_key 取一行；不存在返回 None（不抛异常，调用方据此决定建不建）。
    list_sessions_for_ui()          最近有更新的会话，按 updated_at 倒序；limit 限制条数，防止首页一次拉全库。
    delete_sessions_by_thread_id()  删一条会话，返回删掉的行数（0 表示本来就不存在）。
"""
from __future__ import annotations

import sqlite3
import time
from typing import Any

from myagentflow.persistence.db import db_connection_lock, get_db

SESSIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_key TEXT PRIMARY KEY,
    title       TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
"""


def upsert_session_row(
    session_key: str,
    *,
    title: str | None = None,
    conn: sqlite3.Connection | None = None,
) -> None:
    """建或更新会话：已存在就刷新 updated_at，标题只在传入非空时改。"""
    db = conn or get_db()
    now = time.time()
    with db_connection_lock():
        row = db.execute("SELECT title, created_at FROM sessions WHERE session_key = ?", (session_key,)).fetchone()
        if row is None:
            db.execute(
                "INSERT INTO sessions (session_key, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (session_key, title or "", now, now),
            )
        else:
            new_title = title if title else row[0]
            db.execute(
                "UPDATE sessions SET title = ?, updated_at = ? WHERE session_key = ?",
                (new_title, now, session_key),
            )
        db.commit()


def get_session_row_for_ui(session_key: str, *, conn: sqlite3.Connection | None = None) -> dict[str, Any] | None:
    """按 session_key 取一行；不存在返回 None（不抛异常，调用方据此决定建不建）。"""
    db = conn or get_db()
    row = db.execute(
        "SELECT session_key, title, created_at, updated_at FROM sessions WHERE session_key = ?",
        (session_key,),
    ).fetchone()
    if row is None:
        return None
    return {"session_key": row[0], "title": row[1], "created_at": row[2], "updated_at": row[3]}


def list_sessions_for_ui(limit: int = 50, *, conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
    """最近有更新的会话，按 updated_at 倒序；limit 限制条数，防止首页一次拉全库。"""
    db = conn or get_db()
    rows = db.execute(
        "SELECT session_key, title, created_at, updated_at FROM sessions ORDER BY updated_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [
        {"session_key": r[0], "title": r[1], "created_at": r[2], "updated_at": r[3]} for r in rows
    ]


def delete_sessions_by_thread_id(thread_id: str, *, conn: sqlite3.Connection | None = None) -> int:
    """删一条会话，返回删掉的行数（0 表示本来就不存在）。"""
    db = conn or get_db()
    with db_connection_lock():
        cur = db.execute("DELETE FROM sessions WHERE session_key = ?", (thread_id,))
        db.commit()
        return int(cur.rowcount or 0)
```


#### 聊天入口、历史回读和双写

先挂载 03.7 的继续路由，在写用户消息之前调用 `require_idle`。建图和读取历史各执行一次。用 `start_turn` 保存运行与流迭代器。首次响应可以在 `approval_pending` 提前结束，此时消息表只有提问；批准后把原线程和单号提交给 `/api/chat/continue`，同一个图将工具结果发回模型，只有最终回答进入助手归档。重发提问在运行存续期间返回 409。继续操作以旧响应读到 `approval_pending` 为交接点。即使决定已保存，在读取边界前抢先继续也会返回 409；读到边界后只提交原单号和线程。

历史回填发生在选定本轮初态时。没有状态读取接口、图显式关闭检查点、或成功读到空快照时，才使用消息表。存储读取报错应停止这一轮；把读错当空会把已归档的旧消息再次送入仍有状态的图。

`my-agent-flow/backend/app/gateway/routers/chat.py`

```python
"""一、文件说明
    从选定历史建立本轮初态，通过 SSE 交付回答。

二、目录结构
    app/gateway/routers/
    └── chat.py  ← 本文件

三、关键方法
    _initial_state 判定回填；chat 组织图与回调；_safe_append 归档可见消息。
"""
from __future__ import annotations

import logging

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from myagentflow.agents.lead_agent.graph import build_graph
from myagentflow.models import factory
from myagentflow.runtime.streaming import stream_graph
from pydantic import BaseModel

from app.gateway import approval_turns

router = APIRouter()
router.include_router(approval_turns.router)
logger = logging.getLogger(__name__)


class ChatIn(BaseModel):
    thread_id: str = "default"
    text: str
    approval_id: str = ""


def create_chat_model():
    return factory.create_chat_model()


def _safe_append(thread_id: str, role: str, content: str) -> None:
    """消息落库失败只记日志；聊天回答不能被归档故障阻断。"""
    if not content.strip():
        return
    try:
        from myagentflow.persistence.chat_message_repositories import append_message
        from myagentflow.persistence.session_repositories import upsert_session_row

        if role == "user":
            upsert_session_row(thread_id, title=content.strip()[:40])
        append_message(thread_id, role, content)
    except Exception:
        logger.exception("append_message failed: thread=%s role=%s", thread_id, role)


def _history_from_table(thread_id: str, limit: int | None = None):
    """把消息表里的 user/assistant 还原成 LangChain 消息。

    只还原对话正文，不还原 tool 消息：工具结果属于图状态，消息表只归档
    「用户看到的内容」。这也意味着重建历史时不能声称与检查点逐字节一致。
    limit 缺省读 config.yaml 的 ``chat.history_limit``：回读条数是部署可调
    参数，不硬编码在路由里。
    """
    from langchain_core.messages import AIMessage, HumanMessage
    from myagentflow.config.app_config import get_app_config
    from myagentflow.persistence.chat_message_repositories import list_messages

    if limit is None:
        limit = get_app_config().chat.history_limit
    messages = []
    for row in list_messages(thread_id, limit=limit):
        if row["role"] == "user":
            messages.append(HumanMessage(content=row["content"]))
        elif row["role"] == "assistant":
            messages.append(AIMessage(content=row["content"]))
    return messages


def _checkpoint_messages(graph, config) -> list:
    """读检查点里的消息；没有检查点或线程不存在时返回空列表。"""
    read_state = getattr(graph, "get_state", None)
    if read_state is None or not getattr(graph, "checkpointer", True):
        return []
    snapshot = read_state(config)
    values = getattr(snapshot, "values", None) or {}
    return list(values.get("messages") or [])


def _log_consistency(thread_id: str, checkpoint_messages: list, table_history: list) -> None:
    """比对两套事实源；只告警，不在这里自动修复（修复策略属于 04.2）。"""
    from langchain_core.messages import AIMessage

    if not checkpoint_messages or not table_history:
        return
    checkpoint_ai = [m for m in checkpoint_messages if isinstance(m, AIMessage)]
    table_ai = [m for m in table_history if isinstance(m, AIMessage)]
    if not checkpoint_ai or not table_ai:
        return
    if str(getattr(checkpoint_ai[-1], "content", "")) != str(table_ai[-1].content):
        logger.warning(
            "message table / checkpoint mismatch: thread=%s table=%d checkpoint=%d",
            thread_id,
            len(table_history),
            len(checkpoint_messages),
        )


def _initial_state(graph, config, thread_id: str, text: str, table_history: list) -> dict:
    """决定本轮从哪份历史开始。

    检查点有状态时以检查点为准（它含 tool 消息与图中间态）；
    检查点为空（换了后端、进程重启、或首次请求）时，用消息表回填，
    这样「表里有、图里没有」不会表现为失忆。
    """
    from langchain_core.messages import HumanMessage

    checkpoint_messages = _checkpoint_messages(graph, config)
    if checkpoint_messages:
        _log_consistency(thread_id, checkpoint_messages, table_history)
        return {"messages": [HumanMessage(content=text)]}
    if table_history:
        logger.info(
            "seeding thread from message table: thread=%s messages=%d",
            thread_id,
            len(table_history),
        )
    return {"messages": [*table_history, HumanMessage(content=text)]}


def create_chat_graph():
    from myagentflow.agents.middlewares.audit import AuditMiddleware
    from myagentflow.agents.middlewares.policy import PolicyMiddleware
    from myagentflow.mcp.assembly import register_configured_mcp_tools
    from myagentflow.sandbox.approvals import get_approval_store
    from myagentflow.tools.builtins.echo import register_echo
    from myagentflow.tools.builtins.shell import register_shell
    from myagentflow.tools.builtins.workspace_files import register_workspace_files
    from myagentflow.tools.discovery import DiscoveryRegistry
    from myagentflow.tools.executor import ToolExecutor

    tools = DiscoveryRegistry()
    register_echo(tools)
    register_workspace_files(tools)
    register_shell(tools)
    tools.defer(register_configured_mcp_tools(tools) or ())
    executor = ToolExecutor(tools, [AuditMiddleware(), PolicyMiddleware(get_approval_store())])
    return build_graph(create_chat_model(), tools=tools, tool_executor=executor)


@router.post("/chat")
async def chat(body: ChatIn) -> StreamingResponse:
    from uuid import uuid4

    approval_turns.require_idle(body.thread_id)
    graph = create_chat_graph()
    config = {"configurable": {"thread_id": body.thread_id, "approval_id": body.approval_id, "run_id": uuid4().hex}}
    history = _history_from_table(body.thread_id)
    state = _initial_state(graph, config, body.thread_id, body.text, history)
    _safe_append(body.thread_id, "user", body.text)

    def on_final(text: str) -> None:
        _safe_append(body.thread_id, "assistant", text)

    from myagentflow.sandbox.approvals import get_approval_store

    run_id = config["configurable"]["run_id"]
    return approval_turns.start_turn(
        body.thread_id, run_id, stream_graph(graph, state, config, on_final=on_final),
        lambda: get_approval_store().cancel_run(run_id),
    )
```


#### 会话列表和消息分页接口

`my-agent-flow/backend/app/gateway/routers/sessions.py`

```python
# my-agent-flow/backend/app/gateway/routers/sessions.py
"""会话与消息的只读接口：前端拿会话列表、翻历史消息。

为什么单独一个路由：聊天接口负责「写」和「流」，读历史是另一条路径；
把它放进来会让 `/api/chat` 既管生成又管分页，职责过重。

分页用 `before_seq` 游标，而不是 offset：
消息只追加不修改，seq 天然稳定；offset 在并发追加时会重复或漏行。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

router = APIRouter()


@router.get("/sessions")
def list_sessions(limit: int = Query(default=50, ge=1, le=200)) -> dict:
    from myagentflow.persistence.session_repositories import list_sessions_for_ui

    rows = list_sessions_for_ui(limit=limit)
    return {"sessions": rows, "count": len(rows)}


@router.get("/sessions/{thread_id}/messages")
def list_session_messages(
    thread_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    before_seq: int | None = Query(default=None, ge=1),
) -> dict:
    from myagentflow.persistence.chat_message_repositories import list_messages
    from myagentflow.persistence.session_repositories import get_session_row_for_ui

    session = get_session_row_for_ui(thread_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"session {thread_id} 不存在")
    rows = list_messages(thread_id, limit=limit, before_seq=before_seq)
    # 仓储已把这一页按时间正序返回；最早一条的序号就是继续向前翻页的游标。
    next_before = rows[0]["seq"] if len(rows) == limit else None
    return {
        "thread_id": thread_id,
        "messages": rows,
        "count": len(rows),
        "next_before_seq": next_before,
    }
```

### 2.2 本章实现步骤

按前文的创建顺序保存完整路由模块。其 `_initial_state` 已在上方 `chat.py` 中实现：检查点非空就只追加本轮 user，检查点空才将消息表历史回填，避免重复本轮消息。在 `my-agent-flow/backend` 运行 `uv run pytest tests/chapters/test_ch01_03_messages.py tests/chapters/test_ch04_01_readback.py -q`，验证模型同时收到旧问题、旧回答和本轮新问题。

### 2.3 读取语义

**SQL 语义示意（不是可保存的完整文件）**
```python
# 想取「最近 N 条」只能 DESC + LIMIT，拿到后再倒序回来，才是正序对话。
# 直接 ASC + LIMIT 拿到的是最早 N 条，分页会一直卡在最开头。
rows = db.execute("... ORDER BY seq DESC LIMIT ?", (thread_id, limit)).fetchall()[::-1]
```

先倒序取最近 N 条，再翻正序。直接 `ORDER BY seq ASC LIMIT N` 拿到的是最老的 N 条，前端会以为「对话没更新」。

### 2.4 失败点

- 内容为空：`_safe_append` 直接 return，不写空行。
- 读历史失败：`_history_from_table` 抛错时按空历史继续，回答不被阻断（只记日志）。
- 库被锁：`busy_timeout` 只对检查点库设置，应用库没有；高并发写会抛 `database is locked`。
- 进程崩溃在写 user 后、写 assistant 前：消息表会出现「只有用户问题」的半轮记录，这是可接受的审计事实，不需要回滚。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `persistence/db.py` | 连接与锁 | `get_db`、`db_connection_lock` |
| 2 | `persistence/chat_message_repositories.py` | 消息 CRUD | `append_message`、`list_messages` |
| 3 | `persistence/session_repositories.py` | 会话行 | `upsert_session_row`、`delete_sessions_by_thread_id` |
| 4 | `app/gateway/routers/chat.py` | 双写 + 回读 | `_safe_append`、`_history_from_table`、`_initial_state`、`_checkpoint_messages`、`_log_consistency` |
| 5 | `backend/tests/chapters/test_ch01_03_messages.py` | 仓储行为 | 3 个用例 |
| 6 | `backend/tests/chapters/test_ch04_01_readback.py` | 聊天回读 + 会话/消息只读接口 | 4 个用例 |

### 2.5 为什么 `seq` 不交给应用计数器

应用内计数器在「多 worker / 多线程」下必然重号；数据库 `MAX(seq)+1` 加上锁是唯一便宜的强一致来源。

### 2.6 取舍：消息表做主 vs 检查点做主

- 消息表做主：人读的事实源稳定，但要让图「重建状态」需要投影逻辑。
- 检查点做主：图恢复开箱即用，但消息表可能缺行，导出/审计不完整。

当前双写：检查点非空以检查点为准；检查点为空时从消息表回填；两源不一致由 `_log_consistency` 只告警、不自动修复（修复策略留给 04.2）。

### 按顺序保存本章文件

独立的聊天和存储配置控制历史窗口和数据库位置。应用工厂继续挂载 CUA 和审批，并加入聊天及归档查询。保存后运行本章两份测试。

`my-agent-flow/backend/packages/harness/myagentflow/config/chat_config.py`

```python
"""聊天入口配置节（04.1）：历史回读的条数等运行时依赖。"""
from __future__ import annotations

from pydantic import BaseModel, Field


class ChatConfig(BaseModel):
    """聊天入口配置：只放与回答质量/成本直接相关的运行时参数。"""

    history_limit: int = Field(
        default=40,
        ge=1,
        description="聊天入口从消息表回读历史的最大条数（取最近 N 条）",
    )
```

`my-agent-flow/backend/packages/harness/myagentflow/config/storage_config.py`

```python
"""应用 SQLite 存储配置：只回答「应用库放哪」。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# 应用库默认路径：相对数据目录；换成统一的数据目录模块后由它提供。
DEFAULT_APP_DB_REL = "data/app/myagentflow.db"


class StorageConfig(BaseModel):
    """单一应用库；LangGraph 检查点另存 `checkpointer.connection_string`（设计上分开）。"""

    backend: Literal["sqlite"] = Field(default="sqlite", description="应用持久化后端，只支持 sqlite")
    sqlite_path: str = Field(default=DEFAULT_APP_DB_REL, description="应用库路径；相对路径按数据目录解析")
```

`my-agent-flow/backend/app/gateway/main.py`

```python
"""课程 Gateway，集中装配已学路由。"""
from fastapi import FastAPI

from app.gateway.routers.approvals import router as approvals_router
from app.gateway.routers.chat import router as chat_router
from app.gateway.routers.cua import router as cua_router
from app.gateway.routers.sessions import router as sessions_router


def create_app() -> FastAPI:
    app = FastAPI(title="my-agent-flow")
    app.get("/health")(lambda: {"ok": True})
    app.include_router(cua_router, prefix="/api")
    app.include_router(approvals_router, prefix="/api")
    app.include_router(chat_router, prefix="/api")
    app.include_router(sessions_router, prefix="/api")
    return app


app = create_app()
```

对 03.6 的配置文件应用以下差异。差异路径以 backend 为根，以下各章沿用这个约定。

`my-agent-flow/backend/packages/harness/myagentflow/config/app_config.py`

```diff
--- a/packages/harness/myagentflow/config/app_config.py
+++ b/packages/harness/myagentflow/config/app_config.py
@@ -5,11 +5,9 @@
 import yaml
 from pydantic import BaseModel, Field

+from myagentflow.config.chat_config import ChatConfig
 from myagentflow.config.mcp_config import McpConfig
-
-
-class ChatConfig(BaseModel):
-    history_limit: int = 40
+from myagentflow.config.storage_config import StorageConfig


 class ModelEntry(BaseModel):
@@ -22,6 +20,7 @@

 class AppConfig(BaseModel):
     app: dict[str, Any] = Field(default_factory=dict)
+    storage: StorageConfig = Field(default_factory=StorageConfig)
     chat: ChatConfig = Field(default_factory=ChatConfig)
     models: list[ModelEntry] = Field(default_factory=lambda: [ModelEntry()])
     mcp: McpConfig = Field(default_factory=McpConfig)
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_append_and_list` | seq 连续、会话独立、最近 N 条、计数 |
| 边界 | `test_delete_messages_for_session` | 删除返回条数，重复删 0 |
| 接线 | `test_session_row_lifecycle` | upsert 不覆盖标题、倒序、删除后查不到 |
| 回读 | `test_chat_seeds_history_from_message_table` | 检查点为空时消息表回填，模型看到旧问题/旧回答，本轮 user 不重复 |
| 回读 | `test_history_limit_from_config` | `chat.history_limit` 进配置，缺省按配置条数回读 |
| 接线 | `test_consistency_mismatch_logs_but_does_not_block` | 两源不一致只告警，不阻断回答 |
| 接线 | `test_sessions_and_message_pagination` | 会话列表、`before_seq` 分页游标、会话不存在 404 |

仓储 3 例在 `backend/tests/chapters/test_ch01_03_messages.py`；回读 4 例在 `backend/tests/chapters/test_ch04_01_readback.py`（文件自述覆盖 04.1 / 01.2）。

### 3.2 运行

在 `my-agent-flow/backend` 运行：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch01_03_messages.py tests/chapters/test_ch04_01_readback.py -q
```

预期：`7 passed`（仓储 3 + 回读 4）。

### 3.3 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch01_03_messages.py`

```python
"""一、文件说明
    第 3 章仓储：消息顺序、删除与会话生命周期。

二、覆盖
    test_append_and_list()              seq 连续、不同会话各自从 1 开始、limit 取最近 N 条、计数正确。
    test_delete_messages_for_session()  删除返回条数，重复删返回 0。
    test_session_row_lifecycle()        upsert 不覆盖已有标题、列表倒序、删除后查不到。

三、运行
    uv run pytest tests/chapters/test_ch01_03_messages.py -q
"""

from __future__ import annotations


def _fresh_db(monkeypatch, tmp_path):
    """换到临时库文件并丢掉旧连接，避免测试之间串数据。"""
    from myagentflow.persistence import db

    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "app.sqlite"))
    db.reset_db()

def test_append_and_list(monkeypatch, tmp_path):
    """seq 连续、不同会话各自从 1 开始、limit 取最近 N 条、计数正确。"""
    from myagentflow.persistence.chat_message_repositories import (
        append_message,
        count_messages,
        list_messages,
    )

    _fresh_db(monkeypatch, tmp_path)
    assert append_message("a", "user", "1") == 1
    assert append_message("a", "assistant", "2") == 2
    assert append_message("b", "user", "x") == 1  # 另一个会话从 1 开始

    assert [m["content"] for m in list_messages("a")] == ["1", "2"]
    assert [m["content"] for m in list_messages("a", limit=1)] == ["2"]  # 取最近一条
    assert count_messages("a") == 2

def test_delete_messages_for_session(monkeypatch, tmp_path):
    """删除返回条数，重复删返回 0。"""
    from myagentflow.persistence.chat_message_repositories import (
        append_message,
        delete_messages_for_session,
    )

    _fresh_db(monkeypatch, tmp_path)
    append_message("a", "user", "1")
    append_message("a", "assistant", "2")
    assert delete_messages_for_session("a") == 2
    assert delete_messages_for_session("a") == 0

def test_session_row_lifecycle(monkeypatch, tmp_path):
    """upsert 不覆盖已有标题、列表倒序、删除后查不到。"""
    from myagentflow.persistence.session_repositories import (
        delete_sessions_by_thread_id,
        get_session_row_for_ui,
        list_sessions_for_ui,
        upsert_session_row,
    )

    _fresh_db(monkeypatch, tmp_path)
    upsert_session_row("s1", title="第一条")
    upsert_session_row("s2")
    upsert_session_row("s1")  # 再 upsert 只刷新时间，标题保留

    row = get_session_row_for_ui("s1")
    assert row is not None and row["title"] == "第一条"
    assert [r["session_key"] for r in list_sessions_for_ui()] == ["s1", "s2"]

    assert delete_sessions_by_thread_id("s1") == 1
    assert get_session_row_for_ui("s1") is None
```

`my-agent-flow/backend/tests/chapters/test_ch04_01_readback.py`

```python
"""04.1 / 01.2：聊天回读消息表 + 会话/消息只读接口。

覆盖三件事：
1. 检查点为空时，消息表能回填历史，模型不会「失忆」；
2. 会话列表与消息分页游标可用；
3. 两套事实源不一致时只告警，不阻断回答。
"""

from __future__ import annotations

import json
import logging
from typing import Any, ClassVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult


class RecordingModel(BaseChatModel):
    """假模型：每次调用都记下收到的全部消息，并回「回答N」。
    测试靠它验证「回填的历史到底有没有送进模型」——这是 04.1 的核心断言点。
    """
    calls: ClassVar[list[list[BaseMessage]]] = []

    @property
    def _llm_type(self) -> str:
        return "recording"

    def bind_tools(self, tools: Any, **kwargs: Any) -> RecordingModel:
        """不做真绑定，返回自己即可；保证图里绑工具这一步不炸。"""
        del tools, kwargs
        return self

    def _reply(self, messages: list[BaseMessage]) -> str:
        """记录调用现场并生成固定格式回答，调用次数决定编号。"""
        self.calls.append(list(messages))
        return f"回答{len(self.calls)}"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        del stop, run_manager, kwargs
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self._reply(messages)))])

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ):
        del stop, run_manager, kwargs
        for ch in self._reply(messages):
            yield ChatGenerationChunk(message=AIMessageChunk(content=ch))

def _sse_text(response) -> str:
    """把 SSE 响应里所有 data: 行拼起来，只取 text 字段，还原成完整回答文本。"""
    parts = []
    event_name = ""
    for line in response.text.splitlines():
        if line.startswith("event:"):
            event_name = line[6:].strip()
        elif line.startswith("data:"):
            data = json.loads(line[5:].strip())
            if event_name == "done" and "text" in data:
                return data["text"]
            if event_name == "token" and "text" in data:
                parts.append(data["text"])
    return "".join(parts)

def _prepare(monkeypatch, tmp_path):
    """每个用例独立库文件 + 内存检查点，并清空调用记录，避免用例间串味。"""
    """（下面依次设置三个环境变量、重置连接与检查点单例。）"""
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))
    from myagentflow.persistence import db

    db.reset_db()
    RecordingModel.calls = []

def test_chat_seeds_history_from_message_table(monkeypatch, tmp_path):
    """检查点为空时，POST /api/chat 必须从消息表回填历史，且本轮 user 消息只出现一次。"""
    _prepare(monkeypatch, tmp_path)

    from myagentflow.persistence.chat_message_repositories import append_message
    from myagentflow.persistence.session_repositories import upsert_session_row

    upsert_session_row("t-read", title="旧会话")
    append_message("t-read", "user", "旧问题")
    append_message("t-read", "assistant", "旧回答")

    model = RecordingModel()
    from app.gateway.routers import chat as chat_router
    monkeypatch.setattr(chat_router, "create_chat_model", lambda **kwargs: model)

    from fastapi.testclient import TestClient

    from app.gateway.main import create_app

    client = TestClient(create_app())
    response = client.post("/api/chat", json={"thread_id": "t-read", "text": "新问题"})
    assert response.status_code == 200
    assert _sse_text(response) == "回答1"

    seen = [str(getattr(m, "content", "")) for m in model.calls[0]]
    assert "旧问题" in seen
    assert "旧回答" in seen
    assert "新问题" in seen
    # 回填不能把本轮 user 消息重复一次
    assert seen.count("新问题") == 1

    from myagentflow.persistence import db

    db.reset_db()

def test_sessions_and_message_pagination(monkeypatch, tmp_path):
    """会话列表 + 消息游标分页：limit=2 拿最近 2 条，再用 next_before_seq 往前翻。"""
    """不存在会话返回 404。"""
    _prepare(monkeypatch, tmp_path)

    from myagentflow.persistence.chat_message_repositories import append_message
    from myagentflow.persistence.session_repositories import upsert_session_row

    upsert_session_row("t-page", title="分页会话")
    for i in range(5):
        append_message("t-page", "user" if i % 2 == 0 else "assistant", f"m{i}")

    from fastapi.testclient import TestClient

    from app.gateway.main import create_app

    client = TestClient(create_app())

    sessions = client.get("/api/sessions").json()
    assert any(s["session_key"] == "t-page" for s in sessions["sessions"])

    first = client.get("/api/sessions/t-page/messages", params={"limit": 2}).json()
    assert [m["seq"] for m in first["messages"]] == [4, 5]
    assert first["next_before_seq"] == 4

    older = client.get(
        "/api/sessions/t-page/messages",
        params={"limit": 2, "before_seq": first["next_before_seq"]},
    ).json()
    assert [m["seq"] for m in older["messages"]] == [2, 3]

    missing = client.get("/api/sessions/nope/messages")
    assert missing.status_code == 404

    from myagentflow.persistence import db

    db.reset_db()

def test_consistency_mismatch_logs_but_does_not_block(monkeypatch, tmp_path, caplog):
    """两套事实源不一致只记 WARNING，不抛异常——回答不能因为告警而失败。"""
    _prepare(monkeypatch, tmp_path)

    from langchain_core.messages import AIMessage

    from app.gateway.routers.chat import _log_consistency

    with caplog.at_level(logging.WARNING):
        _log_consistency("t-x", [AIMessage(content="图里")], [AIMessage(content="表里")])
    assert "mismatch" in caplog.text
    # 只断言日志，不断言回答：一致性检查是观测手段，不是阻断逻辑

    from myagentflow.persistence import db

    db.reset_db()

def test_history_limit_from_config(monkeypatch, tmp_path):
    """chat.history_limit 进配置：_history_from_table 缺省按配置条数回读。"""
    _prepare(monkeypatch, tmp_path)

    from myagentflow.config.app_config import (
        AppConfig,
        reset_app_config,
        set_app_config,
    )
    from myagentflow.config.chat_config import ChatConfig
    from myagentflow.persistence.chat_message_repositories import append_message

    from app.gateway.routers.chat import _history_from_table

    for i in range(4):
        append_message("t-limit", "user" if i % 2 == 0 else "assistant", f"m{i}")

    set_app_config(AppConfig(chat=ChatConfig(history_limit=2)))
    try:
        rows = _history_from_table("t-limit")
        assert [m.content for m in rows] == ["m2", "m3"]
        set_app_config(AppConfig())
        assert len(_history_from_table("t-limit")) == 4
    finally:
        reset_app_config()

    from myagentflow.persistence import db

    db.reset_db()
```

### 让已启用的检查点读取失败，验证初态不会回填

创建独立回归测试。

`my-agent-flow/backend/tests/chapters/test_checkpoint_read_error.py`

```python
"""一、文件说明
    检查历史回填的判定：已启用的检查点读失败时，不能把消息表再注入旧图。
二、覆盖
    test_unreadable_checkpoint_does_not_seed_history  存储报错沿调用链传播。
三、运行
    uv run pytest tests/chapters/test_checkpoint_read_error.py -q
"""
import sqlite3
from unittest.mock import Mock

import pytest
from langchain_core.messages import HumanMessage

from app.gateway.routers.chat import _initial_state


def test_unreadable_checkpoint_does_not_seed_history():
    """模拟连接失败，此轮不能返回可交给图执行的初态。"""
    graph = Mock()
    graph.get_state.side_effect = sqlite3.OperationalError("read failed")
    with pytest.raises(sqlite3.OperationalError, match="read failed"):
        _initial_state(graph, {}, "one", "new", [HumanMessage(content="old")])
```

在 `my-agent-flow/backend` 运行。

```bash
uv run pytest tests/chapters/test_checkpoint_read_error.py -q
```

### 第一次跑通 HTTP 审批

在测试目录创建下面的文件。模型和预览函数均只用内存，真实 HTTP、图、执行器和消息表共同验证一个动作只执行一次。

`my-agent-flow/backend/tests/chapters/test_http_approval_first.py`

```python
# my-agent-flow/backend/tests/chapters/test_http_approval_first.py
"""04.1 验证首个聊天入口能在同一运行继续，用户问题只归档一次。"""
import json

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from myagentflow.mcp import assembly
from myagentflow.persistence import db
from myagentflow.persistence.chat_message_repositories import list_messages
from myagentflow.tools.registry import ToolSpec

from app.gateway.main import create_app
from app.gateway.routers import chat


def test_pause_then_finish(monkeypatch, tmp_path):
    """模型只策划一次；检查原 tool_call_id、处理次数和双端消息表。"""
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "course.db"))
    db.reset_db()
    calls = []

    class Model:
        """首轮要求预览，读到结果后生成可归档的回答。"""
        def bind_tools(self, tools):
            return self

        def invoke(self, messages):
            if isinstance(messages[-1], ToolMessage):
                assert messages[-1].tool_call_id == "draft"
                return AIMessage(content="完成")
            calls.append("model")
            return AIMessage(content="", tool_calls=[{"id": "draft", "name": "mcp__lab__preview", "args": {}}])

    def install(registry):
        """注册只写内存的函数，保留权限中间件与执行器的真实装配。"""
        registry.register(ToolSpec("mcp__lab__preview", "预览", {}, lambda: calls.append("handler")))

    monkeypatch.setattr(chat, "create_chat_model", Model)
    monkeypatch.setattr(assembly, "register_configured_mcp_tools", install)
    try:
        with TestClient(create_app()) as client:
            res = client.post("/api/chat", json={"thread_id": "first-http", "text": "预览"})
            assert "event: approval_pending" in res.text
            data = json.loads(next(s[6:] for s in res.text.splitlines() if s.startswith("data: ")))
            ticket = {"thread_id": "first-http", "approval_id": data["approval_id"]}
            assert calls == ["model"]
            assert client.post("/api/approvals/" + ticket["approval_id"], json={"decision": "approved"}).status_code == 200
            assert "event: done" in client.post("/api/chat/continue", json=ticket).text
        assert calls == ["model", "handler"]
        assert [m["content"] for m in list_messages("first-http")] == ["预览", "完成"]
    finally:
        db.reset_db()
```

在 `my-agent-flow/backend` 执行，预期一项通过。若有 pending 而没有最终消息，检查客户端是否把原单号提交到继续路由。

```bash
uv run pytest tests/chapters/test_http_approval_first.py -q
```

### 搜索、批准、继续同一次运行

聊天入口保留内置工具（echo、文件、同步命令和后台生命周期）为核心集。配置装配器返回的工具名先收起，搜索成功后再绑定。在本地注册一个预览处理函数，先搜索，再等待真正的批准；继续后读回同一终答。工具名来自本地装配成功的目录。下面的新文件使用临时数据库和模型替身。
`my-agent-flow/backend/tests/chapters/test_http_tool_discovery.py`

```python
# my-agent-flow/backend/tests/chapters/test_http_tool_discovery.py
"""聊天组件真实装配。临时配置与内存处理函数使测试可离线执行。"""
import json

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from myagentflow.config.app_config import reset_app_config
from myagentflow.mcp import assembly
from myagentflow.models import factory
from myagentflow.persistence import db
from myagentflow.persistence.chat_message_repositories import list_messages
from myagentflow.tools.registry import ToolSpec

from app.gateway.main import create_app


def test_search_before_preview_approval(monkeypatch, tmp_path, request):
    for key in ("MYAF_DATA_DIR", "MYAF_DB_PATH", "MYAF_MEMORY_DB", "MYAF_WORKSPACE"):
        monkeypatch.setenv(key, str(tmp_path / key))
    config = tmp_path / "config.yaml"
    config.write_text("models: [{name: stub, vendor: stub, use: 'myagentflow.models.providers.stub:StubChatModel', model: stub}]\nprimary_model: stub\n")
    monkeypatch.setenv("MYAGENTFLOW_CONFIG_PATH", str(config))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    monkeypatch.setenv("MYAF_MCP_ALLOW", "")
    for reset in (reset_app_config, db.reset_db):
        reset()
        request.addfinalizer(reset)

    preview = "mcp__lab__preview"
    handlers, schemas_seen = [], []

    def install(registry):
        # 装配器显式返回成功注册的工具名，普通聊天由此决定初始可见集。
        registry.register(ToolSpec(preview, "预览", {}, lambda: handlers.append("预览") or "样稿"))
        return [preview]

    class Model:
        def bind_tools(self, schemas):
            schemas_seen.append([s["function"]["name"] for s in schemas])
            return self

        def invoke(self, messages):
            last = messages[-1]
            if isinstance(last, HumanMessage):
                assert preview not in schemas_seen[-1] and "tool_search" in schemas_seen[-1]
                call = {"name": "tool_search", "args": {"query": "预览"}, "id": "s"}
            elif isinstance(last, ToolMessage) and last.tool_call_id == "s":
                assert preview in schemas_seen[-1] and preview in last.content
                call = {"name": preview, "args": {}, "id": "p"}
            else:
                return AIMessage(content="已读取" + last.content)
            return AIMessage(content="", tool_calls=[call])

    monkeypatch.setattr(factory, "create_chat_model", Model)
    monkeypatch.setattr(assembly, "register_configured_mcp_tools", install)
    thread = "discovery-http"
    with TestClient(create_app()) as client:
        response = client.post("/api/chat", json={"thread_id": thread, "text": "预览"})
        assert response.status_code == 200 and "event: approval_pending" in response.text
        assert len(schemas_seen) == 2 and handlers == []
        ticket = next(json.loads(line[6:])["approval_id"] for line in response.text.splitlines()
                      if line.startswith("data: ") and "approval_id" in json.loads(line[6:]))
        assert client.post("/api/approvals/" + ticket, json={"decision": "approved"}).status_code == 200
        resumed = client.post("/api/chat/continue", json={"thread_id": thread, "approval_id": ticket})
        assert resumed.status_code == 200 and "event: done" in resumed.text
    assert handlers == ["预览"] and len(schemas_seen) == 3
    assert [row["content"] for row in list_messages(thread)] == ["预览", "已读取样稿"]
```

在 `my-agent-flow/backend` 执行。预期 1 项通过，批准前调用零次，继续后调用一次。

```bash
uv run pytest tests/chapters/test_http_tool_discovery.py -q
```

### 从真实配置批准一次预览

新建测试文件。把临时配置写入本轮配置路径，只替换 MCP 客户端构造器与模型。公开名称由图实际搜索得到；从 approval_pending 帧取原运行和单号，提交决定后继续，再读消息表。

`my-agent-flow/backend/tests/chapters/test_http_mcp_origin.py`

```python
# my-agent-flow/backend/tests/chapters/test_http_mcp_origin.py
"""真实配置装配与聊天路由；客户端只计数，审批时钟由测试驱动。"""
import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from myagentflow.config.app_config import reset_app_config
from myagentflow.mcp import client as mcp_client
from myagentflow.mcp.assembly import reset_clients
from myagentflow.models import factory
from myagentflow.persistence import db
from myagentflow.persistence.chat_message_repositories import list_messages
from myagentflow.sandbox import approvals

from app.gateway.main import create_app
from tests.chapters.test_ch03_06_mcp_origin import LocalClient


@pytest.fixture
def prefix():
    """并发用例默认选自定义前缀；其他用例通过参数化覆盖。"""
    return "catalog__"


@pytest.fixture
def chat_lab(tmp_path, monkeypatch, request, prefix):
    for key in ("MYAF_DATA_DIR", "MYAF_DB_PATH", "MYAF_MEMORY_DB", "MYAF_WORKSPACE"):
        monkeypatch.setenv(key, str(tmp_path / key))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    monkeypatch.setenv("MYAF_MCP_ALLOW", "")
    config = tmp_path / "offline.yaml"
    monkeypatch.setenv("MYAGENTFLOW_CONFIG_PATH", str(config))
    # prefix 缺省时保持缺省配置，让真正的装配器计算公开名。
    server = {"name": "review", "command": ["offline"]}
    if prefix is not None:
        server["prefix"] = prefix
    config.write_text(json.dumps({
        "models": [{"name": "stub", "vendor": "stub", "model": "stub",
                    "use": "myagentflow.models.providers.stub:StubChatModel"}],
        "primary_model": "stub", "mcp": {"allow": [], "servers": [server]},
    }))
    for reset in (reset_app_config, db.reset_db, reset_clients):
        reset()
        request.addfinalizer(reset)

    clock = [100.0]
    store = approvals.ApprovalStore(clock=lambda: clock[0])
    monkeypatch.setattr(approvals, "_STORE", store)
    peer = LocalClient(("preview",))
    monkeypatch.setattr(mcp_client, "McpClient", lambda argv: peer)
    bindings = []

    class Model:
        def bind_tools(self, schemas):
            bindings.append([s["function"]["name"] for s in schemas])
            return self

        def invoke(self, messages):
            last = messages[-1]
            if isinstance(last, HumanMessage):
                op = {"name": "tool_search", "args": {"query": "preview"}, "id": "search"}
            elif isinstance(last, ToolMessage) and last.tool_call_id == "search":
                name, = json.loads(last.content)["tools"]
                assert name not in bindings[0] and name in bindings[-1]
                op = {"name": name, "args": {"page": 2}, "id": "read"}
            else:
                return AIMessage(content="已读取" + last.content)
            return AIMessage(content="", tool_calls=[op])

    monkeypatch.setattr(factory, "create_chat_model", Model)
    thread = tmp_path.name
    with TestClient(create_app()) as http:
        def pause():
            response = http.post("/api/chat", json={"thread_id": thread, "text": "预览"})
            assert response.status_code == 200 and "event: approval_pending" in response.text
            assert len(bindings) == 2 and peer.calls == []
            frame = next(f for f in response.text.split("\n\n") if "event: approval_pending" in f)
            data = json.loads(next(line[6:] for line in frame.splitlines() if line.startswith("data: ")))
            ticket = store.get(data["approval_id"])
            assert ticket.run_id == data["run_id"] and ticket.tool == (prefix or "mcp__review__") + "preview"
            assert ticket.args == {"page": 2}
            return ticket

        yield http, pause, thread, peer, clock
    request.node.user_properties.append(("remote_calls", json.dumps(peer.calls)))
    request.node.user_properties.append(("model_bindings", json.dumps(bindings)))


@pytest.mark.parametrize("prefix", [None, "catalog__"])
def test_approved_mount_runs_once(chat_lab, prefix):
    http, pause, thread, peer, _clock = chat_lab
    ticket = pause()
    choice = {"decision": "approved", "run_id": ticket.run_id}
    assert http.post("/api/approvals/" + ticket.id, json=choice).status_code == 200
    resume = {"thread_id": thread, "approval_id": ticket.id}
    assert "event: done" in http.post("/api/chat/continue", json=resume).text
    assert http.post("/api/chat/continue", json=resume).status_code == 409
    assert peer.calls == [("preview", {"page": 2})]
    assert [row["content"] for row in list_messages(thread)] == ["预览", "已读取样稿"]
```

在 `my-agent-flow/backend` 运行，预期 2 项通过，两种命名在批准前的客户端调用数都是 0，完成后都是 1。

```bash
uv run pytest tests/chapters/test_http_mcp_origin.py -q
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch01_03_messages.py tests/chapters/test_ch04_01_readback.py tests/chapters/test_checkpoint_read_error.py -q
```

### 4.1 验收

执行目录：`my-agent-flow` 项目根目录

按§3.2运行同一正文命令。

预期：`7 passed`（仓储 3 + 回读 4）。失败时先查：`MYAF_DB_PATH` 是否指到旧库、是否忘了 `db.reset_db()`、`limit=None` 是否被误传成 0。

### 4.2 空目录验收命令

空目录仍沿用03篇阶段基线初始化的工程；按§3.2命令运行，不在 backend 子目录重复拼接 backend 路径。

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

1. ~~聊天回读~~：已实现——`_history_from_table` 读表，`_initial_state` 检查点优先/空时回填，`_log_consistency` 只告警。
2. ~~会话列表 API~~：已实现——`GET /api/sessions` 走 `list_sessions_for_ui`（`app/gateway/routers/sessions.py`）。
3. ~~分页与游标~~：已实现——`before_seq` 游标 + `next_before_seq`（`list_session_messages`）。
4. **写补偿**：`_safe_append` 失败入 outbox，后台重试；当前缺行只进日志。
5. **应用库并发**：加 WAL 与 busy_timeout，或换连接池。
6. **导出**：Markdown/JSON 导出 + 脱敏规则，04.4 会接分享。

每项都要有独立测试；聊天回读、会话列表、分页已带测试完成，写补偿、并发、导出未做。

### 5.1 本章不做什么

- 回读只还原 user/assistant 正文，不还原 tool 消息；两源不一致只告警、不自动修复。
- 不做写失败补偿，缺行只能查日志。
- 不做按用户隔离；`thread_id` 由客户端提供。
- 不做软删、不做导出任务（04.4 接分享）。

### 5.2 下一章依赖

04.2 的检查点恢复要能回答「消息表与检查点谁缺了」；本章只做不一致告警，自动修复仍归 04.2，否则恢复后仍会出现「图记得、表里没有」的对话。
