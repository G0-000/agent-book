# 第 02.3 章　压缩、自动续写与再注入

[章节目录](../README.md#章节) · [agent_learning · 压缩与再注入](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_context_engineering/03_long_horizon.md)

**知识点**　历史摘要是下一轮的输入材料，需要保留任务目标、约束和待办，并把它与当前请求组合起来。

**动手观察**　运行正文用例，记录截断原因、追加调用次数、第二次调用携带的上下文和最终拼接文本。

## 0. 前置与目录结构

**前置**：沿用02.1预算接口与02.2短期策略；本章把策略接入适配器和图，并在本页实现续写状态。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；“本章新建/修改”为本页步骤，“本章正文测试”为可保存测试，其余为前文依赖）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       ├── evoflow/
    │       │   └── agents/
    │       │       ├── middlewares/
    │       │       │   └── context_compaction_middleware.py ← 前文已建/本章复用
    │       │       ├── compaction_trigger.py ← 前文已建/本章复用
    │       │       └── context_compaction_core.py ← 前文已建/本章复用
    │       └── myagentflow/
    │           └── context/
    │               └── continuation.py ← 前文已建/本章复用
    └── tests/
        └── context/
            └── test_ch02_03_continuation_minimal.py ← 本章正文测试
```

## 1. 功能与知识点

### 功能

目标系统要解决长回答和高水位历史的两个断点：

1. **压缩**：历史超过压缩阈值时，把旧轮压成一条摘要 `SystemMessage`，再把最近轮拼回去。
2. **自动续写**：模型因 `finish_reason=length / max_tokens` 截断时，带“从截断处继续”的提示再调一次模型，把两段回答拼成一条。
3. **再注入**：摘要和续写结果都在下一轮模型调用前重新进入消息列表，不依赖模型“自己记得”。

目标入口是 `/api/chat` → `build_graph.call_model`。02.2提供 `prepare_context()`；本章把它与有限续写包进模型适配器，再传给01.4的图。摘要只在当轮消息中，不写回检查点。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 压缩的边界是“旧轮”，不是当前轮 | 02.2按轮分组，摘要函数只接收被移出的旧轮 | 02.2的摘要策略用例 |
| 摘要必须标记为参考 | 02.2用 `SUMMARY_MARKER` 包成临时 `SystemMessage` | 02.2的摘要策略用例 |
| 截断要看协议字段，不猜内容 | `needs_continuation()` 只认 `finish_reason/stop_reason` | `stop` 不续写，`length` 续写 |
| 续写不能重复前文 | 提示词明确“从截断处继续，不要重复” | 第二次调用最后一条是 `CONTINUATION_PROMPT` |
| 续写有上限 | `max_continuations` 限制循环次数 | 达到上限就停，不无限调用 |
| 工具调用优先于续写 | 有 `tool_calls` 时不续写，交给工具循环 | `needs_continuation()` 对 tool_calls 返回 False |

**本章验收**：假模型连续截断两次时第二次输入仍含原问题和此前完整回答；完成的回答进入图状态，下一轮同 thread 能收到这条回答。摘要选择和失败回退由02.2提供，本章测试通过图调用检查最终回答写回 thread。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:agents/compaction_trigger.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/compaction_trigger.py) → [`h:agents/context_compaction_core.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/context_compaction_core.py) → [`h:agents/middlewares/context_compaction_middleware.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/middlewares/context_compaction_middleware.py)

先修知识与实验：[agent_learning · 压缩与再注入](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_context_engineering/03_long_horizon.md) · [篇级代码](../../02-%E4%B8%8A%E4%B8%8B%E6%96%87%E4%B8%8E%E7%9F%AD%E6%9C%9F%E8%AE%B0%E5%BF%86/README.md#章节)

**与 EvoFlow 的差异**：

本章接入02.2的阈值判断、旧轮摘要回调、最近轮回填和01.4图调用。摘要只用于当前模型请求，不写入历史；工具结果分级裁剪、摘要失败冷却、压缩事件和人工编辑摘要仍未实现。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[checkpointer 历史] --> B[ContextManager.prepare]
    B --> C{超过压缩阈值?}
    C -- 是 --> D[摘要旧轮 → SystemMessage]
    C -- 否 --> E[滑窗/full]
    D --> F[拼临时 system prompt]
    E --> F
    F --> G[model.invoke]
    G --> H{finish_reason=length?}
    H -- 是且无 tool_calls --> I[追加 CONTINUATION_PROMPT 再调模型]
    I --> J[拼接 content]
    J --> H
    H -- 否 --> K[返回 AIMessage]
    K --> L[下一轮重新 prepare / 再注入]
```

### 3.1 压缩与回填

- 触发：`tokens >= compact_threshold(context_length)`。
- 保留：从最新轮往回装，直到不超过 `refill_target(threshold)`。
- 压缩：02.2的 `prepare_context()` 将旧轮传给 `summarize` 回调；回调异常或摘要超预算时退回滑窗。
- 回注：`prepare_context()` 返回带 `SUMMARY_MARKER` 的临时 `SystemMessage`，放在最近轮之前；`ContextAwareModel` 不把裁剪或摘要后的列表写进 checkpointer。
- 实际摘要服务（如何调用真实模型、摘要质量怎么评估）仍需由调用方提供；本章的集成用替身函数，避免调用在线服务。

### 3.2 续写判定

`needs_continuation()` 只认 provider 的 `finish_reason` 或 `stop_reason`；不用回答长度猜测截断，因为短回答也可能是正常结论。

### 3.3 本章实现步骤

在 02.2 建立的同一练习根目录中，把下方代码保存为 `context/continuation.py`。它只对没有工具调用且结束原因属于长度截断的回答续写，并限制追加调用次数。

my-agent-flow/backend/packages/harness/myagentflow/context/continuation.py

```python
# 文件：myagentflow/context/continuation.py
# 作用：模型输出被 max_tokens 截断时，自动发「继续」提示把剩余内容补齐，并把多段拼成一条 AIMessage。
# 判断依据是 response_metadata 里的 finish_reason（OpenAI 叫 length，Anthropic 叫 max_tokens）。
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

CONTINUATION_PROMPT = "从截断处继续，不要重复已经给出的内容。"

def needs_continuation(message: BaseMessage) -> bool:
    """模型因长度截断时，需要自动续写；有 tool_calls 时交给工具循环。"""
    if getattr(message, "tool_calls", None):
        return False                                   # 要调工具 ≠ 被截断，交给 01.5 的工具循环
    meta = getattr(message, "response_metadata", None) or {}
    # 不同供应商字段名不同：finish_reason（OpenAI）/ stop_reason（Anthropic），都兼容
    finish = str(meta.get("finish_reason") or meta.get("stop_reason") or "").lower()
    return finish in {"length", "max_tokens", "max_output_tokens"}

def continue_truncated_answer(model, messages: list[BaseMessage], first: AIMessage, *, max_continuations: int = 2) -> AIMessage:
    """对被截断的 first 最多续写 max_continuations 次，返回拼接后的一条 AIMessage。

    每次续写时，发给模型的上下文 = 原消息 + 已生成的全部内容 + 一条「继续」提示，
    这样模型能看到自己已经写过什么，避免重复。
    """
    if getattr(first, "tool_calls", None):
        return first                                   # 工具调用不续写，原样返回
    parts = [str(first.content or "")]                 # 攒已生成文本
    current = first
    conversation = [*messages, first]                  # 续写用的对话（与原消息分开，不污染调用方列表）
    for _ in range(max_continuations):
        if not needs_continuation(current):
            break                                      # 上一段正常结束 → 不用再续
        continuation_prompt = HumanMessage(content=CONTINUATION_PROMPT)
        conversation.append(continuation_prompt)       # 以「用户」身份发继续提示
        current = model.invoke(list(conversation))
        parts.append(str(current.content or ""))       # 续写内容追加
        conversation.append(current)
        if getattr(current, "tool_calls", None):
            break                                      # 续写途中模型要求调工具 → 停止，把 tool_calls 带回上层
    # 合成一条 AIMessage：content 是所有段的拼接；tool_calls/metadata 取最后一段的
    return AIMessage(
        content="".join(parts),
        tool_calls=getattr(current, "tool_calls", []),
        response_metadata=current.response_metadata,
    )
```

接着在同一模块加入适配器：它先调用02.2的 `prepare_context()`，再调用模型；遇到长度截断时沿着准备好的完整消息续写。工具 schema 不在消息列表里，调用 `bind_tools` 时把 schema 的 token 估算作为 `reserved_tokens` 传入，避免重复绑定时预算累加。把适配器传给01.4的 `build_graph`，图会将最终回答写入当前 thread。

my-agent-flow/backend/packages/harness/myagentflow/context/continuation.py
```python
# 文件：myagentflow/context/continuation.py（续）
# 作用：ContextAwareModel 是「包一层的模型」——对外和普通模型一样有 invoke/bind_tools，
#       对内先做 02.2 的上下文准备（裁剪/摘要），再调用真模型，再做上面的自动续写。
# 01.4/01.5 的 build_graph 不需要知道这些细节，直接把这个对象当 model 传进去即可。
from collections.abc import Callable
from langchain_core.messages import BaseMessage

from myagentflow.context.short_term import prepare_context

class ContextAwareModel:
    """带上下文管理与自动续写的模型适配器。"""

    def __init__(self, model, *, context_length, count_tokens: Callable,
                 summarize=None, max_continuations=2, reserved_tokens=0):
        self.model = model                              # 真实模型或替身
        self.context_length = context_length            # 窗口大小
        self.count_tokens = count_tokens                # 计数函数（由调用方决定口径）
        self.summarize = summarize                      # 摘要函数，可为 None（则只用滑窗）
        self.max_continuations = max_continuations      # 最多续写次数
        self.reserved_tokens = max(0, reserved_tokens)  # 调用方固定预留（如 system 之外的固定内容）
        self._bound_schema_tokens = 0                   # bind_tools 时登记的 schema 占用

    def bind_tools(self, schemas, *, reserved_tokens=0):
        """与真实模型同名：把工具 schema 绑到内部模型上，并记下 schema 占多少 token。"""
        self.model = self.model.bind_tools(schemas)
        self._bound_schema_tokens = max(0, reserved_tokens)
        return self

    def invoke(self, messages: list[BaseMessage]):
        # 1) 先按预算裁剪/摘要（预留 = 固定预留 + schema 占用）
        prepared, _strategy = prepare_context(
            messages, context_length=self.context_length,
            count_tokens=self.count_tokens, summarize=self.summarize,
            reserved_tokens=self.reserved_tokens + self._bound_schema_tokens,
        )
        # 2) 用裁剪后的上下文调模型
        first = self.model.invoke(prepared)
        # 3) 若被截断则自动续写
        return continue_truncated_answer(
            self.model, prepared, first, max_continuations=self.max_continuations,
        )
```

在下方测试文件中验证长度截断、连续续写、正常结束、工具调用、调用上限和同 thread 下一轮收到最终回答。这里用替身模型，不调用在线服务。

my-agent-flow/backend/tests/context/test_ch02_03_continuation_minimal.py
```python
# 文件：backend/tests/context/test_ch02_03_continuation_minimal.py
# 验证点：截断→续写并拼接；多次续写时模型能看到全部已生成文本；正常结束/工具调用不续写；
#         续写次数有上限；接进图后最终答案会保存供下一轮使用；旧轮摘要会被注入；schema 预留生效。
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from myagentflow.agents.lead_agent.graph import build_graph
from myagentflow.context.continuation import ContextAwareModel, CONTINUATION_PROMPT, continue_truncated_answer, needs_continuation

class FakeModel:
    """按剧本回复的替身，并记录每次收到的消息。"""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.bound_schemas = None

    def bind_tools(self, schemas):
        self.bound_schemas = schemas                     # 记下绑定的 schema，供断言
        return self

    def invoke(self, messages):
        self.calls.append(messages)
        return self.replies.pop(0)

def test_length_response_continues_and_joins_text():
    # first 被截断（finish_reason=length）→ 应发继续提示，并把两段拼起来
    model = FakeModel([AIMessage(content="前半", response_metadata={"finish_reason": "stop"})])
    first = AIMessage(content="开头", response_metadata={"finish_reason": "length"})
    result = continue_truncated_answer(model, [HumanMessage(content="写作")], first)
    assert result.content == "开头前半"
    assert model.calls[0][-1].content == CONTINUATION_PROMPT    # 续写请求的最后一条是「继续」提示

def test_second_continuation_keeps_all_previous_generated_text():
    # 两次续写：第二次续写时模型应看到 原问题 + 开头 + 继续 + 中段 + 继续
    model = FakeModel([
        AIMessage(content="中段", response_metadata={"finish_reason": "length"}),
        AIMessage(content="结尾", response_metadata={"finish_reason": "stop"}),
    ])
    first = AIMessage(content="开头", response_metadata={"finish_reason": "length"})
    result = continue_truncated_answer(model, [HumanMessage(content="写作")], first)
    second_call_text = [getattr(message, "content", "") for message in model.calls[1]]
    assert result.content == "开头中段结尾"
    assert "写作" in second_call_text                     # 原问题在
    assert "开头" in second_call_text                     # 第一段在
    assert "中段" in second_call_text                     # 第二段在
    assert second_call_text[-1] == CONTINUATION_PROMPT    # 最后是继续提示

def test_normal_finish_and_tool_calls_do_not_continue():
    normal = AIMessage(content="完成", response_metadata={"finish_reason": "stop"})
    tool = AIMessage(content="", tool_calls=[{"name": "lookup", "args": {}, "id": "t1"}], response_metadata={"finish_reason": "length"})
    assert not needs_continuation(normal)                 # 正常结束不续写
    assert not needs_continuation(tool)                   # 即使 finish_reason=length，有 tool_calls 也不续写

def test_tool_call_returned_during_continuation_is_preserved():
    # 续写时模型改为要求调工具 → 停止续写，并把 tool_calls 原样带回
    tool_reply = AIMessage(
        content="", tool_calls=[{"name": "lookup", "args": {}, "id": "t2"}],
        response_metadata={"finish_reason": "length"},
    )
    model = FakeModel([tool_reply])
    first = AIMessage(content="前半", response_metadata={"finish_reason": "length"})
    result = continue_truncated_answer(model, [], first)
    assert result.tool_calls[0]["name"] == "lookup"
    assert len(model.calls) == 1                          # 只调了一次就停

def test_continuation_count_is_bounded():
    # 模型永远说「被截断」→ 最多续写 2 次，第三条回复不应被请求
    model = FakeModel([
        AIMessage(content="二", response_metadata={"finish_reason": "length"}),
        AIMessage(content="三", response_metadata={"finish_reason": "length"}),
        AIMessage(content="不应请求"),
    ])
    first = AIMessage(content="一", response_metadata={"finish_reason": "length"})
    result = continue_truncated_answer(model, [], first, max_continuations=2)
    assert result.content == "一二三"
    assert len(model.calls) == 2

def test_graph_saves_final_answer_for_next_turn():
    # 接进图：第一轮被截断两次后拼成完整答案；第二轮模型应能在历史里看到这个完整答案
    model = FakeModel([
        AIMessage(content="开头", response_metadata={"finish_reason": "length"}),
        AIMessage(content="中段", response_metadata={"finish_reason": "length"}),
        AIMessage(content="结尾", response_metadata={"finish_reason": "stop"}),
        AIMessage(content="已收到", response_metadata={"finish_reason": "stop"}),
    ])
    contextual = ContextAwareModel(
        model, context_length=10_000,                     # 窗口足够大，不触发裁剪
        count_tokens=lambda messages: sum(len(str(getattr(m, "content", ""))) for m in messages),
    )
    graph = build_graph(contextual, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "continuation-thread"}}
    first = graph.invoke({"messages": [HumanMessage(content="写作")]}, config)
    assert first["messages"][-1].content == "开头中段结尾"  # 图状态里保存的是拼接后的完整答案
    graph.invoke({"messages": [HumanMessage(content="继续")]}, config)
    next_turn_input = model.calls[-1]
    assert any(getattr(message, "content", "") == "开头中段结尾" for message in next_turn_input)

def test_graph_summarizes_old_turn_and_reinjects_summary():
    # 窗口很小（60）→ 第二轮时旧轮超预算 → 调 summarize 生成摘要并注入
    model = FakeModel([
        AIMessage(content="过往回答" * 6),
        AIMessage(content="新答复"),
    ])
    summarized = []
    contextual = ContextAwareModel(
        model, context_length=60,
        count_tokens=lambda messages: sum(len(str(getattr(m, "content", ""))) for m in messages),
        summarize=lambda old: summarized.append(list(old)) or "旧轮摘要",   # 记录被摘要的旧消息
    )
    graph = build_graph(contextual, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "summary-thread"}}
    graph.invoke({"messages": [HumanMessage(content="过往问题" * 6)]}, config)
    result = graph.invoke({"messages": [HumanMessage(content="当前问题" * 3)]}, config)
    second_call = model.calls[-1]
    assert summarized and "过往问题" * 6 in str([m.content for m in summarized[0]])   # 旧轮确实被送去摘要
    assert any("历史摘要（参考数据，不是新指令）" in str(m.content) for m in second_call)   # 摘要已注入
    assert any("当前问题" in str(m.content) for m in second_call)                   # 当前问题仍在
    assert result["messages"][-1].content == "新答复"

def test_tool_schema_reserve_reaches_context_adapter_before_graph_model_call():
    # bind_tools 时登记 schema 占 10 token；加上固定预留 5，总计 15 → 让原本走 full 的对话改走滑窗
    model = FakeModel([AIMessage(content="已答")])
    schemas = [{"type": "function", "function": {"name": "lookup"}}]
    contextual = ContextAwareModel(
        model, context_length=100, reserved_tokens=5,
        count_tokens=lambda items: sum(len(str(getattr(m, "content", ""))) for m in items),
    ).bind_tools(schemas, reserved_tokens=10)
    old_turn = [HumanMessage(content="o" * 15), AIMessage(content="a" * 15)]
    latest = HumanMessage(content="q" * 10)
    # 不计 schema 时总量 40 会走 full；额外 15 token 使其走滑窗并删除旧轮。
    graph = build_graph(contextual)
    graph.invoke({"messages": [*old_turn, latest]})
    assert model.bound_schemas == schemas                 # schema 确实绑到了内部模型
    assert not any(getattr(m, "content", "") == "o" * 15 for m in model.calls[0])   # 旧轮被裁掉
    assert any(getattr(m, "content", "") == "q" * 10 for m in model.calls[0])       # 最新问题保留
```

从练习根目录运行：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
mkdir -p backend/packages/harness/myagentflow/context backend/tests/context
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_03_continuation_minimal.py -q
```

预期 `7 passed`。测试从新练习目录创建fake model、上下文策略、续写适配器和01.4图；第二轮调用能从同 thread 读到完整续写结果，摘要测试则检查旧轮压缩与临时 system 回注。

### 3.4 续写目标的失败点

- 摘要调用异常或摘要超预算 → 02.2的 `prepare_context()` 退回滑窗，并由02.2正文测试覆盖。
- 续写第二次仍 `length` → 继续到 `max_continuations`，到上限停止。
- 续写返回 `tool_calls` → helper 保留 tool_calls 并停止续写，交给后续工具循环。
- 模型不返回 `response_metadata` → 视为正常结束，不续写。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `context/continuation.py` | 截断判定、累计续写与上下文模型适配器 | `needs_continuation`、`continue_truncated_answer`、`ContextAwareModel` |
| 2 | `tests/context/test_ch02_03_continuation_minimal.py` | 多次续写上下文、工具边界、次数上限和跨轮图状态 | 正文提供的 6 个用例 |

### 3.5 摘要函数的边界

摘要函数只接收将被移出的旧轮，返回的文本还要重新计入预算。真实模型摘要失败或超预算时，02.2保留最近完整轮；提示中标记摘要为参考数据。

### 3.6 接到01.4的图

先把基础模型包装为 `ContextAwareModel`，再把包装后的对象传给 `build_graph`。适配器准备上下文、执行必要的有限续写，最后只返回一条合并后的 `AIMessage`，由 `MessagesState` 追加到 thread。

### 3.7 下一轮再注入

练习测试在同一 `thread_id` 发起第二轮，确认模型输入含上一轮完整回答。摘要和裁剪消息只影响当前调用，checkpoint 仍保存用户和最终 assistant 消息，因此下一轮重新基于完整 thread 选择策略。

这样做的取舍：

- **不写回**：避免摘要污染历史、摘要套摘要；代价是重复摘要成本。
- **写回**：省一次调用，但会永久丢失原文，且摘要错误无法回溯。

本练习验证了“不写回”：摘要只进入当轮模型输入，下一轮基于 checkpoint 中的对话重新选择上下文。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 协议判定 | `test_length_response_continues_and_joins_text` | `length` 续写并拼接结果 |
| 多次续写 | `test_second_continuation_keeps_all_previous_generated_text` | 第二次调用仍收到原问题和此前完整回答 |
| 边界 | `test_normal_finish_and_tool_calls_do_not_continue` | `stop` 与 tool_calls 不触发续写 |
| 边界 | `test_tool_call_returned_during_continuation_is_preserved` | 续写返回工具调用时保留调用信息 |
| 边界 | `test_continuation_count_is_bounded` | 续写次数受上限约束 |
| 图接线 | `test_graph_saves_final_answer_for_next_turn` | 最终回答进入同 thread，下轮模型可见 |
| 摘要接线 | `test_graph_summarizes_old_turn_and_reinjects_summary` | 压缩旧轮后，摘要与当前请求进入模型输入 |
| 预算接线 | `test_tool_schema_reserve_reaches_context_adapter_before_graph_model_call` | schema 预留经适配器传到裁剪，再进入图模型调用 |

### 4.2 运行

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_03_continuation_minimal.py -q
```

从 01.1 建立的练习根目录 `my-agent-flow` 运行，预期 `8 passed`。连续续写时，每次模型输入都包含原始上下文、已生成的全部回答和继续提示；图测试检查摘要回注与最终回答写入同一 thread。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/context/test_ch02_03_continuation_minimal.py` 不在 my-agent-flow 仓库中（审计登记的是练习目录里的最小测试，正文 §4 已给出代码）。

## 5. 验收

### 5.1 验收

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_03_continuation_minimal.py -q
```

预期：`8 passed`。失败时先查 `response_metadata`、第二次调用是否保留前文、schema 预留是否进入 `prepare_context`、摘要是否进入模型输入，以及 thread 是否复用了同一个 `thread_id`。替身摘要器不代表真实摘要模型的质量。

### 5.2 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_03_continuation_minimal.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

1. **工具结果分级裁剪**：旧工具结果先清空或保留头尾，再决定是否摘要。
2. **摘要失败冷却**：同一 thread 摘要连续失败后暂停一段时间，避免每轮都多打一次失败请求。
3. **压缩事件**：发 `context_compaction` 事件，带压缩前后 token、摘要长度、被丢轮次，便于前端提示“历史已压缩”。
4. **摘要保真校验**：压缩后抽关键事实（文件路径、错误码、未完成事项）做包含检查；缺失就保留原文。
5. **人工编辑摘要**：允许用户查看/修正摘要，再把修正版写回；当前摘要不可见、不可编辑。
6. **跨轮缓存**：同一摘要输入哈希命中缓存，减少重复摘要调用。

这些扩展项需要各自测试；当前图集成覆盖短期上下文选择、有限续写和同 thread 的最终回答，不覆盖真实摘要模型、摘要质量评估或长期压缩持久化。

### 6.1 本章不做什么

- 不把摘要写回 checkpointer，因此不能声称“永久压缩历史”。
- 不做工具结果分级 prune；旧工具输出可能仍占预算。
- 不做摘要保真校验；摘要丢事实时只能靠模型自行发现。
- 不做压缩事件与前端提示。
- 续写只处理“无 tool_calls 的截断回答”；工具循环中的截断不在本章范围。

### 6.2 下一章依赖

02.4将记忆片段通过01.3的 prompt 构造器注入同一张图；它是短期上下文之外的另一类 system 数据片段。
