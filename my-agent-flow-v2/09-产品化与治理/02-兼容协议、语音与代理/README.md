# 第 09.2 章　兼容协议、语音与代理

[学习卡 09.2](%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.2.md)

[章节目录](../README.md#章节) · [agent_learning · 协议适配与语音管道](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_25_multimodal/03_voice_interaction.md)

**知识点**　兼容接口需要在外部字段和内部运行间做映射。语音输入还多出转写或合成，所以错误可能来自不同服务。

**动手观察**　分别读正文列出的兼容聊天和语音入口，各记一组输入、输出及失败状态；用 09 篇 SSE 格式作文本响应对照。

[本篇导航](../README.md)

## 先判定兼容请求的形状

外部请求先经历字段校验，再进入支持能力的分支。缺消息时调用模型毫无意义；请求流式输出而入口只支持同步时，需要返回未实现状态。若模型已经返回但没有完整答案，则定位到下游响应处理，三种错误的责任层不同。

## 0. 前置与目录结构

**前置**：保留第二工程 `my-agent-flow/backend` 在 09.1 结束时的所有文件与测试。在同一目录按本页步骤累加。

**本章要观察的结果**　聊天归档遇到零行拒写后能沿原事件号补交，目标批次合并失败时保留源意图。兼容路由另验输入与响应。空消息被拒绝；未支持的 stream 请求明确返回 501，不以普通同步响应冒充流。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/` 下的存储和配置、消息仓储、`memory/queue.py`、`memory/exchange_outbox.py`、抽取器和工作线程。完整顺序见[学习卡](./学习卡-09.2.md)。
- `app/gateway/` 中的 `routers/chat.py`、`routers/compat.py` 和 `main.py`。
- `tests/chapters/` 中的 `test_ch09_2_entry.py`、`test_turn_recovery_tool.py`、`test_memory_retry_observation.py` 与 `test_memory_handoff.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

把模型兼容请求、工作流兼容端点和音频链路放进各自的协议边界。

- 兼容层翻译消息、模型标识、响应结构和错误。
- ASR 将音频变文字，TTS 将文字变音频。
- 流式语音与 SSE 文本需要独立验收。

### 原理与调用逻辑：兼容协议应有明确支持范围

CompatIn处理外部请求形状，completions转换输入并取回结果。相似的字段名不保证语义兼容；工具调用、流式响应、语音和代理参数都需要各自实现，不能未处理仍返回成功。

**带着问题实现：** 列出支持字段、拒绝字段和默认行为，测试不支持请求明确失败。模型返回未完成tool_call或非最终答案时，不应包装成成功完成的普通文本。

跨章节原理见[《接口权限与可观测评估》](../../知识进阶/09-接口权限与可观测评估.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

原仓对比分别挂载模型与应用的 OpenAI 兼容路由，再看 speech 的 ASR WebSocket 与 TTS 流入口，最后在 LangGraph 模块查看已运行任务的续接流。

### 2.1 本章实现步骤

从上一章通过的第二工程开始，先按下面的文件页依次补齐本章使用的模块，再写本节后面的增量。

1. [准备记忆库存储和事务](./01-记忆库与事务.md)
2. [装配可消费的后台线程](./02-归档待办与工作线程.md)。先区分源结算、目标接收、源清理，再核对新建与合并的写入结果。
3. [在实际图工具执行后验证恢复](./03-恢复时不重复工具执行.md)。核对持久待办、图消息 ID 和文件写入次数，再按[两库回读练习](./03-恢复时不重复工具执行.md#handoff-lab)区分重放与拒写。


在 `my-agent-flow/backend/app/gateway/routers/compat.py` 按代码顺序新增 `CompatIn`、`_last_user` 和路由函数；模型工厂与图复用第二工程的起步骨架。运行 §3 的离线断言，检查「你好」返回 HTTP 200 和 `choices[0].message.content == "echo: 你好"`。

my-agent-flow/backend/app/gateway/routers/compat.py

```python
# 文件职责：compat.py；本段实现“2.1 本章实现步骤”涉及的输入、输出和边界处理。
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter()

class CompatIn(BaseModel):
    model: str = "myaf"
    messages: list[dict]
    stream: bool = False

def _last_user(messages: list[dict]) -> str:
    for message in reversed(messages):
        if message.get("role") == "user":
            content = message.get("content")
            if isinstance(content, str) and content.strip():
                return content
            break
    raise HTTPException(status_code=422, detail="需要非空的用户文本消息")

@router.post("/v1/chat/completions")
def completions(body: CompatIn) -> dict:
    from langchain_core.messages import AIMessage, HumanMessage
    from myagentflow.agents.lead_agent.graph import build_graph
    from myagentflow.models.factory import create_chat_model

    if body.stream:
        raise HTTPException(status_code=501, detail="本章兼容路由仅提供非流式 JSON")
    user_text = _last_user(body.messages)
    graph = build_graph(create_chat_model())
    out = graph.invoke(
        {"messages": [HumanMessage(content=user_text)]},
        {"configurable": {"thread_id": "compat"}},
    )
    messages = out.get("messages") or []
    final = messages[-1] if messages else None
    if (
        not isinstance(final, AIMessage)
        or final.tool_calls
        or final.invalid_tool_calls
        or not isinstance(final.content, str)
        or not final.content.strip()
    ):
        raise HTTPException(status_code=502, detail="模型未返回最终文本")
    return {
        "id": "chatcmpl-myaf",
        "object": "chat.completion",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": final.content},
                     "finish_reason": "stop"}],
        "model": body.model,
    }
```

读仿写 completions 和主图调用，对照如何抽取最后一条用户消息和组装选择项。用本地替身列出正常 JSON、缺用户消息、流式请求和音频格式四项契约。

仿写代码对照见 [`g:main.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/main.py)、[`g:routers/compat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/compat.py)。

### 按顺序保存本章文件

兼容端点使用 /v1 路径，直接挂载到同一个应用工厂。

在已有应用工厂的对应行之后各追加一行，沿用本章前置文件页刚接好的 FastAPI lifespan。

`my-agent-flow/backend/app/gateway/main.py`

```diff
--- a/app/gateway/main.py
+++ b/app/gateway/main.py
@@ -5,4 +5,5 @@

 from app.gateway.routers.chat import router as chat_router
+from app.gateway.routers.compat import router as compat_router


@@ -29,4 +30,5 @@
     app.get("/health")(lambda: {"ok": True})
     app.include_router(chat_router, prefix="/api")
+    app.include_router(compat_router)
     return app

```

### 按顺序保存本章文件

把下面的断言保存在测试目录，后续章节运行累计测试时也会复验本章入口。§3 保留可直接执行的交互示范。

`my-agent-flow/backend/tests/chapters/test_ch09_2_entry.py`

```python
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage


def test_chapter_entry_point():
    from unittest.mock import patch

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from myagentflow.models.providers.stub import StubChatModel

    from app.gateway.routers.compat import router

    app = FastAPI()
    app.include_router(router)
    with patch("myagentflow.models.factory.create_chat_model", return_value=StubChatModel()):
        response = TestClient(app).post("/v1/chat/completions", json={
            "messages": [{"role": "user", "content": "你好"}],
        })
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "echo: 你好"


def test_gateway_rejects_unsupported_completion_requests():
    from fastapi.testclient import TestClient

    from app.gateway.main import create_app

    client = TestClient(create_app())
    path = "/v1/chat/completions"
    assert client.post(path, json={"messages": []}).status_code == 422
    assert client.post(path, json={"messages": [{"role": "user", "content": "你好"}],
                                   "stream": True}).status_code == 501


def test_gateway_keeps_memory_worker_lifespan():
    from fastapi.testclient import TestClient
    from myagentflow.memory import worker

    from app.gateway.main import create_app

    worker.stop_worker()
    with TestClient(create_app()) as client:
        assert client.get("/health").json() == {"ok": True}
        assert worker._worker is not None
        thread = worker._worker._thread
        assert thread is not None and thread.is_alive()
    assert not thread.is_alive()
    assert worker._worker is None


@pytest.mark.parametrize("reply", [
    AIMessage(content="  "),
    AIMessage(content="正在查资料", tool_calls=[{"name": "lookup", "args": {}, "id": "c1"}]),
    AIMessage(content="正在查资料", invalid_tool_calls=[{"name": "lookup", "args": "{", "id": "c2"}]),
])
def test_gateway_rejects_unfinished_model_reply(monkeypatch, reply):
    from myagentflow.models import factory

    from app.gateway.main import create_app

    class OfflineModel:
        def invoke(self, messages):
            return reply

    monkeypatch.setattr(factory, "create_chat_model", OfflineModel)
    response = TestClient(create_app()).post("/v1/chat/completions", json={
        "messages": [{"role": "user", "content": "你好"}],
    })
    assert response.status_code == 502
    assert "choices" not in response.json()
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 本节命令：3. 内嵌测试。
uv run python - <<'PYTHON'
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from myagentflow.models.providers.stub import StubChatModel

from app.gateway.routers.compat import router

app = FastAPI()
app.include_router(router)
with patch("myagentflow.models.factory.create_chat_model", return_value=StubChatModel()):
    response = TestClient(app).post("/v1/chat/completions", json={
        "messages": [{"role": "user", "content": "你好"}],
    })
assert response.status_code == 200
assert response.json()["choices"][0]["message"]["content"] == "echo: 你好"
PYTHON
```

断言验证 JSON 结构与模型回显。在差异清单分开记录：仿写兼容路由固定返回 JSON；原仓的流式文本、ASR、TTS 需要独立用例。

## 4. 验收

本章定向回归共 26 项（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_memory_retry_observation.py tests/chapters/test_turn_recovery_tool.py tests/chapters/test_memory_handoff.py tests/chapters/test_ch09_2_entry.py -q
```

其中抽取观察 11 项、工具恢复 2 项、两库交接 7 项、兼容端点 6 项。当前正文从第二工程基线累建到这里预计 202 项（含 07.7 新增 4 项）。固定篇分支沿用原测试集。

用 [学习卡 09.2](./学习卡-09.2.md) 的单章实验对照实际回执，再运行累计测试。

## 5. 完整化与边界

本章将非流式兼容路由挂到主应用。请求缺少有效用户文本返回 422，要求流式响应返回 501。模型只返回空白、非文本内容或待处理的工具调用时，接口返回 502。只有最终助手文本能产生带 `finish_reason: stop` 的成功响应。ASR、TTS 和线上代理仍需各自的验收。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
