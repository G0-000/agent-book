# 第 09.3 章　渠道适配器与消息总线

[章节目录](../README.md#章节) · [agent_learning · 渠道适配和消息总线](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/04_message_passing.md)

**知识点**　渠道把来源会话、发送者和正文转成内部消息，结果再按原会话路由回去。重复消息要在正确作用域内去重。

**动手观察**　在渠道测试跟踪一条归一化消息，看来源 ID 如何影响回发；再从原仓查渠道监听、消息总线和返回路径。

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线与已完成的前序章节，在 `my-agent-flow/backend` 同一工程中按本页目录树新建/修改文件。01–02 的 `AgentFlowBot` 代码不是本工程依赖；尚未学习的后续章节不作前置。

**本章结束后你能**：一条飞书文本事件能走完「验签 → 解析 → Agent → 发回」，且重复推送不重复回答。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `app/channels/` 中的 `base.py`、`feishu.py`、`message_bus.py`、`service.py`。
- `app/gateway/routers/` 中的 `channels.py`。
- `app/gateway/` 中的 `main.py`。
- `tests/chapters/` 中的 `test_ch09_03_channel_integration.py`、`test_ch09_03_channels.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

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

## 2. 最小实现 {#implementation}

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

### 2.1 从入站事件到出站回复

HTTP 路由校验事件，再把文本归一为 InboundMessage；总线按渠道选择出口。同一事件只处理一次。正文示例默认只给远端会话 echo 工具，宿主文件和命令仍由本机审批入口控制。配置真实回调前应启用平台令牌校验。

### 按顺序保存本章文件

依次建立渠道契约、收发适配器、消息总线和 HTTP 入口。测试传入本地传输函数，核对发出的请求，无需平台账号。

`my-agent-flow/backend/app/channels/base.py`

```python
"""渠道抽象：任何 IM 都只需实现 recv/send。"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Event:
    channel: str
    thread_id: str
    text: str
    raw: dict[str, Any] = field(default_factory=dict)


class Channel(ABC):
    name: str = "channel"

    @abstractmethod
    def send(self, thread_id: str, text: str) -> None: ...


class Bus:
    def __init__(self) -> None:
        self._channels: dict[str, Channel] = {}

    def register(self, channel: Channel) -> None:
        self._channels[channel.name] = channel

    def inbound(self, channel: str, thread_id: str, text: str, raw: dict | None = None) -> Event:
        if channel not in self._channels:
            raise KeyError(f"未知渠道：{channel}")
        return Event(channel=channel, thread_id=f"{channel}:{thread_id}", text=text, raw=raw or {})

    def outbound(self, event: Event, text: str) -> None:
        self._channels[event.channel].send(event.thread_id, text)
```

`my-agent-flow/backend/app/channels/feishu.py`

```python
"""飞书渠道：最小可用实现（Webhook 入站 + 文本回复）。"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from app.channels.base import Channel
from app.channels.message_bus import InboundMessage, InboundMessageType

FEISHU_BASE_URL = "https://open.feishu.cn"
_MENTION = re.compile(r"@_user_\w+")

HttpPost = Callable[[str, dict[str, Any], dict[str, str]], dict[str, Any]]


class FeishuApiError(RuntimeError):
    """飞书返回非 0 code；带 code 与 msg，便于定位权限/参数问题。"""


def _default_http_post(url: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    """最小 JSON POST；不引入 requests/httpx 依赖。"""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers=headers)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


class FeishuApi:
    """飞书 Open API 的最小客户端：token 缓存 + 发文本。"""

    def __init__(
        self,
        *,
        app_id: str | None = None,
        app_secret: str | None = None,
        base_url: str = FEISHU_BASE_URL,
        http_post: HttpPost | None = None,
    ) -> None:
        self.app_id = app_id if app_id is not None else os.getenv("FEISHU_APP_ID", "")
        self.app_secret = (
            app_secret if app_secret is not None else os.getenv("FEISHU_APP_SECRET", "")
        )
        self.base_url = base_url.rstrip("/")
        self._post = http_post or _default_http_post
        self._token: str = ""
        self._token_expire_at: float = 0.0

    def _post_json(self, path: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        return self._post(f"{self.base_url}{path}", payload, headers)

    def tenant_token(self, *, now: float | None = None) -> str:
        """拿 tenant_access_token；提前 60 秒过期，避免请求边界上失效。"""
        now = time.time() if now is None else float(now)
        if self._token and now < self._token_expire_at - 60:
            return self._token
        if not self.app_id or not self.app_secret:
            raise FeishuApiError("缺少 FEISHU_APP_ID / FEISHU_APP_SECRET")
        data = self._post_json(
            "/open-apis/auth/v3/tenant_access_token/internal",
            {"app_id": self.app_id, "app_secret": self.app_secret},
            {"Content-Type": "application/json; charset=utf-8"},
        )
        if int(data.get("code") or 0) != 0:
            raise FeishuApiError(f"tenant token 失败 code={data.get('code')} msg={data.get('msg')}")
        self._token = str(data.get("tenant_access_token") or "")
        self._token_expire_at = now + int(data.get("expire") or 7200)
        return self._token

    def send_text(self, chat_id: str, text: str, *, now: float | None = None) -> dict[str, Any]:
        """按 chat_id 发纯文本；content 必须是 JSON 字符串，不是对象。"""
        token = self.tenant_token(now=now)
        query = urllib.parse.urlencode({"receive_id_type": "chat_id"})
        data = self._post_json(
            f"/open-apis/im/v1/messages?{query}",
            {
                "receive_id": chat_id,
                "msg_type": "text",
                "content": json.dumps({"text": text}, ensure_ascii=False),
            },
            {
                "Content-Type": "application/json; charset=utf-8",
                "Authorization": f"Bearer {token}",
            },
        )
        if int(data.get("code") or 0) != 0:
            raise FeishuApiError(f"发消息失败 code={data.get('code')} msg={data.get('msg')}")
        return data


class FeishuChannel(Channel):
    """渠道实现：入站由路由解析，出站由 `send()` 调 Open API。"""

    name = "feishu"

    def __init__(self, api: FeishuApi | None = None) -> None:
        self.api = api or FeishuApi()

    def send(self, thread_id: str, text: str) -> None:
        chat_id = thread_id.split(":", 1)[1].split("#", 1)[0] if ":" in thread_id else thread_id
        self.api.send_text(chat_id, text)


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
        channel_name=FeishuChannel.name,
        chat_id=chat_id,
        text=text,
        user_id=str(sender.get("open_id") or ""),
        msg_type=InboundMessageType.CHAT,
        metadata={"message_id": message.get("message_id"), "event_id": payload.get("header", {}).get("event_id")},
    )
```

`my-agent-flow/backend/app/channels/message_bus.py`

```python
"""消息总线：IM 渠道与 Agent 调度之间的解耦层。"""
from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from app.channels.base import Channel


class InboundMessageType(StrEnum):
    """入站消息类型；命令消息（/new、/help）与普通聊天分开。"""

    CHAT = "chat"
    COMMAND = "command"


@dataclass
class InboundMessage:
    """一条来自 IM 的消息；thread_id 决定它落到哪个 Agent 会话。"""

    channel_name: str
    chat_id: str
    text: str
    user_id: str = ""
    msg_type: InboundMessageType = InboundMessageType.CHAT
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def thread_id(self) -> str:
        """同一聊天窗口共用一个 thread；换 topic 时由 metadata.topic_id 扩展。"""
        topic = str(self.metadata.get("topic_id") or "").strip()
        base = f"{self.channel_name}:{self.chat_id}"
        return f"{base}#{topic}" if topic else base


@dataclass
class OutboundMessage:
    """一条要发回 IM 的消息；is_final 预留给流式分段。"""

    channel_name: str
    chat_id: str
    text: str
    is_final: bool = True


ReplyHandler = Callable[[InboundMessage], str | Awaitable[str]]


class MessageBus:
    """渠道注册表 + 入站分发；一个进程内一条总线。"""

    def __init__(self) -> None:
        self._channels: dict[str, Channel] = {}
        self._handler: ReplyHandler | None = None
        # None 表示正在生成；有值表示已完成归档，等待投递确认。
        self._pending: dict[tuple[str, str], OutboundMessage | None] = {}

    def register(self, channel: Channel) -> None:
        self._channels[channel.name] = channel

    def set_handler(self, handler: ReplyHandler) -> None:
        self._handler = handler

    def channel(self, name: str) -> Channel:
        ch = self._channels.get(name)
        if ch is None:
            raise KeyError(f"未知渠道：{name}")
        return ch

    async def publish_inbound(self, msg: InboundMessage) -> OutboundMessage:
        """入站 → 调度器 → 出站；没有 handler 时抛错，不静默丢消息。"""
        event_id = str(msg.metadata.get("event_id") or "")
        key = (msg.thread_id, event_id)
        if event_id and key in self._pending:
            reply = self._pending[key]
            if reply is None:
                raise RuntimeError("此事件正在生成回复")
        else:
            if event_id:
                if len(self._pending) >= 500:
                    raise RuntimeError("待投递事件已满，请稍后重试")
                self._pending[key] = None
            try:
                reply = await self._generate_reply(msg)
            except BaseException:
                self._pending.pop(key, None)
                raise
            if event_id:
                self._pending[key] = reply

        self.channel(msg.channel_name).send(msg.thread_id, reply.text)
        self._pending.pop(key, None)
        return reply

    async def _generate_reply(self, msg: InboundMessage) -> OutboundMessage:
        if self._handler is None:
            raise RuntimeError("MessageBus 没有设置 handler")
        result = self._handler(msg)
        if inspect.isawaitable(result):
            result = await result
        return OutboundMessage(channel_name=msg.channel_name, chat_id=msg.chat_id,
                               text=str(result or ""), is_final=True)
```

`my-agent-flow/backend/app/channels/service.py`

```python
"""把平台消息送入 03 篇同一张图，并将最终文本交给渠道总线。"""
from langchain_core.messages import HumanMessage
from myagentflow.runtime.streaming import final_text

from app.channels.message_bus import MessageBus
from myagentflow.agents.checkpointer import get_checkpointer
from myagentflow.agents.lead_agent.graph import build_graph
from myagentflow.models import factory
from myagentflow.persistence.chat_message_repositories import append_message
from myagentflow.persistence.session_repositories import upsert_session_row
from myagentflow.tools.builtins.echo import register_echo
from myagentflow.tools.registry import ToolRegistry


async def agent_reply(msg):
    thread = msg.thread_id
    upsert_session_row(thread, title=msg.text[:40])
    append_message(thread, "user", msg.text)
    tools = ToolRegistry()
    register_echo(tools)
    graph = build_graph(factory.create_chat_model(), get_checkpointer(), tools=tools)
    result = await graph.ainvoke({"messages": [HumanMessage(content=msg.text)]},
                                 {"configurable": {"thread_id": thread}})
    reply = final_text(result["messages"][-1])
    append_message(thread, "assistant", reply)
    return reply


class ChannelService:
    def __init__(self, bus: MessageBus):
        self.bus = bus

    async def handle(self, msg):
        reply = await self.bus.publish_inbound(msg)
        return reply.text
```

`my-agent-flow/backend/app/gateway/routers/channels.py`

```python
"""渠道事件入口：飞书 Webhook 的最小闭环。"""
from __future__ import annotations

import asyncio
import logging
import os
from collections import OrderedDict
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app.channels.feishu import FeishuChannel, parse_message_event
from app.channels.message_bus import MessageBus
from app.channels.service import ChannelService, agent_reply

logger = logging.getLogger(__name__)
router = APIRouter()

_service: ChannelService | None = None
_seen_events: OrderedDict[str, None] = OrderedDict()
_SEEN_LIMIT = 500


def _build_service() -> ChannelService:
    bus = MessageBus()
    bus.register(FeishuChannel())
    bus.set_handler(agent_reply)
    return ChannelService(bus)


def get_channel_service() -> ChannelService:
    global _service
    if _service is None:
        _service = _build_service()
    return _service


def install_channel_service(service: ChannelService) -> None:
    """测试/自定义装配入口：换掉单例，不碰真实飞书。"""
    global _service
    _service = service


def reset_channel_service() -> None:
    global _service
    _service = None
    _seen_events.clear()


def _verify_token(payload: dict[str, Any]) -> None:
    """配了 FEISHU_VERIFICATION_TOKEN 就强校验；没配视为本地开发。"""
    expected = (os.getenv("FEISHU_VERIFICATION_TOKEN") or "").strip()
    if not expected:
        return
    got = str((payload.get("header") or {}).get("token") or payload.get("token") or "")
    if got != expected:
        raise HTTPException(status_code=401, detail="verification token 不匹配")


def _first_time(event_id: str) -> bool:
    """飞书会重推事件；内存去重挡住同一进程内的重复回答。"""
    if not event_id:
        return True
    if event_id in _seen_events:
        return False
    _seen_events[event_id] = None
    while len(_seen_events) > _SEEN_LIMIT:
        _seen_events.popitem(last=False)
    return True


@router.post("/channels/feishu/events")
async def feishu_events(request: Request) -> dict[str, Any]:
    payload = await request.json()
    _verify_token(payload)

    # 飞书配置回调地址时会先发 url_verification，必须原样回 challenge。
    if str(payload.get("type") or "") == "url_verification":
        return {"challenge": str(payload.get("challenge") or "")}

    header = payload.get("header") or {}
    if str(header.get("event_type") or "") != "im.message.receive_v1":
        return {"ok": True, "ignored": "event_type"}

    event_id = str(header.get("event_id") or "")
    if not _first_time(event_id):
        return {"ok": True, "ignored": "duplicate"}

    msg = parse_message_event(payload)
    if msg is None:
        return {"ok": True, "ignored": "non_text"}

    try:
        reply = await get_channel_service().handle(msg)
    except asyncio.CancelledError:
        _seen_events.pop(event_id, None)
        raise
    except Exception:
        _seen_events.pop(event_id, None)
        logger.exception("feishu handle failed: chat=%s", msg.chat_id)
        # 回 200 避免飞书无限重推；错误留在日志与返回体里。
        return {"ok": False, "error": "agent_failed"}
    return {"ok": True, "reply_chars": len(reply)}
```

在已有应用工厂的对应行之后各追加一行，沿用第五篇注册的 FastAPI lifespan。

`my-agent-flow/backend/app/gateway/main.py`

```diff
--- a/app/gateway/main.py
+++ b/app/gateway/main.py
@@ -9,2 +9,3 @@
 from app.gateway.routers.compat import router as compat_router
+from app.gateway.routers.channels import router as channels_router
 from app.gateway.routers.chat import router as chat_router
@@ -36,2 +37,3 @@
     app.include_router(compat_router)
+    app.include_router(channels_router, prefix="/api")
     app.include_router(chat_router, prefix="/api")
```

### 按顺序保存本章文件

再让总线实际调用本地 Agent，连接消息表和检查点。分别让生成失败、让本地渠道首次发送抛错，再重投同一个事件。生成失败时重新调用模型；已有回复而发送失败时，总线只重发缓存文本。用消息表核对一个事件只归档一问一答。

这一保证覆盖单进程内带事件 ID 的重投。待投递缓存占满时，新的事件在生成前返回错误。接收端已收取消息但确认丢失时，同一文本仍可能重发；进程重启会清空内存状态。

`my-agent-flow/backend/tests/chapters/test_ch09_03_channel_integration.py`

```python
import asyncio
from fastapi.testclient import TestClient

from app.channels.base import Channel
from app.channels.message_bus import InboundMessage, MessageBus
from app.channels.service import ChannelService, agent_reply
from app.gateway.main import create_app
from app.gateway.routers.channels import install_channel_service, reset_channel_service
from myagentflow.agents.checkpointer import reset_checkpointer
from myagentflow.persistence import db
from myagentflow.persistence.chat_message_repositories import list_messages


class LocalChannel(Channel):
    name = "feishu"

    def __init__(self):
        self.sent = []

    def send(self, thread_id, text):
        self.sent.append((thread_id, text))


def test_default_reply_persists_and_sends(tmp_path, monkeypatch):
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    db.reset_db()
    reset_checkpointer()
    try:
        channel = LocalChannel()
        bus = MessageBus()
        bus.register(channel)
        bus.set_handler(agent_reply)
        msg = InboundMessage(channel_name="feishu", chat_id="room", text="离线验证")
        answer = asyncio.run(ChannelService(bus).handle(msg))
        assert channel.sent == [(msg.thread_id, "echo: 离线验证")]
        assert [r["content"] for r in list_messages(msg.thread_id)] == [msg.text, answer]
    finally:
        reset_checkpointer()
        db.reset_db()


def test_failed_dispatch_can_be_retried(monkeypatch):
    from tests.chapters.test_ch09_03_channels import _event
    monkeypatch.delenv("FEISHU_VERIFICATION_TOKEN", raising=False)
    channel = LocalChannel()
    bus = MessageBus()
    bus.register(channel)
    calls = []

    def handle(msg):
        calls.append(msg.text)
        if len(calls) == 1:
            raise RuntimeError("temporary")
        return "done"

    bus.set_handler(handle)
    reset_channel_service()
    install_channel_service(ChannelService(bus))
    try:
        with TestClient(create_app()) as client:
            def post():
                return client.post("/api/channels/feishu/events", json=_event("再试")).json()
            assert post()["error"] == "agent_failed"
            assert post()["ok"]
            assert post()["ignored"] == "duplicate"
            assert channel.sent == [("feishu:oc_1", "done")]
    finally:
        reset_channel_service()


def test_malformed_channel_reply_is_neither_archived_nor_sent(tmp_path, monkeypatch):
    import asyncio
    from langchain_core.messages import AIMessage
    from myagentflow.models import factory
    from myagentflow.agents.checkpointer import reset_checkpointer
    from myagentflow.persistence import db
    from myagentflow.persistence.chat_message_repositories import list_messages
    from app.channels.message_bus import MessageBus, InboundMessage
    from app.channels.service import ChannelService, agent_reply
    import pytest

    class Model:
        def bind_tools(self, tools):
            return self
        def invoke(self, messages):
            return AIMessage(content="未完成", invalid_tool_calls=[
                dict(name="echo", args="{", id="bad", error="参数不完整")])

    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    monkeypatch.setattr(factory, "create_chat_model", Model)
    db.reset_db()
    reset_checkpointer()
    try:
        channel, bus = LocalChannel(), MessageBus()
        bus.register(channel)
        bus.set_handler(agent_reply)
        msg = InboundMessage(channel_name="feishu", chat_id="local", text="开始")
        with pytest.raises(ValueError):
            asyncio.run(ChannelService(bus).handle(msg))
        assert channel.sent == []
        assert [r["role"] for r in list_messages(msg.thread_id)] == ["user"]
    finally:
        db.reset_db()
        reset_checkpointer()


def test_delivery_retry_reuses_generated_reply(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.gateway.main import create_app
    from app.gateway.routers.channels import install_channel_service, reset_channel_service
    from app.channels.message_bus import MessageBus
    from app.channels.service import ChannelService, agent_reply
    from myagentflow.agents.checkpointer import reset_checkpointer
    from myagentflow.persistence import db
    from myagentflow.persistence.chat_message_repositories import list_messages
    from tests.chapters.test_ch09_03_channels import _event

    class RetryChannel(LocalChannel):
        attempts = 0
        def send(self, thread_id, text):
            self.attempts += 1
            if self.attempts == 1:
                raise ConnectionError("本地通道尚未接收")
            super().send(thread_id, text)

    monkeypatch.delenv("FEISHU_VERIFICATION_TOKEN", raising=False)
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    channel, bus = RetryChannel(), MessageBus()
    bus.register(channel)
    bus.set_handler(agent_reply)
    db.reset_db()
    reset_checkpointer()
    reset_channel_service()
    install_channel_service(ChannelService(bus))
    try:
        with TestClient(create_app()) as client:
            def send():
                return client.post("/api/channels/feishu/events", json=_event("重投")).json()
            assert not send()["ok"]
            assert send()["ok"]
            assert send().get("ignored") == "duplicate"
        assert channel.attempts == 2 and channel.sent == [("feishu:oc_1", "echo: 重投")]
        assert [r["content"] for r in list_messages("feishu:oc_1")] == ["重投", "echo: 重投"]
    finally:
        reset_channel_service()
        reset_checkpointer()
        db.reset_db()
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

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

累计回归在 backend 执行 `uv run pytest -q`；定向渠道测试与累计回归分别记录。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch09_03_channels.py`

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

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch09_03_channel_integration.py tests/chapters/test_ch09_03_channels.py -q
```

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch09_03_channels.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

按「最小闭环已通、逐项加厚」的顺序：

1. **加密事件**：飞书后台开启 Encrypt Key 后，事件体是 `{"encrypt": "..."}`；需 AES-CBC 解密后再解析。当前只支持明文回调。
2. **事件持久化去重**：`_seen_events` 换 SQLite 表（`event_id` 唯一），多副本共享；顺带记录处理状态，失败可重放。
3. **异步投递**：路由只负责入队，后台 worker 跑 Agent，`send` 用线程池或 async HTTP；否则慢回答必然触发飞书重推。
4. **富消息**：卡片（`msg_type=interactive`）、分段流式更新、图片/文件上传（`im/v1/images`、`im/v1/files`）。
5. **多租户与渠道管理**：按租户与渠道保存应用凭证、启用状态和会话映射；`ChannelService` 按 `channel_name` 选择实例。
6. **更多平台**：微信（公众号/客服）、企业微信、钉钉、Telegram、Slack 各自实现 `Channel.send` + 入站解析，总线与 Agent 侧零改动。
7. **可靠性**：出站重试与退避、`code` 分类（限流/权限/参数）、失败消息落 `channel_io_log`。

**本章不做**：真实凭证联调、加密事件、卡片/文件、流式分段、多平台、持久化去重、渠道管理后台。

**验收命令与预期**：执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch09_03_channels.py -q   # 7 passed
uv run pytest -q
```

**常见失败定位**：

- `401 verification token 不匹配`：环境里的 `FEISHU_VERIFICATION_TOKEN` 与飞书后台不一致。
- `{"ignored": "non_text"}`：事件不是文本；查 `message_type`。
- `{"ok": false, "error": "agent_failed"}`：Agent 侧异常，看 `feishu handle failed` 日志与模型/DB 配置。
- `FeishuApiError: 缺少 FEISHU_APP_ID`：凭证未注入；真实联调前必须设置。
- 发出去但飞书报 `invalid content`：`content` 被当对象传了，必须是 `json.dumps` 后的字符串。

**结论**：渠道层从「只有抽象类」推进到「飞书一条消息能进能出」，并且回答走的是只注册 echo 的阶段主图。它不是「IM 全平台接入完成」，只是第一个可运行渠道；微信/企微等按第3节逐项扩展。

## 审计补充：永久鉴权失败停用渠道 {#audit-permanent-auth}

上游 `app/channels/auth_fail_disable.py::disable_channel_after_permanent_auth_error(channel, detail=...)` 持久设置 `enabled=false`；`app/channels/wecom.py` 的永久鉴权错误分支调用该函数并尽力停止活动连接。输入渠道与失败说明，结果代表是否停用成功；临时错误不应触发永久停用，持久写入失败也不能宣称已成功。仿写 Feishu 只有收发与验证路径，未发现永久鉴权停用机制。本轮不接真实渠道，只核实实现入口。详见[覆盖矩阵 09.3](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。
