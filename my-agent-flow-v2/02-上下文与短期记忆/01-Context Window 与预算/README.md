# 第 02.1 章　Context Window 与预算

[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · 输入预算与输出预留](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_context_engineering/02_context_window.md)

**知识点**　系统指令、用户输入、历史、tool schema 和工具结果都会占用模型输入空间。先给输出保留额度，再为可删部分分配预算。

**动手观察**　把 02 篇里 limit 从 18 改成 17，验证最近一轮整体被裁掉；对照原仓的估算入口查工具定义在哪计入。

> 历史状态（未由本轮复跑）：样板章（正文按六节写完；预算组件已通过 `ContextManager` 接进图，接线边界见 §6）。
> 当前重编排状态：章内知识/代码描述与下方测试结果属于历史记录，本轮未复跑本章测试；文章拆分和导航不代表本章已验收。当前统计见[覆盖矩阵](../../重编排框架与覆盖矩阵.md#四类进度账本)；本人学习进度待本人确认。
> 所属：第 02 篇　上下文与短期记忆

本章 EvoFlow 源码阅读顺序为 [`h:context/model_request_token_estimate.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/context/model_request_token_estimate.py)、[`h:context/capability_token_estimate.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/context/capability_token_estimate.py)、[`h:context/tool_tokens.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/context/tool_tokens.py)。[仿写文件与测试索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md#按章对照源码与仿写证据)

## 1. 功能与知识点

### 功能

在调用模型前回答三个问题：这轮上下文有多大、什么时候必须压缩、压缩后能回填多少；在工具输出进入上下文前回答：超长结果截断还是落盘。

这是两个入口，共用一个预算概念：

- **模型上下文预算**：`estimate_tokens` → `compact_threshold` → `should_compact` → `refill_target`。
- **工具输出预算**：`count_tool_tokens` → `truncate_text_to_token_budget` 或 `maybe_persist`。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| Context window 不等于可用预算 | 模型写 256K，但超过 150K 就压缩；阈值取「比例」和「绝对上限」的较小值 | `compact_threshold(256_000) == 150_000`，`compact_threshold(100_000) == 90_000` |
| 估算宁可高估 | 中文按 1 字 1 token，英文按约 3 字符 1 token | 同一段中英混排，估算值不低于真实分词上限 |
| 压缩后不能立刻再超 | 回填目标 = 阈值 / 1.22（跨轮）或 / 1.5（同轮） | `refill_target(150_000) < 150_000` |
| 截断要保头尾 | 头是命令/错误摘要，尾是最新输出；中间只放省略标记 | 输出以 `HEAD` 开头、`TAIL` 结尾，含 `tokens truncated` |
| 大结果不硬塞上下文 | 超过字符阈值落盘，返回 `<persisted-output>` 信封 | 信封含路径，原文件内容与输入一致 |

**最小验收**：构造 20K 字符工具输出 → 200 token 预算截断 → 头尾保留且 token 不超预算；再构造 20K 字符结果 → 落盘 → 返回信封。

## 2. 最小调用链

### 2.1 模型上下文预算

```mermaid
flowchart TD
    A[本轮 messages + 工具结果] --> B[estimate_tokens]
    B --> C{should_compact?}
    C -- 否 --> D[直接调用模型]
    C -- 是 --> E[触发压缩]
    E --> F[refill_target 计算回填上限]
    F --> G[压缩后按预算回填]
```

关键参数：

- `DEFAULT_CONTEXT = 256_000`：模型没写窗口时的保守估值。
- `AUTO_COMPACT_RATIO = 0.9`：留 10% 给压缩本身。
- `ABSOLUTE_CAP = 150_000`：实测超过后 TTFT 从 2s 级飙到 10s 级。
- `POST_COMPRESS_REFILL = 1.22`、`SAME_TURN_REFILL = 1.5`：回填到阈值的 1/1.22 或 1/1.5。

### 2.2 工具输出预算

```mermaid
flowchart TD
    A[工具返回 raw] --> B[count_tool_tokens]
    B --> C{超 max_tokens?}
    C -- 否 --> D[原样返回]
    C -- 是 --> E{字符数超落盘阈值?}
    E -- 否 --> F[truncate_text_to_token_budget 中间截断]
    E -- 是 --> G[maybe_persist 落盘]
    G --> H[返回 persisted-output 信封]
```

注意顺序：先判断是否超 token 预算，再决定截断；落盘判断看字符数，避免每次大结果都做 token 计数。

### 2.3 失败点

- 空文本：`estimate_tokens("") == 0`；截断函数返回空串，不抛异常。
- `max_tokens <= 0`：截断返回空串，调用方必须自己决定是否报错。
- 预算小到放不下头尾：退化为固定头部 + 提示，不能返回空串。
- 落盘目录不可写：`OSError` 时退回截断摘要，不阻断工具调用。
- 重复落盘：文件名含内容哈希，同一内容重放命中同一文件，不互相覆盖。

## 动手复刻

本节的实作步骤已独立成文：[打开独立实作文章](./动手实现.md)。旧的 `#动手复刻` 锚点保留，旧链接仍可到达本入口。
## 3. 代码创建

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `context/budget.py` | 估算、阈值、是否压缩、回填目标 | `estimate_tokens`、`compact_threshold`、`should_compact`、`refill_target` |
| 2 | `context/tool_tokens.py` | 工具输出 token 计数与字符/ token 换算 | `count_tool_tokens` |
| 3 | `tools/tool_output_truncation.py` | 中间截断、带原始计数的格式化头 | `truncate_text_to_token_budget`、`formatted_truncate_tool_output` |
| 4 | `tools/large_result_store.py` | 超阈值落盘、信封、清理 | `maybe_persist`、`is_persisted_output_content` |
| 5 | `context/short_term.py` | 每轮按预算选策略并在图上生效 | `ContextManager.prepare` |

### 3.1 阈值与回填

```python
# 目录：backend/packages/harness/myagentflow/context/；文件：backend/packages/harness/myagentflow/context/budget.py（阅读示意，不作整文件替换）
DEFAULT_CONTEXT = 256_000
AUTO_COMPACT_RATIO = 0.9
ABSOLUTE_CAP = 150_000
POST_COMPRESS_REFILL = 1.22
SAME_TURN_REFILL = 1.5


def compact_threshold(context_length: int = DEFAULT_CONTEXT) -> int:
    """压缩触发阈值：上下文比例与绝对上限取较小值。"""
    by_ratio = int(context_length * AUTO_COMPACT_RATIO)
    return min(by_ratio, ABSOLUTE_CAP)


def refill_target(threshold: int, same_turn: bool = False) -> int:
    """压缩后的回填目标：按同轮/跨轮比例把阈值换算成可用预算。"""
    ratio = SAME_TURN_REFILL if same_turn else POST_COMPRESS_REFILL
    return int(threshold / ratio)
```

这里最容易讲错的是“窗口 256K 就能用 256K”。绝对上限的存在说明：预算是延迟/成本约束，不是模型容量。

### 3.2 中间截断

**EvoFlow 源码摘录：** `/Users/main/EvoFlow/backend/packages/harness/evoflow/tools/tool_output_truncation.py:11-49`。上游通过 token 预算和二分查找裁剪，并为截断标记预留预算；此段是教学版裁剪逻辑。

```python
# 目录：backend/packages/harness/myagentflow/tools/；文件：backend/packages/harness/myagentflow/tools/tool_output_truncation.py（阅读示意，不作整文件替换）
def truncate_text_to_token_budget(text: str, max_tokens: int) -> str:
    """中间截断到 max_tokens：保留头尾，中间放省略标记。"""
    raw = str(text or "")
    if not raw or max_tokens <= 0:
        return ""
    if count_tool_tokens(raw) <= max_tokens:
        return raw

    omitted = max(0, count_tool_tokens(raw) - max_tokens)
    marker = f"... {omitted} tokens truncated ..."

    lo, hi = 0, len(raw)
    head_len = 0
    while lo <= hi:
        mid = (lo + hi) // 2
        head = raw[:mid]
        tail = raw[len(raw) - mid:] if mid < len(raw) else ""
        candidate = f"{head}\n\n{marker}\n\n{tail}" if tail else f"{head}\n\n{marker}"
        if count_tool_tokens(candidate) <= max_tokens:
            head_len = mid
            lo = mid + 1
        else:
            hi = mid - 1
    ...
```

用二分而不是按比例切：token 估算随字符单调增，二分能保证最终结果不超预算。

### 3.3 落盘信封

**EvoFlow 源码摘录：** `/Users/main/EvoFlow/backend/packages/harness/evoflow/tools/large_result_store.py:144-206`。沿用 maybe_persist 的落盘/引用思路；省略上游 feature/config gate、线程引用登记、摘要封装和 OSError 回退。

```python
# 目录：backend/packages/harness/myagentflow/tools/；文件：backend/packages/harness/myagentflow/tools/large_result_store.py（阅读示意，不作整文件替换）
def maybe_persist(content, tool_name, tool_call_id, *, thread_id=None) -> str:
    n = len(content)
    if n <= THRESHOLD_CHARS or is_persisted_output_content(content):
        return content

    content_hash = hashlib.md5(content.encode("utf-8")).hexdigest()[:12]
    filename = f"{tool_name}_{tool_call_id}_{content_hash}.txt"
    filepath = store_dir / filename
    try:
        _prune_old_files(store_dir)
        filepath.write_text(content, encoding="utf-8")
        return _format_persisted_output_envelope(...)
    except OSError:
        return content[:SUMMARY_MAX_CHARS] + f"\n\n… [persist failed, total {n:,} chars]"
```

信封只给路径和摘要，不把大内容重新塞回上下文；模型需要细节时再读文件。

## 4. 测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 阈值 | `test_cap_beats_ratio` | 大窗口被 150K 截住，小窗口按 90% 算 |
| 回填 | `test_refill` | 回填目标小于阈值，同轮更保守 |
| 截断 | `test_truncate_middle` | 头尾保留、含省略标记、token 不超预算 |
| 落盘 | `test_persist_large` | 信封、路径、原文件内容、重复调用 |
| 边界（建议补） | `truncate_text_to_token_budget("", 0)` | 空输入/零预算返回空串，不抛异常 |
| 失败（建议补） | monkeypatch 写文件抛 `OSError` | 返回摘要，不阻断工具调用 |

### 4.2 运行

工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch03_04_budget.py tests/chapters/test_ch02_01_layered.py -q
```

基线共 7 个用例。新增三项断言覆盖分层配额总量、旧工具结果裁剪和 `prepare` 的历史配额。

## 5. 完整化

`context/budget.py` 的 `layered_quotas` 将阈值分给 system、工具 schema 和历史等组成部分。`ContextManager.prepare` 接收 `tool_tokens`，按历史配额选策略，并经 `prune_tool_results` 裁剪旧轮的工具结果，保留最近一组消息。对应的模型前装配在 `agents/lead_agent/graph.py`。

逐步补完整结果引用回读、统一工具输出落盘与预算观测。成本用模型实际 usage 计算，预算估算用于决策与告警。

## 6. 边界与验收

先用覆盖矩阵中的中英文本和大工具结果跑基础用例，再用分层用例检查配额与最近一组消息。期望 7 项通过。失败时分别检查阈值、工具 schema 估算、历史预算以及落盘目录的写权限。落盘信封当前仅有组件用例。

### 下一章依赖

02.2 的短期记忆策略要用本章的预算：全量/滑窗/摘要不是三种文风，而是三种“在预算内保留什么”的选择。


## 审计补充：前缀缓存命中诊断 {#audit-cache-diagnostics}

上游 `observability/cache_metrics.py::diagnose_cache_hit` 根据供应商 usage/cache token 诊断命中，`inspect_request_cache_risks` 检查请求缓存风险；`queries.py` 与 `summaries.py` 有调用点。输入是用量指标和请求特征，输出分类/风险说明；供应商未报告应是 unknown，不能记成零命中，冷启动写入也要与命中区分。仿写 `context/budget.py` 和 `observability/trace.py` 分别做预算与轨迹，没有相等的供应商缓存诊断。本轮未用真实供应商数据验证。详见[覆盖矩阵 02.1/09.6](../../重编排框架与覆盖矩阵.md)。

源码锚点：[命中诊断](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/observability/cache_metrics.py#L184)、[请求风险诊断](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/observability/cache_metrics.py#L91)、[queries 调用点](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/observability/queries.py#L1373)。
