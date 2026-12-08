# 第 01.5 章　工具调用循环

[章节目录](../README.md#章节) · [agent_learning · Function Calling 与调用 ID](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_tools/02_function_calling.md)

**知识点**　工具 schema 描述模型可以提出什么请求。应用完成执行后把原调用 ID 带回，模型才能关联观察结果。

**动手观察**　运行 01 篇实验，跟踪 c1 从 Call 到 Result；把注册名换掉观察错误回灌，再比较仿写项目中的 ToolMessage 断言。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 04.4 章建好 `backend/packages/harness/myagentflow/authz/acl.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：模型第一轮要求调 `echo`，第二轮看到 `ToolMessage` 后给最终回答；`model.calls == 2`。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── agents/
    │               └── lead_agent/
    │                   └── graph.py    ← 本章新建/修改
    └── tests/
        └── agents/
            └── test_ch01_05_tool_loop_minimal.py    ← 本章测试
```

## 1. 功能与知识点

### 功能

模型不会自己执行工具，它只发 `tool_calls`；图负责执行并回灌：

1. **模型发工具请求**：`AIMessage(tool_calls=[{name, args, id}])`。
2. **图执行工具**：逐条调到 `ToolExecutor`（有中间件）或 `registry.call`（无中间件）。
3. **结果回灌**：每条结果成为一个 `ToolMessage(content, tool_call_id)`，回到模型。
4. **路由判停**：还有 `tool_calls` 且未超轮次 → 回 `tools`；否则 → `END`。

`max_tool_rounds` 默认 4，按 `ToolMessage` 数量计已用轮次。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 工具结果必须带 call_id | `ToolMessage(tool_call_id=call_id)` | 模型能对上「哪个请求的结果」 |
| 工具失败也要回灌 | 异常转 `ERROR: Type: msg` 字符串 | `test_tool_error_is_fed_back` |
| 轮次上限防死循环 | `used < max_tool_rounds` | 超限后直接 END |
| 批内逐条执行 | 一个 `for` 遍历全部 `tool_calls` | 多个调用各有自己的结果 |
| 执行器是唯一边界 | 有 `tool_executor` 就不再直接 `registry.call` | 审计/策略只在一处生效 |

**最小验收**：模型第一轮要求调 `echo`，第二轮看到 `ToolMessage` 后给最终回答；`model.calls == 2`。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:tools/tools.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/tools.py) → [`h:tools/tool_catalog.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/tool_catalog.py) → [`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021)

先修知识与实验：[agent_learning · Function Calling 与调用 ID](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_tools/02_function_calling.md) · [篇级代码](../../01-%E6%9C%80%E5%B0%8F%E5%8F%AF%E8%BF%90%E8%A1%8C%20Agent/README.md#章节)

**与 EvoFlow 的差异**：

EvoFlow 的工具循环还包含：并行执行、参数 schema 校验、幂等键、结果截断/落盘、审批挂起后恢复。本章只做「顺序执行 + 错误回灌 + 轮次上限」，其余在 03.2/03.4/03.7 展开。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[call_model] --> B{最后一条有 tool_calls?}
    B -- 否 --> C[END]
    B -- 是 --> D{已用 ToolMessage < max?}
    D -- 否 --> C
    D -- 是 --> E[call_tools 逐条执行]
    E --> F[ToolExecutor / registry.call]
    F --> G[ToolMessage 回灌]
    G --> A
```

### 3.1 执行与回灌

my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/graph.py
```python
from typing import Any

from langchain_core.messages import SystemMessage, ToolMessage
from langgraph.graph import END, START, MessagesState, StateGraph

def build_graph(model: Any, checkpointer: Any = None, *, tools: Any = None,
                system_prompt: str = "", max_tool_rounds: int = 4):
    graph = StateGraph(MessagesState)

    def call_model(state: MessagesState):
        messages = list(state["messages"])
        if system_prompt:
            messages = [SystemMessage(content=system_prompt), *messages]
        bound = model.bind_tools(tools.schemas()) if tools is not None else model
        return {"messages": [bound.invoke(messages)]}

    def call_tools(state: MessagesState):
        results = []
        for call in getattr(state["messages"][-1], "tool_calls", None) or []:
            name = str(call.get("name") or "")
            args = call.get("args") or {}
            call_id = str(call.get("id") or "")
            try:
                content = str(tools.call(name, args))
            except Exception as exc:
                content = f"ERROR: {type(exc).__name__}: {exc}"
            results.append(ToolMessage(content=content, tool_call_id=call_id))
        return {"messages": results}

    def route_after_model(state: MessagesState):
        last = state["messages"][-1]
        if not getattr(last, "tool_calls", None):
            return END
        used = sum(isinstance(message, ToolMessage) for message in state["messages"])
        return "tools" if tools is not None and used < max_tool_rounds else END

    graph.add_node("call_model", call_model)
    graph.add_edge(START, "call_model")
    if tools is not None:
        graph.add_node("tools", call_tools)
        graph.add_conditional_edges("call_model", route_after_model, {"tools": "tools", END: END})
        graph.add_edge("tools", "call_model")
    else:
        graph.add_edge("call_model", END)
    return graph.compile(checkpointer=checkpointer)
```

一个工具挂了，不影响同批其它调用；错误本身会作为带原调用 ID 的 `ToolMessage` 回灌。

### 3.2 实现步骤

01.4 已在同一练习项目创建单轮图。本章把上方完整 `build_graph` 实现放入同一 `graph.py`，再加入下面的最小工具对象和测试。工具对象提供 `schemas()` 与 `call(name, args)`。

### 3.3 路由

`route_after_model` 只检查最后一条消息；`ToolMessage` 总数达到 `max_tool_rounds` 就停。不要扫描整段历史里的旧 `tool_calls`，否则后续纯文本轮次也会误走工具节点。

只看「最后一条 AI 消息」有没有工具请求。如果看整个历史，第一轮调过工具后，即使用户问的是纯文本，也会被误判成要继续调工具。

### 3.4 失败点

- 未知工具：`KeyError` 被捕获，回灌 `ERROR: KeyError`；模型下一轮通常会换工具或说明。
- 参数不合法：工具函数自己抛错，同样回灌。
- 模型反复调同一个工具：靠 `max_tool_rounds` 兜底，不靠 prompt 自觉。

继续使用 01.1 初始化、01.3 安装 LangGraph 的练习根目录。保存下方测试文件：

my-agent-flow/backend/tests/agents/test_ch01_05_tool_loop_minimal.py
```python
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from myagentflow.agents.lead_agent.graph import build_graph

def tool_call(call_id="call-1"):
    return {"name": "echo", "args": {"text": "hello"}, "id": call_id, "type": "tool_call"}

class ScriptedModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def bind_tools(self, schemas):
        return self

    def invoke(self, messages):
        self.calls.append(list(messages))
        return self.responses.pop(0)

class EchoTools:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def schemas(self):
        return [{"name": "echo", "description": "Echo text"}]

    def call(self, name, args):
        self.calls.append((name, args))
        if self.fail:
            raise KeyError(name)
        if name != "echo":
            raise KeyError(name)
        return args["text"]

def test_tool_loop_executes_and_feeds_back_call_id():
    model = ScriptedModel([AIMessage(content="", tool_calls=[tool_call()]), AIMessage(content="done")])
    tools = EchoTools()
    graph = build_graph(model, tools=tools)
    result = graph.invoke({"messages": [HumanMessage(content="run echo")]})
    returned = next(message for message in model.calls[1] if isinstance(message, ToolMessage))
    assert returned.content == "hello"
    assert returned.tool_call_id == "call-1"
    assert result["messages"][-1].content == "done"

def test_tool_error_is_fed_back():
    model = ScriptedModel([AIMessage(content="", tool_calls=[tool_call()]), AIMessage(content="handled")])
    graph = build_graph(model, tools=EchoTools(fail=True))
    graph.invoke({"messages": [HumanMessage(content="run echo")]})
    returned = next(message for message in model.calls[1] if isinstance(message, ToolMessage))
    assert returned.content.startswith("ERROR: KeyError:")
    assert returned.tool_call_id == "call-1"

def test_max_tool_rounds_stops_repeated_calls():
    model = ScriptedModel([AIMessage(content="", tool_calls=[tool_call("a")]), AIMessage(content="", tool_calls=[tool_call("b")])])
    tools = EchoTools()
    graph = build_graph(model, tools=tools, max_tool_rounds=1)
    graph.invoke({"messages": [HumanMessage(content="keep calling")]})
    assert len(model.calls) == 2
    assert len(tools.calls) == 1
```

从同一练习根目录运行：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/agents/test_ch01_05_tool_loop_minimal.py -q
```

预期 `3 passed`。工具返回与异常都以原 `tool_call_id` 回灌；达到轮数上限后不再执行第二次调用。

### 3.5 为什么不让节点直接调工具函数

本章为保持练习最小化，由图通过 `tools.call` 调用注册表。实际服务应把这一行替换为统一 `ToolExecutor.execute`，让审批、审计和中间件共用一个边界。

### 3.6 为什么用 `ToolMessage` 而不是拼成一条 user 消息

`ToolMessage` 带 `tool_call_id`，是协议层可对齐的结果；拼成自然语言会丢掉「这是哪个请求的返回值」，模型只能靠猜测。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_tool_loop_executes_and_feeds_back_call_id` | schema 绑定、执行、ToolMessage、最终回答 |
| 失败 | `test_tool_error_is_fed_back` | 未知工具错误回灌，模型仍能收尾 |
| 边界 | `test_max_tool_rounds_stops_repeated_calls` | 达到上限停止，不无限循环 |

### 4.2 运行

从与 01.1 相同的练习根目录运行：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/agents/test_ch01_05_tool_loop_minimal.py -q
```

本章测试代码已完整列在 3 节；预期 `3 passed`。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/agents/test_ch01_05_tool_loop_minimal.py` 不在 my-agent-flow 仓库中（审计登记的是练习目录里的最小测试，正文 §4 已给出代码）。

## 5. 验收

### 5.1 验收

从与 01.1 相同的练习根目录运行：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/agents/test_ch01_05_tool_loop_minimal.py -q
```

预期：`3 passed`。失败时先查：模型替身是否实现 `bind_tools`、`max_tool_rounds` 是否被传成 0（0 表示一次都不执行）、`ToolMessage.tool_call_id` 是否和请求一致。

### 5.2 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/agents/test_ch01_05_tool_loop_minimal.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

1. **参数校验**：现在工具函数自己校验；应在执行器统一按 `input_schema` 校验并返回结构化错误。
2. **并行执行**：同批独立工具可并发，但要处理「一个失败一个成功」的部分成功。
3. **幂等键**：重试同一 `tool_call_id` 不应重复产生副作用。
4. **结果截断/落盘**：长输出应走 `truncate_text_to_token_budget` + `maybe_persist`，不是原样塞回模型。
5. **审批挂起**：ask 类工具应暂停图并等待批准，而不是抛异常结束本轮（03.7 已接最小版，恢复链路未做）。
6. **工具选择质量**：多工具时模型选错，需要 schema 描述与示例优化，属于提示词/评测问题。

每项都要有独立测试；当前只完成顺序循环。

### 6.1 本章不做什么

- 不做并行、不做参数 schema 校验、不做幂等。
- 不做「审批通过后自动恢复」；本轮 ask 直接以错误结束。
- 不限制单个工具的输出长度；截断在 03.2/03.4 的工具层做。
- 不区分「工具调用被拒绝」与「工具执行失败」，两者都是 `ERROR` 文本。

### 6.2 下一章依赖

01.6 的流式层要把 `on_tool_end` 事件透出；如果工具循环在 SSE 里静默执行，用户只能看到长时间无输出。

## 审计补充：历史工具回执配对 {#audit-receipt-pairs}

当前工具循环会保留本轮 `tool_call_id`，但不会修复从历史载入的孤立或错位回执。该历史清理步骤和对应验证见[04.2 恢复前的工具回执配对](../../04-运行状态与持久化/02-Checkpoint 与恢复/README.md#audit-receipt-pairs)。

跨章阅读：[ 04.2 恢复前的工具回执配对 ](../../04-运行状态与持久化/02-Checkpoint 与恢复/README.md#audit-receipt-pairs)。
