# 第 02.3 章　压缩、自动续写与再注入

[章节目录](../README.md#章节) · [agent_learning · 压缩与再注入](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_context_engineering/03_long_horizon.md)

**知识点**　历史摘要是下一轮的输入材料，需要保留任务目标、约束和待办，并把它与当前请求组合起来。

**动手观察**　运行续写用例，记录截断原因、追加调用次数和最终拼接文本；摘要压缩仍是本章待完成目标。


## 1. 功能与知识点

### 功能

目标系统要解决长回答和高水位历史的两个断点：

1. **压缩**：历史超过压缩阈值时，把旧轮压成一条摘要 `SystemMessage`，再把最近轮拼回去。
2. **自动续写**：模型因 `finish_reason=length / max_tokens` 截断时，带“从截断处继续”的提示再调一次模型，把两段回答拼成一条。
3. **再注入**：摘要和续写结果都在下一轮模型调用前重新进入消息列表，不依赖模型“自己记得”。

目标入口是 `/api/chat` → `build_graph.call_model`。本章正文只提供独立续写 helper 与测试；压缩策略、图接线及摘要跨轮再注入仍未实现。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 压缩的边界是“旧轮”，不是当前轮 | 设计目标，尚未实现 | 正文没有可运行压缩器 |
| 摘要必须标记为参考 | 设计目标，尚未实现 | 正文没有摘要注入代码 |
| 截断要看协议字段，不猜内容 | `needs_continuation()` 只认 `finish_reason/stop_reason` | `stop` 不续写，`length` 续写 |
| 续写不能重复前文 | 提示词明确“从截断处继续，不要重复” | 第二次调用最后一条是 `CONTINUATION_PROMPT` |
| 续写有上限 | `max_continuations` 限制循环次数 | 达到上限就停，不无限调用 |
| 工具调用优先于续写 | 有 `tool_calls` 时不续写，交给工具循环 | `needs_continuation()` 对 tool_calls 返回 False |

**本章验收**：假模型第一次返回 `finish_reason=length`，续写 helper 追加一次调用并拼接文本；这不是图接线或摘要压缩验收。

## 2. 最小调用链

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

### 2.1 压缩与回填（设计步骤，未实现）

- 触发：`tokens >= compact_threshold(context_length)`。
- 保留：从最新轮往回装，直到不超过 `refill_target(threshold)`。
- 压缩：旧轮 `_transcript()` 成文本，交给摘要模型；摘要最多占回填目标的 12%。
- 回注：`SystemMessage(SUMMARY_MARKER + 摘要)` 放在最近轮之前。

### 2.2 续写判定

`needs_continuation()` 只认 provider 的 `finish_reason` 或 `stop_reason`；不用回答长度猜测截断，因为短回答也可能是正常结论。

### 本章实现：识别长度截断并有限续写 {#implementation}

在 02.2 建立的同一练习根目录中，把下方代码保存为 `context/continuation.py`。它只对没有工具调用且结束原因属于长度截断的回答续写，并限制追加调用次数。


my-agent-flow/backend/packages/harness/myagentflow/context/continuation.py

```python
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

CONTINUATION_PROMPT = "从截断处继续，不要重复已经给出的内容。"


def needs_continuation(message: BaseMessage) -> bool:
    """模型因长度截断时，需要自动续写；有 tool_calls 时交给工具循环。"""
    if getattr(message, "tool_calls", None):
        return False
    meta = getattr(message, "response_metadata", None) or {}
    finish = str(meta.get("finish_reason") or meta.get("stop_reason") or "").lower()
    return finish in {"length", "max_tokens", "max_output_tokens"}


def continue_truncated_answer(model, messages: list[BaseMessage], first: AIMessage, *, max_continuations: int = 2) -> AIMessage:
    if getattr(first, "tool_calls", None):
        return first
    parts = [str(first.content or "")]
    current = first
    for _ in range(max_continuations):
        if not needs_continuation(current):
            break
        current = model.invoke([*messages, current, HumanMessage(content=CONTINUATION_PROMPT)])
        parts.append(str(current.content or ""))
        if getattr(current, "tool_calls", None):
            break
    return AIMessage(
        content="".join(parts),
        tool_calls=getattr(current, "tool_calls", []),
        response_metadata=current.response_metadata,
    )
```

在下方测试文件中验证长度截断、正常结束、工具调用和调用上限。这里用替身模型，不调用在线服务。

my-agent-flow/backend/tests/context/test_ch02_03_continuation_minimal.py
```python
from langchain_core.messages import AIMessage, HumanMessage

from myagentflow.context.continuation import CONTINUATION_PROMPT, continue_truncated_answer, needs_continuation


class FakeModel:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        return self.replies.pop(0)


def test_length_response_continues_and_joins_text():
    model = FakeModel([AIMessage(content="前半", response_metadata={"finish_reason": "stop"})])
    first = AIMessage(content="开头", response_metadata={"finish_reason": "length"})
    result = continue_truncated_answer(model, [HumanMessage(content="写作")], first)
    assert result.content == "开头前半"
    assert model.calls[0][-1].content == CONTINUATION_PROMPT


def test_normal_finish_and_tool_calls_do_not_continue():
    normal = AIMessage(content="完成", response_metadata={"finish_reason": "stop"})
    tool = AIMessage(content="", tool_calls=[{"name": "lookup", "args": {}, "id": "t1"}], response_metadata={"finish_reason": "length"})
    assert not needs_continuation(normal)
    assert not needs_continuation(tool)


def test_tool_call_returned_during_continuation_is_preserved():
    tool_reply = AIMessage(
        content="", tool_calls=[{"name": "lookup", "args": {}, "id": "t2"}],
        response_metadata={"finish_reason": "length"},
    )
    model = FakeModel([tool_reply])
    first = AIMessage(content="前半", response_metadata={"finish_reason": "length"})
    result = continue_truncated_answer(model, [], first)
    assert result.tool_calls[0]["name"] == "lookup"
    assert len(model.calls) == 1


def test_continuation_count_is_bounded():
    model = FakeModel([
        AIMessage(content="二", response_metadata={"finish_reason": "length"}),
        AIMessage(content="三", response_metadata={"finish_reason": "length"}),
        AIMessage(content="不应请求"),
    ])
    first = AIMessage(content="一", response_metadata={"finish_reason": "length"})
    result = continue_truncated_answer(model, [], first, max_continuations=2)
    assert result.content == "一二三"
    assert len(model.calls) == 2
```

从练习根目录运行：

```bash
mkdir -p backend/packages/harness/myagentflow/context backend/tests/context
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_03_continuation_minimal.py -q
```

预期 `4 passed`。这只验证独立续写 helper，不证明它已接入 `build_graph`，也不覆盖本章压缩与摘要再注入目标。

### 2.3 续写目标的失败点

- 摘要调用异常 → 目标实现应退滑窗；本轮未提供此运行实现或测试。
- 续写第二次仍 `length` → 继续到 `max_continuations`，到上限停止。
- 续写返回 `tool_calls` → helper 保留 tool_calls 并停止续写，交给后续工具循环。
- 模型不返回 `response_metadata` → 视为正常结束，不续写。

## 3. 代码创建

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `context/continuation.py` | 截断判定与有限续写 | `needs_continuation`、`continue_truncated_answer` |
| 2 | `tests/context/test_ch02_03_continuation_minimal.py` | 截断、正常结束、工具调用与续写上限 | 正文提供的 4 个用例 |

### 3.1 压缩设计（本章未实现）

实现时先计算最近轮的回填预算，再把剩余旧轮交给摘要器；先摘要再硬塞可能让回填后再次超阈值。本章没有可运行的压缩器。

### 3.2 图接线示意（本章未实现）

若接入图节点，应将“原问题 + 被截断回答 + 继续提示”交给模型，并只把拼接后的最终回答写入图状态。本章的独立 helper 尚未接到图节点。

### 3.3 再注入设计（本章未实现）

设计上摘要只在当轮消息列表里，下一轮可基于完整历史重新判断；该流程尚未实现，不能从本章练习观察到。

这样做的取舍：

- **不写回**：避免摘要污染历史、摘要套摘要；代价是重复摘要成本。
- **写回**：省一次调用，但会永久丢失原文，且摘要错误无法回溯。

若后续实现摘要注入，本课程建议“不写回”；当前没有实现可供验证该取舍。

### 3.4 上游对照

EvoFlow 的压缩链更重：

- `agents/context_compaction_core.py`：消息裁剪、工具结果分级 prune、摘要生成、token 估算、摘要失败冷却。
- `agents/context_compaction_middleware.py`：在模型调用前判断阈值、注入摘要、写事件。
- `context/compaction_token_utils.py`：token 计数与摘要失败冷却常量。

本章目前只实现有限续写 helper。阈值判断、旧轮摘要、最近轮回填及图接线仍未实现；工具结果分级 prune、摘要失败冷却、压缩事件、人工编辑摘要也未实现。

## 4. 测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 协议判定 | `test_length_response_continues_and_joins_text` | `length` 续写并拼接结果 |
| 边界 | `test_normal_finish_and_tool_calls_do_not_continue` | `stop` 与 tool_calls 不触发续写 |
| 边界 | `test_tool_call_returned_during_continuation_is_preserved` | 续写返回工具调用时保留调用信息 |
| 边界 | `test_continuation_count_is_bounded` | 续写次数受上限约束 |

### 4.2 运行

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_03_continuation_minimal.py -q
```

从 01.1 建立的练习根目录 `my-agent-flow` 运行，预期 `4 passed`。压缩与摘要再注入尚未提供可运行实现。

## 5. 完整化

1. **工具结果分级 prune**：复刻 EvoFlow 的 critical/moderate 分级，旧工具结果先清空或保留头尾，再决定是否摘要。
2. **摘要失败冷却**：同一 thread 摘要连续失败后暂停一段时间，避免每轮都多打一次失败请求。
3. **压缩事件**：发 `context_compaction` 事件，带压缩前后 token、摘要长度、被丢轮次，便于前端提示“历史已压缩”。
4. **摘要保真校验**：压缩后抽关键事实（文件路径、错误码、未完成事项）做包含检查；缺失就保留原文。
5. **人工编辑摘要**：允许用户查看/修正摘要，再把修正版写回；当前摘要不可见、不可编辑。
6. **跨轮缓存**：同一摘要输入哈希命中缓存，减少重复摘要调用。

每项都要有独立测试；当前只完成独立续写 helper，不能宣称自动续写已接入 Agent 图。

## 6. 边界与验收

### 本章不做什么

- 不把摘要写回 checkpointer，因此不能声称“永久压缩历史”。
- 不做工具结果分级 prune；旧工具输出可能仍占预算。
- 不做摘要保真校验；摘要丢事实时只能靠模型自行发现。
- 不做压缩事件与前端提示。
- 续写只处理“无 tool_calls 的截断回答”；工具循环中的截断不在本章范围。

### 验收

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_03_continuation_minimal.py -q
```

预期：`4 passed`。失败时先查：`response_metadata` 是否带 `finish_reason`、第二次调用是否真的收到 `CONTINUATION_PROMPT`、`max_continuations` 是否为 0。这个结果不覆盖摘要压缩和图接线。

### 下一章依赖

02.4 继续练习记忆片段的信任声明。本章尚未接入摘要压缩或工具流，因此不能把这些内容说成已在运行链包装。
