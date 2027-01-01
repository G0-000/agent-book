# 第 09.3 章　渠道适配器与消息总线

[学习卡 09.3](%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.3.md)

[章节目录](../README.md#章节) · [agent_learning · 渠道适配和消息总线](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/04_message_passing.md)

**知识点**　渠道把来源会话、发送者和正文转成内部消息，结果再按原会话路由回去。同一会话的稳定事件号标识一次入站；一份确认能留多久，还取决于同库其他会话的发送量。

**动手观察**　收件器一回没写入，一回已经写入，两回都返回 `{}`。先预测哪回会留下 `sent_at`。完成[渠道实现](#implementation)和[基础测试](#channel-tests)后，保存[回包测试](#receipt-tests)，再用[空回包实验](#receipt-lab)核对重投后有几份相同的原文。

## 收到 `echo: 离线验证`，谁执行了什么？ {#reply-path}

先把同一条 `离线验证` 发给本地渠道。若收件箱里有 `echo: 离线验证`，先查模型返回了什么，再查注册表。只看 `echo` 这个单词会把三条不同路径混在一起。

| 从哪个用例看 | 实际经过哪里 | 能证明什么 |
|---|---|---|
| `test_text_event_to_channel_send` | 测试把总线处理函数设为 `lambda`，手写回复 | 事件解析和发送目标正确，未进 Agent 图 |
| `test_default_reply_persists_and_sends` | `agent_reply` 建图，离线模型直接返回带前缀的文本 | 消息已归档且发往本地渠道。该回答没有工具请求 |
| [两组工具实验](#tool-lab) | 同一个 `agent_reply`，切换模型第一轮是否给出 `tool_calls` | 可逐项核对请求、真实函数返回、同号回执、归档和发送 |

**按先后读一遍。** `agent_reply` 先把入站原文写为 `user`。`register_echo` 只登记函数，`schemas()` 和 `bind_tools` 让模型看到声明。模型若直接给出完整文本，图就可以结束。若它请求 `echo` 且预算允许，图进入 `ToolRegistry.call`，参数通过校验后执行函数，再把带调用号的 `ToolMessage` 交给模型生成最终回答。`final_text` 接受完成态后，`agent_reply` 将它写为 `assistant`，总线才调用 `send`。工具回执留在图消息中，聊天表里只看见这一问一答。[逐行找出分支](./01-渠道调用的工具注册表.md#tool-contract)

**三种编号各管一件事。** `feishu:room` 是会话，`echo-09` 配对图里的一次请求与结果，入站 `event_id` 用来认领一次投递。下面的工具实验省略 `event_id`，直接发到本地收件器。要查待发原文和 `sent_at`，请换到带稳定事件号的[发送回包实验](#receipt-tests)。

**上游和练习的边界。** EvoFlow 把入站消息放入队列，由 [渠道管理器取走](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/channels/manager.py#L2471-L2476)，另有[响应文本提取逻辑](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/channels/manager.py#L1085-L1095)。本章简化为总线直接等待处理函数。后面的本地计数和 SQLite 待发记录是教学扩展，无法推断真实模型选了哪个工具或飞书是否收件。

## 先读发送结果，再决定能否确认 {#send-receipt}

先从 EvoFlow 的 [飞书入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/channels/feishu.py#L3768) 跟进 [publish_inbound](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/channels/message_bus.py#L151)。回程看 [publish_outbound](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/channels/message_bus.py#L341) 如何[调用渠道回调并处理异常](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/channels/message_bus.py#L430)。回调抛错会记为 `callback_error`。假如适配器吞掉一个坏回包，总线还能从哪里知道发送有问题？

在第二工程里，`send` 正常返回就允许总线执行下一步。先约定 `FeishuApi.send_text` 在什么情况下能返回，再画投递表的状态变化。

| 发送接口的回包 | 本地判断 | 有稳定事件号时的下一步 |
|---|---|---|
| 对象中 `code` 是普通整数 `0` | 满足本章最低成功信号，原样返回该对象 | 总线调用 `confirm`，写入成功后才算本地已确认 |
| `code` 是非零整数，如 `42` 或 `-1` | 明确拒绝，抛 `FeishuSendRejected` | 保留原文，检查拒绝原因 |
| `{}`、非对象、缺值、空串、布尔、浮点、字符串或无法解析的响应体 | 无法确认，抛 `FeishuSendUnconfirmed` | 保留原文，接收方可能已有一份 |

这里的 `code` 来自发送接口。入站 Webhook 返回的 HTTP 200 或 503 是我们给调用方的回答。两者与收件器实际写入次数都要分开看。实验只约定普通整数零，不额外要求消息 ID，也不据此判断真人已读。线上飞书接口、重投策略和接收端去重能力需要另行核实。

**当前修订**　固定篇分支和对应旧正文保留当时的判定。沿用当前正文时保存下面的适配器和新增测试。完整整合工程在 `AgentFlowBot/backend` 可运行原回包测试。固定篇不含工具对照文件。两套成品工程已同步这两项测试，可直接跳到[成品工程运行入口](#product-tools)。独立工程在 `my-agent-flow/backend`，跨进程与确认丢失用例在 `test_ch09_03_channels.py` 内，另见[本篇入口](../README.md)。

## 回执丢失后查哪份记录

旧渠道笔记用入站归一化、内部处理、按原渠道回发描述消息总线。把发送原文与确认拆开存，恢复器才能只做第三步。若本地记录待发但接收端已有一份原文，先判断是重复生成还是确认丢失，两者应检查不同的调用计数。 [入站与回发](../../../my-agent-flow/10-HTTP%E7%BD%91%E5%85%B3%E4%B8%8E%E6%B8%A0%E9%81%93/03-%E6%B8%A0%E9%81%93%E9%80%82%E9%85%8D%E5%99%A8%E4%B8%8E%E6%B6%88%E6%81%AF%E6%80%BB%E7%BA%BF.md)

## 0. 前置与目录结构

**前置**：保留第二工程 `my-agent-flow/backend` 在 09.2 结束时的所有文件与测试。在同一目录按本页步骤累加。

**本章结束后你能**：一条飞书文本事件能走完「令牌校验 → 解析 → Agent → 发回」，已确认事件在回执保留期间重投会被忽略。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/tools/` 中的 `input_schema.py`、`registry.py` 和 `builtins/echo.py`。
- `app/channels/` 中的 `recover.py`、`base.py`、`feishu.py`、`delivery_store.py`、`message_bus.py`、`service.py`。
- `app/gateway/routers/` 中的 `channels.py`。
- `app/gateway/` 中的 `main.py`。
- `tests/chapters/` 中保存 `test_ch09_03_channel_integration.py`、`test_ch09_03_channels.py`、`test_channel_send_receipt.py`、`test_channel_receipt_window.py` 和 `test_channel_tool_execution.py`。

**回执窗口练习的目录**　完成本章渠道实现后，在第二工程按下图找到四个沿用文件，再新增测试。

```text
my-agent-flow/backend/
├── app/channels/
│   ├── base.py                   沿用：Channel 定义本地收件器实现的 send 接口
│   ├── message_bus.py            沿用：MessageBus 认领入站事件，调用生成器和渠道，再确认发送
│   └── delivery_store.py         沿用：保存待发原文，登记确认并清理超出窗口的回执
├── packages/harness/myagentflow/persistence/
│   └── db.py                     沿用：提供应用库连接，测试用 MYAF_DB_PATH 指向临时库
└── tests/chapters/
    └── test_channel_receipt_window.py  新增：重投 A，比较调用次数、实际落件和只读查到的回执
```

> **动手顺序**　从 09.2 的 215 项开始。先看输入和输出，再按第 2 节保存实现与集成测试。第 3 节先保存完整的渠道基础测试，只跑该文件的 8 项。补齐回包和窗口测试后，[新建并追加工具对照测试](#tool-lab)，还原反例再做[章末验收](#acceptance)。

## 1. 功能与知识点

### 功能

同一套 Agent 要服务 Web 与 IM。若每加一个渠道就在 Agent 里写一遍分支，渠道数 × 能力数会迅速失控。从入站、处理和出站三个环节看这条链路。

1. **入站归一**　`parse_message_event` 将文本事件转为 `InboundMessage`，填入渠道、聊天号、正文、发送者和元数据。例如聊天号 `oc_1` 对应会话 `feishu:oc_1`，事件号取自 `header.event_id`。
2. **出站归一**：Agent 返回纯文本 → `OutboundMessage` → 渠道 `send(thread_id, text)`。
3. **总线解耦**：`MessageBus.publish_inbound()` 处理入站，`recover_pending()` 补发已保存的回复。渠道不知道 Agent 存在，Agent 不知道飞书存在。
4. **飞书最小适配**：`/api/channels/feishu/events` 处理 `url_verification`、校验 `verification token`、按 `event_id` 去重、解析 `im.message.receive_v1` 文本。
5. **出站真调用**：`FeishuApi.tenant_token()` 缓存 token（提前 60 秒失效），`send_text()` 调 `im/v1/messages?receive_id_type=chat_id`。
6. **回答复用图构造函数**　`agent_reply` 通过 `build_graph` 建立本次渠道图，注册 `echo`，用 `ainvoke` 获取最终回答。具体是否调用工具取决于模型请求与图的路由。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 渠道只做传输 | `FeishuChannel` 只有 `send()`；不建图、不碰记忆 | `test_text_event_to_channel_send` |
| 会话映射 | `thread_id = feishu:<chat_id>`，可选 `#topic` | 断言发送目标 `feishu:oc_1` |
| 回调地址验证 | `url_verification` 原样回 `challenge` | `test_url_verification` |
| 来源校验 | 配置了预期令牌且收到的令牌不匹配时返回 401 | `test_token_mismatch_401` |
| 幂等 | 同一会话的同一 `event_id` 在确认仍保留时返回 `ignored=duplicate` | `test_duplicate_event_answered_once` |
| 事件类型过滤 | 图片/文件不进 Agent | `test_non_text_ignored` |
| 提及清洗 | `@_user_xxx` 不进 prompt | `test_mention_stripped` |
| 凭证缓存 | 两次发送只取一次 token | `test_feishu_api_token_cache_and_payload` |
| 工具执行 | 跟踪一次明确请求，核对原函数返回和同号回执 | `test_channel_plain_text`、`test_channel_requests_echo` |
| 发送判定 | 真实适配器检查回包，未知结果不能触发确认 | `test_invalid_first_receipt`、`test_invalid_scan_receipt` |
| 重复风险 | 两次投递复用同一份原文，收件器可能写入两次 | `test_missing_after_landing_can_duplicate` |

**最小验收**：一条飞书文本事件能走完「令牌校验 → 解析 → Agent → 发回」，已确认事件在回执保留期间重投会被忽略。

### 恢复承诺的准确范围

当前记录保存待发原文和最近500条确认回执，支持相同事件重投后的恢复。生成到保存之间仍有窗口，接收方收到到本地记回执之间也有窗口；后者可能造成重复投递。严格 transactional outbox 要把业务变更与待发记录放入同一事务，并由独立发送者持续处理。本章还未满足完整条件。[AWS outbox说明](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html)于2026-12-28复核；重启反例和边界见[可靠运行导读](../../00-总览/从闭环到可靠运行.md#恢复边界)。

### 原理与调用逻辑：处理成功与投递成功分开

沿一条带稳定事件号的新消息跟读。路由把解析结果交给 `ChannelService.handle_event`，总线按 `(thread_id, event_id)` 认领事件，调用 `agent_reply` 生成回复。总线先用 `save_reply` 提交原文，再调用 `send(thread_id, text)`。只有发送正常返回且 `confirm` 写入成功，才会留下本地确认时间。

同键重投时，已确认的记录让路由返回 `ignored=duplicate`。有原文但尚未确认的记录可在重新认领后复用原文。若对方已收下第一份，重发仍可能重复。会话键支持附加话题号，账号隔离需另行设计。

**带着问题实现：** 检查发送失败重投与启动后主动恢复是两个不同入口；模拟确认丢失，承认对端无去重时可能重复。错误类别应保留，不能把未发送的结果标为已确认。

跨章节原理见[《接口权限与可观测评估》](../../知识进阶/09-接口权限与可观测评估.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

从上一章通过的第二工程开始，先按下面的文件页依次补齐本章使用的模块，再写本节后面的增量。

1. [补齐渠道 Agent 可用的工具契约](./01-渠道调用的工具注册表.md)


```mermaid
flowchart TD
    A[飞书 POST] --> D[校验 verification token]
    D --> B{url_verification?}
    B -- 是 --> C[回 challenge]
    B -- 否 --> E[过滤事件类型并解析文本]
    E -- 不接收的事件或非文本 --> F[ignored]
    E -- 归一化入站消息 --> I[MessageBus.publish_inbound]
    I -- 有稳定事件号 --> G{claim 查到已确认?}
    G -- 是 --> V[返回旧原文与 duplicate]
    G -- 否 --> P{已有待发原文?}
    P -- 否 --> J[生成并保存原文]
    P -- 是 --> K[渠道 send]
    J --> K
    O[主动扫描] --> Q[认领租约已到期的原文]
    Q --> K
    K --> R{发送回包}
    R -- 普通整数零 --> L[confirm 记回执并清理]
    R -- 非零整数 --> S[明确拒绝]
    R -- 缺失或无效 --> T[无法确认]
    S --> U{哪条路径}
    T --> U
    U -- 入站 --> W[保留原文并释放租约 返回 503]
    U -- 扫描 --> X[保留原文和租约 failed 加一]
    I -- 无事件号 --> N[直接生成并发送]
```

### 2.1 从入站事件到出站回复

HTTP 路由校验事件，再把文本归一为 InboundMessage；总线按渠道选择出口。携带稳定事件 ID 时，总线先查同会话的投递记录，再决定生成、重发或忽略。正文示例默认只给远端会话 echo 工具，宿主文件和命令仍由本机审批入口控制。配置真实回调前应启用平台令牌校验。

### 主动恢复已落盘的回复 {#channel-files}

先保存入口文件。它依赖下文的渠道模块，跟练时无需启动补发进程。运维时运行 `uv run python -m app.channels.recover`，读取同一应用库，每次扫描最多 32 条。需要持续恢复时运行 `uv run python -m app.channels.recover --interval 15`，每隔 15 秒读取一页。单次模式适合手工排查，持续模式适合独立运行的补发进程。输出给出本轮成功与失败数，单次扫描遇到投递失败时退出码为 1。接入真实渠道时这条命令会实际发送；本章测试注入本地接收器。

`my-agent-flow/backend/app/channels/recover.py`

```python
"""在 backend 运行 python -m app.channels.recover，可一次扫描或持续补发。"""
from __future__ import annotations

import argparse
import math
import time

from app.gateway.routers.channels import get_channel_service


def main(interval: float | None = None) -> int:
    """每轮扫描一页待发记录。默认跑一轮；持续模式在两轮之间释放数据库和 CPU。"""
    if interval is not None and (not math.isfinite(interval) or interval <= 0):
        raise ValueError("扫描间隔必须是正的有限秒数")
    bus = get_channel_service().bus
    try:
        while True:
            stats = bus.recover_pending()
            print(f"sent={stats['sent']} failed={stats['failed']}", flush=True)
            if interval is None:
                return int(stats["failed"] > 0)
            # 发送结果未知时保留租约，后续轮次负责重试。应用重启不依赖上次进程内的计时器。
            time.sleep(interval)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval", type=float, help="持续扫描的间隔秒数；省略时只扫描一页")
    raise SystemExit(main(parser.parse_args().interval))
```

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

**第一步，收紧返回条件。** 从 `FeishuChannel.send` 跳到 `send_text`。旧写法 `int(data.get("code") or 0)` 遇到 `{}` 就补了一个零，还会把 `0.5` 截成零。即便改成 `code == 0`，`False` 和 `0.0` 也会通过。先检查对象形状，再用 `type(...) is int` 排除布尔等值，最后判断数值。

两个新异常都继承 `FeishuApiError`。日志能区分未确认与明确拒绝，发送异常不拼接原始响应、`msg` 或认证头。这里只处理发送响应，取令牌与缓存仍走原来的 `tenant_token` 分支。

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

HttpPost = Callable[[str, dict[str, Any], dict[str, str]], Any]


class FeishuApiError(RuntimeError):
    """调用适配器失败。原调用者仍可统一捕获此异常。"""


class FeishuSendRejected(FeishuApiError):
    """收到非零整数状态码，发送被明确拒绝。"""


class FeishuSendUnconfirmed(FeishuApiError):
    """缺少可信的发送回包，接收方可能已经收下消息。"""


def _default_http_post(url: str, payload: dict[str, Any], headers: dict[str, str]) -> Any:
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

    def _post_json(self, path: str, payload: dict[str, Any], headers: dict[str, str]) -> Any:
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
        try:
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
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise FeishuSendUnconfirmed("发送回包无法解析") from None

        # 缺字段、非对象和类型错误都不能确认。bool 是 int 的子类，须排除。
        if not isinstance(data, dict) or type(data.get("code")) is not int:
            raise FeishuSendUnconfirmed("发送回包缺少有效的整数 code")
        if data["code"] != 0:
            raise FeishuSendRejected(f"发送被拒绝 code={data['code']}")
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

**第二步，查哪次写入已经提交。** 新建投递记录模块，沿用第二工程 09.1 的应用 SQLite 连接。`claim` 以会话和事件号认领一行，`save_reply` 在调用渠道前单独提交原文。`confirm` 检查认领者后写入 `sent_at`。因此即使回包有效，本地确认仍可能失败。

`my-agent-flow/backend/app/channels/delivery_store.py`

```python
"""一、文件说明
    保存单个入站事件的待发回复和最近的投递回执。模型生成和网络发送都在事务外。

二、目录结构
    app/channels/
    ├── delivery_store.py  ← 本文件：认领、保存原文、确认
    └── message_bus.py     驱动生成和发送

三、关键方法
    claim()      认领新事件或读取已保存的回复
    save_reply() 提交待发原文后才允许调用渠道
    confirm()    记录成功，保留最近 500 条已确认事件
    release()    失败时释放认领，等待同一事件重投
"""
from __future__ import annotations

import time
import uuid
from contextlib import contextmanager

from myagentflow.persistence import db


@contextmanager
def _transaction():
    """与 04.1 共用应用库。先认领写事务，竞争者才能看到最新状态。"""
    with db.db_connection_lock():
        conn = db.get_db()
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS channel_deliveries (
                    thread_id TEXT NOT NULL, event_id TEXT NOT NULL,
                    reply TEXT, owner TEXT NOT NULL DEFAULT '',
                    lease_until REAL NOT NULL DEFAULT 0, sent_at REAL,
                    PRIMARY KEY (thread_id, event_id)
                )
            """)
            yield conn


def claim(thread_id: str, event_id: str) -> tuple[str, str | None, bool]:
    """返回本次令牌、已有原文、是否已确认；租约过期可由新进程接手。"""
    key = (thread_id, event_id)
    owner = uuid.uuid4().hex
    with _transaction() as conn:
        now = time.time()
        row = conn.execute("SELECT reply, lease_until, sent_at FROM channel_deliveries "
                           "WHERE thread_id=? AND event_id=?", key).fetchone()
        if row:
            reply, lease_until, sent_at = row
            if sent_at is not None:
                return "", reply, True
            if lease_until > now:
                raise RuntimeError("事件正在处理，请稍后重试")
            conn.execute("UPDATE channel_deliveries SET owner=?, lease_until=? "
                         "WHERE thread_id=? AND event_id=?", (owner, now + 60, *key))
            return owner, reply, False

        count = conn.execute("SELECT count(*) FROM channel_deliveries WHERE sent_at IS NULL").fetchone()[0]
        if count >= 500:
            raise RuntimeError("待投递事件已满，请稍后重试")
        conn.execute("INSERT INTO channel_deliveries(thread_id,event_id,owner,lease_until) "
                     "VALUES(?,?,?,?)", (*key, owner, now + 60))
        return owner, None, False


def save_reply(key: tuple[str, str], owner: str, text: str) -> None:
    """只有当前认领者可登记原文；提交成功之后才开始网络发送。"""
    with _transaction() as conn:
        changed = conn.execute("UPDATE channel_deliveries SET reply=?, lease_until=? "
                               "WHERE thread_id=? AND event_id=? AND owner=?",
                               (text, time.time() + 60, *key, owner))
        if changed.rowcount != 1:
            raise RuntimeError("事件已由其他处理者接手")


def confirm(key: tuple[str, str], owner: str) -> None:
    """仅清理旧回执；待投递的回复再旧也不能按容量淘汰。"""
    with _transaction() as conn:
        changed = conn.execute("UPDATE channel_deliveries SET sent_at=?, owner='', lease_until=0 "
                               "WHERE thread_id=? AND event_id=? AND owner=?", (time.time(), *key, owner))
        if changed.rowcount != 1:
            raise RuntimeError("发送确认时事件已由其他处理者接手")
        conn.execute("DELETE FROM channel_deliveries WHERE rowid IN (SELECT rowid "
                     "FROM channel_deliveries WHERE sent_at IS NOT NULL "
                     "ORDER BY sent_at DESC, rowid DESC LIMIT -1 OFFSET 500)")


def release(key: tuple[str, str], owner: str) -> None:
    """未生成时可从头再试；已有回复时保留待发记录，释放本次租约。"""
    with _transaction() as conn:
        conn.execute("DELETE FROM channel_deliveries WHERE thread_id=? AND event_id=? "
                     "AND owner=? AND reply IS NULL", (*key, owner))
        conn.execute("UPDATE channel_deliveries SET owner='', lease_until=0 "
                     "WHERE thread_id=? AND event_id=? AND owner=?", (*key, owner))


def ready_replies(channels: tuple[str, ...], limit: int) -> list[tuple[str, str]]:
    """只扫描已注册渠道、已有原文且租约到期的记录；每轮最多取一页。"""
    if not channels:
        return []
    if limit < 1:
        raise ValueError("limit 必须为正整数")
    placeholders = ",".join("?" for _ in channels)
    with _transaction() as conn:
        rows = conn.execute(
            "SELECT thread_id, event_id FROM channel_deliveries WHERE sent_at IS NULL "
            "AND reply IS NOT NULL AND lease_until<=? "
            f"AND substr(thread_id,1,instr(thread_id,':')-1) IN ({placeholders}) "
            "ORDER BY lease_until, rowid LIMIT ?", (time.time(), *channels, limit),
        ).fetchall()
    return [(thread_id, event_id) for thread_id, event_id in rows]


def claim_saved(key: tuple[str, str]) -> tuple[str, str] | None:
    """扫描只是候选快照。发前再原子检查一次，其他进程已接手或确认就跳过。"""
    owner = uuid.uuid4().hex
    with _transaction() as conn:
        now = time.time()
        changed = conn.execute("UPDATE channel_deliveries SET owner=?, lease_until=? "
                               "WHERE thread_id=? AND event_id=? AND sent_at IS NULL "
                               "AND reply IS NOT NULL AND lease_until<=?", (owner, now + 60, *key, now))
        if not changed.rowcount:
            return None
        reply = conn.execute("SELECT reply FROM channel_deliveries WHERE thread_id=? AND event_id=?",
                             key).fetchone()[0]
        return owner, reply
```

**第三步，沿两条路径找异常出口。** 入站的 `publish_inbound` 在发送异常后执行 `release`，已有原文的行会清空认领者和租约，随后由路由返回 503。同键重投可立刻重用原文。主动扫描的 `recover_pending` 先经 `claim_saved` 复查租约，发送失败计 `failed` 并保留这次 60 秒租约，避免同一行马上又被选中。两条路径都要等到 `send` 正常返回，才有机会执行 `confirm`。没有稳定事件号的直发路径不建立这条记录。

`my-agent-flow/backend/app/channels/message_bus.py`

```python
"""消息总线：IM 渠道与 Agent 调度之间的解耦层。"""
from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from app.channels import delivery_store
from app.channels.base import Channel

logger = logging.getLogger(__name__)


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
    duplicate: bool = False


ReplyHandler = Callable[[InboundMessage], str | Awaitable[str]]


class MessageBus:
    """渠道注册表 + 入站分发；一个进程内一条总线。"""

    def __init__(self) -> None:
        self._channels: dict[str, Channel] = {}
        self._handler: ReplyHandler | None = None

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
        """相同事件重投时恢复待发原文；缺少稳定事件 ID 的消息直接发送。"""
        event_id = str(msg.metadata.get("event_id") or "")
        if not event_id:
            reply = await self._generate_reply(msg)
            self.channel(msg.channel_name).send(msg.thread_id, reply.text)
            return reply

        key = (msg.thread_id, event_id)
        owner, text, confirmed = delivery_store.claim(*key)
        if confirmed:
            return OutboundMessage(msg.channel_name, msg.chat_id, text, duplicate=True)
        try:
            if text is None:
                reply = await self._generate_reply(msg)
                delivery_store.save_reply(key, owner, reply.text)
            else:
                reply = OutboundMessage(msg.channel_name, msg.chat_id, text)
            self.channel(msg.channel_name).send(msg.thread_id, reply.text)
            delivery_store.confirm(key, owner)
            return reply
        except BaseException:
            delivery_store.release(key, owner)
            raise

    def recover_pending(self, limit: int = 32) -> dict[str, int]:
        """主动补发一页已保存的回复，无需等待新的入站事件或重新生成原文。"""
        stats = {"sent": 0, "failed": 0}
        for key in delivery_store.ready_replies(tuple(self._channels), limit):
            claimed = delivery_store.claim_saved(key)
            if claimed is None:
                continue
            owner, text = claimed
            try:
                thread_id, _ = key
                self.channel(thread_id.partition(":")[0]).send(thread_id, text)
                delivery_store.confirm(key, owner)
                stats["sent"] += 1
            except Exception:
                # 发送或确认失败时保留 60 秒租约，避免坏记录连续占用下一页。
                # 对端可能已经接收；此处不把未知结果记成成功。
                logger.exception("待发回复仍待确认：thread=%s event=%s", *key)
                stats["failed"] += 1
        return stats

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
from myagentflow.agents.checkpointer import get_checkpointer
from myagentflow.agents.lead_agent.graph import build_graph
from myagentflow.models import factory
from myagentflow.persistence.chat_message_repositories import append_message
from myagentflow.persistence.session_repositories import upsert_session_row
from myagentflow.runtime.streaming import final_text
from myagentflow.tools.builtins.echo import register_echo
from myagentflow.tools.registry import ToolRegistry

from app.channels.message_bus import MessageBus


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

    async def handle_event(self, msg):
        """给 HTTP 入口返回回执状态；原有 handle 调用者只取文本。"""
        return await self.bus.publish_inbound(msg)

    async def handle(self, msg):
        reply = await self.handle_event(msg)
        return reply.text
```

`my-agent-flow/backend/app/gateway/routers/channels.py`

```python
"""渠道事件入口：飞书 Webhook 的最小闭环。"""
from __future__ import annotations

import logging
import os
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from app.channels.feishu import FeishuChannel, parse_message_event
from app.channels.message_bus import MessageBus
from app.channels.service import ChannelService, agent_reply

logger = logging.getLogger(__name__)
router = APIRouter()

_service: ChannelService | None = None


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


def _verify_token(payload: dict[str, Any]) -> None:
    """配了 FEISHU_VERIFICATION_TOKEN 就强校验；没配视为本地开发。"""
    expected = (os.getenv("FEISHU_VERIFICATION_TOKEN") or "").strip()
    if not expected:
        return
    got = str((payload.get("header") or {}).get("token") or payload.get("token") or "")
    if got != expected:
        raise HTTPException(status_code=401, detail="verification token 不匹配")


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

    msg = parse_message_event(payload)
    if msg is None:
        return {"ok": True, "ignored": "non_text"}

    try:
        reply = await get_channel_service().handle_event(msg)
    except Exception:
        logger.exception("feishu handle failed: chat=%s", msg.chat_id)
        # 暂时失败返回 503。平台或调用方重投同一事件时从持久记录继续。
        return JSONResponse({"ok": False, "error": "agent_failed"}, status_code=503)
    if reply.duplicate:
        return {"ok": True, "ignored": "duplicate"}
    return {"ok": True, "reply_chars": len(reply.text)}
```

在已有应用工厂的对应行之后各追加一行，保留 09.2 装配的 FastAPI lifespan。

`my-agent-flow/backend/app/gateway/main.py`

```diff
--- a/app/gateway/main.py
+++ b/app/gateway/main.py
@@ -5,4 +5,5 @@

 from app.gateway.routers.chat import router as chat_router
+from app.gateway.routers.channels import router as channels_router
 from app.gateway.routers.compat import router as compat_router

@@ -30,4 +31,5 @@
     app.get("/health")(lambda: {"ok": True})
     app.include_router(chat_router, prefix="/api")
+    app.include_router(channels_router, prefix="/api")
     app.include_router(compat_router)
     return app
```

### 先保存集成测试，等基础测试就绪后再运行 {#channel-integration}

这份文件中的用例会从下一节的 `test_ch09_03_channels.py` 导入 `_event` 和 `FakeChannel`。先把集成测试整块保存，等到第 4 节再一起执行。

集成测试让总线实际调用本地 Agent，连接消息表和检查点。分别让生成失败、让本地渠道首次发送抛错，再重投同一个事件。生成失败时重新调用模型；已有回复而发送失败时，总线从 SQLite 读取原回复再发送。用消息表核对一个事件只归档一问一答。

用应用库中的 `(thread_id, event_id)` 认领事件。生成完毕先提交回复，再调用渠道；投递失败释放认领并返回 HTTP 503。调用方重投同一事件时，新进程也能读取原文。成功发送后保留最近 500 条已确认回执；超过该窗口的旧事件可能重新处理。最多保留 500 条未确认记录，容量耗尽时拒绝新事件，原待发记录仍在。

发送方在网络调用中崩溃时，接手者需等 60 秒租约到期。接收方已收下但确认丢失，可能收到两份相同文本；本章用本地接收器实际重现这个窗口。另一个窗口在 Agent 归档消息之后、回复落入投递表之前，崩溃可能导致重新生成或归档。事件重投或运维命令都能补发。恢复命令只认领已注册渠道、已保存原文且租约到期的记录；可独立运行持续扫描进程。

EvoFlow 的 `publish_outbound` 向订阅者投递并记录结果；特定树回执另有持久化认领入口。本章把稳定事件 ID、原文和确认状态放在同一个练习表中。[EvoFlow 出站总线](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/channels/message_bus.py#L341) · [EvoFlow 回执认领](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/channel_push_repositories.py#L951) · [AWS 关于投递重复的说明](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html)

`my-agent-flow/backend/tests/chapters/test_ch09_03_channel_integration.py`

```python
import asyncio

from fastapi.testclient import TestClient
from myagentflow.agents.checkpointer import reset_checkpointer
from myagentflow.persistence import db
from myagentflow.persistence.chat_message_repositories import list_messages

from app.channels.base import Channel
from app.channels.message_bus import InboundMessage, MessageBus
from app.channels.service import ChannelService, agent_reply
from app.gateway.main import create_app
from app.gateway.routers.channels import install_channel_service, reset_channel_service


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


def test_failed_dispatch_can_be_retried(monkeypatch, tmp_path):
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "dispatch.sqlite"))
    db.reset_db()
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

    import pytest
    from langchain_core.messages import AIMessage
    from myagentflow.agents.checkpointer import reset_checkpointer
    from myagentflow.models import factory
    from myagentflow.persistence import db
    from myagentflow.persistence.chat_message_repositories import list_messages

    from app.channels.message_bus import InboundMessage, MessageBus
    from app.channels.service import ChannelService, agent_reply

    class Model:
        def bind_tools(self, tools):
            return self
        def invoke(self, messages):
            return AIMessage(content="未完成", invalid_tool_calls=[
                {"name": "echo", "args": "{", "id": "bad", "error": "参数不完整"}])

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
    from myagentflow.agents.checkpointer import reset_checkpointer
    from myagentflow.persistence import db
    from myagentflow.persistence.chat_message_repositories import list_messages

    from app.channels.message_bus import MessageBus
    from app.channels.service import ChannelService, agent_reply
    from app.gateway.main import create_app
    from app.gateway.routers.channels import (
        install_channel_service,
        reset_channel_service,
    )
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


def test_restart_reuses_pending_reply_and_remembers_receipt(tmp_path, monkeypatch):
    """在三个独立进程重投同一 HTTP 事件，分别验证发送失败、重发原文、忽略已确认事件。"""
    import json
    import subprocess
    import sys
    import textwrap

    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "delivery.sqlite"))
    monkeypatch.setenv("MYAF_MEMORY_DB", str(tmp_path / "memory.sqlite"))
    monkeypatch.delenv("FEISHU_VERIFICATION_TOKEN", raising=False)
    script = textwrap.dedent("""
        import json, sys
        from fastapi.testclient import TestClient
        from app.channels.message_bus import MessageBus
        from app.channels.service import ChannelService
        from app.gateway.main import create_app
        from app.gateway.routers.channels import install_channel_service
        from tests.chapters.test_ch09_03_channels import FakeChannel, _event

        phase = sys.argv[1]
        calls = []
        class Channel(FakeChannel):
            def send(self, thread_id, text):
                if phase == "first":
                    raise ConnectionError("本地发送失败")
                super().send(thread_id, text)

        def generate(msg):
            calls.append(msg.text)
            return "第一次生成的原文"

        channel, bus = Channel(), MessageBus()
        bus.register(channel)
        bus.set_handler(generate)
        install_channel_service(ChannelService(bus))
        with TestClient(create_app()) as client:
            response = client.post("/api/channels/feishu/events", json=_event("同一事件"))
        print(json.dumps([response.status_code, response.json(), calls, channel.sent]))
    """)
    def post(phase):
        """每次重投重新启动应用，只复用测试目录内的 SQLite 文件。"""
        result = subprocess.run([sys.executable, "-c", script, phase], check=True,
                                text=True, capture_output=True, timeout=20)
        return json.loads(result.stdout.splitlines()[-1])

    status, body, calls, sent = post("first")
    assert not body["ok"] and calls == ["同一事件"] and sent == []
    second = post("retry")
    assert second[0] == 200 and second[1]["ok"]
    assert second[2:] == [[], [["feishu:oc_1", "第一次生成的原文"]]]
    assert status == 503
    assert post("confirmed") == [200, {"ok": True, "ignored": "duplicate"}, [], []]


def test_lost_remote_ack_can_repeat_delivery(tmp_path, monkeypatch):
    """模拟接收方已收消息而发送方没收到确认，观察重复投递同一原文。"""
    import asyncio

    import pytest
    from myagentflow.persistence import db

    from app.channels.message_bus import InboundMessage, MessageBus

    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "lost-ack.sqlite"))
    db.reset_db()
    received, calls = [], []
    class Receiver:
        name = "feishu"

        def send(self, thread_id, text):
            received.append(text)
            if len(received) == 1:
                raise ConnectionError("接收方已收下，确认在返回时丢失")

    def bus():
        instance = MessageBus()
        instance.register(Receiver())
        def generate(msg):
            calls.append(msg.text)
            return "原回复"
        instance.set_handler(generate)
        return instance

    msg = InboundMessage("feishu", "room", "问题", metadata={"event_id": "event-1"})
    try:
        with pytest.raises(ConnectionError):
            asyncio.run(bus().publish_inbound(msg))
        asyncio.run(bus().publish_inbound(msg))
        assert calls == ["问题"]
        assert received == ["原回复", "原回复"]
    finally:
        db.reset_db()
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

以文本“你好”为例，先预测发给哪个会话、发出什么内容，再预测同一事件重投时的发送次数。下面 8 项用本地替身核对这些行为。假渠道能记录发送调用，真实适配器对坏回包的判断留到第 3.2 节验证。

1. `test_url_verification`：回显 challenge。
2. `test_text_event_to_channel_send`：回复发到 `feishu:oc_1`，内容含原文本。
3. `test_duplicate_event_answered_once`：第二次 `ignored=duplicate`，只发一次。
4. `test_non_text_ignored`：`image` 事件不发消息。
5. `test_mention_stripped`：`@_user_123 帮我总结` → `帮我总结`。
6. `test_token_mismatch_401`：配了 token 后错误 token 被拒，渠道未发送。
7. `test_feishu_api_token_cache_and_payload`：假传输断言 token 只取一次、`content` 是 JSON 字符串、Authorization 头正确。
8. `test_scan_recovers_saved_reply_without_new_inbound_event` 在租约过期后用无模型总线补发，下一轮不再发送。

### 3.1 保存完整的渠道基础测试 {#channel-tests}

新建下面的文件，整块复制到最后一行 `db.reset_db()`。开头的 `FakeChannel` 记录发送目标和原文，`_event` 构造入站事件，`client` 为每个用例隔离临时库。只复制测试函数会漏掉这些依赖。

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
def client(monkeypatch, tmp_path):
    """每例独占应用库，已确认事件在测试中的生命周期与临时库一致。"""
    from myagentflow.persistence import db

    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "channels.sqlite"))
    db.reset_db()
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
    db.reset_db()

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


def test_scan_recovers_saved_reply_without_new_inbound_event(tmp_path, monkeypatch):
    """模拟上个进程留下已过期的发送租约；恢复者没有模型，也没有新的入站事件。"""
    from myagentflow.persistence import db

    from app.channels import delivery_store
    from app.channels.message_bus import MessageBus

    class Receiver:
        name = "local"

        def __init__(self):
            self.received = []

        def send(self, thread_id, text):
            self.received.append((thread_id, text))

    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "application.sqlite"))
    db.reset_db()
    try:
        with monkeypatch.context() as old_clock:
            old_clock.setattr(delivery_store.time, "time", lambda: 100)
            key = ("local:room#topic", "event-1")
            owner, _, _ = delivery_store.claim(*key)
            delivery_store.save_reply(key, owner, "落盘的原文")
        db.reset_db()
        bus = MessageBus()
        receiver = Receiver()
        bus.register(receiver)
        assert bus.recover_pending() == {"sent": 1, "failed": 0}
        assert bus.recover_pending() == {"sent": 0, "failed": 0}
        assert receiver.received == [(key[0], "落盘的原文")]
    finally:
        db.reset_db()
```

#### 保存后只跑这个文件 {#channel-check}

确认文件已写入磁盘，在 `my-agent-flow/backend` 运行下方命令。

```bash
uv run pytest tests/chapters/test_ch09_03_channels.py -q
# 核对事件校验、路由、本地传输和主动恢复。
```

预期 8 项通过。先看 `test_text_event_to_channel_send` 中发往 `feishu:oc_1` 的文本，再看 `test_duplicate_event_answered_once` 中两次请求为何只有一次发送。若提示 `file or directory not found`，检查当前目录和[保存路径](#channel-tests)。若集成测试找不到 `_event` 或 `FakeChannel`，检查文件开头是否复制完整。

### 3.2 让适配器真正读到坏回包 {#receipt-tests}

前面用 `FakeChannel.send` 计数能看到总线发了几次，却跳过了回包判断。现在保留 `create_app → feishu_events → ChannelService.handle_event → MessageBus → FeishuChannel.send → FeishuApi.send_text`。测试控制时钟，只用本地函数代替生成和 HTTP 传输。

1. 先读 `DeliveryLab.post_json`。取令牌的请求单独返回，发送请求才把 `content` 解出的文本记入 `attempts`。让 `landed` 单独控制是否写入 `received`，最后再交出 `response`。真实调用方看不到 `landed`。
2. 再读 `row` 与 `check`。只读连接按 `(feishu:oc_1, e1)` 回读原文、`sent_at`、`lease_until` 和是否有人占用。若错误地生成了第二次，回复会从“回复1”变为“回复2”，即使落件总数相同也能发现。
3. 跟进 `test_invalid_first_receipt` 和 `test_invalid_scan_receipt`。每组复用 12 种回包。第一组在首次入站观察 503，第二组先让发送明确被拒，再用没有生成处理器的新总线扫描。两组都要查原文与租约。
4. 最后看正对照、已经落件的反例、错误类型和解析失败。7 个测试函数经参数化收集 30 项，其中两组各 12 项，成功、拒绝、已落件和异常分类各 1 项，另有 2 项检查无法解析的响应体。

新建 `my-agent-flow/backend/tests/chapters/test_channel_send_receipt.py`

```python
"""09.3 发送回包实验。只替换生成函数和 HTTP 传输，用独立连接核对已提交的回执。"""

import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from myagentflow.persistence import db

from app.channels import delivery_store
from app.channels.feishu import FeishuApi, FeishuApiError, FeishuChannel
from app.channels.message_bus import MessageBus
from app.channels.service import ChannelService
from app.gateway.main import create_app
from app.gateway.routers.channels import install_channel_service, reset_channel_service
from tests.chapters.test_ch09_03_channels import _event

OK = {"code": 0}
REJECT = {"code": 42, "msg": "private-reply"}
FAILURE = (503, {"ok": False, "error": "agent_failed"})
SUCCESS = (200, {"ok": True, "reply_chars": 3})
DUPLICATE = (200, {"ok": True, "ignored": "duplicate"})
UNKNOWN = [
    pytest.param({}, id="missing"),
    pytest.param({"code": None}, id="null"),
    pytest.param({"code": ""}, id="blank"),
    pytest.param({"code": False}, id="false"),
    pytest.param({"code": True}, id="true"),
    pytest.param({"code": 0.5}, id="fraction"),
    pytest.param({"code": 0.0}, id="float-zero"),
    pytest.param({"code": "0"}, id="string-zero"),
    pytest.param({"code": "42"}, id="string-error"),
    pytest.param({"code": [], "msg": "private-reply"}, id="array-code"),
    pytest.param([], id="array"),
    pytest.param(None, id="non-object"),
]


class DeliveryLab:
    """回包由 response 决定，收件器是否写入由 landed 独立决定。"""

    def __init__(self, path):
        self.path = path
        self.now = 100
        self.generated, self.attempts, self.received = [], [], []
        self.response, self.landed = OK, True

    def generate(self, msg):
        self.generated.append(msg.text)
        return f"回复{len(self.generated)}"

    def post_json(self, url, payload, headers):
        if "tenant_access_token" in url:
            return {"code": 0, "tenant_access_token": "local-token", "expire": 7200}
        assert "/im/v1/messages?" in url and payload["receive_id"] == "oc_1"
        text = json.loads(payload["content"])["text"]
        self.attempts.append(text)
        if self.landed:
            self.received.append(text)
        return self.response

    def bus(self):
        api = FeishuApi(app_id="local", app_secret="local-secret", http_post=self.post_json)
        bus = MessageBus()
        bus.register(FeishuChannel(api))
        return bus

    def inbound(self, response, landed):
        self.response, self.landed = response, landed
        result = self.client.post("/api/channels/feishu/events", json=_event("问题", event_id="e1"))
        return result.status_code, result.json()

    def scan(self, response, landed):
        self.response, self.landed = response, landed
        db.reset_db()
        return self.bus().recover_pending()  # 新总线没有生成处理器。

    def row(self):
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as conn:
            (row,) = conn.execute(
                "SELECT reply, sent_at, lease_until, owner <> '' FROM channel_deliveries "
                "WHERE thread_id=? AND event_id=?", ("feishu:oc_1", "e1")
            ).fetchall()
        return row

    def check(self, attempts, received, sent_at, lease=0):
        assert self.generated == ["问题"]
        assert self.attempts == ["回复1"] * attempts
        assert self.received == ["回复1"] * received
        assert self.row() == ("回复1", sent_at, lease, int(lease != 0))


@contextmanager
def delivery_lab():
    with TemporaryDirectory() as folder, pytest.MonkeyPatch.context() as patch:
        lab = DeliveryLab(Path(folder) / "app.sqlite")
        patch.setenv("MYAF_DB_PATH", str(lab.path))
        patch.setenv("MYAF_MEMORY_DB", str(Path(folder) / "memory.sqlite"))
        patch.delenv("FEISHU_VERIFICATION_TOKEN", raising=False)
        patch.setattr(delivery_store, "time", SimpleNamespace(time=lambda: lab.now))
        db.reset_db()
        bus = lab.bus()
        bus.set_handler(lab.generate)
        install_channel_service(ChannelService(bus))
        try:
            with TestClient(create_app()) as lab.client:
                yield lab
        finally:
            reset_channel_service()
            db.reset_db()


@pytest.fixture
def lab():
    with delivery_lab() as instance:
        yield instance


def test_success_skips_replay(lab):
    assert lab.inbound(OK, True) == SUCCESS
    lab.check(1, 1, 100)
    assert lab.inbound(OK, True) == DUPLICATE
    assert lab.scan(OK, True) == {"sent": 0, "failed": 0}
    lab.check(1, 1, 100)


def test_rejection_reuses_original(lab, caplog):
    assert lab.inbound(REJECT, False) == FAILURE
    lab.check(1, 0, None)
    assert "FeishuSendRejected" in caplog.text
    assert "private-reply" not in caplog.text
    assert lab.inbound(OK, True) == SUCCESS
    lab.check(2, 1, 100)


@pytest.mark.parametrize("response", UNKNOWN)
def test_invalid_first_receipt(lab, response, caplog):
    assert lab.inbound(response, False) == FAILURE
    assert "FeishuSendUnconfirmed" in caplog.text
    lab.check(1, 0, None)
    assert lab.inbound(OK, True) == SUCCESS
    lab.check(2, 1, 100)
    assert lab.inbound(OK, True) == DUPLICATE
    lab.check(2, 1, 100)


def test_missing_after_landing_can_duplicate(lab):
    assert lab.inbound({}, True) == FAILURE
    lab.check(1, 1, None)
    assert lab.inbound(OK, True) == SUCCESS
    lab.check(2, 2, 100)


@pytest.mark.parametrize("response", UNKNOWN)
def test_invalid_scan_receipt(lab, response, caplog):
    assert lab.inbound(REJECT, False) == FAILURE
    lab.check(1, 0, None)
    assert lab.scan(response, False) == {"sent": 0, "failed": 1}
    lab.check(2, 0, None, lease=160)
    assert "FeishuSendUnconfirmed" in caplog.text
    assert all(word not in caplog.text for word in ("private-reply", "local-token", "local-secret"))
    lab.now = 159
    assert lab.scan(OK, True) == {"sent": 0, "failed": 0}
    lab.check(2, 0, None, lease=160)
    lab.now = 161
    assert lab.scan(OK, True) == {"sent": 1, "failed": 0}
    lab.check(3, 1, 161)
    assert lab.inbound(OK, True) == DUPLICATE
    lab.check(3, 1, 161)


def test_api_distinguishes_rejection_from_uncertainty():
    from app.channels.feishu import FeishuSendRejected, FeishuSendUnconfirmed

    lab = DeliveryLab(None)
    api = FeishuApi(app_id="local", app_secret="local-secret", http_post=lab.post_json)
    assert api.send_text("oc_1", "问题") is OK
    lab.landed = False
    lab.response = {"code": -1, "msg": "private-reply"}
    with pytest.raises(FeishuApiError, match="code=-1") as rejected:
        api.send_text("oc_1", "问题")
    assert isinstance(rejected.value, FeishuSendRejected)
    assert "private-reply" not in str(rejected.value)
    lab.response = {"code": "private-reply"}
    with pytest.raises(FeishuApiError) as unknown:
        api.send_text("oc_1", "问题")
    assert isinstance(unknown.value, FeishuSendUnconfirmed)
    assert "private-reply" not in str(unknown.value)


@pytest.mark.parametrize("body", [b"", b"\xff"])
def test_unreadable_response(body):
    from app.channels.feishu import FeishuSendUnconfirmed

    def post(url, payload, headers):
        if "tenant_access_token" in url:
            return {"code": 0, "tenant_access_token": "local-token"}
        return json.loads(body.decode("utf-8"))

    api = FeishuApi(app_id="local", app_secret="local-secret", http_post=post)
    with pytest.raises(FeishuSendUnconfirmed):
        api.send_text("oc_1", "问题")
```

在 `my-agent-flow/backend` 先跑新增文件。预期 30 项通过。若首次就返回 200，先查 `send_text` 是否给缺失的字段补零。若补发报告成功但没有落件，先查 `sent_at` 是否被过早写入。

```bash
uv run pytest tests/chapters/test_channel_send_receipt.py -q
```

### 3.3 交互练习　同一个空对象，两种收件结果 {#receipt-lab}

在同一个 backend 复制整块运行。每次 `delivery_lab()` 都新开临时库。在读输出之前，先遮住下面表格的落件列。只看 `503` 和空确认，能判断对方收到几份吗？

```bash
uv run python - <<'PYTHON'
"""在 backend 用 uv run python -m tests.examples.09_3 观察本地回包与落件。"""
from tests.chapters.test_channel_send_receipt import FAILURE, OK, REJECT, SUCCESS, delivery_lab


def show(label, result, lab):
    print(label, lab.now, result, "生成", len(lab.generated), "发送", lab.attempts,
          "落件", lab.received, "原文/确认/租约/占用", lab.row())


for first_landed in (False, True):
    with delivery_lab() as lab:
        first = lab.inbound({}, first_landed)
        show("初发", first, lab)
        assert first == FAILURE
        lab.check(1, int(first_landed), None)
        replay = lab.inbound(OK, True)
        show("重投", replay, lab)
        assert replay == SUCCESS
        lab.check(2, 1 + int(first_landed), 100)

with delivery_lab() as lab:
    rejected = lab.inbound(REJECT, False)
    show("拒绝", rejected, lab)
    assert rejected == FAILURE
    lab.check(1, 0, None)
    failed = lab.scan({}, False)
    show("补发", failed, lab)
    assert failed == {"sent": 0, "failed": 1}
    lab.check(2, 0, None, lease=160)
    lab.now = 159
    skipped = lab.scan(OK, True)
    show("租约内", skipped, lab)
    assert skipped == {"sent": 0, "failed": 0}
    lab.check(2, 0, None, lease=160)
    lab.now = 161
    recovered = lab.scan(OK, True)
    show("再补发", recovered, lab)
    assert recovered == {"sent": 1, "failed": 0}
    lab.check(3, 1, 161)
PYTHON
```

故意失败的步骤会在标准错误里显示 `FeishuSendRejected` 或 `FeishuSendUnconfirmed`。对照打印出的八行，计数从每个新库重新开始。表中每次尝试发送的都是库中保存的“回复1”。

| 路径与时刻 | 入站应答或扫描结果 | 生成 | 发送尝试 | 实际落件 | 确认时刻 | 租约截止 / 占用 |
|---|---|---:|---:|---:|---|---|
| 未落件，初发收到 `{}` | 503 | 1 | 1 | 0 | 空 | 0 / 否 |
| 同键重投，有效成功 | 200 | 1 | 2 | 1 | 100 | 0 / 否 |
| 已落件，初发收到 `{}` | 503 | 1 | 1 | 1 | 空 | 0 / 否 |
| 同键重投，有效成功 | 200 | 1 | 2 | 2 | 100 | 0 / 否 |
| 100，初发明确拒绝 | 503 | 1 | 1 | 0 | 空 | 0 / 否 |
| 100，补发收到 `{}` | sent=0 failed=1 | 1 | 2 | 0 | 空 | 160 / 是 |
| 159，仍在租约内 | sent=0 failed=0 | 1 | 2 | 0 | 空 | 160 / 是 |
| 161，补发有效成功 | sent=1 failed=0 | 1 | 3 | 1 | 161 | 0 / 否 |

**改一处验证。** 临时把 `lab.now = 159` 改成 `160`，再跑一遍。`lease_until <= now` 在相等时已经成立，原先预期跳过的那条断言会失败，输出应为 `sent=1 failed=0`。改回 159 再跑通。

**为什么还要查收件器？** [《Agent 应用的部署架构》“挑战二：工具调用的副作用”](../../../agent-learning/chapter_22_deployment/01_deployment_architecture.md) 提醒我们，重试请求可能重复外部操作。两次空回包留下相同的本地行，却可能对应零份或一份已收消息。复用原文省掉重新生成，无法撤销第一次写入。本例不保证恰好一次送达。实际补发前还应核对接收端记录及其去重能力。

### 谁挤出了 A 的回执？ {#receipt-window}

先看 EvoFlow 飞书入口收到重派消息时查什么。它把账号、消息号、聊天号、正文交给 `is_duplicate`。消息号缓存跨账号戳，还可查询持久入站日志；内容缓存按账号、聊天和归一化正文区分，缓存有时间和数量清理。第二工程在总线内另建一张 SQLite 投递表，便于用一组本地消息观察生成、保存和确认。下面的 500 是第二工程的策略。[飞书入站检查](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/channels/feishu.py#L3968) · [去重键与清理](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/channels/feishu.py#L134)

**先区分查一条与留多少条。** `claim` 按 `(thread_id, event_id)` 查，故 `(local:A, e0)` 和 `(local:B, e0)` 各能生成一次。新事件沿 `publish_inbound → claim → 生成 → save_reply → send → confirm` 前进；原文已提交但发送失败，`release` 留下 `sent_at IS NULL` 的待发行。遇到已确认键，总线从该行取旧文本并返回 `duplicate=True`。旧笔记“调用逻辑”将入站、调度和回发分开；这里按这三处分别数生成、发送尝试和实际落件，再另开只读连接查确认。[旧笔记的渠道调用逻辑](../../../my-agent-flow/10-HTTP网关与渠道/03-渠道适配器与消息总线.md)

**再区分数量与时间。** 每一次 `confirm` 在全表已确认行中按 `sent_at DESC, rowid DESC` 留前 500 个；同一确认时刻，较大的行号排在前面。这里所有早期行都在同一时刻依次创建、确认，所以最早插入的已确认 A 行先出窗。待发 P 虽然更早插入，清理查询只选 `sent_at IS NOT NULL`。新认领的 60 秒租约决定其他处理者何时可接手尚未确认的事件；实验中 P 发送失败后已经释放租约。确认行没有按天设置的到期点。

先在纸上画四列：A 的回执、P 的待发原文、全库确认数、A 重投产生的调用。让 A 先收到 `e0`，B 再收到 `e0…e498`，合计 500 次确认。以下各步共用一库，P 是 A 会话中另一个事件。

| 本步唯一变化 | A/e0 的库中状态 | 全库确认数 | 本步预期 |
|---|---|---:|---|
| 在原时刻重投 A/e0 | 首次回复仍在 | 500 | 返回旧文本，生成、发送、落件各增 0 |
| 时钟前移 365 天，再重投 A/e0 | 同一行、同一确认时刻 | 500 | 三项仍各增 0 |
| 时钟停住，B 再收到 e499 | A/e0 消失，B/e0 仍在 | 500 | B 自己第 500 次确认，全库第 501 次 |
| 再投完全相同的 A/e0 | 新生成文本、新确认时刻 | 500 | 三项各增 1，本地收件器读到新文本 |

每步都核对 P 的键、完整原文和空确认时刻。若一年后 A 就重发，先看是否引入按日期清理；若 B 确认后仍能查到 A，先看确认是否发生、清理是否按会话分组；若 P 丢失，检查删除语句选择了哪些行。这里观察的是同一教学库里的记录及本地收件效果。接入真实渠道时要另查平台重投条件和接收方的去重依据。《Agent 应用的部署架构》“挑战二：工具调用的副作用”解释了为什么请求重试可能重复发送。用它解释这里单独记录落件的理由。[重试与重复发送](../../../agent-learning/chapter_22_deployment/01_deployment_architecture.md)

新建 `my-agent-flow/backend/tests/chapters/test_channel_receipt_window.py`

```python
"""一、文件说明
    09.3 用 A、B 两个会话共用一份临时 SQLite 库，观察同一事件何时会再次送达。
    本文件提供本地生成器、收件器和只读回查。message_bus 分发入站消息，
    delivery_store 保存原文与回执。逐步比较返回值、生成次数、发送尝试、落件和库中记录。

二、覆盖
    test_other_thread_evicts_receipt：全库有 500 条确认时，A 同键重投在原时刻和一年后均跳过。B 的第 500 次确认挤出 A 的旧回执（全库第 501 次）后，A 同键重投重新生成、发送、落件各一次，待发 P 的原文始终保留。

三、运行
    在 my-agent-flow/backend 目录执行
    uv run pytest tests/chapters/test_channel_receipt_window.py -q
"""

import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest
from myagentflow.persistence import db

from app.channels import delivery_store
from app.channels.base import Channel
from app.channels.message_bus import InboundMessage, MessageBus


class LocalInbox(Channel):
    """本地渠道兼作生成替身。分别记录生成结果、发送尝试与实际落件。"""

    name = "local"

    def __init__(self):
        """每一轮实验从空记录开始。离线开关只影响发送到落件这一步。"""
        self.generated = []
        self.attempts = []
        self.received = []
        self.offline = False

    def generate(self, msg):
        """接收真实总线转来的消息；把生成序号写进回复，以便识别复用与重算。"""
        text = f"{msg.thread_id}/{msg.text} 第{len(self.generated) + 1}次生成"
        self.generated.append((msg.thread_id, text))
        return text

    def send(self, thread_id, text):
        """按总线传入的目标和原文登记尝试。离线时在落件前报错，在线时保留一份。"""
        self.attempts.append((thread_id, text))
        if self.offline:
            raise OSError("本地收件器离线")
        self.received.append((thread_id, text))

    def counts(self):
        """按生成、发送尝试、实际落件的顺序读数，供每次重投前后比较。"""
        return len(self.generated), len(self.attempts), len(self.received)


def read_window(path):
    """另开只读连接，以复合键回读原文和确认时刻。键缺失与存在但未确认分开观察。"""
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        rows = conn.execute("SELECT thread_id, event_id, reply, sent_at FROM channel_deliveries")
        return {(thread, event): (reply, sent) for thread, event, reply, sent in rows}


@pytest.fixture
def app_db(tmp_path, monkeypatch):
    """将真实仓储切到本例新库，测试退出时关闭缓存连接，再由 pytest 恢复环境。"""
    path = tmp_path / "receipts.sqlite"
    monkeypatch.setenv("MYAF_DB_PATH", str(path))
    db.reset_db()
    try:
        yield path
    finally:
        db.reset_db()


async def test_other_thread_evicts_receipt(app_db, monkeypatch):
    """给 A/B 同号事件、A 的待发 P 和固定时钟；先验两次跳过，再验跨会话淘汰与新落件。"""
    now = 100
    monkeypatch.setattr(delivery_store, "time", SimpleNamespace(time=lambda: now))
    inbox = LocalInbox()
    bus = MessageBus()
    bus.register(inbox)
    bus.set_handler(inbox.generate)

    async def publish(chat, event):
        """把会话和事件号放入真实入站消息，让总线自行认领、生成或复用、发送并确认。"""
        msg = InboundMessage("local", chat, event, metadata={"event_id": event})
        return await bus.publish_inbound(msg)

    pending_key = ("local:A", "P")
    a_key = ("local:A", "e0")
    b_key = ("local:B", "e0")

    # P 有落库原文、没有确认。它占一个待发位置，用作每次清理后的旁证。
    inbox.offline = True
    with pytest.raises(OSError, match="本地收件器离线"):
        await publish("A", "P")
    inbox.offline = False
    pending = (inbox.generated[0][1], None)
    assert read_window(app_db) == {pending_key: pending}
    assert inbox.counts() == (1, 1, 0)

    first = await publish("A", "e0")
    for i in range(499):
        await publish("B", f"e{i}")
    full = read_window(app_db)
    assert not first.duplicate and full[a_key] == (first.text, now)
    assert full[b_key] == (inbox.generated[2][1], now)
    assert full[pending_key] == pending
    assert sum(sent is not None for _, sent in full.values()) == 500
    assert inbox.received[0] == ("local:A", first.text)
    before = inbox.counts()
    assert before == (501, 501, 500)

    # 先在原时刻重投；再只把仓储时钟向前拨一年，仍无新增调用或落件。
    same_day = await publish("A", "e0")
    assert same_day.duplicate and same_day.text == first.text
    assert inbox.counts() == before and read_window(app_db) == full
    now += 365 * 86400
    next_year = await publish("A", "e0")
    assert next_year.duplicate and next_year.text == first.text
    assert inbox.counts() == before and read_window(app_db) == full

    # 停住时钟，只增加一次 B 的确认。区分全库第 501 次与 B 自己第 500 次。
    crossing = await publish("B", "e499")
    after = read_window(app_db)
    assert a_key not in after
    assert after[b_key] == full[b_key]
    assert after[("local:B", "e499")] == (crossing.text, now)
    assert after.get(pending_key) == pending
    assert sum(sent is not None for _, sent in after.values()) == 500

    before_replay = inbox.counts()
    again = await publish("A", "e0")
    assert not again.duplicate and again.text != first.text
    assert inbox.counts() == tuple(count + 1 for count in before_replay)
    record = ("local:A", again.text)
    assert inbox.generated[-1] == inbox.attempts[-1] == inbox.received[-1] == record
    final = read_window(app_db)
    assert final[a_key] == (again.text, now)
    assert final.get(pending_key) == pending
    assert sum(sent is not None for _, sent in final.values()) == 500
```

### 3.4 对照普通文本与显式工具请求 {#tool-lab}

先完成上面的窗口测试。保留四份原测试，尤其是 `test_default_reply_persists_and_sends`。本节在手写工程单独新建第五份测试。两次都用同样的入站文本、新数据库和空检查点。先预测哪个值会出现在聊天表里，再运行。

| 观察点 | 普通文本 | 明确请求 `echo` |
|---|---|---|
| 模型收到的末条消息 | 一次，`human` | 两次，依次为 `human`、`tool` |
| 注册和公开的名称 | `echo` | `echo` |
| 模型提出的请求 | 无 | `echo-09`，参数为 `{"text": "蓝票"}` |
| 进入 `ToolRegistry.call` / 原函数成功返回 | 0 / 0 | 1 / 1，返回 `蓝票` |
| 第二次输入里的 `ToolMessage` | 无 | `tool_call_id="echo-09"`，内容为 `蓝票` |
| `assistant` 归档与发往 `feishu:room` 的文本 | `echo: 离线验证` | `已核对：蓝票` |

#### 第一步　新建文件，先验证普通文本 {#tool-plain}

从 `exercise` 末尾的 `bus.set_handler(agent_reply)` 往回读。图、注册表、参数校验、原始 `echo` 和 SQLite 都实际运行。`observe_call` 在进入保存下来的原方法前记录参数，`observe_echo` 在原函数返回后才记结果。两层记录都不提供答案。测试替换模型工厂，用本地 `Inbox` 代替远端渠道。`monkeypatch` 在每项结束时自动还原，`finally` 释放数据库和检查点。只打印这组虚构数据。

新建 `my-agent-flow/backend/tests/chapters/test_channel_tool_execution.py`

```python
"""两种模型回复走同一条渠道路径。所有打印值都是本地练习数据。"""
import asyncio
from dataclasses import replace

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from myagentflow.agents.checkpointer import reset_checkpointer
from myagentflow.models import factory
from myagentflow.models.providers.stub import StubChatModel
from myagentflow.persistence import db
from myagentflow.persistence.chat_message_repositories import list_messages
from myagentflow.tools.registry import ToolRegistry

from app.channels.base import Channel
from app.channels.message_bus import InboundMessage, MessageBus
from app.channels.service import ChannelService, agent_reply


def exercise(tmp_path, monkeypatch, *, ask_tool):
    # 每次用新库和空检查点。两组输入相同，只有模型首轮的决定不同。
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    registered, bound, turns, requests = [], [], [], []
    calls, results, receipts, sent = [], [], [], []
    register, call = ToolRegistry.register, ToolRegistry.call

    def observe_register(registry, spec):
        # 保留原来的 schema 和函数。只在原函数确实返回后记录它的结果。
        def observe_echo(**kwargs):
            result = spec.fn(**kwargs)
            results.append(result)
            return result

        register(registry, replace(spec, fn=observe_echo))
        registered.append(spec.name)

    def observe_call(registry, name, args):
        # 进入注册表与成功返回分别计数。参数校验、分派仍走原方法。
        calls.append((name, dict(args)))
        return call(registry, name, args)

    class Model(StubChatModel):
        def bind_tools(self, schemas):
            bound.append([s["function"]["name"] for s in schemas])
            return super().bind_tools(schemas)

        def invoke(self, messages):
            turns.append(messages[-1].type)
            if not ask_tool:
                # 直接运行课程的离线回显。不要手写一个带 echo 前缀的答案。
                answer = super().invoke(messages)
            elif len(turns) == 1:
                assert isinstance(messages[-1], HumanMessage)
                # 请求中的 text 故意不同于入站文本，便于看出谁产生了哪段文字。
                answer = AIMessage(content="", tool_calls=[
                    {"name": "echo", "id": "echo-09", "args": {"text": "蓝票"}}
                ])
            else:
                # 从图送回的实际消息中取值。每个请求都要找得到自己的回执。
                request, receipt = messages[-2:]
                assert isinstance(request, AIMessage)
                assert isinstance(receipt, ToolMessage)
                assert receipt.tool_call_id == request.tool_calls[0]["id"]
                receipts.append((receipt.tool_call_id, receipt.content))
                answer = AIMessage(content=f"已核对：{receipt.content}")
            requests.extend((c["id"], c["name"], c["args"]) for c in answer.tool_calls)
            return answer

    class Inbox(Channel):
        name = "feishu"

        def send(self, thread_id, text):
            # 在 send 入口读库，验证最终回答此时已经归档。
            rows = [(r["role"], r["content"]) for r in list_messages(thread_id)]
            sent.append((thread_id, text, rows))

    monkeypatch.setattr(ToolRegistry, "register", observe_register)
    monkeypatch.setattr(ToolRegistry, "call", observe_call)
    monkeypatch.setattr(factory, "create_chat_model", Model)
    db.reset_db()
    reset_checkpointer()
    try:
        bus = MessageBus()
        bus.register(Inbox())
        bus.set_handler(agent_reply)
        msg = InboundMessage(channel_name="feishu", chat_id="room", text="离线验证")
        reply = asyncio.run(ChannelService(bus).handle(msg))
        print("注册", registered, "绑定", bound, "模型输入末条", turns, "请求", requests)
        print("call 次数", len(calls), "原函数结果", results, "回执", receipts, "发送与归档", sent)
        assert registered == ["echo"]
        # 有的图会在第二轮重新绑定。每次公布的名单都应只有 echo。
        assert bound and all(names == ["echo"] for names in bound)
        expected = "已核对：蓝票" if ask_tool else "echo: 离线验证"
        assert reply == expected
        archive = [("user", msg.text), ("assistant", expected)]
        assert sent == [("feishu:room", expected, archive)]
        assert [(r["role"], r["content"]) for r in list_messages(msg.thread_id)] == archive
        return turns, requests, calls, results, receipts
    finally:
        reset_checkpointer()
        db.reset_db()


def test_channel_plain_text(tmp_path, monkeypatch):
    observed = exercise(tmp_path, monkeypatch, ask_tool=False)
    # 模型收到用户消息后直接结束。没有请求、注册表调用、函数结果或工具回执。
    assert observed == (["human"], [], [], [], [])
```

保存到第一项断言末尾。在 `my-agent-flow/backend` 运行，预期 1 项通过。`registered` 和 `bound` 都有 `echo`，但请求、调用、结果和回执四列都为空。模型沿用 `StubChatModel.invoke`，前缀就在这里生成。

```bash
uv run pytest tests/chapters/test_channel_tool_execution.py::test_channel_plain_text -q -s
```

#### 第二步　追加工具请求，核对调用号 {#tool-request}

保留刚才的全部内容，在同一文件末尾空两行，顶格追加第二个函数。`ask_tool=True` 让模型首轮只提出请求。第二轮必须真的收到 `ToolMessage`，最终文本由它的 `content` 拼出。对照中间结果和最终文本，确认本地收件器只收到一次最终回答。

追加 `my-agent-flow/backend/tests/chapters/test_channel_tool_execution.py`

```python


def test_channel_requests_echo(tmp_path, monkeypatch):
    turns, requests, calls, results, receipts = exercise(tmp_path, monkeypatch, ask_tool=True)
    assert turns == ["human", "tool"]
    assert requests == [("echo-09", "echo", {"text": "蓝票"})]
    # 请求、进入注册表、原函数返回、模型收到结果，各自都只能出现一次。
    assert calls == [("echo", {"text": "蓝票"})]
    assert results == ["蓝票"]
    assert receipts == [("echo-09", "蓝票")]
```

仍在 `my-agent-flow/backend` 运行整个新文件。预期共 2 项通过，第一项已经算在里面。比对输出中的 `echo-09`、`蓝票` 和 `已核对：蓝票`。`send` 入口当场读取一次消息表，返回后再读一次。这样既能检查写入顺序，也能发现多写一条工具结果的问题。

```bash
uv run pytest tests/chapters/test_channel_tool_execution.py -q -s
```

#### 第三步　故意跳过执行，找出哪条断言能识别 {#tool-skip}

只在本章的本地练习副本做。打开 `my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/graph.py`，在 `call_tools` 内临时把唯一的 `return tools.call(name, args)` 换成 `return args["text"]`。重跑上面的两项。这个改动绕过了参数校验和工具执行，仅用于反例，不能留在工程中。

普通文本仍通过。第二项的请求号、`ToolMessage`、最终回答甚至数据库行都可以保持原样，因为 `echo` 原本就原样返回参数。但输出显示 `call 次数 0`、`原函数结果 []`，`assert calls == …` 失败。若调用有记录而原函数结果为空，先查看参数校验与异常分支。**还原原行**，确认两项重新通过，再做章末回归。后续章节会在这里接入执行器。

## 4. 验收 {#acceptance}

确认集成、渠道基础、回包、窗口和工具对照五份测试都已保存，图已还原。在 `my-agent-flow/backend` 运行新定向命令。

```bash
uv run pytest tests/chapters/test_ch09_03_channel_integration.py tests/chapters/test_ch09_03_channels.py tests/chapters/test_channel_receipt_window.py tests/chapters/test_channel_send_receipt.py tests/chapters/test_channel_tool_execution.py -q
```

预期 47 项通过。原定向的 6 项集成、8 项渠道基础、1 项窗口和 30 项回包共 45 项，再加工具对照的 2 项。若只复核原四份文件，运行下面的旧范围。

```bash
uv run pytest tests/chapters/test_ch09_03_channel_integration.py tests/chapters/test_ch09_03_channels.py tests/chapters/test_channel_receipt_window.py tests/chapters/test_channel_send_receipt.py -q
```

窗口练习单独用一条回归串起四个观察点。分别检查三次进程启动时的模型调用次数，以及确认丢失时接收器记录的两次相同投递。

### 4.1 从第二工程基线累建到本章

```bash
uv run pytest -q
```

按当前正文从第二工程基线逐章写到 09.3，预计累计 262 项。09.2 已有 215 项，原四份文件增加 45 项到 260 项，第五份再增加 2 项。基础测试的 8 项和学习卡的 7 项选例都包含在定向 47 项中。完整整合工程另含前六篇、后续章节和跨篇测试。独立工程将部分测试放在不同文件里，按[学习卡](学习卡-09.3.md)核对共同的 30 项。

### 4.2 在成品工程复验工具调用 {#product-tools}

按手头的工程选一条命令。两边都已包含 `tests/chapters/test_channel_tool_execution.py`，各跑 2 项。这两项已经计入[手写路线](#acceptance)的 47 项定向和 262 项累计，无需重复相加。

1. 整合工程。在 `AgentFlowBot/backend` 运行。渠道只登记 `echo`，测试文件与[第一块](#tool-plain)和[第二块](#tool-request)拼接后的内容相同。

```bash
MYAGENTFLOW_CONFIG_PATH="$PWD/../config.offline.yaml" uv run pytest tests/chapters/test_channel_tool_execution.py -q -s
```

2. 独立工程。在 `my-agent-flow/backend` 运行。渠道还登记了文件和命令工具，共八个。测试核对登记数、`echo` 只登记一次，以及每轮绑定名单与登记顺序一致。保留工程自带的断言，手写时仍只登记 `echo`。

```bash
MYAGENTFLOW_CONFIG_PATH="$PWD/config.offline.yaml" uv run pytest tests/chapters/test_channel_tool_execution.py -q -s
```

从两边的 `app/channels/service.py` 看 `agent_reply`。成品图都经 `ToolExecutor.execute` 进入注册表，手写 09.3 的[跳过执行实验](#tool-skip)只适用于当时那张图。对照输出，普通文本执行零次，显式请求只执行一次 `echo`。原函数返回 `蓝票`，同号回执 `echo-09` 交回模型。本地 `send` 收到 `已核对：蓝票`，发送时和返回后都只查到完整的一问一答。

## 5. 完整化与边界

按「最小闭环已通、逐项加厚」的顺序：

1. **加密事件**：飞书后台开启 Encrypt Key 后，事件体是 `{"encrypt": "..."}`；需 AES-CBC 解密后再解析。当前只支持明文回调。
2. **回执保留期**：本章按最近 500 条已确认事件去重。接入外部平台前，还需核对其重投窗口、账号隔离和接收端幂等支持。
3. **异步投递**：路由只负责入队，后台 worker 跑 Agent，`send` 用线程池或 async HTTP；否则慢回答必然触发飞书重推。
4. **富消息**：卡片（`msg_type=interactive`）、分段流式更新、图片/文件上传（`im/v1/images`、`im/v1/files`）。
5. **多租户与渠道管理**：按租户与渠道保存应用凭证、启用状态和会话映射；`ChannelService` 按 `channel_name` 选择实例。
6. **更多平台**：微信（公众号/客服）、企业微信、钉钉、Telegram、Slack 各自实现 `Channel.send` + 入站解析，总线与 Agent 侧零改动。
7. **可靠性**：出站重试与退避、`code` 分类（限流/权限/参数）、失败消息落 `channel_io_log`。

**本章不做**：真实凭证联调、加密事件、卡片/文件、流式分段、多平台、生产多账号隔离、渠道管理后台。

**常见失败定位**：

- `401 verification token 不匹配`：环境里的 `FEISHU_VERIFICATION_TOKEN` 与飞书后台不一致。
- `{"ignored": "non_text"}`：事件不是文本；查 `message_type`。
- `{"ok": false, "error": "agent_failed"}`：生成、存储或渠道异常都可能触发。先读异常类型，再查原文、确认和租约。若是 `FeishuSendUnconfirmed`，还要单独核对收件情况。
- `FeishuApiError: 缺少 FEISHU_APP_ID`：凭证未注入；真实联调前必须设置。
- `FeishuSendRejected` 保留整数状态码。检查请求构造时先在本地验证 `content` 是 `json.dumps` 后的字符串，避免记录完整回包和凭证。

**结论**　本章在本地验证了渠道文本收发、消息归档和两条图路径。普通回显的工具调用为零，显式请求可通过真实注册表执行一次 `echo`。消息已归档、工具已执行、本地发送已确认是三个需要分别取证的结论。

## 审计补充：永久鉴权失败停用渠道 {#audit-permanent-auth}

上游 `app/channels/auth_fail_disable.py::disable_channel_after_permanent_auth_error(channel, detail=...)` 持久设置 `enabled=false`；`app/channels/wecom.py` 的永久鉴权错误分支调用该函数并尽力停止活动连接。输入渠道与失败说明，结果代表是否停用成功；临时错误不应触发永久停用，持久写入失败也不能宣称已成功。仿写 Feishu 只有收发与验证路径，未发现永久鉴权停用机制。本轮不接真实渠道，只核实实现入口。详见[覆盖矩阵 09.3](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。
