# 第 02.2 章　短期记忆：全量、滑窗、摘要

[章节目录](../README.md#章节) · [agent_learning · 滑窗与完整轮次](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/02_short_term_memory.md)

**知识点**　滑窗的裁剪单位需要与对话结构一致。切开用户与回答，或者工具请求与回执，会留下难以解释的孤立消息。

**动手观察**　加一个更长的最近轮次，观察教学代码保留连续后缀的效果，再读原仓工作记忆怎样处理工具消息组。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 02.2 章建好 `backend/packages/harness/myagentflow/persistence/chat_message_repositories.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── context/
    │               └── short_term.py    ← 本章新建/修改
    └── tests/
        └── context/
            └── test_ch02_02_short_term_minimal.py    ← 本章测试
```

## 1. 功能与知识点

### 功能

目标系统在每一轮调用模型前，按当前上下文水位选择一种短期记忆策略：

- **full**：窗口还宽裕，历史原样送模型。
- **sliding_window**：只保留最近若干轮，从旧到新按 token 预算丢弃。
- **summary**：把更旧的消息压成一条 `SystemMessage` 摘要，再拼最近消息。

三种策略共用 `prepare_context()`：低水位保留全量，中水位按完整轮滑窗，高水位摘要旧轮并回填最近轮；摘要器失败退回滑窗。本章不接入自动模型摘要服务，调用者需提供摘要函数。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 消息要按轮切，不按条切 | Human/AI/Tool 成组；不会留下没有 `tool_call` 的孤儿 ToolMessage | `test_tool_request_and_result_stay_in_one_turn` |
| 滑窗不能裁掉当前问题 | 预算不足时仍保留最新完整轮 | `test_latest_turn_is_kept_even_if_it_exceeds_budget` |
| full/sliding/summary 策略切换 | `prepare_context()` 按输入 token 估算选择 | 正文中的策略选择测试 |
| 摘要失败降级 | 摘要函数抛错时退回滑窗 | 正文中的失败回退测试 |

**本章验收**：工具调用及回执留在同一轮；按完整轮执行全量、滑窗或摘要；预算不足时仍不裁掉当前问题，摘要器失败退回滑窗。模型服务与图接线由02.3完成。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:context/working_memory.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/context/working_memory.py) → [`ThreadState`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/thread_state.py#L77) → [`h:config/working_memory_config.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/config/working_memory_config.py)

先修知识与实验：[agent_learning · 滑窗与完整轮次](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/02_short_term_memory.md) · [篇级代码](../../02-%E4%B8%8A%E4%B8%8B%E6%96%87%E4%B8%8E%E7%9F%AD%E6%9C%9F%E8%AE%B0%E5%BF%86/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[/api/chat 收到用户消息/] --> B[checkpointer 取同 thread 历史]
    B --> C[build_graph.call_model]
    C --> D[prepare_context]
    D --> E{tokens 水位}
    E -- < 50% window --> F[full：原样]
    E -- < compact_threshold --> G[sliding_window：保留最近轮]
    E -- >= compact_threshold --> H[summary：旧消息压成 SystemMessage]
    F --> I[拼临时 system prompt]
    G --> I
    H --> I
    I --> J[model.bind_tools + invoke]
```

### 3.1 水位规则

| 条件 | 策略 | 保留目标 |
|---|---|---|
| `tokens < context_length * 0.5` | `full` | 全部历史 |
| `tokens < compact_threshold(context_length)` | `sliding_window` | 最近轮，总 token ≤ 窗口 50% |
| `tokens >= compact_threshold(context_length)` | `summary` | 摘要 + 最近轮，回填到 `refill_target()` 以内 |

`compact_threshold()` 仍来自 02.1：比例 90% 与绝对上限 150K 取较小值。默认窗口 256K 时，128K 以下是 full，128K–150K 是滑窗，150K 以上是摘要。

### 3.2 本章实现步骤

本节依次实现消息分组、完整轮次滑窗与 `prepare_context()` 三策略选择器。摘要服务作为回调传入；摘要失败或超预算时回退到滑窗。02.3负责在真实图调用前接入这个选择器。

my-agent-flow/backend/packages/harness/myagentflow/context/short_term.py

```python
# 文件：myagentflow/context/short_term.py
# 作用：短期记忆（本次对话内的消息）的三种策略：全量保留 / 滑动窗口 / 旧消息摘要。
# 核心概念「轮」(group)：一条 HumanMessage 开头，后面跟着它的 AI 回复和 Tool 结果，直到下一条 HumanMessage。
# 截断必须按整轮取舍：把「工具调用」和「工具结果」拆开会让模型看到残缺的一轮。
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

def split_message_groups(messages: list[BaseMessage]) -> list[list[BaseMessage]]:
    """按 HumanMessage 切轮；AI/Tool 跟随当前轮，开头 system 留在首组。"""
    groups: list[list[BaseMessage]] = []
    current: list[BaseMessage] = []
    for msg in messages:
        if isinstance(msg, HumanMessage):
            if current:
                groups.append(current)       # 上一轮结束，收进结果
            current = [msg]                   # 新一轮从这条用户消息开始
        elif not current:
            current = [msg]                   # 开头不是用户消息（例如 system）→ 自成一组
        else:
            current.append(msg)               # AI/Tool 消息归入当前轮
    if current:
        groups.append(current)                # 最后一轮
    return groups
```

把分组函数保存到 `short_term.py`。接着在同一文件加入滑窗函数：从最新轮往前保留预算内的完整轮次；预算再小时也保留最新轮。

my-agent-flow/backend/packages/harness/myagentflow/context/short_term.py
```python
# 文件：myagentflow/context/short_term.py（续）
# 作用：滑动窗口的「取最近几轮」逻辑。从最新一轮往前装，装不下就停。
# count_tokens 由调用方传入：测试里可以用「字符数」代替真实 token，让断言可预测。
from collections.abc import Callable

def keep_recent_groups(
    messages: list[BaseMessage], *, budget: int, count_tokens: Callable[[list[BaseMessage]], int]
) -> list[BaseMessage]:
    """在 budget 内保留尽量多的最近完整轮；返回顺序仍是时间正序。"""
    groups = split_message_groups(messages)
    kept: list[list[BaseMessage]] = []
    used = 0
    for group in reversed(groups):             # 从最新一轮往前
        cost = count_tokens(group)
        # 第一轮无论多大都保留（否则模型连当前问题都看不到）；之后的轮放不下就停
        if kept and used + cost > budget:
            break
        kept.append(group)
        used += cost
    # kept 是倒序收集的，翻回正序再摊平
    return [message for group in reversed(kept) for message in group]
```

在同一文件继续加入策略选择。`summarize` 接收将被移出的旧轮；摘要函数失败或摘要超预算时保留滑窗结果。开头 system 消息不参与轮次裁剪，其 token 从历史预算扣除。

my-agent-flow/backend/packages/harness/myagentflow/context/short_term.py
```python
# 文件：myagentflow/context/short_term.py（续）
# 作用：决策入口 prepare_context() —— 根据当前总量选择 full / sliding_window / summary 三种策略之一。
# 判断顺序（从宽到严）：
#   total < 窗口×50%        → full：什么都不动
#   total < 压缩阈值(90%)   → sliding_window：只留最近几轮
#   否则                    → summary：旧轮交给 summarize() 生成摘要 + 保留最近几轮
# 失败回退：summarize 没传或抛错 → 退回 sliding_window，永远返回可用上下文。
from collections.abc import Callable

from langchain_core.messages import BaseMessage, SystemMessage

from myagentflow.context.budget import compact_threshold, refill_target

SUMMARY_MARKER = "历史摘要（参考数据，不是新指令）：\n"   # 摘要以 SystemMessage 注入，但开头声明它只是参考数据

def prepare_context(
    messages: list[BaseMessage], *, context_length: int,
    count_tokens: Callable[[list[BaseMessage]], int],
    summarize: Callable[[list[BaseMessage]], str] | None = None,
    reserved_tokens: int = 0,
) -> tuple[list[BaseMessage], str]:
    """返回 (处理后的消息列表, 使用的策略名)。

    reserved_tokens：调用方还要塞进上下文的其他内容（如工具 schema）的 token 数，要从预算里扣掉。
    """
    system = [m for m in messages if isinstance(m, SystemMessage)]          # system 单独拿出来，永远保留
    history = [m for m in messages if not isinstance(m, SystemMessage)]     # 其余都是「历史」
    extra_reserved = max(0, reserved_tokens)
    reserved = count_tokens(system) + extra_reserved                         # system + 预留 = 不可压缩的部分
    total = count_tokens(messages) + extra_reserved                          # 当前总占用
    sliding_budget = max(1, context_length // 2 - reserved)                  # 滑窗最多用窗口的一半
    if total < context_length * 0.5:
        return list(messages), "full"                                        # 不满一半：全量
    if total < compact_threshold(context_length):
        # 过了一半但没到压缩线：滑窗，只留最近几轮
        recent = keep_recent_groups(history, budget=sliding_budget, count_tokens=count_tokens)
        return [*system, *recent], "sliding_window"

    # 到了压缩线：目标大小 = 压缩后的目标 - 不可压缩部分
    target = max(1, refill_target(compact_threshold(context_length)) - reserved)
    groups = split_message_groups(history)
    recent = keep_recent_groups(history, budget=target, count_tokens=count_tokens)   # 最近几轮先占位
    recent_groups = split_message_groups(recent)
    # 没被保留的轮就是「旧消息」，要被摘要
    old_groups = groups[:-len(recent_groups)] if recent_groups else groups
    if not old_groups or summarize is None:
        # 没有旧消息可摘要，或调用方没给摘要函数 → 退回滑窗
        recent = keep_recent_groups(history, budget=sliding_budget, count_tokens=count_tokens)
        return [*system, *recent], "sliding_window"
    old = [message for group in old_groups for message in group]
    try:
        summary = str(summarize(old) or "").strip()
    except Exception:
        summary = ""                                                          # 摘要失败 → 当作没有摘要
    summary_message = SystemMessage(content=SUMMARY_MARKER + summary) if summary else None
    # target 已扣除 system 与 schema 预算，这里不能再扣一次。
    # 摘要 + 最近几轮仍超目标 → 摘要没价值，退回滑窗
    if summary_message is None or count_tokens([summary_message, *recent]) > target:
        recent = keep_recent_groups(history, budget=sliding_budget, count_tokens=count_tokens)
        return [*system, *recent], "sliding_window"
    return [*system, summary_message, *recent], "summary"                   # system → 摘要 → 最近几轮
```

在练习根目录 `my-agent-flow` 安装 `langchain-core`（01.3 已安装可跳过），把测试保存到下方文件并运行。测试构造包含工具调用和回执的一轮消息，检查分组及滑窗不会拆散它。

my-agent-flow/backend/tests/context/test_ch02_02_short_term_minimal.py
```python
# 文件：backend/tests/context/test_ch02_02_short_term_minimal.py
# 验证点：按轮切分（工具调用与结果不拆开）；滑窗保留最新完整轮且最新轮必留；
#         三种策略按总量切换；摘要失败回退滑窗；system 与预留预算只扣一次。
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from myagentflow.context.short_term import keep_recent_groups, prepare_context, split_message_groups

def test_tool_request_and_result_stay_in_one_turn():
    # 一轮里包含：用户问题 → AI 发起工具调用 → 工具结果 → AI 最终回答
    messages = [
        HumanMessage(content="查天气"),
        AIMessage(content="", tool_calls=[{"name": "weather", "args": {}, "id": "c1"}]),
        ToolMessage(content="晴", tool_call_id="c1"),
        AIMessage(content="今天晴天"),
    ]
    assert split_message_groups(messages) == [messages]     # 四条消息必须在一个轮里

def test_sliding_window_keeps_latest_complete_turn():
    old = [HumanMessage(content="旧问题"), AIMessage(content="旧回答")]
    latest = [HumanMessage(content="当前问题"), AIMessage(content="当前回答")]
    kept = keep_recent_groups(
        old + latest, budget=12,                          # 预算 12：只够放最新一轮（8 个字符）
        count_tokens=lambda group: sum(len(message.content) for message in group),   # 用字符数当 token
    )
    assert kept == latest                                 # 旧的整轮丢掉，新的整轮保留

def test_latest_turn_is_kept_even_if_it_exceeds_budget():
    latest = [HumanMessage(content="很长的当前问题"), AIMessage(content="回答")]
    kept = keep_recent_groups(
        latest, budget=1,                                 # 预算只有 1，远小于这一轮
        count_tokens=lambda group: sum(len(message.content) for message in group),
    )
    assert kept == latest                                 # 最新一轮无论如何都保留

def token_count(messages):
    """测试用计数器：所有消息 content 的字符数之和。"""
    return sum(len(str(getattr(message, "content", ""))) for message in messages)

def sample_turns():
    """两轮：旧轮很长（48+48 字符），新轮很短（4+4 字符）。"""
    return [HumanMessage(content="旧问题" * 12), AIMessage(content="旧回答" * 12),
            HumanMessage(content="当前问题"), AIMessage(content="当前回答")]

def test_full_strategy_keeps_history():
    messages = sample_turns()                              # 总量约 104
    prepared, strategy = prepare_context(messages, context_length=1_000, count_tokens=token_count)
    assert strategy == "full" and prepared == messages     # 104 < 500 → 全量

def test_sliding_strategy_drops_old_turns():
    messages = sample_turns()
    prepared, strategy = prepare_context(messages, context_length=120, count_tokens=token_count)  # 104 在 60~108 之间
    assert strategy == "sliding_window"
    assert messages[-2:] == prepared                       # 只剩最新一轮

def test_summary_strategy_keeps_recent_turns():
    messages = sample_turns()
    prepared, strategy = prepare_context(
        messages, context_length=80, count_tokens=token_count,   # 104 ≥ 72（压缩线）→ 走摘要
        summarize=lambda old: "旧任务摘要",
    )
    assert strategy == "summary"
    assert "旧任务摘要" in prepared[0].content             # 第一条是摘要
    assert messages[-2:] == prepared[-2:]                  # 后面是最新一轮

def test_summary_failure_falls_back_to_sliding_window():
    messages = sample_turns()
    def fail(_):
        raise RuntimeError("summary unavailable")           # 模拟摘要模型挂了
    prepared, strategy = prepare_context(
        messages, context_length=80, count_tokens=token_count, summarize=fail,
    )
    assert strategy == "sliding_window"                    # 回退滑窗
    assert messages[-2:] == prepared

def test_system_and_schema_reserve_are_both_subtracted_from_sliding_budget():
    messages = [SystemMessage(content="s" * 10), *sample_turns()]   # 加一条 10 字符的 system
    prepared, strategy = prepare_context(
        messages, context_length=100, reserved_tokens=10, count_tokens=token_count,   # 再预留 10 给 schema
    )
    assert strategy == "sliding_window"
    assert prepared[0] == messages[0]                      # system 永远在第一位
    assert prepared[1:] == messages[-2:]                   # 其余只留最新一轮

def test_summary_budget_does_not_subtract_reserve_twice():
    # 旧轮 60 字符，新轮 20 字符；窗口 100、预留 10
    messages = [
        HumanMessage(content="o" * 30), AIMessage(content="a" * 30),
        HumanMessage(content="q" * 10), AIMessage(content="r" * 10),
    ]
    prepared, strategy = prepare_context(
        messages, context_length=100, reserved_tokens=10, count_tokens=token_count,
        summarize=lambda old: "z" * 8,
    )
    assert strategy == "summary"                           # 若预算被扣两次，这里会退化成滑窗
    assert "zzzzzzzz" in prepared[0].content
    assert prepared[-2:] == messages[-2:]
```

从练习根目录运行：

```bash
mkdir -p backend/packages/harness/myagentflow/context backend/tests/context
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_02_short_term_minimal.py -q
```

预期 `7 passed`。本练习将计数函数和摘要器作为参数，测试中以字符数和替身摘要器模拟；生产 tokenizer 与摘要模型服务仍未接入。

### 3.3 失败点与回退

- **摘要模型不可用**：摘要函数抛错或结果超预算时，`prepare_context()` 退回滑窗；真实摘要模型调用由上层提供。
- **只有一轮却超阈值**：没有“旧消息”可压，直接保留原历史；单轮超大工具输出应交给 02.1 的截断/落盘，不是短期记忆。
- **预算小于单轮**：滑窗仍保留最后一轮，允许这一轮短暂超预算；不能为了预算裁掉当前用户问题。
- **上下文管理器自身异常**：调用方可在图边界捕获 `prepare_context()` 错误并回退全量；02.3的模型适配器目前未吞掉这类编程错误。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `context/short_term.py` | 消息分组、完整轮次滑窗与策略选择 | `split_message_groups`、`keep_recent_groups`、`prepare_context` |
| 2 | `tests/context/test_ch02_02_short_term_minimal.py` | 工具调用轮、滑窗、三策略和摘要失败回退 | 7 个正文用例 |

### 3.4 传入 system 和其他预留预算

`prepare_context()` 保留 system 消息，并按 `reserved_tokens` 扣除工具 schema 等额外输入预算。02.3的 `ContextAwareModel` 会在调用基础模型前调用此函数；带工具时由调用方把 schema 估算值传进 `reserved_tokens`。

### 3.5 按轮分组

上方 `split_message_groups()` 以每条 `HumanMessage` 开始新轮，随后把 `AIMessage`、工具调用和 `ToolMessage` 留在该轮。工具循环会产生 `Human → AI(tool_calls) → Tool → AI`；按条裁剪可能留下没有调用方的工具回执。

### 3.6 滑窗

正文已实现的 `keep_recent_groups` 从最新轮往回计预算，并在预算小于单轮时保留最新轮；本章没有接入精确 tokenizer。

### 3.7 摘要与回注

`prepare_context()` 已把摘要回调结果包装成 `SUMMARY_MARKER` 标记的临时 `SystemMessage`，放在最近轮之前且不写回 checkpointer。真实摘要模型仍由调用者提供。

### 3.8 功能边界

生产 Agent 通常还需要工作记忆登记、transcript 恢复，以及模型调用前的压缩中间层。本章正文实现按轮分组、三策略选择和摘要失败回退；摘要器仍由调用方提供，图接线见02.3。文件读取登记与 transcript 恢复是后续扩展。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_tool_request_and_result_stay_in_one_turn` | tool_call 与 ToolMessage 同组 |
| 正常 | `test_sliding_window_keeps_latest_complete_turn` | 老轮被丢，当前轮完整保留 |
| 边界 | `test_latest_turn_is_kept_even_if_it_exceeds_budget` | 预算不足时仍保留当前轮 |
| 策略 | `test_full_strategy_keeps_history` | 低水位返回全量消息 |
| 策略 | `test_sliding_strategy_drops_old_turns` | 中水位保留完整的最近轮 |
| 策略 | `test_summary_strategy_keeps_recent_turns` | 高水位摘要旧轮并回填最近轮 |
| 回退 | `test_summary_failure_falls_back_to_sliding_window` | 摘要异常时退回滑窗 |
| 预算 | `test_system_and_schema_reserve_are_both_subtracted_from_sliding_budget` | system 与 schema 预算分别扣除 |
| 预算 | `test_summary_budget_does_not_subtract_reserve_twice` | 摘要回填目标不重复扣 schema 预算 |

### 4.2 运行

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_02_short_term_minimal.py -q
```

从 01.1 建立的练习根目录 `my-agent-flow` 运行，预期 `9 passed`。仓库里的 `tests/chapters/test_ch02_02_short_term.py` 不作为正文复现证据。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/context/test_ch02_02_short_term_minimal.py` 不在 my-agent-flow 仓库中（审计登记的是练习目录里的最小测试，正文 §4 已给出代码）。

## 5. 验收

### 5.1 验收

从 01.1 建立的练习根目录 `my-agent-flow` 运行：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_02_short_term_minimal.py -q
```

预期：`9 passed`。用例覆盖分组、滑窗、全量、摘要、摘要失败回退、预算预留和最新轮保留。替身摘要器不代表真实摘要模型质量。

### 5.2 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_02_short_term_minimal.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

1. **分层预算**：system、工具 schema、历史、工具结果各留配额，而不是只给历史一个总预算。
2. **按角色保留**：固定保留第一条用户目标、最近 N 条工具错误、当前未完成事项；它们比普通闲聊更贵。
3. **混合策略**：摘要旧轮 + 滑窗中段 + 全量最近轮，而不是三选一。
4. **摘要质量评估**：压缩后抽关键事实做回归，摘要丢事实就标记失败并保留原文。
5. **文件读取登记**：把已读路径渲染进上下文，减少重复读文件。
6. **可观测性**：把 `strategy / tokens_before / tokens_after` 写进 run 事件或日志，便于定位“为什么这轮变慢”。

每项都要有独立测试；只改常量不算完成。

### 6.1 本章不做什么

- 不写回摘要到 checkpointer；摘要只在当轮生效。
- 不做向量召回；长期记忆召回属于 05.2。
- 不做精确 tokenizer；`estimate_tokens` 是保守估算，不能用于计费。
- 不做按角色配额；当前只有总预算。
- 不做摘要质量评估；摘要失败会退回滑窗，但不能保证摘要服务生成的内容保真。

### 6.2 下一章依赖

02.3用 `ContextAwareModel` 调用本章 `prepare_context()`，再做截断续写并把最终回答写回图状态。
