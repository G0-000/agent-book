# 01 事件与SSE

| 项 | 值 |
|---|---|
| 代码路径 | `backend/packages/harness/agentflowbot/runtime/events.py` |
| 文件角色 | 事件对象 + SSE 序列化；定义 start / delta / end / error |
| 被谁调用 | `runtime/stream.py`（产出）、`cli/main.py` 的 `run_stream_cli`（打印） |
| 依赖 | 标准库 `json`、`dataclasses` |
| 对应 EvoFlow | `app/gateway/routers/events.py` 的 `StreamingResponse`（SSE 协议在网关层） |
| 本章位置 | 第 1 个文件；先有「事件的形状」，才有「怎么吐」 |

## 1. 它解决什么问题

流式输出的本质不是「更快」，而是**把一次回答拆成多条可传输的消息**。拆出来的东西必须有个形状：

- 给程序看的：一个带 `event` 名和 `data` 的纯数据对象；
- 给网络看的：一段符合 SSE 规范的文本。

两件事分开，从此「产事件」和「发事件」互不依赖：CLI 打印它，以后的 HTTP 入口原样塞进响应体。

## 2. 完整代码

**完整文件，整段覆盖**：`backend/packages/harness/agentflowbot/runtime/events.py`

```python
"""流式事件：把「跑到哪一步了」变成可传输的小对象。

为什么要有事件层，而不是直接 print：
    打印是给人看的，事件是给程序看的。同一个 run_stream() 产出的东西，
    CLI 打印成 SSE 行，01.6 之后接 HTTP 时原样塞进响应体，前端不用懂 Python。
    这就是「输出的形状」和「输出的目的地」分开。

四种事件（这一章只需要这四个，够了）：
    start —— 开始跑。data: {"prompt": ...}
    delta —— 增量文本。data: {"text": "你"}
    end   —— 结束。data: {"text": 全文, "stopped": bool}
    error —— 出错。data: {"message": ...}

与 EvoFlow 的关系：
    EvoFlow 的 SSE 在网关层（`app/gateway/routers/events.py` 的 StreamingResponse），
    内部把 LangGraph 的 `astream` / `astream_events` 输出翻译成前端事件；
    事件名和字段由网关协议决定，harness 只产出原始流。
    本章把「事件对象 + SSE 序列化」放在 runtime 层，是为了让 CLI 和未来的 HTTP 共用一套。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class StreamEvent:
    """一条流式事件。frozen：发出之后不该再被改。"""

    event: str
    """事件名：start / delta / end / error。"""

    data: dict[str, Any] = field(default_factory=dict)
    """负载。必须是 JSON 可序列化的纯数据，不能放消息对象。"""

    def to_sse(self) -> str:
        """序列化成一条 SSE 报文。

        SSE 的格式是死的：`event: <名>` 一行、`data: <json>` 一行、再空一行。
        末尾的双换行不能省——客户端靠它判断「这条事件收完了」。

        `ensure_ascii=False` 是刻意的：中文直接出现在报文里，调试时肉眼可读；
        若用默认的 True，中文会变成 \\uXXXX，日志没法看。
        """
        payload = json.dumps(self.data, ensure_ascii=False)
        return f"event: {self.event}\ndata: {payload}\n\n"

    @classmethod
    def start(cls, prompt: str) -> StreamEvent:
        """开始事件。带上 prompt，方便前端先渲染用户气泡。"""
        return cls("start", {"prompt": prompt})

    @classmethod
    def delta(cls, text: str) -> StreamEvent:
        """增量事件。只放这一块新增的文本，不放累积全文。"""
        return cls("delta", {"text": text})

    @classmethod
    def end(cls, text: str, *, stopped: bool = False) -> StreamEvent:
        """结束事件。带上全文与「是否被中断」，调用方不用自己拼。"""
        return cls("end", {"text": text, "stopped": stopped})

    @classmethod
    def error(cls, message: str) -> StreamEvent:
        """错误事件。只放一句话，不放堆栈。"""
        return cls("error", {"message": message})
```

配套的 `runtime/__init__.py` 是**空文件**（0 字节），只为了让 Python 把 `runtime/` 当成包，不做任何导出。

## 3. 调用关系

```text
run_stream(graph, prompt)
  ├── StreamEvent.start(prompt)  → to_sse() → "event: start\ndata: {...}\n\n"
  ├── StreamEvent.delta(text)    → …
  └── StreamEvent.end(text, stopped=…)

run_stream_cli()
  └── print(event.to_sse(), end="")
```

| 类方法 | 负载 | 谁发 |
|---|---|---|
| `start(prompt)` | `{"prompt": ...}` | `run_stream` 第一条 |
| `delta(text)` | `{"text": ...}` | 每块文本一条 |
| `end(text, stopped=False)` | `{"text": 全文, "stopped": bool}` | 最后一条 |
| `error(message)` | `{"message": ...}` | CLI 捕获异常时 |

## 4. 知识点

### 4.1 `frozen=True` 的意义

事件发出后不该再改（改了会和已经发出去的报文不一致）。`@dataclass(frozen=True)` 让赋值直接抛 `FrozenInstanceError`，比「约定别改」可靠。

### 4.2 为什么 `data` 是 `dict` 而不是消息对象

消息对象（`AIMessage`）里有 metadata、tool_calls、usage，JSON 化会带上大量前端用不到的东西，还可能序列化失败。事件层只放**已经提炼好的纯数据**。

### 4.3 SSE 的三行格式

```text
event: delta
data: {"text": "你"}
<空行>
```

- 末尾的双换行不能省：客户端靠它判断「这条收完」；
- 也不能多：多一个空行等于多发一条空事件。

### 4.4 `ensure_ascii=False` 为什么是刻意的

默认 `True` 会把中文变成 `\u4f60`。调试时 `grep "你"` 搜不到，日志也没法读。关掉之后报文里直接是中文，代价只是文件字节多一点。

### 4.5 `end` 为什么要带 `stopped`

「正常结束」和「被用户中断」在 UI 上表现不同（后者通常要显示「已停止」）。让事件自己带这个位，前端不用猜「delta 少了是不是断了」。

### 4.6 `def start(cls, prompt)` 里的 `cls` 是什么

`cls` 就是**这个类本身**（`StreamEvent`），它是 `@classmethod` 自动传入的第一个参数——和普通方法自动传 `self` 是一回事，只是传的东西从「一个对象」换成了「类」。

```python
@dataclass(frozen=True)
class StreamEvent:
    event: str
    data: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def start(cls, prompt: str) -> StreamEvent:
        # cls == StreamEvent（谁调用就是谁；子类调用就是子类）
        return cls("start", {"prompt": prompt})
```

| 对比 | 普通方法 `def f(self)` | 类方法 `def start(cls)` |
|---|---|---|
| 第一个参数 | `self` = **一个实例**（已经造好的对象） | `cls` = **类本身**（造对象的模板） |
| 怎么调用 | `event.f(...)`，必须先有对象 | `StreamEvent.start(...)`，不用先有对象 |
| 用途 | 读写这个对象自己的数据 | **当工厂**：造一个本类对象并返回 |

所以 `StreamEvent.start("你好")` 等价于 `StreamEvent("start", {"prompt": "你好"})`。写 `start / delta / end / error` 这四个类方法，是为了得到四个「**命名构造器**」：比手写 `kind` 字符串更不容易拼错，字段名也固定，调用方（`run_stream`）一眼能看出自己发的是哪种事件。

为什么写 `cls(...)` 而不是直接写 `StreamEvent(...)`：如果以后有人写 `class MyEvent(StreamEvent)`，那么 `MyEvent.start(...)` 得到的就是 `MyEvent` 对象；写死 `StreamEvent(...)` 的话，子类调用也会拿到父类对象，继承就失效了。

验证：

```bash
cd AgentFlowBot/backend
.venv/bin/python3.12 -c "
from agentflowbot.runtime.events import StreamEvent
e = StreamEvent.start('你好')
print(type(e) is StreamEvent, e.event, e.data)

class MyEvent(StreamEvent): pass
print(type(MyEvent.start('x')) is MyEvent)   # True：cls 跟着调用者走
"
```

期望：`True start {'prompt': '你好'}`，随后一行 `True`。

## 5. 自己动手验证

```bash
cd AgentFlowBot/backend
.venv/bin/python3.12 -c "
from agentflowbot.runtime.events import StreamEvent
print(repr(StreamEvent.delta('你好').to_sse()))
print(StreamEvent.end('完成', stopped=True).to_sse(), end='')
print(StreamEvent.error('出错了').to_sse(), end='')
"
```

期望：`'event: delta\ndata: {"text": "你好"}\n\n'`，随后两条各三行、以空行结尾。

## 6. 常见错误

| 现象 | 原因 | 修法 |
|---|---|---|
| 前端收到「两个事件粘一起」 | 少了结尾空行 | `to_sse` 末尾 `\n\n` |
| 日志里全是 `\uXXXX` | `ensure_ascii` 默认 True | 传 `ensure_ascii=False` |
| `TypeError: Object of type AIMessage is not JSON serializable` | 把消息对象塞进 `data` | 先提炼成 str / int |
| 改了事件对象后已发报文不一致 | 可变 dataclass | `frozen=True` |
