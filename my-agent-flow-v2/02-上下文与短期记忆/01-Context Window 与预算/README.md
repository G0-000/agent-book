# 第 02.1 章　Context Window 与预算

[章节目录](../README.md#1-功能与知识点) · **开始学习从这里进 → [学习卡 02.1](./学习卡-02.1.md)** · 上一章：[01.6 流式输出、重试与中断](../../01-最小可运行%20Agent/06-流式输出、重试与中断/README.md) · 下一章：[02.2 短期记忆：全量、滑窗、摘要](../02-短期记忆：全量、滑窗、摘要/README.md)

**一句话**：先算本轮能放多少 token，再决定哪些内容进上下文；工具输出超限保留头尾，特别大的落盘只回路径。

本章**新建 5 个代码文件 + 1 个包标记**、**改 1 个旧文件**（`graph.py` 加 `tool_result_tokens`），原门槛为 55 项，含前篇 12 项回归及本章 1 项准入边界，累计 **68 passed**。

## 0. 前置与目录结构

**前置**：01.5 的 `build_graph()` 与 tools 节点；01.1 的 `ModelConfig`。

**本章结束后你能**：

- 用 `estimate_tokens()` 估中英混合文本，并说出它为什么不能用于计费
- 算出任一窗口的压缩阈值、回填目标、四层配额
- 说清工具输出为什么保留头尾、为什么先落盘再截断
- 在 `build_graph` 上传 `tool_result_tokens`，看到大结果被缩小

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改）

```text
packages/harness/agentflowbot/
├── context/
│   ├── ⏩ __init__.py                   包说明
│   ├── ⏩ budget.py                     估算、阈值、回填、配额
│   └── ⏩ tool_tokens.py                工具输出计数入口
├── tools/
│   ├── ⏩ tool_output_truncation.py     头尾截断
│   └── ⏩ large_result_store.py         大结果落盘
└── agents/lead_agent/
    └── ✏️ graph.py                     build_graph(tool_result_tokens=...)；tools 节点接截断
tests/context/
└── ⏩ test_ch02_01_budget.py            7 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 1 | `context/budget.py` | 估算 token；压缩阈值 = min(窗口×0.9, 150k)；回填目标；四层配额 | `agents/compaction_trigger.py:20-24`（两个回填比例）；`context/compaction_token_utils.py`（计数） |
| 2 | `context/tool_tokens.py` | 工具输出计数入口（当前与文本同口径） | `context/tool_tokens.py` |
| 3 | `tools/tool_output_truncation.py` | 头尾截断 + 带 Warning 的截断 | `agents/context_compaction_core.py:85-88`（按字符切头尾） |
| 4 | `tools/large_result_store.py` | 超 1 万字符落盘，回 `<persisted-output>` 信封 | `tools/large_result_store.py:144 maybe_persist` |
| 5 | `agents/lead_agent/graph.py`（改） | `tool_result_tokens` 参数；tools 节点先落盘再截断 | 压缩中间件里的工具结果 prune |
| 6 | `tests/context/test_ch02_01_budget.py` | 7 个用例 | 无 |

## 1. 功能与知识点

### 1.1 三组数字

| 规则 | 公式 | 默认窗口 256k 时 |
|---|---|---|
| 压缩阈值 | `min(窗口 × 0.9, 150_000)` | `min(230_400, 150_000) = 150_000` |
| 压缩后回填（跨轮） | `阈值 / 1.22` | `122_950` |
| 压缩后回填（同轮再压） | `阈值 / 1.5` | `100_000` |

四层配额（总量 = 阈值）：system 15%、工具 schema 15%、工具结果 25%、历史拿剩余。

### 1.2 三个知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 估算 ≠ 计费 | `estimate_tokens` 的 docstring | 估算只用于「要不要压缩」；真实用量看供应商返回的 usage |
| system 和 schema 不截断 | `layered_quotas` 按需封顶 | 截掉半句规则，模型行为就变了；超限时由 01.3 的 `compose` 整段取舍 |
| 先落盘再截断 | `graph.py` tools 节点的顺序 | 先截断会毁掉原文，再落盘只能存残缺内容 |

## 2. 最小实现 {#implementation}

**顺序不许换**：先定数字规则 → 再给工具输出一个计数入口 → 再写截断 → 再写落盘 → 最后接图。

### 2.1 五步

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `context/budget.py` | `compact_threshold(256_000) == 150_000` | `agents/compaction_trigger.py:20-24` |
| 2 | `context/tool_tokens.py` | `count_tool_tokens("中文") == 2` | `context/tool_tokens.py` |
| 3 | `tools/tool_output_truncation.py` | 4000 个 x 截到 200 token，头尾都在 | `context_compaction_core.py:85-88` |
| 4 | `tools/large_result_store.py` | 2.4 万字符落成信封，再调一次命中同一文件 | `tools/large_result_store.py:144` |
| 5 | `graph.py` 加 `tool_result_tokens` | 大结果回灌后 ≤ 200 token | 压缩中间件的 prune |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `context/budget.py` | [01 预算规则](./01-预算规则.md) | `estimate_tokens`、`count_message_tokens`、`compact_threshold`、`should_compact`、`refill_target`、`layered_quotas` |
| `context/tool_tokens.py` | [02 工具输出计数](./02-工具输出计数.md) | `count_tool_tokens` |
| `tools/tool_output_truncation.py` | [03 头尾截断](./03-头尾截断.md) | `truncate_text_to_token_budget`、`formatted_truncate_tool_output` |
| `tools/large_result_store.py` | [04 大结果落盘](./04-大结果落盘.md) | `maybe_persist`、`is_persisted_output_content`、`THRESHOLD_CHARS` |
| `agents/lead_agent/graph.py`（改） | [05 图接预算](./05-图接预算.md) | `build_graph(tool_result_tokens=)`、tools 节点 |
| `tests/context/test_ch02_01_budget.py` | [06 测试-七个用例](./06-测试-七个用例.md) | 7 个用例 |

### 2.3 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 字符估算 vs tiktoken | 字符估算 | 不同文本和模型可能高估或低估 | 接真实模型并要求精确预算时 |
| 截断循环 vs 一次算准 | 循环试切 | 最坏情况多算几次 token | 文本特别大时改成二分 |

在 [01 预算规则](./01-预算规则.md#request-admission) 完成阈值模块后，继续保存同页的 `AgentFlowBot/backend/packages/harness/agentflowbot/context/model_request_token_estimate.py`。从 [06 测试](./06-测试-七个用例.md) 同时创建 `AgentFlowBot/backend/tests/context/test_request_budget.py`，验证输入与输出预留之和恰好等于窗口。

## 3. 内嵌测试

### 3.1 覆盖矩阵（7 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_context_threshold_and_quotas` | 阈值超过绝对上限；配额算错 | `150_000`、`90_000`、`8_800` |
| 2 | `test_estimate_tokens_counts_cjk_as_one_and_ascii_as_third` | 中文按英文算；漏算 `tool_calls` 参数 | `"中文"→2`、`"abc"→1`、tool_calls 参数 `→8` |
| 3 | `test_truncation_keeps_head_tail_within_budget` | 截断丢头或丢尾；结果仍超预算 | 头尾都在、含 `middle omitted`、≤200；预算 0 返回空串 |
| 4 | `test_formatted_output_stays_within_token_budget` | Warning 头把预算撑爆 | 含 `Warning: truncated output` 且 ≤200 |
| 5 | `test_large_output_is_saved_once` | 重复落盘；对信封再落盘 | 两次信封一致；读回原文一致；信封不再套娃 |
| 6 | `test_unwritable_dir_falls_back_to_summary` | 磁盘不可写炸图 | 无信封、≤200 token |
| 7 | `test_graph_shrinks_tool_output_with_budget` | 图里没接预算 | 无预算原文进状态；有预算 ≤200 |

**60 + 7 + 1 = 68 passed（原门槛 55）**。

## 4. 验收

```bash
cd AgentFlowBot/backend
make test      # 68 passed
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 budget.py | ✅ | 用例 1、2 |
| 2 tool_tokens.py | ✅ | 用例 2 |
| 3 截断 | ✅ | 用例 3、4 |
| 4 落盘 | ✅ | 用例 5、6 |
| 5 接图 | ✅ | 用例 7 |

## 5. 完整化与边界 {#audit-cache-diagnostics}

### 5.1 坑：估算低估 → 请求被厂商拒

`estimate_tokens` 对英文按 3 字符 1 token，代码、JSON、URL 的实际编码长度可能更高。低估会让 `should_compact` 判「不用压」，请求发出去才 400。**修法**：接真实模型时先跑一轮长对话，对比供应商返回的 `usage` 与估算值，偏差大就改估算口径或换 tiktoken。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 完整对话压缩器 | 只定数字规则 | 02.2 |
| 真实 tokenizer | 多一个依赖 | 09 篇 |
| 旧文件清理 | 落盘文件会越积越多 | 03 篇 |
| LLM 摘要落盘内容 | 先有信封够用 | 03 篇 |

### 5.3 下一章依赖

02.2 的 `prepare_context()` 直接 import 本章的 `compact_threshold` 与 `refill_target`；`count_tokens` 参数由调用方传，本章的 `count_message_tokens` 是默认实现。
