# 第 02.3 章　压缩、自动续写与再注入

[章节目录](../README.md#1-功能与知识点) · **开始学习从这里进 → [学习卡 02.3](./学习卡-02.3.md)** · 上一章：[02.2 短期记忆](../02-短期记忆：全量、滑窗、摘要/README.md) · 下一章：[02.4 上下文注入与提示注入防御](../04-上下文注入与提示注入防御/README.md)

**一句话**：把 02.2 的预算判断和「回答被截断就自动续写」包成一个模型适配器，图把它当普通模型用；再用 checkpointer 让第二轮自动带上第一轮。

本章**新建 1 个代码文件 + 4 个测试文件**、**改 3 个旧文件**（`graph.py`、`cli/main.py`、`model_config.py`），原门槛为 66 → 78。承接前篇 12 项回归，另加轮次边界 5 项和适配器流式 4 项、准入 7 项，累计 106 项。

## 0. 前置与目录结构

**前置**：02.2 `prepare_context()`；01.5 `build_graph()`；01.2 `list_messages()` / `append_message()`。

**本章结束后你能**：

- 说清为什么用适配器包模型，而不是改图的 model 节点
- 只凭 `response_metadata.finish_reason` 判断是否续写，并说出为什么不看回答长度
- 解释为什么摘要只进模型输入，而启用 checkpointer 后下一轮能读到合并答复
- 用 `make context` 看到本轮用了哪种策略
- 把 `InMemorySaver()` 传给 `build_graph`，第二轮 invoke 自动带回第一轮

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改）

```text
packages/harness/agentflowbot/
├── context/
│   └── ⏩ continuation.py            needs_continuation / continue_truncated_answer / make_summarizer / ContextAwareModel
├── config/
│   └── ✏️ model_config.py            +context_length
├── agents/lead_agent/
│   └── ✏️ graph.py                   +checkpointer；run_once(history=)
└── cli/
    └── ✏️ main.py                    _context_aware / _selected_model_config；run --thread；context 子命令
tests/context/
├── ⏩ test_ch02_03_continuation.py    原阶段 12 项
├── ⏩ test_ch02_03_turn_boundaries.py    轮次回归 5 项
└── ⏩ test_ch02_03_stream_context.py     适配器流式回归 4 项
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 1 | `context/continuation.py` | 截断判定、续写、摘要器工厂、`ContextAwareModel` | `agents/compaction_trigger.py`、`agents/middlewares/context_compaction_middleware.py` |
| 2 | `config/model_config.py`（改） | 加 `context_length` 字段 | `config/model_config.py` 的窗口字段 |
| 3 | `agents/lead_agent/graph.py`（改） | `build_graph(checkpointer=)`、`run_once(history=)` | `agents/thread_state.py:77 ThreadState` + checkpointer |
| 4 | `cli/main.py`（改） | `run --thread`、`context` 子命令 | `app/gateway/routers/chat.py` → `build_graph` |
| 5 | `tests/context/test_ch02_03_continuation.py` | 12 个用例 | 无 |

## 1. 功能与知识点

### 1.1 一次 `invoke` 里发生了什么

```text
graph model 节点 → ContextAwareModel.invoke(messages)
                      1. prepare_context()  按 02.2 的水位选 full / sliding_window / summary
                      2. model.invoke(prepared)
                      3. needs_continuation(first)?  → 是则追发「继续」最多 2 次，拼接
                      → 返回一条 AIMessage → add_messages 追加进 state
```

### 1.2 五个知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 适配器而不是改节点 | `ContextAwareModel` 有 `invoke` / `bind_tools` | 图只认「有 invoke 的对象」；预算、摘要、续写与图解耦 |
| 截断只认协议字段 | `needs_continuation` | 短回答可能是正常结束，长回答可能刚好写完 |
| 有 `tool_calls` 不续写 | `needs_continuation` 第一行 | 要调工具 ≠ 被截断，交给 01.5 的工具循环 |
| 续写带上全部已生成内容 | `conversation = [*messages, first]` | 模型要看到自己写过什么才能不重复 |
| 续写有上限 | `max_continuations=2` | 「永远说被截断」的模型会让这一轮无限调用 |

### 1.3 再注入：摘要只进当轮输入

| 做法 | 好处 | 代价 |
|---|---|---|
| 摘要写回 checkpointer | 下一轮不用再摘要 | 原文永久丢失；摘要错了无法回溯 |
| **本章：不写回** | 原文完整保留，每轮重新选择策略 | 每轮可能重复摘要一次 |

## 2. 最小实现 {#implementation}

### 2.1 五步

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `needs_continuation` + `continue_truncated_answer` | 两段拼成 `开头前半` | `context_compaction_middleware.py` 里的续写分支 |
| 2 | `make_summarizer` | 替身收到摘要指令和旧轮文本 | `context/tool_result_summarizer.py` |
| 3 | `ContextAwareModel` | 旧轮被摘要、摘要进当轮输入 | 同上 |
| 4 | `graph.py` 加 `checkpointer`、`run_once(history=)` | 第二轮 state 有四条 | `agents/thread_state.py:77` |
| 5 | CLI：`run --thread`、`context` | 两次 `run-t` 后 `history` 有 4 条 | `app/gateway/routers/chat.py` |
| 6 | 12 个原用例 + 回归 | 106 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `context/continuation.py` | [01 截断续写与上下文模型](./01-截断续写与上下文模型.md) | `CONTINUATION_PROMPT`、`needs_continuation`、`continue_truncated_answer`、`make_summarizer`、`ContextAwareModel` |
| `agents/lead_agent/graph.py` + `config/model_config.py`（改） | [02 图接检查点](./02-图接检查点.md) | `build_graph(checkpointer=)`、`run_once(history=)`、`ModelConfig.context_length` |
| `cli/main.py`（改） | [03 命令行-会话与窗口](./03-命令行-会话与窗口.md) | `_context_aware`、`_selected_model_config`、`run_agent`、`context` 子命令 |
| `tests/context/test_ch02_03_continuation.py` | [04 测试-十二个用例](./04-测试-十二个用例.md) | 12 个用例 |

### 2.3 三个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 适配器 vs middleware 链 | 一个类 | 少了中间件的顺序、短路、可观测 | 03.2 做中间件链时把适配器拆成两个 middleware |
| 摘要器 = 主模型 | 不加配置 | 摘要质量和成本绑定主模型 | 09 篇加模型路由 |
| CLI 会话用自建消息表 | 复用 01.2 | 只存 user/assistant，工具轮不落库 | 04 篇用 checkpointer 持久化 |

在 [01 模型适配器](./01-截断续写与上下文模型.md) 将 `request_budget` 接入首调、内置摘要和续写，在 [04 测试](./04-测试-十二个用例.md) 保存 `AgentFlowBot/backend/tests/context/test_guarded_adapter.py`。若在模型看到超长 schema 后才报错，检查绑定的完整定义是否送进最后一次 `check`。

## 3. 内嵌测试

### 3.1 覆盖矩阵（12 个用例）

| # | 用例 | 挡什么错 |
|---|---|---|
| 1 | `test_length_response_continues_and_joins_text` | 截断不续写 / 两段不拼 |
| 2 | `test_second_continuation_keeps_all_previous_generated_text` | 第二次续写丢了前文 |
| 3 | `test_normal_finish_and_tool_calls_do_not_continue` | `stop` / tool_calls / 无元数据也续写 |
| 4 | `test_tool_call_returned_during_continuation_is_preserved` | 续写途中要调工具却丢了 `tool_calls` |
| 5 | `test_continuation_count_is_bounded` | 无限续写 |
| 6 | `test_graph_saves_final_answer_for_next_turn` | 图里存的是半截回答 |
| 7 | `test_graph_summarizes_old_turn_and_reinjects_summary` | 旧轮没被摘要 / 摘要没进输入 |
| 8 | `test_summary_is_not_written_back_to_checkpoint` | 摘要污染 checkpoint |
| 9 | `test_tool_schema_reserve_reaches_context_adapter_before_graph_model_call` | schema 没计入预算 |
| 10 | `test_checkpointer_restores_history_without_adapter` | checkpointer 没生效 / thread 互串 |
| 11 | `test_make_summarizer_calls_model_and_returns_text` | 摘要器没调模型 |
| 12 | `test_cli_run_with_thread_persists_both_turns` | CLI 会话没落库 |

**原门槛 66 + 12 = 78；含 28 项回归，累计 106 passed**（02.1–02.3 原阶段共 30 项）。

## 4. 验收

```bash
cd AgentFlowBot/backend
make test      # 106 passed（原门槛 78 + 同步 2 + 流式 10 + 轮次 5 + 上下文流式 4 + 准入 7）
make lint

export AGENTFLOWBOT_DB_PATH="$(mktemp -d)/demo.sqlite"
make run-t q="第一句" t=demo
make context q="第二句" t=demo w=60      # stderr：窗口 60 token，本轮策略：sliding_window
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 续写 | ✅ | 用例 1–5 |
| 2 适配器 | ✅ | 用例 6–9 |
| 3 checkpointer | ✅ | 用例 10 |
| 4 CLI | ✅ | 用例 12 |

## 5. 完整化与边界

### 5.1 坑：`build_graph(model.bind_tools(...))` 与适配器的 `bind_tools` 顺序

run 和 stream 先由 _context_aware 调用适配器的 bind_tools，绑定工具并登记 schema 预算，再传 bind_tools=False 给 build_graph。若在编译图时再次绑定，适配器会用缺省值 0 覆盖预留，给历史消息多分空间。

### 5.2 坑：续写后的 `AIMessage` 没有id

`continue_truncated_answer` 合成的新 `AIMessage` 没有 `id`。LangGraph 的 `add_messages` 对没有 id 的消息会自动分配，所以不会覆盖原消息；但如果把自己写的 `id=first.id` 塞进去，就会把首段替换掉，看起来像「续写没发生」。

### 5.3 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 摘要写回 checkpointer | 原文会永久丢失 | 不做 |
| 工具循环中的截断续写 | 有 `tool_calls` 时交给工具节点 | 03 篇 |
| 摘要失败冷却 | 先有回退够用 | 09 篇 |
| 压缩事件 | 没有事件总线 | 03.2 |

### 5.4 下一章依赖

02.4 把长期记忆块经 `build_system_prompt(memory_block=...)` 送进同一张图；本章的 `ContextAwareModel` 会把它当 system 消息计入预算、永远保留。
