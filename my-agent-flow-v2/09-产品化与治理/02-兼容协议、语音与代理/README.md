# 第 09.2 章　兼容协议、语音与代理



[章节目录](../README.md#章节) · [agent_learning · 协议适配与语音管道](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_25_multimodal/03_voice_interaction.md)

**知识点**　兼容接口需要在外部字段和内部运行间做映射。语音输入还多出转写或合成，所以错误可能来自不同服务。

**动手观察**　分别读正文列出的兼容聊天和语音入口，各记一组输入、输出及失败状态；用 09 篇 SSE 格式作文本响应对照。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

把模型兼容请求、工作流兼容端点和音频链路放进各自的协议边界。

- 兼容层翻译消息、模型标识、响应结构和错误。
- ASR 将音频变文字，TTS 将文字变音频。
- 流式语音与 SSE 文本需要独立验收。

## 2. 最小调用链

原仓对比分别挂载模型与应用的 OpenAI 兼容路由，再看 speech 的 ASR WebSocket 与 TTS 流入口，最后在 LangGraph 模块查看已运行任务的续接流。

**EvoFlow 阅读顺序**

1. [`g:routers/openai_compat_apps.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/openai_compat_apps.py)
2. [`g:routers/openai_compat_models.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/openai_compat_models.py)
3. [`g:routers/speech.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/speech.py)
4. [`g:routers/langgraph_proxy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/langgraph_proxy.py)

### 本章实现：02-兼容协议、语音与代理 {#implementation}

在 `my-agent-flow/backend/app/gateway/routers/compat.py` 按代码顺序新增 `CompatIn`、`_last_user` 和路由函数；模型工厂与图复用 01.1、01.4。运行“4. 测试”的离线断言，检查「你好」返回 HTTP 200 和 `choices[0].message.content == "echo: 你好"`。


my-agent-flow/backend/app/gateway/routers/compat.py

```python
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class CompatIn(BaseModel):
    model: str = "myaf"
    messages: list[dict]
    stream: bool = False


def _last_user(messages: list[dict]) -> str:
    for message in reversed(messages):
        if message.get("role") == "user":
            return str(message.get("content", ""))
    return ""


@router.post("/v1/chat/completions")
def completions(body: CompatIn) -> dict:
    from langchain_core.messages import HumanMessage
    from myagentflow.agents.lead_agent.graph import build_graph
    from myagentflow.models.factory import create_chat_model

    graph = build_graph(create_chat_model())
    out = graph.invoke(
        {"messages": [HumanMessage(content=_last_user(body.messages))]},
        {"configurable": {"thread_id": "compat"}},
    )
    text = out["messages"][-1].content
    return {
        "id": "chatcmpl-myaf",
        "object": "chat.completion",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                     "finish_reason": "stop"}],
        "model": body.model,
    }
```

## 3. 仿写与练习

读仿写 completions 和主图调用，对照如何抽取最后一条用户消息和组装选择项。用本地替身列出正常 JSON、缺用户消息、流式请求和音频格式四项契约。

仿写代码对照见 [`g:main.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/main.py)、[`g:routers/compat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/compat.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run python - <<'PYTHON'
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.gateway.routers.compat import router
from myagentflow.models.providers.stub import StubChatModel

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

## 5. 完整化

仿写仓已有最小非流式兼容路由，主 Gateway create_app 尚未挂载。上面的离线练习独立挂载路由并验证 JSON。主 Gateway 的装配、兼容流式和语音调用各有独立的验收入口。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
