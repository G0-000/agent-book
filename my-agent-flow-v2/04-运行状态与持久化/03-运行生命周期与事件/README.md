# 第 04.3 章　运行生命周期与事件

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 04.3](./学习卡-04.3.md)** · 上一章：[04.2 Checkpoint 与恢复](../02-Checkpoint%20与恢复/README.md) · 下一章：[04.4 分享、导出与一致性](../04-分享、导出与一致性/README.md)

**一句话**：一次图运行是一条 `runs` 行：running → finished / failed / cancelled，终态不可再变；过程写成 `run_events`。

本章**新建 1 个模块**，收口线从 137 涨到 **141 passed**。

## 0. 前置与目录结构

**前置**：04.1 的连接；01.4 `build_graph`。

**本章结束后你能**：

- 用 `RunRegistry` 开一次运行、记事件、收尾
- 说出四个终态转移里哪些合法、哪些抛 `InvalidTransition`
- 用 `tracked_run()` 让失败也落库再重新抛出
- 在运行中查到 running 状态

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/runtime/
├── ✅ events.py / retry.py / stream.py   01.6 已有
└── ⏩ runs.py                            runs / run_events 表 / RunRegistry / tracked_run
tests/persistence/
└── ⏩ test_ch04_03_runs.py               4 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `runs.py` | `runs` + `run_events` 两张表；状态机；`tracked_run` 包装器 | `runtime/`、`session_execution/`、`cancellation/` |
| 2 | `test_ch04_03_runs.py` | 4 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 状态机 | `_require_status(run_id, RUNNING)` | finished 之后再 cancel 是 bug，应当在数据层拒绝 |
| 失败也要落库 | `except Exception: fail(); raise` | 只抛不记，运行表里永远 running |
| latest_for_thread | 按 started_at 倒序取最近一条 | UI 显示「这个会话最后一次跑成什么样」 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 事件表 vs JSON 列 | 事件表 | 多一张表 | 事件少时可合并 |
| 时间戳来源 | `time.time()` | 测试不可控 | 可注入 clock |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | 建表 | runs 状态列、run_events 序列 | `runtime/` |
| 2 | `start/finish/fail/cancel` | 终态再变抛 InvalidTransition | `session_execution/` |
| 3 | `note` + `events` | 事件按 seq 升序 | `runtime/` |
| 4 | `tracked_run` | 失败先落库再抛 | `cancellation/` |
| 5 | 4 个用例 | 141 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `runs.py` | [01 运行登记](./01-运行登记.md) | `InvalidTransition`、`RunRegistry`、`tracked_run`、`RUNNING`/`FINISHED`/`FAILED`/`CANCELLED` |
| `test_ch04_03_runs.py` | [02 测试-4个用例](./02-测试-4个用例.md) | 4 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（4 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_lifecycle_finish_and_events` | finish 后状态错；事件顺序乱 | status=finished；events 按 seq |
| 2 | `test_failure_is_recorded_then_reraised` | 失败没记或吞了异常 | status=failed 且异常抛出 |
| 3 | `test_terminal_states_cannot_change` | 终态再转移 | 抛 InvalidTransition |
| 4 | `test_running_is_visible_while_in_progress` | 运行中查不到 running | `get()` 返回 running |

**137 + 4 = 141 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（04.3 收口时 141）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 建表 | ✅ | runs 状态列、run_events 序列 |
| 2 `start/finish/fail/cancel` | ✅ | 终态再变抛 InvalidTransition |
| 3 `note` + `events` | ✅ | 事件按 seq 升序 |
| 4 `tracked_run` | ✅ | 失败先落库再抛 |
| 5 4 个用例 | ✅ | 141 passed |

## 5. 完整化与边界

### 5.1 坑：`tracked_run` 里 `finally` 一律 finish

失败也被标成 finished。**规则**：成功路径 `finish`，`except` 路径 `fail` 后 `raise`，取消路径 `cancel`；三种终态各走各的分支。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 取消信号 | 只有状态，没有真正中断图 | 09 篇 |
| 并发上限 | 无 | 09 篇 |

### 5.3 下一章依赖

04.4 的 `create_share` 可以带上 `latest_for_thread()` 的状态作为快照元信息。
