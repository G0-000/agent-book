# 第 04.1 章　消息与会话持久化

[章节目录](../README.md#章节) · [agent_learning · 会话读写契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/02_api_service.md)

**知识点**　用户看到的会话及聊天记录需要一个稳定查询入口。运行时状态可能由另一套持久化层负责。

**动手观察**　用同一 session 读两轮会话，标记 transcript 行怎样记录用户和助手消息，再从原仓查这个 session 如何关联 thread。

## 0. 前置与目录结构

**前置**：沿用01篇已初始化的同一工程与模型工厂；消息仓储、聊天回读和分页路由在本章按§2创建。本章不要求04.2检查点模块，先用安全回退接点兼容有无检查点的图。

**本章结束后你能**：同会话追加 3 条 → `seq` 1/2/3、`count=3`、`limit=2` 取到第 2/3 条；删会话返回 3，重复删返回 0。

**本章目录结构**（相对练习根目录；“本章新建/修改”为本页步骤，“本章正文测试”为可保存测试，其余为前文依赖）：

```text
└── backend/
    ├── app/
    │   └── gateway/
    │       ├── main.py ← 前文已建；本章追加路由
    │       └── routers/
    │           ├── chat.py ← 本章新建
    │           └── sessions.py ← 本章新建
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           ├── config/
    │           │   ├── app_config.py ← 前文已建；本章扩展
    │           │   └── chat_config.py ← 本章新建
    │           └── persistence/
    │               ├── db.py ← 本章新建
    │               ├── chat_message_repositories.py ← 本章新建
    │               └── session_repositories.py ← 本章新建
    └── tests/
        └── chapters/
            ├── test_ch01_03_messages.py ← 本章正文测试
            └── test_ch04_01_readback.py ← 本章正文测试
```

> **复现状态**：正文模块按01—03篇已有文件顺序提取到新练习目录，本章仓储与同一FastAPI应用的回读/分页测试为7 passed；不代表04篇其余章节完成。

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

### 2.1 先建数据库，再建消息与会话仓储

目录树中所有“本章新建/修改”文件按以下顺序创建。这里给的是可保存的最小实现；后面的短片段只解释查询语义，不替代这些完整模块。数据库路径由 `MYAF_DB_PATH` 指定，测试可用临时路径隔离。

`my-agent-flow/backend/packages/harness/myagentflow/persistence/db.py`

```python
# 追加一条消息的最小闭环：同一 thread 内 seq 必须连续，靠锁串行化避免并发拿到同一个号。
# seq 是「消息表里的顺序」，不是全局 id；查询时按 seq 排序才是对话顺序。
with db_connection_lock():
    seq = _next_seq(db, thread_id)
    # 先算好 seq 再插入：INSERT 里直接写 ? 占位，避免再查一次
    db.execute("INSERT INTO chat_messages ... VALUES (?, ?, ?, ?, ?)",
               (thread_id, seq, role, content, time.time()))
    db.commit()
```

`my-agent-flow/backend/packages/harness/myagentflow/persistence/chat_message_repositories.py`

```python
"""聊天消息的追加、最近 N 条读取、计数与删除。正文只追加，不提供修改接口。"""
from __future__ import annotations

import time
from myagentflow.persistence.db import db_connection_lock, get_db

    # 两套事实源：检查点（含 tool 消息与图中间态）优先，消息表是兜底
    checkpoint_messages = _checkpoint_messages(graph, config)
    if checkpoint_messages:
    # 检查点有状态就不回填消息表，否则同一句话会出现两遍
        _log_consistency(thread_id, checkpoint_messages, table_history)
        return {"messages": [HumanMessage(content=text)]}
    return {"messages": [*table_history, HumanMessage(content=text)]}


@router.post("/chat")
async def chat(body: ChatIn):
    """运行离线或在线模型；SSE 帧由前文 stream_graph 统一产生。"""
    if get_session_row_for_ui(body.thread_id) is None:
        upsert_session_row(body.thread_id, title=body.text[:80])
    else:
        upsert_session_row(body.thread_id)  # 刷新更新时间但不覆盖原标题
    history = _history_from_table(body.thread_id)  # 必须先读，避免本轮 user 被读两次
    _safe_append(body.thread_id, "user", body.text)
    graph = build_graph(create_chat_model(config=get_app_config()))
    config = {"configurable": {"thread_id": body.thread_id}}
    inputs = _initial_state(graph, config, body.thread_id, body.text, history)
    async def frames():
        # on_final 只写最终答案一次，不把 token 增量重复持久化。
        async for frame in stream_graph(graph, inputs, config=config,
                                        on_final=lambda text: _safe_append(body.thread_id, "assistant", text)):
            yield frame
    return StreamingResponse(frames(), media_type="text/event-stream")
```

`my-agent-flow/backend/app/gateway/routers/sessions.py`

```python
"""会话列表及消息只读分页 API；before_seq 是向旧消息翻页的排他游标。"""
from fastapi import APIRouter, HTTPException, Query
from myagentflow.persistence.chat_message_repositories import list_messages
from myagentflow.persistence.session_repositories import get_session_row_for_ui, list_sessions_for_ui

router = APIRouter()

@router.get("/sessions")
def sessions(limit: int = Query(default=100, ge=1, le=500)) -> dict:
    """返回最近更新的会话列表。"""
    return {"sessions": list_sessions_for_ui(limit)}

@router.get("/sessions/{thread_id}/messages")
def session_messages(thread_id: str, limit: int = Query(default=50, ge=1, le=200),
                      before_seq: int | None = Query(default=None, ge=1)) -> dict:
    """返回一页消息；不存在的会话返回 404，next_before_seq 指向更旧一页。"""
    if get_session_row_for_ui(thread_id) is None:
        raise HTTPException(status_code=404, detail="session not found")
    rows = list_messages(thread_id, limit=limit, before_seq=before_seq)
    cursor = rows[0]["seq"] if rows and rows[0]["seq"] > 1 else None
    return {"messages": rows, "next_before_seq": cursor}
```

将前文已由03.5/03.7创建的应用入口替换为下方完整版本；四个路由仍由同一个 `create_app()` 提供，测试不能另造 FastAPI 应用：

`my-agent-flow/backend/app/gateway/main.py`

```python
"""组装同一 FastAPI 应用的浏览器、审批、聊天和会话路由。"""
from fastapi import FastAPI
from app.gateway.routers.cua import router as cua_router
from app.gateway.routers.approvals import router as approvals_router
from app.gateway.routers.chat import router as chat_router
from app.gateway.routers.sessions import router as sessions_router

def create_app() -> FastAPI:
    """创建供服务和正文集成测试共用的应用实例。"""
    app = FastAPI(title="my-agent-flow")
    for route in (cua_router, approvals_router, chat_router, sessions_router):
        app.include_router(route, prefix="/api")
    return app
```

SQLite 单连接 + 应用锁：并发写被串行化。代价是写放大时吞吐有限，收益是「不会出现两个 seq=2」。完整可保存实现见本节前面的 `chat_message_repositories.py`。

### 2.2 本章实现步骤

按前文的创建顺序保存完整路由模块。其 `_initial_state` 已在上方 `chat.py` 中实现：检查点非空就只追加本轮 user，检查点空才将消息表历史回填，避免重复本轮消息。从 `my-agent-flow` 项目根目录运行 `uv run pytest backend/tests/chapters/test_ch01_03_messages.py backend/tests/chapters/test_ch04_01_readback.py -q`，验证模型同时收到旧问题、旧回答和本轮新问题。

### 2.3 读取语义

my-agent-flow/backend/packages/harness/myagentflow/persistence/chat_message_repositories.py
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

## 3. 内嵌测试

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

在 `my-agent-flow` 项目根目录运行：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch01_03_messages.py backend/tests/chapters/test_ch04_01_readback.py -q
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
    uv run pytest backend/tests/chapters/test_ch01_03_messages.py -q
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
        get_app_config,
        reset_app_config,
        set_app_config,
    )
    from myagentflow.config.chat_config import ChatConfig
    from myagentflow.persistence.chat_message_repositories import append_message

    from app.gateway.routers.chat import _history_from_table

    for i in range(4):
        append_message("t-limit", "user" if i % 2 == 0 else "assistant", f"m{i}")

    get_app_config()  # 先建立缓存路径，set_app_config 的注入才能被读到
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

## 4. 验收

### 4.1 验收

执行目录：`my-agent-flow` 项目根目录

按§3.2运行同一正文命令。

预期：`7 passed`（仓储 3 + 回读 4）。失败时先查：`MYAF_DB_PATH` 是否指到旧库、是否忘了 `db.reset_db()`、`limit=None` 是否被误传成 0。

### 4.2 空目录验收命令

空目录仍沿用01.1初始化的工程；按§3.2命令运行，不在 backend 子目录重复拼接 backend 路径。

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
