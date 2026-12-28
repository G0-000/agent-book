# 第 09.1 章　Gateway 与聊天 API

[学习卡 09.1](%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.1.md)

[章节目录](../README.md#章节) · [agent_learning · Gateway 组装与契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/02_api_service.md)

**知识点**　应用入口注册路由、组装依赖，再把请求转换成运行时输入。接口级测试可以验证调用是否真正走到能力层。

**动手观察**　运行 HTTP 流用例，写下请求、事件名、结束信号和历史读取，再从原仓 create_app 追到路由注册。

[本篇导航](../README.md)

本章运行本地单用户 SSE 路线。要在入口区分用户和工作区，先完成本章，再学[09.4 会话入口授权](../04-身份、组织、ACL%20与%20Workspace/README.md)。

## 一轮聊天有三个观察位置

HTTP 读者看到流结束、模型拿到的消息序列、数据库保存的一问一答，分别回答三个问题。发第二轮时将第一轮答案设成容易识别的值，检查模型输入是否包含它；若只在历史列表能看见，排查组装下一轮输入的路径。

## 0. 前置与目录结构

**前置**　第二工程已从基线累建至 08.6。保留 08.6 的人工对账、审计回滚用例和当前目录。以下四步依次新增应用库、图检查点、HTTP 入口和失败轮次恢复，每步给出读者要保存的完整文件或针对前一步的差异。

**本章要观察的结果**　两轮分别读到对应回答；第二次模型输入包含前一问一答，归档按 user、assistant 顺序追加。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `tests/chapters/` 中的 `test_ch01_02_r0_e2e.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

从 HTTP 请求追到运行入口和事件流，并理解网关隔离故障的职责。

- FastAPI 路由负责验证传输输入。
- 运行 ID 和线程 ID 支持排查。
- SSE 区分增量、终态与错误。
- 流量分级把不同负载的拥塞隔开。

### 原理与调用逻辑：入口装配决定功能是否真正生效

HTTP路由将请求转成图输入，再把图事件编码给客户端；_history_from_table提供业务历史。生命周期启动、身份、消息追加和saver必须在同一实际入口检查，独立函数测试无法证明路由接线正确。

**带着问题实现：** 原 HTTP 测试覆盖首轮和第二轮历史，第三步的补充用例分别验证错误和取消；断线后按约定重连或取消。看到200响应头不代表流最终成功，应检查终态事件及已提交消息。

跨章节原理见[《接口权限与可观测评估》](../../知识进阶/09-接口权限与可观测评估.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

从 `create_app` 和 `router_registry` 查看装配。主运行入口依部署使用进程内 LangGraph 挂载或外部代理。续接流、v4 会话投影与流量分级看各自入口。

### 2.1 本章实现步骤

1. [建立会话与有序消息表](./01-会话表与消息顺序.md)。从一条 HTTP 请求辨认会话键；用数据库事务给同一线程的记录排序。
2. [装配检查点并判断恢复来源](./02-检查点与恢复来源.md)。比较活跃图与空图：前者追加新问题，后者从持久表取可见历史。
3. [接入请求、取消和流终态](./03-请求和流的终态.md)。把模型创建留在请求阶段，成功后才追加助手消息。本章树为 my-agent-flow/backend 下的 packages/harness/myagentflow/{config,persistence,agents/checkpointer,session_execution}、app/gateway/{main.py,routers/chat.py} 和 tests/chapters/。
4. [补交失败轮次，再开始下一问](./04-未完成轮次与幂等恢复.md)。在图先于归档提交时核对 run_id，并验证热读、重启与并发。

**源码阅读顺序**　2026-12-28 核对。先从 [EvoFlow 的 create_app](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/app.py#L343) 看应用如何装载路由，再沿 my-agent-flow 提交 `f528881` 的 `backend/app/gateway/routers/chat.py` 读 chat → _prepare_turn → _initial_state → stream_graph。练习在本地单用户入口保留这一读回顺序，用已有模型图返回 SSE，暂不挂载工具审批和远端代理。最后读[旧笔记“在 FastAPI 中实现流式 SSE”](../../../agent-learning/chapter_22_deployment/04_streaming_concurrency.md)解释为什么回答过程中出错仍可能看到 HTTP 200。试改变一条只存在于表中的正文，分别预测热读和冷读的模型输入，再用第三步的测试核对。

下面保留历史函数示意，供阅读完整实现时对照。

**历史读取函数示意（片段；本章第三步给出完整路由）**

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

当前入口见 `f528881` 的 `backend/app/gateway/main.py`、`backend/app/gateway/routers/chat.py` 和 `backend/tests/chapters/test_ch01_02_r0_e2e.py`。下列链接保留更早的源码快照，供追查接口演进。历史仿写代码对照见 [`g:main.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/main.py)、[`g:routers/chat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/chat.py)、[`t:test_ch01_02_r0_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch01_02_r0_e2e.py)。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py -q
```

断言 HTTP 200、增量拼出的回复、`done` 事件以及第二轮得到同一线程历史。无效请求、上游异常、过载与重连按不同入口分别验证。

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

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py -q
```

原测试应见两轮回答和四条归档。再运行第三个文件页的三项边界测试，分别区分热检查点、冷表回填、失败和取消，再完成第四个文件页的 8 项恢复回归，最后运行累计测试。

```bash
uv run pytest -q
```

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

本章在 `POST /api/chat` 打通本地 SSE 协议。Gateway 过载、图代理与持久化回放未纳入本章实现。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。

## 审计补充：过载车道分类（只读扩展） {#audit-overload-lanes}

上游 `app/gateway/traffic_lanes.py::classify_path(path, method=...)` 将路径和方法映射为车道决策，`overload_action(lane)` 返回该车道的过载动作。输入是路径、HTTP 方法及车道，输出是分类/策略；规则分类并不证明压力下容量或延迟。仿写 `app/gateway/main.py::create_app` 装配路由，没有等价三车道实现，因此只读扩展，不新增功能。按样例比较普通数据请求与低优先级请求的分类和动作；本轮未跑压力测试。详见[覆盖矩阵 09.1](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。
