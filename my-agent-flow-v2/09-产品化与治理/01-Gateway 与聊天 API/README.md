# 第 09.1 章　Gateway 与聊天 API

[章节目录](../README.md#章节) · [agent_learning · Gateway 组装与契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/02_api_service.md)

**知识点**　应用入口注册路由、组装依赖，再把请求转换成运行时输入。接口级测试可以验证调用是否真正走到能力层。

**动手观察**　运行 HTTP 流用例，写下请求、事件名、结束信号和历史读取，再从原仓 create_app 追到路由注册。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 01.1 章建好 `backend/packages/harness/myagentflow/automation/store.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── app/
    │   └── gateway/
    │       └── routers/
    │           └── chat.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch01_02_r0_e2e.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

从 HTTP 请求追到运行入口和事件流，并理解网关隔离故障的职责。

- FastAPI 路由负责验证传输输入。
- 运行 ID 和线程 ID 支持排查。
- SSE 区分增量、终态与错误。
- 流量分级把不同负载的拥塞隔开。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`create_app`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/app.py#L343) → [`g:router_registry.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/router_registry.py) → [`g:lazy_langgraph.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/lazy_langgraph.py) → [`g:routers/langgraph_proxy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/langgraph_proxy.py) → [`stream_v4_session`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/v4/routes.py#L86) → [`g:traffic_lanes.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/traffic_lanes.py)

先修知识与实验：[agent_learning · Gateway 组装与契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/02_api_service.md) · [篇级代码](../../09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

从 `create_app` 和 `router_registry` 查看装配。主运行入口依部署使用进程内 LangGraph 挂载或外部代理。续接流、v4 会话投影与流量分级看各自入口。

**EvoFlow 阅读顺序**

1. [`create_app`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/app.py#L343)
2. [`g:router_registry.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/router_registry.py)
3. [`g:lazy_langgraph.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/lazy_langgraph.py)
4. [`g:routers/langgraph_proxy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/langgraph_proxy.py)
5. [`stream_v4_session`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/v4/routes.py#L86)
6. [`g:traffic_lanes.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/traffic_lanes.py)

### 3.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/app/gateway/routers/chat.py` 创建或修改 `_history_from_table`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch01_02_r0_e2e.py -q`，确认chat.history_limit 进配置：_history_from_table 缺省按配置条数回读。

my-agent-flow/backend/app/gateway/routers/chat.py

```python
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
```

在仿写的 POST /api/chat HTTP 用例检查请求和首尾事件，读应用装配区列出挂载路由。对照原仓分清转发 LangGraph、v4 订阅和 /runs 运维管理。

仿写代码对照见 [`g:main.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/main.py)、[`g:routers/chat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/chat.py)、[`t:test_ch01_02_r0_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch01_02_r0_e2e.py)。

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py -q
```

断言 HTTP 200、增量拼出的回复、`done` 事件以及第二轮得到同一线程历史。无效请求、上游异常、过载与重连按不同入口分别验证。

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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch01_02_r0_e2e.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

仿写仓用 /chat 打通最小协议。Gateway 过载、LangGraph 反代与 v4 投影属于 EvoFlow 产品级能力。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。

## 审计补充：过载车道分类（只读扩展） {#audit-overload-lanes}

上游 `app/gateway/traffic_lanes.py::classify_path(path, method=...)` 将路径和方法映射为车道决策，`overload_action(lane)` 返回该车道的过载动作。输入是路径、HTTP 方法及车道，输出是分类/策略；规则分类并不证明压力下容量或延迟。仿写 `app/gateway/main.py::create_app` 装配路由，没有等价三车道实现，因此只读扩展，不新增功能。按样例比较普通数据请求与低优先级请求的分类和动作；本轮未跑压力测试。详见[覆盖矩阵 09.1](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。

源码锚点：[路径分类](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/traffic_lanes.py#L163)、[过载动作](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/traffic_lanes.py#L393)。
