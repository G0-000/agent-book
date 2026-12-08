# 第 09.3 章　渠道适配器与消息总线

[章节目录](../README.md#章节) · [agent_learning · 渠道适配和消息总线](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/04_message_passing.md)

**知识点**　渠道把来源会话、发送者和正文转成内部消息，结果再按原会话路由回去。重复消息要在正确作用域内去重。

**动手观察**　在渠道测试跟踪一条归一化消息，看来源 ID 如何影响回发；再从原仓查渠道监听、消息总线和返回路径。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 03.3 章建好 `backend/packages/harness/myagentflow/automation/heartbeat.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：一条飞书文本事件能走完「验签 → 解析 → Agent → 发回」，且重复推送不重复回答。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── app/
    │   └── channels/
    │       └── feishu.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch09_03_channels.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

### 功能

同一套 Agent 要服务 Web 与 IM。若每加一个渠道就在 Agent 里写一遍分支，渠道数 × 能力数会迅速失控。本章把渠道压成两件事：

1. **入站归一**：平台事件 → `InboundMessage(channel_name, chat_id, text, user_id, metadata)`，`thread_id` 由 `channel:chat` 派生。
2. **出站归一**：Agent 返回纯文本 → `OutboundMessage` → 渠道 `send(thread_id, text)`。
3. **总线解耦**：`MessageBus.publish_inbound()` 是唯一入口：取 handler → 拿回复 → 调渠道发回。渠道不知道 Agent 存在，Agent 不知道飞书存在。
4. **飞书最小适配**：`/api/channels/feishu/events` 处理 `url_verification`、校验 `verification token`、按 `event_id` 去重、解析 `im.message.receive_v1` 文本。
5. **出站真调用**：`FeishuApi.tenant_token()` 缓存 token（提前 60 秒失效），`send_text()` 调 `im/v1/messages?receive_id_type=chat_id`。
6. **回答复用主链路**：`agent_reply()` 与 `/api/chat` 建同一张图（工具、策略、审批、记忆、上下文管理器），只是把流式换成 `ainvoke`。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 渠道只做传输 | `FeishuChannel` 只有 `send()`；不建图、不碰记忆 | `test_text_event_to_channel_send` |
| 会话映射 | `thread_id = feishu:<chat_id>`，可选 `#topic` | 断言发送目标 `feishu:oc_1` |
| 回调地址验证 | `url_verification` 原样回 `challenge` | `test_url_verification` |
| 来源校验 | 配了 `FEISHU_VERIFICATION_TOKEN` 就 401 | `test_token_mismatch_401` |
| 幂等 | 同 `event_id` 第二次 `ignored=duplicate` | `test_duplicate_event_answered_once` |
| 事件类型过滤 | 图片/文件不进 Agent | `test_non_text_ignored` |
| 提及清洗 | `@_user_xxx` 不进 prompt | `test_mention_stripped` |
| 凭证缓存 | 两次发送只取一次 token | `test_feishu_api_token_cache_and_payload` |

**最小验收**：一条飞书文本事件能走完「验签 → 解析 → Agent → 发回」，且重复推送不重复回答。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`c:base.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/channels/base.py) → [`c:service.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/channels/service.py) → [`c:message_bus.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/channels/message_bus.py) → [`c:feishu.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/channels/feishu.py) → [`c:manager.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/channels/manager.py)

先修知识与实验：[agent_learning · 渠道适配和消息总线](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/04_message_passing.md) · [篇级代码](../../09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[飞书 POST /api/channels/feishu/events] --> B{type=url_verification?}
    B -- 是 --> C[回 challenge]
    B -- 否 --> D[校验 verification token]
    D --> E{event_type 是文本消息?}
    E -- 否 --> F[ignored]
    E -- 是 --> G{event_id 已见过?}
    G -- 是 --> F
    G -- 否 --> H[parse_message_event]
    H --> I[MessageBus.publish_inbound]
    I --> J[agent_reply: 建图 + ainvoke]
    J --> K[FeishuChannel.send]
    K --> L[tenant_token + im/v1/messages]
```

### 3.1 入站解析

my-agent-flow/backend/app/channels/feishu.py
```python
raw = json.loads(message["content"])          # content 是字符串，不是对象
text = _MENTION.sub("", raw["text"]).strip()  # @_user_123 不进 prompt
```

`message_type != "text"` 直接返回 `None`。图片/文件后续要做，但必须先有媒体下载与存储，不能把 `content` 里的 file_key 当文本塞给模型。

### 3.2 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/app/channels/feishu.py` 创建或修改 `parse_message_event`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch09_03_channels.py -q`，确认输入里的平台提及标记不会出现在假渠道回复的 echo:帮我总结 前缀里。

my-agent-flow/backend/app/channels/feishu.py

```python
import json
import re
from typing import Any

from app.channels.message_bus import InboundMessage, InboundMessageType

_MENTION = re.compile(r"@_user_\w+")

def parse_message_event(payload: dict[str, Any]) -> InboundMessage | None:
    """解析 `im.message.receive_v1`；非文本/缺 chat_id 返回 None，不抛异常。"""
    event = payload.get("event") or {}
    message = event.get("message") or {}
    if str(message.get("message_type") or "") != "text":
        return None
    chat_id = str(message.get("chat_id") or "").strip()
    if not chat_id:
        return None
    raw_content = message.get("content") or "{}"
    try:
        content = json.loads(raw_content) if isinstance(raw_content, str) else raw_content
    except json.JSONDecodeError:
        return None
    text = str((content or {}).get("text") or "").strip()
    text = _MENTION.sub("", text).strip()
    if not text:
        return None
    sender = (event.get("sender") or {}).get("sender_id") or {}
    return InboundMessage(
        channel_name="feishu",
        chat_id=chat_id,
        text=text,
        user_id=str(sender.get("open_id") or ""),
        msg_type=InboundMessageType.CHAT,
        metadata={"message_id": message.get("message_id"), "event_id": payload.get("header", {}).get("event_id")},
    )
```

### 3.3 thread 映射

my-agent-flow/backend/app/channels/message_bus.py
```python
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

class InboundMessageType(StrEnum):
    CHAT = "chat"
    COMMAND = "command"

@dataclass
class InboundMessage:
    channel_name: str
    chat_id: str
    text: str
    user_id: str = ""
    msg_type: InboundMessageType = InboundMessageType.CHAT
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def thread_id(self) -> str:
        base = f"{self.channel_name}:{self.chat_id}"
        topic = str(self.metadata.get("topic_id") or "").strip()
        return f"{base}#{topic}" if topic else base
```

同一群聊共用一个 thread，checkpointer 才有连续上下文。若按 `message_id` 建 thread，每句话都是新会话，Agent 永远「第一次见你」。

### 3.4 出站

my-agent-flow/backend/app/channels/feishu.py
```python
data = post("/open-apis/im/v1/messages?receive_id_type=chat_id", {
    "receive_id": chat_id,
    "msg_type": "text",
    "content": json.dumps({"text": text}, ensure_ascii=False),   # 必须二次编码
}, {"Authorization": f"Bearer {token}"})
```

`content` 是 JSON 字符串而非对象，这是飞书 API 最容易踩的坑：传对象会得到 `code=230001 invalid content`。

### 3.5 失败点

- **缺凭证**：`FEISHU_APP_ID/SECRET` 为空时 `tenant_token()` 抛 `FeishuApiError`，不静默发空消息。
- **Agent 失败**：路由记录异常并回 200 + `ok:false`，避免飞书按失败无限重推；代价是这条消息不会自动重试，需要人工看日志。
- **去重只在内存**：`_seen_events` 上限 500，进程重启即清空；多副本部署时两个实例都会回答同一条。
- **同步阻塞**：`send()` 是同步 HTTP，Agent 慢时整个事件请求被拉长；飞书 3 秒超时会重推，靠 `event_id` 去重兜住。

| 文件 | 符号 | 谁调用 | 输入 → 输出 |
|---|---|---|---|
| `app/channels/message_bus.py` | `InboundMessage.thread_id` | 路由、服务 | 入站 → `feishu:oc_1` |
| 同上 | `MessageBus.publish_inbound()` | `ChannelService.handle` | `InboundMessage` → `OutboundMessage`，并调用渠道 `send` |
| `app/channels/feishu.py` | `FeishuApi.tenant_token()` | `send_text` | 凭证 → token（缓存 7200 秒） |
| 同上 | `FeishuApi.send_text()` | `FeishuChannel.send` | `chat_id, text` → 飞书响应 |
| 同上 | `parse_message_event()` | 路由 | 原始事件 → `InboundMessage \| None` |
| `app/channels/service.py` | `agent_reply()` | 总线 handler | `InboundMessage` → 回复文本（并写消息表） |
| `app/gateway/routers/channels.py` | `feishu_events()` | FastAPI | HTTP → JSON 结果 |
| `app/gateway/main.py` | `include_router(channels_router)` | 启动 | 挂载 `/api/channels/feishu/events` |

### 3.6 总线分发

my-agent-flow/backend/app/channels/message_bus.py
```python
import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

class Channel(Protocol):
    name: str
    def send(self, thread_id: str, text: str) -> None: ...

@dataclass
class OutboundMessage:
    channel_name: str
    chat_id: str
    text: str
    is_final: bool = True

ReplyHandler = Callable[[InboundMessage], str | Awaitable[str]]

class MessageBus:
    def __init__(self) -> None:
        self._channels: dict[str, Channel] = {}
        self._handler: ReplyHandler | None = None

    def register(self, channel: Channel) -> None:
        self._channels[channel.name] = channel

    def set_handler(self, handler: ReplyHandler) -> None:
        self._handler = handler

    def channel(self, name: str) -> Channel:
        return self._channels[name]

    async def publish_inbound(self, msg: InboundMessage) -> OutboundMessage:
        if self._handler is None:
            raise RuntimeError("MessageBus 没有设置 handler")
        result = self._handler(msg)
        if inspect.isawaitable(result):
            result = await result
        reply = OutboundMessage(msg.channel_name, msg.chat_id, str(result or ""))
        self.channel(msg.channel_name).send(msg.thread_id, reply.text)
        return reply
```

handler 允许同步/异步两种形态，测试注入 `lambda msg: "echo"` 就不必起模型。

### 3.7 复用主链路

my-agent-flow/backend/app/channels/service.py
```python
graph = build_graph(model, get_checkpointer(), tools=tools, tool_executor=executor,
                    system_prompt=build_system_prompt(memory_block=memory_block),
                    context_manager=ContextManager(model=model), max_continuations=2)
result = await graph.ainvoke({"messages": [HumanMessage(content=msg.text)]},
                             {"configurable": {"thread_id": msg.thread_id, "channel": msg.channel_name}})
```

工具集与 `/api/chat` 保持一致（echo、workspace files、shell + 审计/策略中间件）。IM 里 Agent 能干活，而不是只会聊天，靠的就是这里没有另建一张「简化图」。

## 4. 内嵌测试

用例（`tests/chapters/test_ch09_03_channels.py`，7 个）：

1. `test_url_verification`：回显 challenge。
2. `test_text_event_to_channel_send`：回复发到 `feishu:oc_1`，内容含原文本。
3. `test_duplicate_event_answered_once`：第二次 `ignored=duplicate`，只发一次。
4. `test_non_text_ignored`：`image` 事件不发消息。
5. `test_mention_stripped`：`@_user_123 帮我总结` → `帮我总结`。
6. `test_token_mismatch_401`：配了 token 后错误 token 被拒，渠道未发送。
7. `test_feishu_api_token_cache_and_payload`：假传输断言 token 只取一次、`content` 是 JSON 字符串、Authorization 头正确。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch09_03_channels.py -q
# 7 passed
```

全量回归：`uv run pytest -q` → **191 passed**；`uv run ruff check .` → All checks passed。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch09_03_channels.py`

```python
"""第 09.3 章：飞书渠道最小闭环。

覆盖：
- url_verification 原样回 challenge
- 配了 token 时校验失败 401
- 文本事件 → 总线 → 回复 → 渠道 send（thread 为 feishu:chat）
- 同一 event_id 重复推送只回答一次
- 非文本事件忽略；@ 提及被剥掉
- FeishuApi：token 缓存 + 发消息 payload 正确
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.channels.base import Channel

class FakeChannel(Channel):
    name = "feishu"

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, thread_id: str, text: str) -> None:
        self.sent.append((thread_id, text))

def _event(text: str = "你好", *, event_id: str = "ev-1", message_type: str = "text") -> dict:
    return {
        "header": {"event_id": event_id, "event_type": "im.message.receive_v1", "token": "t"},
        "event": {
            "message": {
                "message_id": "om-1",
                "chat_id": "oc_1",
                "message_type": message_type,
                "content": json.dumps({"text": text}, ensure_ascii=False),
            },
            "sender": {"sender_id": {"open_id": "ou_1"}},
        },
    }

@pytest.fixture()
def client(monkeypatch):
    from app.channels.message_bus import MessageBus
    from app.channels.service import ChannelService
    from app.gateway.main import create_app
    from app.gateway.routers.channels import (
        install_channel_service,
        reset_channel_service,
    )

    monkeypatch.delenv("FEISHU_VERIFICATION_TOKEN", raising=False)
    monkeypatch.delenv("FEISHU_APP_ID", raising=False)
    monkeypatch.delenv("FEISHU_APP_SECRET", raising=False)
    reset_channel_service()

    ch = FakeChannel()
    bus = MessageBus()
    bus.register(ch)
    bus.set_handler(lambda msg: f"echo:{msg.text}:{msg.thread_id}")
    install_channel_service(ChannelService(bus))

    app = create_app()
    with TestClient(app) as c:
        yield c, ch
    reset_channel_service()

def test_url_verification(client):
    c, _ = client
    r = c.post("/api/channels/feishu/events", json={"type": "url_verification", "challenge": "abc"})
    assert r.status_code == 200
    assert r.json() == {"challenge": "abc"}

def test_text_event_to_channel_send(client):
    c, ch = client
    r = c.post("/api/channels/feishu/events", json=_event("你好"))
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert ch.sent == [("feishu:oc_1", "echo:你好:feishu:oc_1")]

def test_duplicate_event_answered_once(client):
    c, ch = client
    payload = _event("重复", event_id="ev-dup")
    assert c.post("/api/channels/feishu/events", json=payload).json()["ok"] is True
    assert c.post("/api/channels/feishu/events", json=payload).json()["ignored"] == "duplicate"
    assert len(ch.sent) == 1

def test_non_text_ignored(client):
    c, ch = client
    r = c.post("/api/channels/feishu/events", json=_event("x", message_type="image"))
    assert r.json()["ignored"] == "non_text"
    assert ch.sent == []

def test_mention_stripped(client):
    c, ch = client
    payload = _event("@_user_123 帮我总结")
    c.post("/api/channels/feishu/events", json=payload)
    assert ch.sent[0][1].startswith("echo:帮我总结")

def test_token_mismatch_401(client, monkeypatch):
    c, ch = client
    monkeypatch.setenv("FEISHU_VERIFICATION_TOKEN", "expected")
    r = c.post("/api/channels/feishu/events", json=_event("x", event_id="ev-token"))
    assert r.status_code == 401
    assert ch.sent == []

def test_feishu_api_token_cache_and_payload():
    from app.channels.feishu import FeishuApi

    calls: list[tuple[str, dict, dict]] = []

    def fake_post(url, payload, headers):
        calls.append((url, payload, headers))
        if "tenant_access_token" in url:
            return {"code": 0, "tenant_access_token": "tok", "expire": 7200}
        return {"code": 0, "data": {"message_id": "om-x"}}

    api = FeishuApi(app_id="a", app_secret="b", http_post=fake_post)
    api.send_text("oc_1", "hi", now=100.0)
    api.send_text("oc_1", "hi2", now=101.0)
    assert len(calls) == 3  # 一次 token + 两次发消息
    url, payload, headers = calls[1]
    assert "receive_id_type=chat_id" in url
    assert payload["receive_id"] == "oc_1"
    assert payload["msg_type"] == "text"
    assert json.loads(payload["content"]) == {"text": "hi"}
    assert headers["Authorization"] == "Bearer tok"
```

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch09_03_channels.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

按「最小闭环已通、逐项加厚」的顺序：

1. **加密事件**：飞书后台开启 Encrypt Key 后，事件体是 `{"encrypt": "..."}`；需 AES-CBC 解密后再解析。当前只支持明文回调。
2. **事件持久化去重**：`_seen_events` 换 SQLite 表（`event_id` 唯一），多副本共享；顺带记录处理状态，失败可重放。
3. **异步投递**：路由只负责入队，后台 worker 跑 Agent，`send` 用线程池或 async HTTP；否则慢回答必然触发飞书重推。
4. **富消息**：卡片（`msg_type=interactive`）、分段流式更新、图片/文件上传（`im/v1/images`、`im/v1/files`）。
5. **多租户与渠道管理**：对齐 EvoFlow 的 `manager.py/store.py`，把 app 凭证、启用状态、会话映射存表；`ChannelService` 按 `channel_name` 取实例。
6. **更多平台**：微信（公众号/客服）、企业微信、钉钉、Telegram、Slack 各自实现 `Channel.send` + 入站解析，总线与 Agent 侧零改动。
7. **可靠性**：出站重试与退避、`code` 分类（限流/权限/参数）、失败消息落 `channel_io_log`。

**本章不做**：真实凭证联调、加密事件、卡片/文件、流式分段、多平台、持久化去重、渠道管理后台。

**验收命令与预期**：执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch09_03_channels.py -q   # 7 passed
uv run pytest -q                                            # 191 passed
```

**常见失败定位**：

- `401 verification token 不匹配`：环境里的 `FEISHU_VERIFICATION_TOKEN` 与飞书后台不一致。
- `{"ignored": "non_text"}`：事件不是文本；查 `message_type`。
- `{"ok": false, "error": "agent_failed"}`：Agent 侧异常，看 `feishu handle failed` 日志与模型/DB 配置。
- `FeishuApiError: 缺少 FEISHU_APP_ID`：凭证未注入；真实联调前必须设置。
- 发出去但飞书报 `invalid content`：`content` 被当对象传了，必须是 `json.dumps` 后的字符串。

**结论**：渠道层从「只有抽象类」推进到「飞书一条消息能进能出」，并且回答走的是带工具与治理的主图。它不是「IM 全平台接入完成」，只是第一个可运行渠道；微信/企微等按第 5 节逐项扩展。

## 审计补充：永久鉴权失败停用渠道 {#audit-permanent-auth}

上游 `app/channels/auth_fail_disable.py::disable_channel_after_permanent_auth_error(channel, detail=...)` 持久设置 `enabled=false`；`app/channels/wecom.py` 的永久鉴权错误分支调用该函数并尽力停止活动连接。输入渠道与失败说明，结果代表是否停用成功；临时错误不应触发永久停用，持久写入失败也不能宣称已成功。仿写 Feishu 只有收发与验证路径，未发现永久鉴权停用机制。本轮不接真实渠道，只核实实现入口。详见[覆盖矩阵 09.3](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。

源码锚点：[永久鉴权停用函数](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/channels/auth_fail_disable.py#L20)、[WeCom 调用分支](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/channels/wecom.py#L460)。
