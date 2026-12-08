# 第 01.6 章　流式输出、重试与中断

[章节目录](../README.md#章节) · [agent_learning · SSE、结束、取消](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/04_streaming_concurrency.md)

**知识点**　流式传输把一轮响应拆成有边界的事件。本章在01.4图上实现事件转换、事件边界取消检查、最终回调和终态回调；真实HTTP路由与客户端断线重连仍由后续章节负责。

**动手观察**　跑流式用例并画出 delta、done 及错误；想一想客户端从同一游标重连时应该在哪一层跳过已显示事件。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 05.5 章建好 `backend/packages/harness/myagentflow/authz/jwt.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── runtime/
    │               ├── events.py    ← 本章新建/修改
    │               └── streaming.py    ← 本章新建/修改
    └── tests/
        └── runtime/
            └── test_ch01_06_events.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

### 功能

目标体验是一轮聊天「先出字、可中断、有终态」。本章练习实现图事件到SSE的转换、取消和收尾回调；HTTP路由、数据库 run registry 和客户端重连仍需后续集成：

1. **流式**：`graph.astream_events(version="v2")` → `on_chat_model_stream` 转 `token` 事件，`on_tool_end` 转 `tool` 事件。
2. **收敛**：成功发 `done`，异常发 `error`，取消发 `cancelled`；每个事件带递增 `seq`。
3. **中断**：`/api/chat/cancel` 给活跃 run 打取消标记；流每处理一个图事件前检查一次。
4. **重试**：provider 层 `max_retries`（`ChatOpenAI` 构造参数），流层不做重试。
5. **终态**：`RunRegistry` 把 run 从 `running` 落到 `finished/error/cancelled`。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 流要可排序 | 每帧 `id: seq` + JSON 里的 `seq` | 前端可按 seq 去重 |
| 事件类型固定 | token/tool/done/error/cancelled | `stream_graph` 按图事件调用 `EventStream.emit` |
| 取消是信号不是强杀 | 回调只标记取消，生成器在下一事件边界收尾 | 取消集成用例 |
| 取消检查在事件边界 | 每处理一个 raw 事件前查一次 | 取消集成用例 |
| 取消过的 run 不许报成功 | 终态回调收到 `cancelled`，不发 `done` | 取消集成用例 |
| 落库失败不报成功 | `on_final` 失败时发 `error` 并落 `error` 终态 | final callback 失败用例 |

**本章验收**：图产出的最终回答可转为 `done` SSE；取消和最终回调失败分别转 `cancelled`、`error`，且不会错误发成功事件。run registry 的数据库持久化仍不在当前练习中。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`g:routers/langgraph_proxy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/langgraph_proxy.py) → [`g:agui_stream_encode.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/agui_stream_encode.py) → [`h:cancellation/task_cancellation.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/cancellation/task_cancellation.py)

先修知识与实验：[agent_learning · SSE、结束、取消](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/04_streaming_concurrency.md) · [篇级代码](../../01-%E6%9C%80%E5%B0%8F%E5%8F%AF%E8%BF%90%E8%A1%8C%20Agent/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[POST /api/chat] --> B[RunRegistry.start]
    B --> C[stream_graph]
    C --> D[astream_events v2]
    D --> E{取消标志?}
    E -- 是 --> F[emit cancelled + on_cancel]
    E -- 否 --> G{事件类型}
    G -- on_chat_model_stream --> H[emit token]
    G -- on_tool_end --> I[emit tool]
    H --> D
    I --> D
    D --> J[结束: on_final + emit done]
    D --> K[异常: on_error + emit error]
```

### 3.1 事件序列化

在01.1创建的练习根目录中，先运行 `mkdir -p backend/packages/harness/myagentflow/runtime backend/tests/runtime`，再把下方完整模块保存为 `backend/packages/harness/myagentflow/runtime/events.py`。它维护单调递增序号，并同时写入 SSE 的 `id` 和 JSON 的 `seq`。

my-agent-flow/backend/packages/harness/myagentflow/runtime/events.py
```python
# 文件：myagentflow/runtime/events.py
# 作用：定义流式输出的两条基础件 —— 单个事件 StreamEvent，和给它编号的 EventStream。
# SSE（Server-Sent Events）帧格式固定为四行：
#   id: 序号 / event: 类型 / data: JSON / 空行
# 浏览器按空行切帧，按 event 分发，按 id 续传（断线后从最后一个 id 继续）。
from dataclasses import dataclass, field
import json
from typing import Any

@dataclass(frozen=True)
class StreamEvent:
    """一条流式事件。frozen=True 保证发出后不会被改。"""
    seq: int                                     # 本连接内的递增序号，从 1 开始
    type: str                                    # 事件类型：token / tool / done / cancelled / error
    data: dict[str, Any] = field(default_factory=dict)   # 事件附带的数据

    def to_sse(self) -> str:
        """序列化成一帧 SSE 文本。ensure_ascii=False 让中文原样输出。"""
        payload = json.dumps({**self.data, "seq": self.seq}, ensure_ascii=False)  # seq 也放进 data，方便客户端校验
        return f"id: {self.seq}\nevent: {self.type}\ndata: {payload}\n\n"

class EventStream:
    """为一个连接分配事件序号：每 emit 一次 +1，保证客户端收到的 seq 单调递增。"""

    def __init__(self) -> None:
        self._seq = 0

    def emit(self, event_type: str, **data: Any) -> StreamEvent:
        self._seq += 1
        return StreamEvent(self._seq, event_type, data)
```

`id` 与 payload 里的 `seq` 必须一致：浏览器重连用 `id`，前端解析用 `seq`。

### 3.2 取消的两段式

在同一项目新增完整 `streaming.py`。生成器每处理一个图事件前检查 `should_cancel`；取消回调负责标记 run，生成器发 `cancelled` 并返回，不强杀模型或工具线程。

my-agent-flow/backend/packages/harness/myagentflow/runtime/streaming.py
```python
# 文件：myagentflow/runtime/streaming.py
# 作用：把 LangGraph 的 astream_events 翻译成 SSE 帧：token 增量、工具结束、最终答案、取消、异常。
# 设计要点：
#   - 异步生成器：调用方 async for 一帧一帧拿，不用先攒完。
#   - 回调分离：on_final（持久化最终文本）/ on_terminal（写终态）/ on_error 由调用方决定做什么，
#     本函数只保证「每种结局恰好触发一次」。
#   - 取消只在事件边界检查（每个事件到来前查一次 should_cancel），不强行打断模型内部。
from collections.abc import Callable, Mapping
from typing import Any

from myagentflow.runtime.events import EventStream

def _text(value: Any) -> str:
    """把消息/分块的 content 统一转成纯文本。

    content 可能是：str（普通文本）、list（多段 [{"type":"text","text":...}]）、或其他对象。
    """
    value = getattr(value, "content", value)      # 传进来的是 Message 就取 .content
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        # 只认带 text 字段的映射段，图片/工具段跳过
        return "".join(str(part.get("text", "")) for part in value if isinstance(part, Mapping))
    return ""

async def stream_graph(
    graph, inputs: dict[str, Any], *, config=None,
    should_cancel: Callable[[], bool] | None = None,     # 返回 True 表示用户要求取消
    on_cancel: Callable[[], None] | None = None,         # 取消时的回调（例如标记任务）
    on_final: Callable[[str], None] | None = None,       # 拿到最终文本时的回调（例如入库）
    on_error: Callable[[Exception], None] | None = None, # 出错时的回调
    on_terminal: Callable[[str], None] | None = None,    # 任何终态（finished/cancelled/error）都会调一次
):
    """异步生成器：逐帧 yield SSE 文本。"""
    stream = EventStream()
    text_parts: list[str] = []                  # 攒 token 增量，用于拼最终答案

    def finish(status: str) -> None:
        """统一写终态，保证只写一次。"""
        if on_terminal is not None:
            on_terminal(status)

    try:
        # version="v2"：LangChain 的事件流协议版本，字段为 event / data
        async for raw in graph.astream_events(inputs, config=config, version="v2"):
            # 取消检查放在每个事件前：不打断模型，但保证最多晚一个事件就停
            if should_cancel is not None and should_cancel():
                if on_cancel is not None:
                    on_cancel()
                finish("cancelled")
                yield stream.emit("cancelled").to_sse()
                return

            event_name = raw.get("event")
            data = raw.get("data") or {}
            if event_name == "on_chat_model_stream":
                # 模型增量 token：有文本才发，空块跳过
                text = _text(data.get("chunk"))
                if text:
                    text_parts.append(text)
                    yield stream.emit("token", text=text).to_sse()
            elif event_name == "on_tool_end":
                # 一个工具调用结束：把输出作为 tool 事件发给前端展示
                yield stream.emit("tool", text=_text(data.get("output"))).to_sse()
            elif event_name == "on_chain_end":
                # 图结束：output.messages 是完整历史，取最后一条 ai 消息作为权威最终答案
                output = data.get("output")
                messages = output.get("messages") if isinstance(output, Mapping) else None
                if messages:
                    final = next((message for message in reversed(messages)
                                  if getattr(message, "type", "") == "ai"), None)
                    if final is not None:
                        # 用图状态的最终消息覆盖 token 拼接结果（更可靠，例如模型没有流式输出时）
                        text_parts = [_text(final)]

        final_text = "".join(text_parts)
        # 流结束前再查一次取消：避免「用户已取消但仍报完成」
        if should_cancel is not None and should_cancel():
            if on_cancel is not None:
                on_cancel()
            finish("cancelled")
            yield stream.emit("cancelled").to_sse()
            return
        if on_final is not None:
            on_final(final_text)                 # 例如：把最终回答写入消息表
        finish("finished")
        yield stream.emit("done", text=final_text).to_sse()
    except Exception as exc:
        # 任何异常（包括 on_final 抛出的）都转成 error 帧，不让连接无声断掉
        if on_error is not None:
            on_error(exc)
        finish("error")
        yield stream.emit("error", message=f"{type(exc).__name__}: {exc}").to_sse()
```

`on_terminal` 是持久化层的接点；本练习用列表验证状态值。真实 HTTP `/chat/cancel` 路由只需设置取消标志，再由流生成器在下一个事件边界收尾。

### 3.3 终态保护

路由层应保证同一个 run 的取消标志在 `on_terminal("finished")` 前仍可读；若取消和正常结束同时发生，事件边界上的取消检查优先发 `cancelled`，不可再发 `done`。数据库 run registry 和状态冲突锁属于后续服务层。

## 4. 内嵌测试

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/runtime/test_ch01_06_events.py` 不在 my-agent-flow 仓库中（审计登记的是练习目录里的最小测试，正文 §4 已给出代码）。

## 5. 验收

把下方测试保存为 `backend/tests/runtime/test_ch01_06_events.py`：

my-agent-flow/backend/tests/runtime/test_ch01_06_events.py
```python
# 文件：backend/tests/runtime/test_ch01_06_events.py
# 验证点：SSE 帧格式与 seq；图正常结束发 done 并触发 on_final/on_terminal；
#         事件边界取消发 cancelled 而不是 done；on_final 抛错发 error 而不是 done。
import json
import asyncio

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from myagentflow.agents.lead_agent.graph import build_graph
from myagentflow.runtime.events import EventStream
from myagentflow.runtime.streaming import stream_graph

def test_sse_id_matches_payload_sequence():
    event = EventStream().emit("token", text="你好")
    frame = event.to_sse()
    # 帧头三行顺序固定：id / event / data
    assert frame.startswith("id: 1\nevent: token\ndata: ")
    payload = json.loads(frame.split("data: ", 1)[1])
    assert payload == {"text": "你好", "seq": 1}     # data 里也带 seq，与 id 一致

def test_sequence_increases_for_each_event():
    stream = EventStream()
    first = stream.emit("token", text="a")
    second = stream.emit("done")
    assert (first.seq, second.seq) == (1, 2)         # 同一连接内严格递增

def frames_of_type(frames):
    """从 SSE 帧里取出第二行 event: 后面的类型名。"""
    return [frame.split("\n", 2)[1].removeprefix("event: ") for frame in frames]

class EchoModel:
    def invoke(self, messages):
        return AIMessage(content="echo: " + messages[-1].content)

def test_graph_final_answer_becomes_done_and_terminal():
    graph = build_graph(EchoModel())
    terminal = []
    saved = []
    frames = asyncio.run(_collect(stream_graph(
        graph, {"messages": [HumanMessage(content="你好")]},
        on_final=saved.append, on_terminal=terminal.append,
    )))
    # EchoModel 不支持流式 → 没有 token 帧，只有 done
    assert frames_of_type(frames) == ["done"]
    assert saved == ["echo: 你好"]          # on_final 收到最终文本
    assert terminal == ["finished"]         # 终态恰好一次

async def _collect(stream):
    return [frame async for frame in stream]

def test_cancel_at_event_boundary_does_not_report_done():
    class FakeGraph:
        # 假图：只吐两个 token 事件，不调真实模型
        async def astream_events(self, *args, **kwargs):
            yield {"event": "on_chat_model_stream", "data": {"chunk": AIMessageChunk(content="a")}}
            yield {"event": "on_chat_model_stream", "data": {"chunk": AIMessageChunk(content="b")}}

    checks = iter([False, True])            # 第 1 个事件前不取消，第 2 个事件前取消
    terminal = []
    cancelled = []
    frames = asyncio.run(_collect(stream_graph(
        FakeGraph(), {}, should_cancel=lambda: next(checks),
        on_cancel=lambda: cancelled.append(True), on_terminal=terminal.append,
    )))
    assert frames_of_type(frames) == ["token", "cancelled"]   # 第 2 个 token 没发出，直接 cancelled
    assert cancelled == [True]
    assert terminal == ["cancelled"]       # 终态是 cancelled，不是 finished

def test_final_callback_failure_emits_error_not_done():
    class EmptyGraph:
        async def astream_events(self, *args, **kwargs):
            if False:                      # 让函数成为空异步生成器
                yield {}

    terminal = []

    def fail(_text):
        raise OSError("save failed")       # 模拟入库失败

    frames = asyncio.run(_collect(stream_graph(
        EmptyGraph(), {}, on_final=fail, on_terminal=terminal.append,
    )))
    assert frames_of_type(frames) == ["error"]   # 没有发 done
    assert terminal == ["error"]
```

在练习根目录运行：

```bash
mkdir -p backend/packages/harness/myagentflow/runtime backend/tests/runtime
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/runtime/test_ch01_06_events.py -q
```

预期 `5 passed`。除事件序号外，测试还从01.4真实图读取最终回答并检查 `done` 与 `finished`；另验证事件边界取消只产生 `cancelled`，以及最终保存回调失败只产生 `error`。

### 5.1 为什么在流层做取消检查

图内部没有「用户点了停止」这个输入；把检查放在流的循环里，是唯一不侵入图节点的位置。代价是取消延迟取决于下一个事件到达时间。

### 5.2 `on_final` 失败不等于回答成功

`stream_graph()` 将 `on_final(final_text)` 放在 `done` 之前；回调抛错会进入统一错误分支，发 `error` 并记录 `error` 终态。测试用故意失败的保存回调确认不会误报成功。

### 5.3 上游对照

当前练习已覆盖图事件到最终 SSE、事件边界取消和终态回调。断线重连（`Last-Event-ID` 续传）、事件缓冲、背压、心跳与真实 HTTP 路由仍未实现。

### 5.4 验收

按第3节命令运行，预期 `5 passed`。其中图成功收尾使用01.4正文中的离线模型；取消由可控异步事件源模拟。真实模型供应商、HTTP路由和数据库仍未集成。

### 5.5 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/runtime/test_ch01_06_events.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

1. **断线续传**：事件缓冲 + `Last-Event-ID` 重放；现在重连只能从头再跑。
2. **心跳**：长工具调用期间发 `ping`，避免网关判定空闲超时。
3. **背压**：前端慢时不能无限攒事件；需要缓冲上限与降级（只发 done + 全文）。
4. **流层重试**：provider 重试之外，模型中途断流是否需要「续写式重试」要单独设计。
5. **取消即时性**：现在下一个事件才生效；工具执行中要能中断，需要工具层配合（03.4）。
6. **错误分级**：`error` 事件只有 message，前端无法区分「模型失败」「落库失败」「工具失败」。

每项都要有独立测试；当前正文测试覆盖事件格式、图成功收尾、取消边界和回调失败，不覆盖 HTTP 与持久化服务。

本章从空目录复用01.4图并验证事件对象、成功收尾、事件边界取消和保存失败；不运行仓库内端到端测试。HTTP路由、数据库 run registry 与跨请求取消标志仍由服务层补齐。

### 6.1 本章不做什么

- 不做断线续传、心跳、背压。
- 不做流层重试；重试只发生在 provider 的 HTTP 客户端。
- 不做工具执行中的强制中断。
- 不做事件持久化；刷新页面看不到历史流。

### 6.2 下一章依赖

第 02 篇要在「每轮模型调用前」做上下文裁剪；它必须发生在 `on_chat_model_stream` 之前，否则流里看到的是被裁剪后的历史，而 token 统计已经错过。
