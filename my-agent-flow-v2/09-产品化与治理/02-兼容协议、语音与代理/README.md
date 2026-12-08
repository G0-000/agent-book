# 第 09.2 章　兼容协议、语音与代理

[章节目录](../README.md#章节) · [agent_learning · 协议适配与语音管道](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_25_multimodal/03_voice_interaction.md)

**知识点**　兼容接口需要在外部字段和内部运行间做映射。语音输入还多出转写或合成，所以错误可能来自不同服务。

**动手观察**　分别读正文列出的兼容聊天和语音入口，各记一组输入、输出及失败状态；用 09 篇 SSE 格式作文本响应对照。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**：沿用01.1建立的同一练习工程与环境；本章需要的新模块按本页§2顺序创建。尚未学习的后续章节不作为前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章目录结构**（相对练习根目录；“本章新建/修改”为本页步骤，“本章正文测试”为可保存测试，其余为前文依赖）：

```text
└── backend/
    └── app/
        └── gateway/
            ├── routers/
            │   └── compat.py ← 本章新建/修改
            └── main.py ← 本章新建/修改
```

> **复现状态**：本章尚未完成逐章空目录复现；具体缺口见逐章审计。

## 1. 功能与知识点

把模型兼容请求、工作流兼容端点和音频链路放进各自的协议边界。

- 兼容层翻译消息、模型标识、响应结构和错误。
- ASR 将音频变文字，TTS 将文字变音频。
- 流式语音与 SSE 文本需要独立验收。

## 2. 最小实现 {#implementation}

原仓对比分别挂载模型与应用的 OpenAI 兼容路由，再看 speech 的 ASR WebSocket 与 TTS 流入口，最后在 LangGraph 模块查看已运行任务的续接流。

### 2.1 本章实现步骤

在 `my-agent-flow/backend/app/gateway/routers/compat.py` 按代码顺序新增 `CompatIn`、`_last_user` 和路由函数；模型工厂与图复用 01.1、01.4。运行“4. 测试”的离线断言，检查「你好」返回 HTTP 200 和 `choices[0].message.content == "echo: 你好"`。

my-agent-flow/backend/app/gateway/routers/compat.py

```python
# 文件职责：compat.py；本段实现“2.1 本章实现步骤”涉及的输入、输出和边界处理。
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

读仿写 completions 和主图调用，对照如何抽取最后一条用户消息和组装选择项。用本地替身列出正常 JSON、缺用户消息、流式请求和音频格式四项契约。

仿写代码对照见 [`g:main.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/main.py)、[`g:routers/compat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/compat.py)。

## 3. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 本节命令：3. 内嵌测试。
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

## 4. 验收

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

## 5. 完整化与边界

仿写仓已有最小非流式兼容路由，主 Gateway create_app 尚未挂载。上面的离线练习独立挂载路由并验证 JSON。主 Gateway 的装配、兼容流式和语音调用各有独立的验收入口。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
