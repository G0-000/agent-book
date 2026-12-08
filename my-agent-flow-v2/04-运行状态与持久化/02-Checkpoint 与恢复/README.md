# 第 04.2 章　Checkpoint 与恢复

[章节目录](../README.md#章节) · [agent_learning · Checkpoint 与继续执行](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/05_human_in_the_loop.md)

**知识点**　检查点保存图停到哪及后续需要的状态。会话文本和图检查点回答的是不同查询。

**动手观察**　以相同 thread 读取检查点，另用新 thread 验证隔离。说明 04 篇事件回放只重建输出顺序，图恢复还需要哪些状态。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 02.2 章建好 `backend/packages/harness/myagentflow/agents/middlewares/chain.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：sqlite 后端连续两次 `get_checkpointer()` 返回同一对象且 `checkpoints` 表存在；读不存在线程返回 `None`；同 thread 第二轮带第一轮历史。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── agents/
    │               └── checkpointer/
    │                   └── provider.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            ├── test_ch01_02_r0_e2e.py    ← 本章测试
            └── test_ch02_01_checkpointer.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

### 功能

检查点解决「同一 thread 第二轮还能看到第一轮」，并允许换后端：

1. **三种后端**：`memory`（默认，进程内）、`sqlite`（WAL + busy_timeout）、`postgres`（DSN）。
2. **单例**：`get_checkpointer()` 进程内只建一次；`reset_checkpointer()` 给测试用。
3. **只读快照**：`read_thread_state()` 返回 `checkpoint_id/values/metadata`，不 compile 图。
4. **写前剥对话**：`OmitTranscriptCheckpointer` 可把 `messages/ui_messages` 清空，但有未配对 `tool_calls` 时必须保留。
5. **同线程恢复**：`/api/chat` 传 `{"configurable":{"thread_id":...}}`，第二轮带历史。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 后端可换、协议不变 | 三个 `_build` 分支返回同一个 `Checkpointer` 接口 | 改 `MYAF_CHECKPOINTER` 不动业务代码 |
| 默认要能跑 | `memory` 是默认后端 | 什么都不配也能起服务 |
| 连接要长持有 | SqliteSaver 复用 connection | 避免 setup 反复执行/锁表 |
| 读不写 | WAL 模式 | 读不阻塞写 |
| 缺连接串要指名 | `POSTGRES_CONN_REQUIRED` 写明环境变量 | 报错可执行 |
| 剥对话不能剥断工具 | `has_unresolved_tool_calls` 时保留 | 防止恢复后 `tool_call_id` 丢失 |

**最小验收**：sqlite 后端连续两次 `get_checkpointer()` 返回同一对象且 `checkpoints` 表存在；读不存在线程返回 `None`；同 thread 第二轮带第一轮历史。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:agents/checkpointer/provider.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/checkpointer/provider.py) → [`h:agents/checkpointer/omit_transcript.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/checkpointer/omit_transcript.py) → [`h:agents/checkpointer/thread_state_reader.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/checkpointer/thread_state_reader.py)

先修知识与实验：[agent_learning · Checkpoint 与继续执行](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/05_human_in_the_loop.md) · [篇级代码](../../04-%E8%BF%90%E8%A1%8C%E7%8A%B6%E6%80%81%E4%B8%8E%E6%8C%81%E4%B9%85%E5%8C%96/README.md#章节)

**与 EvoFlow 的差异**：

EvoFlow 的检查点还包含：跨进程恢复、断点续跑（interrupt 后 resume）、检查点清理策略、迁移工具。本章只做「同进程同 thread 恢复」。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A["/api/chat"] --> B[get_checkpointer]
    B --> C{backend}
    C -- memory --> D[InMemorySaver]
    C -- sqlite --> E[SqliteSaver + WAL]
    C -- postgres --> F[PostgresSaver]
    D --> G[build_graph compile]
    E --> G
    F --> G
    G --> H[astream_events thread_id]
    H --> I[写检查点]
    I --> J[第二轮 get_tuple 读回]
```

### 3.1 构建

my-agent-flow/backend/packages/harness/myagentflow/agents/checkpointer/provider.py
```python
if backend == "sqlite":
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    saver = SqliteSaver(conn)
    saver.setup()
```

`check_same_thread=False` 是因为 FastAPI 线程池与图执行可能不同线程；WAL + 5s busy_timeout 是「短写高频读」场景的默认最佳组合。

### 3.2 剥对话的边界

my-agent-flow/backend/packages/harness/myagentflow/agents/checkpointer/omit_transcript.py
```python
if has_unresolved_tool_calls(messages):
    return checkpoint          # 有未配对工具调用，剥掉会让恢复找不到结果
return omit_transcript_channels(checkpoint)
```

剥掉的是「人看的对话副本」，不是「图的执行状态」；一旦有 `AIMessage.tool_calls` 还没收到对应 `ToolMessage`，必须保留，否则恢复后的图会缺一条工具结果。

### 3.3 本章实现步骤

在 `my-agent-flow/backend/packages/harness/myagentflow/agents/checkpointer/omit_transcript.py` 依次加入 typing import、`has_unresolved_tool_calls` 与 `omit_transcript_channels`。将本节最小断言保存为 `backend/tests/test_omit_transcript_minimal.py`，从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/test_omit_transcript_minimal.py -q`；检查配对消息会清空对话通道而保留其他状态，未配对工具调用会原样保留检查点。

my-agent-flow/backend/packages/harness/myagentflow/agents/checkpointer/omit_transcript.py

```python
from __future__ import annotations

from typing import Any

def has_unresolved_tool_calls(messages: list[Any] | None) -> bool:
    pending: set[str] = set()
    for message in messages or []:
        for call in getattr(message, "tool_calls", None) or []:
            call_id = call.get("id") if isinstance(call, dict) else getattr(call, "id", None)
            if call_id:
                pending.add(str(call_id))
        result_id = getattr(message, "tool_call_id", None)
        if result_id:
            pending.discard(str(result_id))
    return bool(pending)

def omit_transcript_channels(checkpoint: dict[str, Any]) -> dict[str, Any]:
    """安全时清空 messages / ui_messages，返回浅拷贝；不安全或没东西可剥就原样返回。

    返回新 dict 而不是原地改：checkpoint 可能还被调用方持有，原地改会污染它的状态。
    """
    if not isinstance(checkpoint, dict):
        return checkpoint

    channel_values = checkpoint.get("channel_values")
    if not isinstance(channel_values, dict):
        return checkpoint

    messages = channel_values.get("messages")
    if has_unresolved_tool_calls(messages):
        return checkpoint

    # 没有对话也没有 UI 消息：不用白拷一份
    if not messages and not channel_values.get("ui_messages"):
        return checkpoint

    new_values = dict(channel_values)
    new_values["messages"] = []
    if "ui_messages" in new_values:
        new_values["ui_messages"] = []
    out = dict(checkpoint)
    out["channel_values"] = new_values
    return out
```

my-agent-flow/backend/tests/test_omit_transcript_minimal.py
```python
from types import SimpleNamespace

from myagentflow.agents.checkpointer.omit_transcript import omit_transcript_channels

def test_safe_checkpoint_is_copied_and_cleared():
    original = {"channel_values": {"messages": [SimpleNamespace(tool_calls=[])], "ui_messages": ["shown"], "plan": {"step": 1}}}
    cleaned = omit_transcript_channels(original)
    assert cleaned is not original
    assert cleaned["channel_values"]["messages"] == []
    assert cleaned["channel_values"]["ui_messages"] == []
    assert cleaned["channel_values"]["plan"] == {"step": 1}
    assert original["channel_values"]["messages"]

def test_unpaired_tool_call_is_kept():
    message = SimpleNamespace(tool_calls=[{"id": "call-1"}])
    checkpoint = {"channel_values": {"messages": [message]}}
    assert omit_transcript_channels(checkpoint) is checkpoint
```

### 3.4 失败点

- sqlite 路径目录不存在：`os.makedirs(dirname or ".", exist_ok=True)` 兜底；路径为纯文件名时 `dirname` 为空串，写成 `"."`。
- postgres 缺包：报「安装：uv add langgraph-checkpoint-postgres…」，不是裸 ImportError。
- 进程重启 + memory 后端：历史全丢，这是后端选择的结果，不是 bug。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `agents/checkpointer/provider.py` | 后端选择、单例、pragma | `get_checkpointer`、`_build` |
| 2 | `agents/checkpointer/omit_transcript.py` | 写前剥对话 | `OmitTranscriptCheckpointer`、`has_unresolved_tool_calls` |
| 3 | `agents/checkpointer/thread_state_reader.py` | 只读快照 | `read_thread_state` |
| 4 | `app/gateway/routers/chat.py` | 传 thread_id | `configurable` |
| 5 | `tests/chapters/test_ch02_01_checkpointer.py` | 单例/建表/剥离 | 5 个用例 |
| 6 | `tests/chapters/test_ch01_02_r0_e2e.py` | 同 thread 历史 | 1 个用例 |

### 3.5 为什么单例

`setup()` 会建表；每次请求 new 一个 saver 等于每次重跑 DDL，还会在 sqlite 上抢锁。单例是正确性要求，不只是性能优化。

### 3.6 取舍：剥对话 vs 保留

- 剥：检查点小，但消息表必须可靠（现在聊天不回读，剥了第二轮就失忆）。
- 保留：恢复简单，但检查点随对话增长。

当前默认不剥，用环境变量显式开启；等 04.1 的回读接完再切默认。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_sqlite_setup_and_singleton` | 单例 + `checkpoints` 表 |
| 边界 | `test_read_unknown_thread` | 不存在的线程返回 None |
| 边界 | `test_omit_transcript_on_put` | 正常轮次剥掉 messages |
| 边界 | `test_keep_messages_for_unresolved_tool_call` | 工具未配对时保留 |
| 开关 | `test_omit_switch_off` | 关闭时原样写入 |
| 端到端 | `test_http_chat_streams_and_second_turn_sees_history` | 第二轮带历史 + 消息表四条 |

### 4.2 运行

从仓库根目录运行：

```bash
uv run pytest tests/test_omit_transcript_minimal.py -q
```

历史测试结果（未由本轮复跑）：5 + 1 = 6 passed。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch01_02_r0_e2e.py`

```python
"""R0 端到端：HTTP /api/chat → 流式模型 → checkpointer → 消息归档。"""

from __future__ import annotations

import json
from typing import Any, ClassVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult

class StreamingE2EModel(BaseChatModel):
    """真实 LangChain ChatModel 替身：按字符流式输出，并记录每次看到的上下文。"""

    calls: ClassVar[list[list[BaseMessage]]] = []

    @property
    def _llm_type(self) -> str:
        return "e2e-stream"

    def bind_tools(self, tools: Any, **kwargs: Any) -> StreamingE2EModel:
        del tools, kwargs
        return self

    def _reply(self, messages: list[BaseMessage]) -> str:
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
    """把 token 事件里的文本拼回来；SSE 每帧是独立 JSON。"""
    parts = []
    for line in response.text.splitlines():
        if not line.startswith("data:"):
            continue
        data = json.loads(line[5:].strip())
        if "text" in data:
            parts.append(data["text"])
    return "".join(parts)

def test_http_chat_streams_and_second_turn_sees_history(monkeypatch, tmp_path):
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    monkeypatch.setenv("MYAF_CHECKPOINT_SQLITE_PATH", str(tmp_path / "checkpoints.sqlite"))

    from fastapi.testclient import TestClient
    from myagentflow.agents.checkpointer import reset_checkpointer
    from myagentflow.persistence import db

    db.reset_db()
    reset_checkpointer()

    model = StreamingE2EModel()
    monkeypatch.setattr("myagentflow.models.factory.create_chat_model", lambda: model)

    from app.gateway.main import create_app

    client = TestClient(create_app())
    first = client.post("/api/chat", json={"thread_id": "t-e2e", "text": "ping"})
    assert first.status_code == 200
    assert "event: done" in first.text
    assert _sse_text(first) == "回答1"

    second = client.post("/api/chat", json={"thread_id": "t-e2e", "text": "再来"})
    assert second.status_code == 200
    assert _sse_text(second) == "回答2"

    # 第二轮模型必须看到第一轮的用户消息与回答，证明 checkpointer 真带历史。
    assert any(getattr(m, "content", "") == "ping" for m in model.calls[1])
    assert any(getattr(m, "content", "") == "回答1" for m in model.calls[1])

    from myagentflow.persistence.chat_message_repositories import list_messages

    roles = [m["role"] for m in list_messages("t-e2e")]
    assert roles == ["user", "assistant", "user", "assistant"]
    db.reset_db()
    reset_checkpointer()
```

`backend/tests/chapters/test_ch02_01_checkpointer.py`

```python
"""一、文件说明
    02/01 检查点：单例、建表、空线程读取。

二、覆盖
    test_sqlite_setup_and_singleton()  两次取检查点返回同一对象，且 setup() 建出了 checkpoints 表。
    test_read_unknown_thread()         读不存在的线程返回 None，不抛异常。
    test_omit_transcript_on_put()      正常轮次写入前把 messages / ui_messages 清空。
    test_keep_messages_for_unresolved_tool_call()  工具没配对的轮次必须保留 messages。
    test_omit_switch_off()             开关关闭时原样写入，不剥对话。

三、运行
    uv run pytest tests/chapters/test_ch02_01_checkpointer.py -q
"""

from __future__ import annotations

import sqlite3

def test_sqlite_setup_and_singleton(tmp_path, monkeypatch):
    """两次取检查点返回同一对象，且 setup() 建出了 checkpoints 表。"""
    db = tmp_path / "cp.sqlite"
    monkeypatch.setenv("MYAF_CHECKPOINTER", "sqlite")
    monkeypatch.setenv("MYAF_CHECKPOINT_SQLITE_PATH", str(db))

    from myagentflow.agents.checkpointer import provider

    provider.reset_checkpointer()  # 清掉上一条用例留下的单例
    cp1 = provider.get_checkpointer()
    cp2 = provider.get_checkpointer()
    assert cp1 is cp2  # 单例

    tables = {
        row[0]
        for row in sqlite3.connect(db).execute(
            "select name from sqlite_master where type='table'"
        )
    }
    assert "checkpoints" in tables  # setup() 真的跑过

    provider.reset_checkpointer()

def test_read_unknown_thread(tmp_path, monkeypatch):
    """读不存在的线程返回 None，不抛异常。"""
    monkeypatch.setenv("MYAF_CHECKPOINTER", "sqlite")
    monkeypatch.setenv("MYAF_CHECKPOINT_SQLITE_PATH", str(tmp_path / "x.sqlite"))

    from myagentflow.agents.checkpointer import provider
    from myagentflow.agents.checkpointer.thread_state_reader import read_thread_state

    provider.reset_checkpointer()
    assert read_thread_state(provider.get_checkpointer(), "nope") is None
    provider.reset_checkpointer()

class _RecordingSaver:
    """记录 put 收到什么的假 saver：只验证「写之前被改成了什么」。"""

    def __init__(self) -> None:
        """初始化记录字段；不连接真实 saver。"""
        self.checkpoint = None

    def put(self, config, checkpoint, metadata, new_versions):
        """同步写入：只记下最终 checkpoint，供断言剥离结果。"""
        self.checkpoint = checkpoint

    async def aput(self, config, checkpoint, metadata, new_versions):
        """异步写入：与 put 相同，只记最终 checkpoint。"""
        self.checkpoint = checkpoint

def test_omit_transcript_on_put(monkeypatch):
    """正常轮次（工具都配对）写入前把两个对话通道清空，其他通道保留。"""
    monkeypatch.delenv("MYAF_CHECKPOINT_OMIT_TRANSCRIPT", raising=False)
    from langchain_core.messages import AIMessage, HumanMessage
    from myagentflow.agents.checkpointer.omit_transcript import (
        OmitTranscriptCheckpointer,
    )

    inner = _RecordingSaver()
    cp = OmitTranscriptCheckpointer(inner)
    cp.put(
        {"configurable": {"thread_id": "t1"}},
        {
            "channel_values": {
                "messages": [HumanMessage(content="hi"), AIMessage(content="ok")],
                "ui_messages": [{"type": "human"}],
                "plan": {"steps": 1},
            }
        },
        {},
        {},
    )
    assert inner.checkpoint["channel_values"]["messages"] == []
    assert inner.checkpoint["channel_values"]["ui_messages"] == []
    assert inner.checkpoint["channel_values"]["plan"] == {
        "steps": 1
    }  # 非对话通道不许动

def test_keep_messages_for_unresolved_tool_call(monkeypatch):
    """AI 带 tool_call、还没有对应 ToolMessage 时，messages 必须原样保留。"""
    monkeypatch.delenv("MYAF_CHECKPOINT_OMIT_TRANSCRIPT", raising=False)
    from langchain_core.messages import AIMessage
    from myagentflow.agents.checkpointer.omit_transcript import (
        OmitTranscriptCheckpointer,
    )

    messages = [
        AIMessage(
            content="",
            tool_calls=[{"name": "echo", "args": {"text": "x"}, "id": "call-1"}],
        )
    ]
    inner = _RecordingSaver()
    cp = OmitTranscriptCheckpointer(inner)
    cp.put(
        {"configurable": {"thread_id": "t1"}},
        {"channel_values": {"messages": messages}},
        {},
        {},
    )
    assert inner.checkpoint["channel_values"]["messages"] == messages

def test_omit_switch_off(monkeypatch):
    """开关设 0 时，put 收到的 checkpoint 保持原样。"""
    monkeypatch.setenv("MYAF_CHECKPOINT_OMIT_TRANSCRIPT", "0")
    from langchain_core.messages import HumanMessage
    from myagentflow.agents.checkpointer.omit_transcript import (
        OmitTranscriptCheckpointer,
    )

    messages = [HumanMessage(content="hi")]
    inner = _RecordingSaver()
    cp = OmitTranscriptCheckpointer(inner)
    cp.put(
        {"configurable": {"thread_id": "t1"}},
        {"channel_values": {"messages": messages}},
        {},
        {},
    )
    assert inner.checkpoint["channel_values"]["messages"] == messages

def test_provider_does_not_strip_by_default(monkeypatch):
    """默认不包剥对话：聊天历史仍由 checkpointer 提供。"""
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    monkeypatch.delenv("MYAF_CHECKPOINT_OMIT_TRANSCRIPT", raising=False)

    from myagentflow.agents.checkpointer import provider
    from myagentflow.agents.checkpointer.omit_transcript import (
        OmitTranscriptCheckpointer,
    )

    provider.reset_checkpointer()
    cp = provider.get_checkpointer()
    assert not isinstance(cp, OmitTranscriptCheckpointer)
    provider.reset_checkpointer()

def test_omit_wrapper_accepted_by_langgraph(monkeypatch):
    """显式开启剥对话时，包装也必须能通过 LangGraph 的 saver 校验。"""
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    monkeypatch.setenv("MYAF_CHECKPOINT_OMIT_TRANSCRIPT", "1")

    from myagentflow.agents.checkpointer import provider
    from myagentflow.agents.lead_agent.graph import build_graph

    provider.reset_checkpointer()
    cp = provider.get_checkpointer()
    graph = build_graph(object(), cp)  # 只编译，不调用模型
    assert graph.checkpointer is cp
    provider.reset_checkpointer()
```

## 5. 验收

### 5.1 验收

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch02_01_checkpointer.py -q
```

预期：`5 passed`。失败时先查：`provider.reset_checkpointer()` 是否调用、`MYAF_CHECKPOINTER` 与路径是否成对设置、`setup()` 是否真的执行。

### 5.2 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch01_02_r0_e2e.py backend/tests/chapters/test_ch02_01_checkpointer.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

1. **跨进程恢复**：同一 sqlite 文件被两个 worker 打开时的锁竞争与版本冲突。
2. **断点续跑**：`interrupt` 后从检查点 resume；现在审批走异常，没有挂起点。
3. **清理策略**：按 thread 保留最近 N 个检查点，旧版本删除。
4. **检查点与消息表对账**：启动时抽样比对，发现「图有表无」要能修。
5. **迁移**：memory → sqlite 的导入工具。
6. **剥对话默认化**：回读接完后把默认切成「剥」，并做兼容开关。

每项都要有独立测试；当前只完成同进程恢复。

### 6.1 本章不做什么

- 不做跨进程/多 worker 恢复验证。
- 不做 `interrupt` 挂起与 resume。
- 不做检查点清理与迁移。
- 不做消息表与检查点自动对账。

### 6.2 下一章依赖

04.3 的 run 生命周期不存检查点，它只记「这次执行到哪」；两者不能混为一份状态。

## 审计补充：恢复前的工具回执配对 {#audit-receipt-pairs}

恢复 checkpoint 可能停在请求与工具结果之间。上游 `dangling_tool_call_middleware.sanitize_tool_call_pairs(messages)` 在模型调用前修复不完整历史；这不等于 checkpoint 持久化本身。仿写 `graph.py::call_tools` 正常返回带原 ID 的 ToolMessage，但没有恢复前 sanitize。输入是恢复后的消息列表，输出是修正后的列表或 None；缺失或错位回执是处理边界。本轮核对路径和符号，未运行恢复测试。详见[覆盖矩阵 01.5/04.2](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。

跨章阅读：[ 01.5 历史工具回执配对 ](../../01-最小可运行 Agent/05-工具调用循环/README.md#audit-receipt-pairs)。
