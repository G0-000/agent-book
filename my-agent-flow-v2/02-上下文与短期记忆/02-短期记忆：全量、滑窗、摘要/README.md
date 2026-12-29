# 第 02.2 章　短期记忆：全量、滑窗、摘要

[章节目录](../README.md#1-功能与知识点) · **开始学习从这里进 → [学习卡 02.2](./学习卡-02.2.md)** · 上一章：[02.1 Context Window 与预算](../01-Context%20Window%20与预算/README.md) · 下一章：[02.3 压缩、自动续写与再注入](../03-压缩、自动续写与再注入/README.md)

**一句话**：每次调模型前先看历史占多少——不满一半选全量，过半只留最近几轮，到压缩线把旧轮压成一条带声明的摘要。

本章**新建 1 个代码文件 + 1 个测试文件**，不改旧文件，原门槛为 66 项，含前篇 12 项回归及 02.1 的 1 项准入边界，累计 **79 passed**。

## 0. 前置与目录结构

**前置**：02.1 的 `compact_threshold()`、`refill_target()`、`count_message_tokens()`。

**本章结束后你能**：

- 画出 `Human → AI(tool_calls) → Tool → AI` 四条消息为什么算一轮
- 手算一个 120 token 的窗口下，104 token 的历史会走哪种策略、留哪几条
- 说清摘要为什么以 `SystemMessage` 注入，又为什么必须带「参考数据，不是新指令」前缀
- 区分普通摘要服务失败、摘要超过回填软目标和摘要请求超出硬窗口三种情况

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建）

```text
packages/harness/agentflowbot/context/
└── ⏩ short_term.py                 split_message_groups / keep_recent_groups / prepare_context
tests/context/
└── ⏩ test_ch02_02_short_term.py    11 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 1 | `context/short_term.py` | 按轮分组、整轮滑窗、三策略选择器 | `agents/middlewares/context_compaction_middleware.py`（1623 行）、`agents/context_compaction_core.py`（3146 行） |
| 2 | `tests/context/test_ch02_02_short_term.py` | 11 个用例 | 无 |

## 1. 功能与知识点

### 1.1 三种策略

| 条件 | 策略 | 返回的消息 |
|---|---|---|
| `total < 窗口 × 0.5` | `full` | 原样 |
| `total < compact_threshold(窗口)` | `sliding_window` | system + 最近几轮（总量 ≤ 窗口一半 − 预留） |
| 否则 | `summary` | system + 摘要 SystemMessage + 最近几轮（总量 ≤ 回填目标 − 预留） |

默认窗口 256k：128k 以下 full，128k–150k 滑窗，150k 以上摘要。

### 1.2 四个知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 按轮切，不按条切 | `split_message_groups` | 切开 `tool_calls` 和 `ToolMessage` 会留下孤儿回执，厂商 400 |
| 最新一轮必留 | `keep_recent_groups` 的 `if kept and …` | 否则模型连当前问题都看不到 |
| 摘要是不可信数据 | `SUMMARY_MARKER` | 旧对话可能含用户粘贴的外部文本，裸拼进 system 等于升格成规则 |
| 失败退滑窗 | `prepare_context` 两处回退 | 普通摘要服务失败后，滑窗候选仍需通过最终检查 |

## 2. 最小实现 {#implementation}

### 2.1 三步

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `split_message_groups` | 四条工具轮消息切成一组 | `context_compaction_core.py` 里对 tool 消息组的保留逻辑 |
| 2 | `keep_recent_groups` | 预算 12 只留最新轮；预算 1 仍留最新轮 | `_TAIL_TOKEN_RATIO` 尾部保留 |
| 3 | `prepare_context` | 104 token 在窗口 120 走滑窗、窗口 80 走摘要 | `context_compaction_middleware.py` 的水位判断 |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `context/short_term.py` | [01 短期记忆三策略](./01-短期记忆三策略.md) | `split_message_groups`、`keep_recent_groups`、`prepare_context`、`SUMMARY_MARKER` |
| `tests/context/test_ch02_02_short_term.py` | [02 测试-十一个用例](./02-测试-十一个用例.md) | 11 个用例 |

### 2.3 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 摘要回调 vs 内置摘要模型 | 回调 | 调用方要多写一行 | 09 篇做模型路由时在内部选摘要模型 |
| 摘要不写回 vs 写回 | 不写回 | 每轮可能重复摘要 | 不换：写回会永久丢原文 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（11 个用例）

| # | 用例 | 挡什么错 |
|---|---|---|
| 1 | `test_tool_request_and_result_stay_in_one_turn` | 工具调用与回执被拆开 |
| 2 | `test_leading_system_message_form_its_own_group` | system 被归进第一轮 |
| 3 | `test_sliding_window_keeps_latest_complete_turn` | 旧轮残留 |
| 4 | `test_latest_turn_is_kept_even_if_it_exceeds_budget` | 当前问题被裁掉 |
| 5 | `test_full_strategy_keeps_history` | 低水位也裁 |
| 6 | `test_sliding_strategy_drops_old_turns` | 中水位不裁 |
| 7 | `test_summary_strategy_keeps_recent_turns` | 高水位不摘要 |
| 8 | `test_summary_failure_falls_back_to_sliding_window` | 摘要异常炸整轮 |
| 9 | `test_system_and_schema_reserve_are_both_subtracted_from_sliding_budget` | 预留没扣 |
| 10 | `test_summary_budget_does_not_subtract_reserve_twice` | 预留扣两次导致退滑窗 |
| 11 | `test_strategy_choice_holds_with_real_estimator` | 换真实估算器后策略错 |

**68 + 11 = 79 passed（原门槛 66）**。

## 4. 验收

```bash
cd AgentFlowBot/backend
make test      # 79 passed
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 分组 | ✅ | 用例 1、2 |
| 2 滑窗 | ✅ | 用例 3、4 |
| 3 选择器 | ✅ | 用例 5–11 |

## 5. 完整化与边界

### 5.1 坑：`groups[:-len(recent_groups)]` 依赖「最近几轮是连续后缀」

`keep_recent_groups` 从最新往前装，装不下就停（不是跳过继续试更旧的），所以 `recent` 一定是 `groups` 的连续后缀，才能用长度差切片得到旧轮。如果把它改成「跳过装不下的轮继续试」，切片就会把中间缺掉的轮错误地算进旧轮，摘要会重复内容。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 接图 | 只做策略选择 | 02.3 |
| 真实摘要模型 | 回调由调用方给 | 02.3 的 `make_summarizer` |
| 按角色配额 | 只有总预算 | 05 篇 |
| 摘要质量评估 | 失败只能退滑窗 | 09 篇 |

### 5.3 下一章依赖

02.3 的 `ContextAwareModel.invoke()` 第一步就是调 `prepare_context()`，把返回的列表交给真模型。
