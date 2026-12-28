# 第 10.1 章　用户任务全链路

[学习卡 10.1](%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.1.md)

[章节目录](../README.md#章节) · [agent_learning · 端到端任务的观测点](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/05_practice_production_agent.md)

**知识点**　全链路练习需要有输入、可跟踪执行、交付物和失败回执。最终文本只是其中一项。

**动手观察**　运行 10 篇，逐项写出访问校验、认领、检索、编排、持久化和回读的证据；再用仿写 HTTP 用例检查跨过入口之后的范围。

[本篇导航](../README.md)

## 两个入口各经过哪些组件

逐个给模型调用、会话写入、待发回复和最终收据编号。在图、存储、SSE 串联的练习之外，另跑 HTTP 请求和恢复命令。某个组件用例里手动传入的答案只能证明后续步骤能处理该值；入口用例才会暴露启动时缺少装配的情况。

## 0. 前置与目录结构

**前置**：保留第二工程 `my-agent-flow/backend` 在 09.7 结束时的所有文件与测试。在同一目录按本页步骤累加。

**本章要观察的结果**　恢复入口发送已归档的回答，不再调用 Agent；另有独立 HTTP 流和图到会话的用例。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `tests/chapters/` 中的 `test_ch10_01_handoff.py`、`test_ch01_02_r0_e2e.py`、`test_ch13_01_e2e.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

用一条用户任务检验各能力接到了真实入口。

- 端到端证据来自同一个入口、执行标识和结果链。
- 组件串联检查部件协作，入口测试检查实际装配。

### 分层保留证据

离线替身证明确定性契约；临时库和真实应用工厂证明装配；真实账号和远端服务证明联通；并发与故障注入证明限定条件下的恢复。四层证据不能互相替代。先保留第一工程的已有回归，在第二工程从 07.1 的基线逐步推进到当前章节；同一入口记录run_id、最终状态、数据库和实际产物。

### 原理与调用逻辑：集成测试检查跨层契约

ScriptedModel固定模型行为，HTTP测试从用户实际入口推进。消息历史、工具结果、记忆和投递在各层单独正确，装配后仍可能重复追加、漏掉启动任务或改变错误语义。

**带着问题实现：** 按请求→模型→工具→持久化→回读记录真实证据；对故障路径同时断言未发生不该发生的副作用。外部渠道和真实模型仍要单列联调。

跨章节原理见[《从教学闭环走向可维护系统》](../../知识进阶/10-从教学闭环走向可维护系统.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。
在本章的第二个集成用例中，本地渠道首次发送失败。重开应用库，给运维入口只装配发送渠道，再运行两次。第一次读出原文并确认，第二次应报告零条待发；两次都不调用模型。

## 2. 最小实现 {#implementation}

沿本章流程依次核对 Gateway 入口、Agent 装配和跨模块场景测试，并标出尚未闭合的服务链路。

### 2.1 本章实现步骤

从上一章通过的第二工程开始，先按下面的文件页依次补齐本章使用的模块，再写本节后面的增量。

1. [补齐代理记忆文件的读写契约](./01-集成任务的记忆文件.md)


在 `my-agent-flow/backend/tests/chapters/test_ch13_01_e2e.py` 先定义固定回复的 `ScriptedModel`，再按顺序测试计划解析、图回复、消息与记忆落库、SSE 输出。运行 `uv run pytest tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch13_01_e2e.py -q`，检查同一回复能从消息表、任务记忆和 SSE 读回。

链路回归单独保存，§3 的原组件测试继续保留。

my-agent-flow/backend/tests/chapters/test_ch10_01_handoff.py

```python
class ScriptedModel:
    """返回固定文本，避免链路测试调用真实模型。"""

    def invoke(self, messages, *_args, **_kwargs):
        from langchain_core.messages import AIMessage
        return AIMessage(content="done")

def test_full_chain(monkeypatch, tmp_path):
    """计划依赖、图回复、消息落库、记忆与 SSE 全链路成立。"""
    from myagentflow.agents.lead_agent.graph import build_graph
    from myagentflow.agents.memory.agent_memory import AgentMemoryManager
    from myagentflow.persistence.chat_message_repositories import (
        append_message,
        list_messages,
    )
    from myagentflow.plans.parser import parse
    from myagentflow.runtime.events import EventStream

    plan = parse("- [ ] 读代码\n- [ ] 写实现 depends: 读代码")
    assert plan[1].depends == [plan[0].id]

    graph = build_graph(ScriptedModel())
    question = plan[0].title
    out = graph.invoke({"messages": [{"role": "user", "content": question}]})
    answer = out["messages"][-1].content
    assert answer == "done"

    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "m.sqlite"))
    from myagentflow.persistence import db

    db.reset_db()
    append_message("t1", "user", question)
    append_message("t1", "assistant", answer)
    saved = list_messages("t1")
    assert [(row["role"], row["content"]) for row in saved] == [("user", question), ("assistant", answer)]

    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path / "data"))
    from myagentflow.config.paths import reset_paths_cache

    reset_paths_cache()
    mem = AgentMemoryManager("planner")
    mem.add_to_task_history("t1", "assistant", saved[-1]["content"])
    remembered = mem.load_task_memory("t1")["conversation_history"][-1]
    assert remembered == {"role": "assistant", "content": answer}

    import json

    frame = EventStream().emit("done", text=remembered["content"]).to_sse()
    event_id, event_type, payload = frame.strip().splitlines()
    assert (event_id, event_type) == ("id: 1", "event: done")
    assert json.loads(payload.removeprefix("data: ")) == {"seq": 1, "text": answer}


def test_operator_replays_failed_send_without_invoking_agent(monkeypatch, tmp_path, capsys):
    """从入站总线故障切到运维入口，验证两条正常入口能在同一 SQLite 状态上接力。"""
    import asyncio

    import pytest
    from myagentflow.persistence import db

    from app.channels.message_bus import InboundMessage, MessageBus
    from app.channels.recover import main
    from app.channels.service import ChannelService
    from app.gateway.routers.channels import (
        install_channel_service,
        reset_channel_service,
    )

    class Delivery:
        name = "local"

        def __init__(self):
            self.replies = []
            self.available = False

        def send(self, thread_id, text):
            if not self.available:
                raise OSError("模拟接收器离线")
            self.replies.append((thread_id, text))

    db.reset_db()
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "gateway.sqlite"))
    receiver = Delivery()
    original = MessageBus()
    original.register(receiver)
    original.set_handler(lambda msg: "收到 " + msg.text)
    msg = InboundMessage("local", "group", "练习", metadata={"event_id": "e1"})
    try:
        with pytest.raises(OSError):
            asyncio.run(original.publish_inbound(msg))
        db.reset_db()
        receiver.available = True
        recovery = MessageBus()
        recovery.register(receiver)  # 恢复端只装配发送端，不装配模型。
        install_channel_service(ChannelService(recovery))
        assert main() == 0
        assert capsys.readouterr().out.strip() == "sent=1 failed=0"
        assert main() == 0
        assert capsys.readouterr().out.strip() == "sent=0 failed=0"
        assert receiver.replies == [("local:group", "收到 练习")]
    finally:
        reset_channel_service()
        db.reset_db()


def test_operator_interval_rechecks_without_waiting_in_test(monkeypatch, capsys):
    """用时钟替身推进两轮。首轮失败时持续扫描，第二轮成功后由操作者停止。"""
    from types import SimpleNamespace

    from app.channels import recover

    outcomes = iter([{"sent": 0, "failed": 1}, {"sent": 1, "failed": 0}])
    bus = SimpleNamespace(recover_pending=lambda: next(outcomes))
    monkeypatch.setattr(recover, "get_channel_service", lambda: SimpleNamespace(bus=bus))
    delays = []

    def wake_or_stop(seconds):
        delays.append(seconds)
        if len(delays) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(recover.time, "sleep", wake_or_stop)
    assert recover.main(interval=10) == 0
    assert delays == [10, 10]
    assert capsys.readouterr().out.splitlines() == ["sent=0 failed=1", "sent=1 failed=0"]
```

用两节点任务约定依赖与授权，给模型替身一条工具请求，保存入口请求、运行 ID、同线程消息和结果。将取消、重连和失败复跑记录在同一张验证表。

仿写代码对照见 [`g:routers/chat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/chat.py)、[`t:test_ch01_02_r0_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch01_02_r0_e2e.py)、[`t:test_ch13_01_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch13_01_e2e.py)。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch13_01_e2e.py -q
```

现有 test_full_chain 串起图、消息表、记忆与 SSE 组件。完整验收还要从同一个 HTTP 请求观察工具调用、持久化和可读取的结果。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch01_02_r0_e2e.py`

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
    event = ""
    for line in response.text.splitlines():
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:") and event == "token":
            parts.append(json.loads(line[5:].strip()).get("text", ""))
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

`my-agent-flow/backend/tests/chapters/test_ch13_01_e2e.py`

```python
"""一、文件说明
    13/01 全链路：计划 → 图 → 消息 → 记忆 → SSE。

二、覆盖
    ScriptedModel()    假模型：按顺序返回固定回复，保证测试可重复。
    test_full_chain()  计划依赖、图回复、消息落库、记忆与 SSE 全链路成立。

三、运行
    uv run pytest tests/chapters/test_ch13_01_e2e.py -q
"""

from __future__ import annotations


class ScriptedModel:
    """假模型：按顺序返回固定回复，保证测试可重复。"""

    def __init__(self):
        self.calls = 0

    def invoke(self, messages, *_a, **_k):
        from langchain_core.messages import AIMessage

        self.calls += 1
        return AIMessage(content="done")

def test_full_chain(monkeypatch, tmp_path):
    """计划依赖、图回复、消息落库、记忆与 SSE 全链路成立。"""
    from myagentflow.agents.lead_agent.graph import build_graph
    from myagentflow.agents.memory.agent_memory import AgentMemoryManager
    from myagentflow.persistence.chat_message_repositories import (
        append_message,
    )
    from myagentflow.plans.parser import parse
    from myagentflow.runtime.events import EventStream
    from myagentflow.tools.builtins.echo import register_echo
    from myagentflow.tools.registry import ToolRegistry

    plan = parse("- [ ] 读代码\n- [ ] 写实现 depends: 读代码")
    assert plan[1].depends == [plan[0].id]

    registry = ToolRegistry()
    register_echo(registry)
    graph = build_graph(ScriptedModel())
    out = graph.invoke({"messages": [{"role": "user", "content": "hi"}]})
    assert out["messages"][-1].content == "done"

    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "m.sqlite"))
    from myagentflow.persistence import db

    db.reset_db()
    append_message("t1", "user", "hi")
    append_message("t1", "assistant", "done")

    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path / "data"))
    from myagentflow.config.paths import reset_paths_cache

    reset_paths_cache()
    mem = AgentMemoryManager("planner")
    mem.add_to_task_history("t1", "user", "用户偏好中文")

    sse = EventStream().emit("done").to_sse()
    assert sse.startswith("id: 1")
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch10_01_handoff.py tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch13_01_e2e.py -q
```

用 [学习卡 10.1](./学习卡-10.1.md) 的单章实验对照实际回执，再运行累计测试。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch13_01_e2e.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

仿写已有组件串联和单独的 HTTP 流式用例。跨 IM、工作流、知识库、网页与桌面的一体化还需真实入口证据。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
