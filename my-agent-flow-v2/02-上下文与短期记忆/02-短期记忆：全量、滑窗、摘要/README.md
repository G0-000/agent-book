# 第 02.2 章　短期记忆：全量、滑窗、摘要

[章节目录](../README.md#章节) · [agent_learning · 滑窗与完整轮次](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/02_short_term_memory.md)

**知识点**　滑窗的裁剪单位需要与对话结构一致。切开用户与回答，或者工具请求与回执，会留下难以解释的孤立消息。

**动手观察**　加一个更长的最近轮次，观察教学代码保留连续后缀的效果，再读原仓工作记忆怎样处理工具消息组。


## 1. 功能与知识点

### 功能

目标系统在每一轮调用模型前，按当前上下文水位选择一种短期记忆策略：

- **full**：窗口还宽裕，历史原样送模型。
- **sliding_window**：只保留最近若干轮，从旧到新按 token 预算丢弃。
- **summary**：把更旧的消息压成一条 `SystemMessage` 摘要，再拼最近消息。

三种策略可共用一条 `prepare()` 链。本章正文只实现消息分组与滑窗函数；尚未提供 `ContextManager`、摘要模型或 `build_graph` 接线。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 消息要按轮切，不按条切 | Human/AI/Tool 成组；不会留下没有 `tool_call` 的孤儿 ToolMessage | `test_tool_request_and_result_stay_in_one_turn` |
| 滑窗不能裁掉当前问题 | 预算不足时仍保留最新完整轮 | `test_latest_turn_is_kept_even_if_it_exceeds_budget` |
| full/sliding/summary 策略切换 | 设计目标，当前未实现 | 本章正文无 `ContextManager` 实现 |
| 摘要失败降级 | 设计目标，当前未实现 | 本章正文无摘要模型调用 |

**本章验收**：工具调用及回执留在同一轮；滑窗优先保留最近完整轮，预算小于该轮时仍不裁掉当前问题。三策略切换尚未实现。

## 2. 最小调用链

```mermaid
flowchart TD
    A[/api/chat 收到用户消息/] --> B[checkpointer 取同 thread 历史]
    B --> C[build_graph.call_model]
    C --> D[ContextManager.prepare]
    D --> E{tokens 水位}
    E -- < 50% window --> F[full：原样]
    E -- < compact_threshold --> G[sliding_window：保留最近轮]
    E -- >= compact_threshold --> H[summary：旧消息压成 SystemMessage]
    F --> I[拼临时 system prompt]
    G --> I
    H --> I
    I --> J[model.bind_tools + invoke]
```

### 2.1 水位规则

| 条件 | 策略 | 保留目标 |
|---|---|---|
| `tokens < context_length * 0.5` | `full` | 全部历史 |
| `tokens < compact_threshold(context_length)` | `sliding_window` | 最近轮，总 token ≤ 窗口 50% |
| `tokens >= compact_threshold(context_length)` | `summary` | 摘要 + 最近轮，回填到 `refill_target()` 以内 |

`compact_threshold()` 仍来自 02.1：比例 90% 与绝对上限 150K 取较小值。默认窗口 256K 时，128K 以下是 full，128K–150K 是滑窗，150K 以上是摘要。

### 本章实现：按完整轮次保留短期上下文 {#implementation}

本节实现消息分组和滑窗这两个可独立验证的基础件。三策略选择、摘要模型调用和图接线依赖本章未给出的接口，不用仓库现成测试冒充正文复现；当前边界见第 6 节。


my-agent-flow/backend/packages/harness/myagentflow/context/short_term.py

```python
from langchain_core.messages import BaseMessage, HumanMessage


def split_message_groups(messages: list[BaseMessage]) -> list[list[BaseMessage]]:
    """按 HumanMessage 切轮；AI/Tool 跟随当前轮，system 单独成组。"""
    groups: list[list[BaseMessage]] = []
    current: list[BaseMessage] = []
    for msg in messages:
        if isinstance(msg, HumanMessage):
            if current:
                groups.append(current)
            current = [msg]
        elif not current:
            current = [msg]
        else:
            current.append(msg)
    if current:
        groups.append(current)
    return groups
```

把分组函数保存到 `short_term.py`。接着在同一文件加入滑窗函数：从最新轮往前保留预算内的完整轮次；预算再小时也保留最新轮。

my-agent-flow/backend/packages/harness/myagentflow/context/short_term.py
```python
from collections.abc import Callable


def keep_recent_groups(
    messages: list[BaseMessage], *, budget: int, count_tokens: Callable[[list[BaseMessage]], int]
) -> list[BaseMessage]:
    groups = split_message_groups(messages)
    kept: list[list[BaseMessage]] = []
    used = 0
    for group in reversed(groups):
        cost = count_tokens(group)
        if kept and used + cost > budget:
            break
        kept.append(group)
        used += cost
    return [message for group in reversed(kept) for message in group]
```

在练习根目录 `my-agent-flow` 安装 `langchain-core`（01.3 已安装可跳过），把测试保存到下方文件并运行。测试构造包含工具调用和回执的一轮消息，检查分组及滑窗不会拆散它。

my-agent-flow/backend/tests/context/test_ch02_02_short_term_minimal.py
```python
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from myagentflow.context.short_term import keep_recent_groups, split_message_groups


def test_tool_request_and_result_stay_in_one_turn():
    messages = [
        HumanMessage(content="查天气"),
        AIMessage(content="", tool_calls=[{"name": "weather", "args": {}, "id": "c1"}]),
        ToolMessage(content="晴", tool_call_id="c1"),
        AIMessage(content="今天晴天"),
    ]
    assert split_message_groups(messages) == [messages]


def test_sliding_window_keeps_latest_complete_turn():
    old = [HumanMessage(content="旧问题"), AIMessage(content="旧回答")]
    latest = [HumanMessage(content="当前问题"), AIMessage(content="当前回答")]
    kept = keep_recent_groups(
        old + latest, budget=12,
        count_tokens=lambda group: sum(len(message.content) for message in group),
    )
    assert kept == latest


def test_latest_turn_is_kept_even_if_it_exceeds_budget():
    latest = [HumanMessage(content="很长的当前问题"), AIMessage(content="回答")]
    kept = keep_recent_groups(
        latest, budget=1,
        count_tokens=lambda group: sum(len(message.content) for message in group),
    )
    assert kept == latest
```

从练习根目录运行：

```bash
mkdir -p backend/packages/harness/myagentflow/context backend/tests/context
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_02_short_term_minimal.py -q
```

预期 `3 passed`。本练习将计数函数作为参数，测试中以字符数替身；生产 tokenizer 尚未接入。

### 2.2 目标系统的失败点（正文练习未实现）

- **摘要模型不可用**：目标实现应在摘要失败后退回滑窗；本章正文未提供摘要器。
- **只有一轮却超阈值**：没有“旧消息”可压，直接保留原历史；单轮超大工具输出应交给 02.1 的截断/落盘，不是短期记忆。
- **预算小于单轮**：滑窗仍保留最后一轮，允许这一轮短暂超预算；不能为了预算裁掉当前用户问题。
- **上下文管理器自身异常**：目标实现可在图节点回退全量历史；本章正文未接入图。

## 3. 代码创建

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `context/short_term.py` | 消息分组与完整轮次滑窗 | `split_message_groups`、`keep_recent_groups` |
| 2 | `tests/context/test_ch02_02_short_term_minimal.py` | 工具调用轮、滑窗与最新轮保留 | 3 个正文用例 |

### 3.1 后续扩展接口（本章未实现）

完整实现还需要 `ContextManager(model, context_length, summarizer)` 和 `prepare(messages, reserved_tokens)`，并在图节点前接入。本章没有提供这些函数；预算还必须计入本轮 system prompt，不能只算历史。

### 3.2 按轮分组

my-agent-flow/backend/packages/harness/myagentflow/context/short_term.py
```python
def split_message_groups(messages):
    groups, current = [], []
    for msg in messages:
        if isinstance(msg, HumanMessage):
            if current:
                groups.append(current)
            current = [msg]
        elif not current:
            current = [msg]
        else:
            current.append(msg)
    if current:
        groups.append(current)
    return groups
```

工具循环会产生 `Human → AI(tool_calls) → Tool → AI`。按条裁剪可能把 `Tool` 留下、`AI(tool_calls)` 丢掉，模型会报协议错误；按轮分组是最低要求。

### 3.3 滑窗

正文已实现的 `keep_recent_groups` 从最新轮往回计预算，并在预算小于单轮时保留最新轮；本章没有接入精确 tokenizer。

### 3.4 摘要与回注

后续摘要实现应把带有 `SUMMARY_MARKER` 的 `SystemMessage` 临时放在最近轮之前，不写回 checkpointer。本章还没有摘要模型或回注实现。

### 3.5 上游对照

EvoFlow 的短期上下文不是单一策略枚举：

- `context/working_memory.py` 维护本 thread 已读文件/已写文件登记，渲染进 `<mission_state>`，解决“不要重复读同一个文件”。
- `agents/middlewares/transcript_middleware.py`、`session_transcript_hydration_middleware.py` 负责 transcript 注入与恢复。
- 真正的长历史压缩在 `agents/context_compaction_core.py`，由 `context_compaction_middleware.py` 在模型调用前触发。

本章正文目前只实现按轮分组与滑窗；策略选择、摘要和图接线未实现。文件读取登记、transcript hydration 是后续完整化目标。

## 4. 测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_tool_request_and_result_stay_in_one_turn` | tool_call 与 ToolMessage 同组 |
| 正常 | `test_sliding_window_keeps_latest_complete_turn` | 老轮被丢，当前轮完整保留 |
| 边界 | `test_latest_turn_is_kept_even_if_it_exceeds_budget` | 预算不足时仍保留当前轮 |

### 4.2 运行

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_02_short_term_minimal.py -q
```

从 01.1 建立的练习根目录 `my-agent-flow` 运行，预期 `3 passed`。仓库里的 `tests/chapters/test_ch02_02_short_term.py` 不作为正文复现证据。

## 5. 完整化

1. **分层预算**：system、工具 schema、历史、工具结果各留配额，而不是只给历史一个总预算。
2. **按角色保留**：固定保留第一条用户目标、最近 N 条工具错误、当前未完成事项；它们比普通闲聊更贵。
3. **混合策略**：摘要旧轮 + 滑窗中段 + 全量最近轮，而不是三选一。
4. **摘要质量评估**：压缩后抽关键事实做回归，摘要丢事实就标记失败并保留原文。
5. **文件读取登记**：复刻 EvoFlow `working_memory.py`，把已读路径渲染进上下文，减少重复读文件。
6. **可观测性**：把 `strategy / tokens_before / tokens_after` 写进 run 事件或日志，便于定位“为什么这轮变慢”。

每项都要有独立测试；只改常量不算完成。

## 6. 边界与验收

### 本章不做什么

- 不写回摘要到 checkpointer；摘要只在当轮生效。
- 不做向量召回；长期记忆召回属于 05.2。
- 不做精确 tokenizer；`estimate_tokens` 是保守估算，不能用于计费。
- 不做按角色配额；当前只有总预算。
- 不做摘要质量评估；摘要失败只保证“不阻断”，不保证“摘要一定保真”。

### 验收

从 01.1 建立的练习根目录 `my-agent-flow` 运行：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_02_short_term_minimal.py -q
```

预期：`3 passed`。这只覆盖分组与滑窗，不覆盖摘要和策略切换。

### 下一章依赖

02.3 的摘要压缩设计目前没有可调用的 `ContextManager` 接口；本章只提供按轮分组和滑窗练习，不能把下一章片段视作已接上的运行链。
