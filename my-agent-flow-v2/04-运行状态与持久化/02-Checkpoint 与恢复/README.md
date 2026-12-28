# 第 04.2 章　Checkpoint 与恢复

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 04.2](./学习卡-04.2.md)** · 上一章：[04.1 消息与会话持久化](../01-消息与会话持久化/README.md) · 下一章：[04.3 运行生命周期与事件](../03-运行生命周期与事件/README.md)

**一句话**：每轮开始前把「到目前为止的消息」存成 running，跑完存 finished；崩溃后同一线程再来，先续跑这一轮。

本章**新建 1 个模块**，收口线从 134 涨到 **137 passed**。

## 0. 前置与目录结构

**前置**：04.1 的连接；01.4 `build_graph` / `graph.invoke`。

**本章结束后你能**：

- 用 `TurnStateStore.save/load` 存取消息列表
- 解释为什么用 `message_to_dict` 而不是 `model_dump`
- 说出轮次级检查点的边界：崩溃那一轮内部消息丢失、续跑会重做该轮工具

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/
└── ⏩ agents/checkpointer/state_store.py   graph_checkpoints 表 / TurnStateStore / run_resumable
tests/persistence/
└── ⏩ test_ch04_02_checkpoint.py         3 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `state_store.py` | 表 `graph_checkpoints`、`TurnStateStore`、`run_resumable()` | `agents/checkpointer/provider.py`、`async_provider.py`、`thread_state_reader.py` |
| 2 | `test_ch04_02_checkpoint.py` | 3 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 轮次级而非节点级 | 只在轮次边界 save | 实现简单、够用；代价是崩溃那一轮内部消息丢 |
| 序列化用 message_to_dict | `messages_from_dict` 能还原类型 | `model_dump()` 产出的 dict 缺 `type` 包装，还原时 `KeyError: 'data'` |
| 续跑不重复 user | prompt=None 时直接用存的消息 | 用户消息在轮次开始前就存了 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 轮次级 vs 节点级 | 轮次级 | 崩溃轮内消息丢、工具重做 | 接 LangGraph SqliteSaver |
| JSON 列 vs 消息表 | JSON 一列 | 不能按条查 | 需要时拆表 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | 建表 | thread_id 主键、status、messages JSON | `agents/checkpointer/provider.py` |
| 2 | `save/load` | 还原的消息类型不变 | `thread_state_reader.py` |
| 3 | `run_resumable` | prompt=None 续跑；没有中断轮次报错 | `agents/checkpointer/provider.py` |
| 4 | 3 个用例 | 137 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `state_store.py` | [01 轮次检查点](./01-轮次检查点.md) | `RUNNING`、`FINISHED`、`TurnStateStore`、`run_resumable` |
| `test_ch04_02_checkpoint.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_interrupted_turn_resumes_without_duplicating_user_message` | 续跑又写了一条 user | user 消息只有 1 条 |
| 2 | `test_next_turn_continues_after_finished_checkpoint` | finished 后开新轮失败 | 新轮正常；状态再次 finished |
| 3 | `test_resume_without_interrupted_turn_is_an_error` | 没有中断轮却续跑 | 抛 ValueError |

**134 + 3 = 137 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（04.2 收口时 137）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 建表 | ✅ | thread_id 主键、status、messages JSON |
| 2 `save/load` | ✅ | 还原的消息类型不变 |
| 3 `run_resumable` | ✅ | prompt=None 续跑；没有中断轮次报错 |
| 4 3 个用例 | ✅ | 137 passed |

## 5. 完整化与边界

### 5.1 坑：用 `model_dump()` 序列化消息

`HumanMessage(content='hi').model_dump()` 得到 `{'content':'hi',...}`，`messages_from_dict` 期待 `{'type':'human','data':{...}}`，直接 `KeyError: 'data'`。**规则**：LangGraph 存消息一律 `message_to_dict` / `messages_from_dict` 成对使用。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 节点级检查点 | 需要 LangGraph checkpointer | 按需 |
| 多线程并发同一线程 | 没加锁 | 09 篇 |

### 5.3 下一章依赖

04.3 的 `tracked_run()` 可以包住 `run_resumable()`，一边续跑一边记运行事件。
