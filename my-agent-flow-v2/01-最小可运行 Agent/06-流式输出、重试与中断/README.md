# 第 01.6 章　流式输出、重试与中断

[章节目录](../README.md#章节) · [agent_learning · SSE、结束、取消](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/04_streaming_concurrency.md)

**知识点**　流式传输把一轮响应拆成有边界的事件。本章先在01.1练习项目中实现可排序的SSE事件与测试；服务端图事件转换、取消和终态仍按后续小节理解，不把未提供的整套网关代码当作本章已实现。

**动手观察**　跑流式用例并画出 delta、done 及错误；想一想客户端从同一游标重连时应该在哪一层跳过已显示事件。


## 1. 功能与知识点

### 功能

目标体验是一轮聊天「先出字、可中断、有终态」。本章空目录练习目前只实现事件对象和 SSE 序列化；下列其他行为是接入设计，尚未由本章代码实现：

1. **流式**：`graph.astream_events(version="v2")` → `on_chat_model_stream` 转 `token` 事件，`on_tool_end` 转 `tool` 事件。
2. **收敛**：成功发 `done`，异常发 `error`，取消发 `cancelled`；每个事件带递增 `seq`。
3. **中断**：`/api/chat/cancel` 给活跃 run 打取消标记；流每处理一个图事件前检查一次。
4. **重试**：provider 层 `max_retries`（`ChatOpenAI` 构造参数），流层不做重试。
5. **终态**：`RunRegistry` 把 run 从 `running` 落到 `finished/error/cancelled`。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 流要可排序 | 每帧 `id: seq` + JSON 里的 `seq` | 前端可按 seq 去重 |
| 事件类型固定 | token/tool/done/error/cancelled | 网关按流阶段调用 `EventStream.emit` |
| 取消是信号不是强杀 | `cancel()` 只 set 标志，收尾由执行方做 | 集成设计；本节不含可运行实现 |
| 取消检查在事件边界 | 每处理一个 raw 事件前查一次 | 集成设计；本节不含可运行实现 |
| 取消过的 run 不许报成功 | `finish(status="finished")` 应自动改 `cancelled` | 设计要求，练习未实现 |
| 客户端断开也要终态 | 生成器 `finally` 里 `finish(cancelled)` | `chat.py` 的 `gen()` |

**本章验收**：事件序号递增，SSE 的 `id` 与 JSON `seq` 一致。假模型流、取消和 run 终态不在当前练习中实现或验收。

## 2. 最小调用链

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

### 2.1 事件序列化 {#implementation}

在01.1创建的练习根目录中，先运行 `mkdir -p backend/packages/harness/myagentflow/runtime backend/tests/runtime`，再把下方完整模块保存为 `backend/packages/harness/myagentflow/runtime/events.py`。它维护单调递增序号，并同时写入 SSE 的 `id` 和 JSON 的 `seq`。

my-agent-flow/backend/packages/harness/myagentflow/runtime/events.py
```python
from dataclasses import dataclass, field
import json
from typing import Any


@dataclass(frozen=True)
class StreamEvent:
    seq: int
    type: str
    data: dict[str, Any] = field(default_factory=dict)

    def to_sse(self) -> str:
        payload = json.dumps({**self.data, "seq": self.seq}, ensure_ascii=False)
        return f"id: {self.seq}\nevent: {self.type}\ndata: {payload}\n\n"


class EventStream:
    def __init__(self) -> None:
        self._seq = 0

    def emit(self, event_type: str, **data: Any) -> StreamEvent:
        self._seq += 1
        return StreamEvent(self._seq, event_type, data)
```

`id` 与 payload 里的 `seq` 必须一致：浏览器重连用 `id`，前端解析用 `seq`。

### 2.2 取消的两段式

my-agent-flow/backend/packages/harness/myagentflow/runtime/streaming.py
```python
if should_cancel is not None and should_cancel():
    if on_cancel is not None:
        on_cancel()
    yield stream.emit("cancelled").to_sse()
    return
```

这段是接入既有 `stream_graph` 时的关键判断，不是本节独立练习中的完整模块。第一段是「发信号」（路由层 `/chat/cancel`）；第二段是「执行方看到信号后收尾」。没有强杀线程，避免把 SQLite 连接直接掐断。

### 2.3 终态保护

my-agent-flow/backend/packages/harness/myagentflow/session_execution/lifecycle.py
```python
if rec.cancelled.is_set() and status == "finished":
    status = "cancelled"
```

这是 `RunRegistry.finish` 应执行的状态保护，需与取消登记和流生成器一起集成；本节的独立练习只验证事件对象，不声称实现了该注册表。取消和正常结束可能同时发生；只要取消标记在，最终状态必须是 `cancelled`，不能因为生成器跑完了就报成功。

## 3. 验证事件顺序与SSE格式

把下方测试保存为 `backend/tests/runtime/test_ch01_06_events.py`：

my-agent-flow/backend/tests/runtime/test_ch01_06_events.py
```python
import json

from myagentflow.runtime.events import EventStream


def test_sse_id_matches_payload_sequence():
    event = EventStream().emit("token", text="你好")
    frame = event.to_sse()
    assert frame.startswith("id: 1\nevent: token\ndata: ")
    payload = json.loads(frame.split("data: ", 1)[1])
    assert payload == {"text": "你好", "seq": 1}


def test_sequence_increases_for_each_event():
    stream = EventStream()
    first = stream.emit("token", text="a")
    second = stream.emit("done")
    assert (first.seq, second.seq) == (1, 2)
```

在练习根目录运行：

```bash
mkdir -p backend/packages/harness/myagentflow/runtime backend/tests/runtime
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/runtime/test_ch01_06_events.py -q
```

预期 `2 passed`。这两个断言验证本章提供的可运行核心；网关落库、断线重连和取消流程要在具备对应运行服务后再集成测试，本练习没有实现它们。

### 3.1 为什么在流层做取消检查

图内部没有「用户点了停止」这个输入；把检查放在流的循环里，是唯一不侵入图节点的位置。代价是取消延迟取决于下一个事件到达时间。

### 3.2 `on_final` 失败不等于回答成功

my-agent-flow/backend/packages/harness/myagentflow/runtime/streaming.py
```python
try:
    on_final(final_text)
except Exception as exc:
    on_error(str(exc))
    yield stream.emit("error", message=f"final callback failed: {exc}").to_sse()
    return
```

落库失败时不能发 `done`：用户会以为回答已保存，实际没有。宁可报错，也不静默成功。

### 3.3 上游对照

当前练习只做事件对象与 SSE 序列化。断线重连（`Last-Event-ID` 续传）、事件缓冲、背压、模型流、取消和心跳均未实现。

## 4. 本章实现边界

本章从空目录验证事件对象及序号，不运行仓库内端到端测试。取消检查、落库收尾和HTTP路由属于上方调用链设计说明；它们需要前文的图、持久化和Gateway实现，当前练习未提供这些完整文件。

## 5. 完整化

1. **断线续传**：事件缓冲 + `Last-Event-ID` 重放；现在重连只能从头再跑。
2. **心跳**：长工具调用期间发 `ping`，避免网关判定空闲超时。
3. **背压**：前端慢时不能无限攒事件；需要缓冲上限与降级（只发 done + 全文）。
4. **流层重试**：provider 重试之外，模型中途断流是否需要「续写式重试」要单独设计。
5. **取消即时性**：现在下一个事件才生效；工具执行中要能中断，需要工具层配合（03.4）。
6. **错误分级**：`error` 事件只有 message，前端无法区分「模型失败」「落库失败」「工具失败」。

每项都要有独立测试；当前只完成事件格式与序号测试。

## 6. 边界与验收

### 本章不做什么

- 不做断线续传、心跳、背压。
- 不做流层重试；重试只发生在 provider 的 HTTP 客户端。
- 不做工具执行中的强制中断。
- 不做事件持久化；刷新页面看不到历史流。

### 验收

按第3节命令运行，预期 `2 passed`。本结果只覆盖事件格式与序号，不表示取消、落库或真实模型流已通过集成测试。

### 下一章依赖

第 02 篇要在「每轮模型调用前」做上下文裁剪；它必须发生在 `on_chat_model_stream` 之前，否则流里看到的是被裁剪后的历史，而 token 统计已经错过。
