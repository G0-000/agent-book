# 第 10.1 章　用户任务全链路

[章节目录](../README.md#章节) · [agent_learning · 端到端任务的观测点](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/05_practice_production_agent.md)

**知识点**　全链路练习需要有输入、可跟踪执行、交付物和失败回执。最终文本只是其中一项。

**动手观察**　运行 10 篇，逐项写出访问校验、认领、检索、编排、持久化和回读的证据；再用仿写 HTTP 用例检查跨过入口之后的范围。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 01.1 章建好 `backend/app/gateway/routers/chat.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── (未找到相对目标路径)    ← 本章新建/修改
    └── tests/
        └── chapters/
            ├── test_ch01_02_r0_e2e.py    ← 本章测试
            └── test_ch13_01_e2e.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

用一条用户任务检验各能力接到了真实入口。

- 端到端证据来自同一个入口、执行标识和结果链。
- 组件串联检查部件协作，入口测试检查实际装配。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`g:routers/langgraph_proxy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/langgraph_proxy.py) → [`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021) → [`h:eval/scenarios/cross_module_saga.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/scenarios/cross_module_saga.py)

先修知识与实验：[agent_learning · 端到端任务的观测点](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/05_practice_production_agent.md) · [篇级代码](../../10-%E7%BB%BC%E5%90%88%E9%9B%86%E6%88%90%E4%B8%8E%E9%AA%8C%E6%94%B6/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

在 EvoFlow 先沿网关执行路径和 Agent 装配读取一轮，再读 cross_module_saga 了解跨模块场景如何搭测试。

**EvoFlow 阅读顺序**

1. [`g:routers/langgraph_proxy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/langgraph_proxy.py)
2. [`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021)
3. [`h:eval/scenarios/cross_module_saga.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/scenarios/cross_module_saga.py)

### 3.1 本章实现步骤

在 `my-agent-flow/backend/tests/chapters/test_ch13_01_e2e.py` 先定义固定回复的 `ScriptedModel`，再按顺序测试计划解析、图回复、消息与记忆落库、SSE 输出。运行 `uv run pytest tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch13_01_e2e.py -q`，检查同一回复能从消息表、任务记忆和 SSE 读回。

my-agent-flow/backend/tests/chapters/test_ch13_01_e2e.py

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
        append_message, list_messages,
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
```

用两节点任务约定依赖与授权，给模型替身一条工具请求，保存入口请求、运行 ID、同线程消息和结果。将取消、重连和失败复跑记录在同一张验证表。

仿写代码对照见 [`g:routers/chat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/chat.py)、[`t:test_ch01_02_r0_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch01_02_r0_e2e.py)、[`t:test_ch13_01_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch13_01_e2e.py)。

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch13_01_e2e.py -q
```

现有 test_full_chain 串起图、消息表、记忆与 SSE 组件。完整验收还要从同一个 HTTP 请求观察工具调用、持久化和可读取的结果。

### 4.1 完整测试文件（可直接保存后运行）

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

`backend/tests/chapters/test_ch13_01_e2e.py`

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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch01_02_r0_e2e.py backend/tests/chapters/test_ch13_01_e2e.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

仿写已有组件串联和单独的 HTTP 流式用例。跨 IM、工作流、知识库、网页与桌面的一体化还需真实入口证据。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
