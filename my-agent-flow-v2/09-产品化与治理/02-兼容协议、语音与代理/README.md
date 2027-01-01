# 第 09.2 章　兼容协议、语音与代理

[学习卡 09.2](%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.2.md)

[章节目录](../README.md#章节) · [agent_learning · 协议适配与语音管道](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_25_multimodal/03_voice_interaction.md)

向 `/v1/chat/completions` 发“你好”，收到 `echo: 你好`。如果漏掉了应用工厂里的路由注册，这个例子还会通过吗？先看测试把请求发给谁。单独挂载路由能检查消息转换，这里要用 `create_app()` 创建应用，再发请求检查注册是否生效。

本章还要接好 09.1 的聊天归档。沿 `/api/chat` 追踪回答和记忆待办，沿 `/v1/chat/completions` 检查一次同步回答。两条路共用应用，兼容请求不会走聊天的归档回调。

## 0. 前置与目录结构

从 [09.1 章末](../01-Gateway%20与聊天%20API/README.md#acceptance) 的 `my-agent-flow/backend` 继续，保留已通过的 189 项、共享模型、恢复夹具和应用工厂。沿用[第二工程基线](../../03-工具与行动/03-stage-baseline.md)的离线配置、`StubChatModel` 和 `build_graph`。测试在进程内发请求，无需启动网关或配置在线模型。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/` 下的存储和配置、消息仓储、`memory/queue.py`、`memory/exchange_outbox.py`、抽取器和工作线程。完整顺序见[学习卡](./学习卡-09.2.md)。
- `app/gateway/` 中的 `routers/chat.py`、`routers/compat.py` 和 `main.py`。
- `tests/chapters/` 中的 `test_ch09_2_entry.py`、`test_turn_recovery_tool.py`、`test_memory_retry_observation.py` 与 `test_memory_handoff.py`。

## 1. 先沿请求走一遍

1. **能不能接收？** `CompatIn` 要求 `messages` 是字典列表。缺字段会在进入函数前返回 422。空列表能通过形状校验。进入 `completions` 后先检查 `stream`，为真就返回 501。否则 `_last_user` 从后往前找最近一条用户消息，找不到、内容非字符串或全是空白都返回 422。最后一条用户消息无效时不会退回更早的问题。
2. **模型看见什么？** 路由只把这条用户原文包成 `HumanMessage`，交给 `build_graph(create_chat_model())`，再调用 `graph.invoke`。这里没有传入历史检查点或工具。`model` 默认是 `myaf`，只回填到响应体，客户端改它不会切换模型。
3. **何时可以说完成？** 检查图的最后一条消息。只有 `AIMessage` 带非空白文本，且没有待执行或解析失败的工具调用，才把原文放进 `choices[0].message.content`，标记 `finish_reason: stop`。否则返回 502。比如“正在查资料”后面还带着工具请求，直接交给客户端会让它误以为本轮已经结束。

### 对照 EvoFlow 的两个入口 {#upstream}

2027-01-01 核对 [EvoFlow 路由注册](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/router_registry.py#L177-L178)。两个入口都以 `chat/completions` 结尾，执行对象不同。

- [应用入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/openai_compat_apps.py#L273-L321)的 `/v1/chat/completions` 校验应用令牌，运行已发布的工作流。同步、流式和异步受理各有分支，流式和异步不能同时请求。
- [模型入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/openai_compat_models.py#L48-L70)的 `/openai/v1/chat/completions` 调用已配置的模型。这里请求流式或传空列表会返回 400。
- **课堂取舍**　借用应用入口的路径，用单轮图练习同步 JSON。422、501 和未完成回复的 502 是本章约定。后台记忆的两库交接与拒写实验是另一组教学扩展，单独验收。

## 2. 最小实现 {#implementation}

### 2.1 本章实现步骤

从上一章通过的第二工程开始，先按下面的文件页依次补齐本章使用的模块，再写本节后面的增量。

1. [准备记忆库存储和事务](./01-记忆库与事务.md)
2. [装配可消费的后台线程](./02-归档待办与工作线程.md)。先区分源结算、目标接收、源清理，再核对新建与合并的写入结果。
3. [在实际图工具执行后验证恢复](./03-恢复时不重复工具执行.md)。核对持久待办、图消息 ID 和文件写入次数，再按[两库回读练习](./03-恢复时不重复工具执行.md#handoff-lab)区分重放与拒写。

### 2.2 写非流式兼容路由 {#compat-router}

前三页完成后，先写请求模型、用户文本选择和响应判定。等路由、工厂和完整测试文件都保存后再运行本页命令。

新建 `my-agent-flow/backend/app/gateway/routers/compat.py`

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

### 2.3 把路由接到已有工厂 {#compat-app}

保留前面接好的 `_lifespan` 和聊天路由。在导入 `chat_router` 后导入 `compat_router`，再在 `create_app()` 返回前挂载它。兼容路由已经声明 `/v1`，不要再加聊天路由的 `/api` 前缀。下面只添加两行，`+` 是差异标记。

局部更新 `my-agent-flow/backend/app/gateway/main.py`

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

### 2.4 先辨认测试入口，再保存六项用例 {#compat-tests}

先看每组测试创建的应用，再预测结果。`TestClient` 可以直接发请求。要观察启动与关闭，还需要用 `with` 进入并退出应用的生命周期。

| 测试函数 | 请求交给谁 | 读哪条证据 |
|---|---|---|
| `test_chapter_entry_point` | 新建 `FastAPI()`，只挂 `router`。把模型工厂替换成返回 `StubChatModel` 的函数，发送“你好” | 200 且首个选项的正文为 `echo: 你好`。跳过了 `create_app()`，所以即使漏做 2.3，这一项也能通过 |
| `test_gateway_rejects_unsupported_completion_requests` | `TestClient(create_app())` 先发空列表，再发带 `stream: true` 的正常用户消息 | 一项测试断言两次响应，依次为 422、501。两个分支都在创建模型之前返回 |
| `test_gateway_keeps_memory_worker_lifespan` | 先停旧线程，再进入 `with TestClient(create_app())`，访问 `/health` | 返回 `{"ok": true}`，块内检查工作线程存活，退出后检查同一线程停止且 `_worker` 清空。这里没有检查批次是否被消费 |
| `test_gateway_rejects_unfinished_model_reply` | 保留 `create_app()` 和图，只让模型工厂构造 `OfflineModel`。对同一句“你好”分别返回空白、带 `tool_calls` 的文本、带 `invalid_tool_calls` 的文本 | 参数化为三项，每项都要看到 502 且响应里没有 `choices`。替身模拟的是模型返回值，未连接外部服务 |

把下面整段保存到同一文件，包含最后的参数化测试。四个函数共收集 1 + 1 + 1 + 3 项。

新建 `my-agent-flow/backend/tests/chapters/test_ch09_2_entry.py`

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

## 3. 内嵌测试 {#compat-check}

先在 `my-agent-flow/backend` 运行刚保存的完整文件。预期 6 项通过，注意最后一个函数的三行参数化结果。

```bash
uv run pytest tests/chapters/test_ch09_2_entry.py -v
```

再在同一目录执行下面的交互示范。它只重复第一项的单独路由回显，两条断言通过时没有业务输出。对照上一条命令，找出示范里缺少的应用工厂和生命周期。

执行目录 `my-agent-flow/backend`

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

**按失败位置排查**

- 回显通过，工厂请求却是 404，先核对 [2.3](#compat-app) 的注册行和前缀。若是 422，先看请求体有没有 `messages`，再查最近一条用户文本。测 501 时使用合法文本，避免把字段错误当作流式拒绝。
- 健康检查可读但线程状态不对，检查 `FastAPI(lifespan=_lifespan)`、`with` 的缩进和 `finally` 里的 `stop_worker()`。要证明消费结果，回到[抽取与队列实验](./02-归档待办与工作线程.md)读库。
- 未完成回复被当成成功时，先看 `OfflineModel` 的替换位置，再逐项核对末条消息的文本和两个工具字段。这组三例没有单测结构化内容。

## 4. 验收 {#acceptance}

本章定向回归共 26 项（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_memory_retry_observation.py tests/chapters/test_turn_recovery_tool.py tests/chapters/test_memory_handoff.py tests/chapters/test_ch09_2_entry.py -q
```

按文件顺序核对抽取观察 11 项、工具恢复 2 项、两库交接 7 项、入口测试 6 项。[学习卡](./学习卡-09.2.md)另选其中的 1 + 2 + 4 项，重复运行不会增加总数。

仍在 `my-agent-flow/backend` 运行累计回归。

```bash
uv run pytest -q
```

当前手写工程应有 **215 项**，即 09.1 的 189 项加本章 26 项。若只收集到旧版的 202 项，回看 [08.2 调度实验](../../08-自动化与主动%20Agent/02-调度器与重启补偿/README.md#original-minute)。该章从 3 项增至 16 项，`test_ch08_02_scheduler.py` 新增 11 项，`test_automation_scheduler_slot_claim.py` 新增 2 项。先对照收集到的用例名，再判断是否漏写。

[篇09 固定版](../README.md)配套的旧正文在本章选 3 个文件、18 项。当前手写版多了工具恢复中的 1 项和两库交接的 7 项。固定分支的 602 项是 `AgentFlowBot/backend` 整篇结束时的累计数，包含前六篇。

## 5. 完整化与边界

入口文件的六项没有用 `create_app()` 验证兼容请求成功时的 200 正文。若要补这项练习，保留第一项的输入、替身和两条断言，另在交互示范中把客户端改接工厂，在同一路径核对回显。单独挂载路由的用例仍保留，便于定位失败发生在哪一层。

旧版独立工程的 [compat.py](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/compat.py) 也定义了这个路径，但同版 [main.py](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/main.py) 没有挂载它。对照时分别找路由定义和注册行，练习继续使用本章手写工程。

语音和代理只读源码。对照 [ASR WebSocket](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/speech.py#L340)、[TTS 流](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/speech.py#L526)和[已有运行的续接流](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/langgraph_proxy.py#L530)，分别找出语音转文字、文字合成音频、凭运行号继续读取事件的入口。这些能力和真实工作流均未在本章联调。

保留现有文件，进入 [09.3 渠道适配器与消息总线](../03-渠道适配器与消息总线/README.md)。
