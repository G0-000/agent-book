# 第 04 篇　运行状态与持久化

[上一篇](../03-工具与行动/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../05-长期记忆与资产/README.md)

**一句话**：把「内存里的东西」换成「表里的行」：消息按 seq 接续、轮次状态可续跑、运行有生命周期、会话能冻结成分享快照。

本篇在 `AgentFlowBot` 新建 **3 个模块**（`agents/checkpointer/state_store.py`、`runtime/runs.py`、`persistence/share.py`），不改旧文件，收口线从 132 涨到 **144 passed**。

## 0. 前置与目录结构

**前置**：03 篇全部；01.2 的 `db.py` / `chat_message_repositories.py` / `session_repositories.py`。

**本篇结束后你能**：

- 用环境变量把内存库换成文件库，模拟进程退出再回读
- 用 `message_to_dict` / `messages_from_dict` 存取消息，并说出为什么不能 `model_dump`
- 让一轮被中断的对话续跑且不重复写用户消息
- 说清检查点是轮次级：崩溃那一轮内部消息会丢、续跑会重做工具
- 用 `RunRegistry` 走完 running → finished / failed / cancelled 并读事件
- 导出会话算摘要，冻结成分享快照并用 token 解析

**本篇目录结构**（相对 `AgentFlowBot/`；⏩ 本篇新建，✏️ 本篇修改，✅ 已有）

```text
AgentFlowBot/backend/
├── packages/harness/agentflowbot/
│   ├── ✅ persistence/db.py               04.1 复用：路径优先级
│   ├── ✅ persistence/chat_message_repositories.py   04.1 复用：append / list
│   ├── ✅ persistence/session_repositories.py        04.1 复用：upsert_session_row
│   ├── ⏩ agents/checkpointer/state_store.py          04.2 轮次检查点 + run_resumable
│   ├── ⏩ runtime/runs.py                             04.3 运行生命周期与事件
│   └── ⏩ persistence/share.py                       04.4 导出 / 摘要 / 分享快照
└── tests/persistence/                                4 个测试文件，12 个用例
```

## 1. 功能与知识点

| 章 | 功能 | 一句话知识点 |
|---|---|---|
| [04.1 消息与会话持久化](./01-消息与会话持久化/README.md) | 无新代码：换文件库 + `close_db()` 模拟重启 | seq 接续；内存库关闭即丢 |
| [04.2 Checkpoint 与恢复](./02-Checkpoint%20与恢复/README.md) | `TurnStateStore` + `run_resumable()` | 中断轮次续跑不重复 user 消息；finished 后开新一轮 |
| [04.3 运行生命周期与事件](./03-运行生命周期与事件/README.md) | `RunRegistry` 状态机 + `run_events` | running 可查；终态不可再变 |
| [04.4 分享、导出与一致性](./04-分享、导出与一致性/README.md) | `export_thread` / `export_digest` / `create_share` / `resolve_share` | 导出幂等；分享是冻结快照 |

## 2. 运行与验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 144 passed（本篇开始时 132）
make lint      # All checks passed!
```

| 章 | 验收看到什么 | 状态 |
|---|---|---|
| 04.1 | 2 条仍在；新写入 seq=3；关闭后 0 条 | ✅ 134 passed |
| 04.2 | user 消息只有 1 条；新轮正常；状态再次 finished | ✅ 137 passed |
| 04.3 | status=finished；events 按 seq；status=failed 且异常抛出 | ✅ 141 passed |
| 04.4 | 两次相同；追加一条后不同；追加后解析仍是旧内容 | ✅ 144 passed |

## 3. 与 EvoFlow 的差异（记账）

| 项 | EvoFlow（v1.3.70 / 1.4.0） | 本篇 | 何时补 |
|---|---|---|---|
| 检查点 | `agents/checkpointer/provider.py` 节点级 SqliteSaver | `state_store.py` 轮次级 | 需要节点级恢复时接 LangGraph checkpointer |
| 运行记录 | `runtime/`、`session_execution/`、`cancellation/` | `runs.py` 一张表 + 事件表 | 09 篇补取消信号 |
| 导出 | `organizations/export.py` | `share.py` 单会话导出 | 多会话/组织级导出时扩 |
