# 第 03.4 章　后台任务与输出快照

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 03.4](./学习卡-03.4.md)** · 上一章：[03.3 宿主边界与直接执行](../03-宿主边界与直接执行/README.md) · 下一章：[03.5 浏览器与 Computer-Use](../05-浏览器与%20Computer-Use/README.md)

**一句话**：长任务放到线程里跑，立刻返回 task_id；输出按行收集，模型随时拿尾部快照，而不是等任务结束。

本章**新建 1 个模块**，收口线从 114 涨到 **117 passed**。

## 0. 前置与目录结构

**前置**：03.1 `ToolSpec`；02.1 `maybe_persist`。

**本章结束后你能**：

- 说清 `submit` 为什么立刻返回而不是等任务结束
- 用 `snapshot(task_id, last_n=50)` 读最后 50 行
- 解释失败为什么是 status 而不是异常

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/tools/
└── ⏩ background.py              BackgroundTasks / TaskSnapshot / make_task_tools
tests/tools/
└── ⏩ test_ch03_04_background.py 3 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `background.py` | 线程池之外的轻量后台任务：提交、取消、输出快照、两个工具 | `tools/builtins/process_tool.py:44 ProcessSession`、`:101 _save_finished_record` |
| 2 | `test_ch03_04_background.py` | 3 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 任务与工具解耦 | `runner` 由调用方传入 | 工具层不知道任务内容，测试可注入假任务 |
| 快照是切片 | `lines[-last_n:]` | 长输出全给模型会撑爆上下文；尾部通常包含结论 |
| 失败是状态 | `except Exception` 记入 status/error | 后台异常没人接，会直接丢；记状态让模型能查 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 线程 vs 进程 | 线程 | GIL 限制 CPU 密集任务 | CPU 密集换 `ProcessPoolExecutor` |
| 按行收集 vs 整块 | 按行 | 无换行的输出会一行很长 | 按长度再切 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `submit(fn, *args)` | 返回 task_id，立刻返回 | `process_tool.py:44` |
| 2 | 输出收集 `_append` | 每行进 `lines` | — |
| 3 | `snapshot` 尾部切片 | `last_n` 只给最后 N 行 | `process_tool.py:101` |
| 4 | `make_task_tools` | `start_task`/`task_output` schema | — |
| 5 | 3 个用例 | 117 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `background.py` | [01 后台任务](./01-后台任务.md) | `BackgroundTasks`、`submit`、`cancel`、`should_cancel`、`snapshot`、`TaskSnapshot`、`make_task_tools` |
| `test_ch03_04_background.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_submit_returns_id_and_snapshot_is_a_slice` | submit 阻塞；快照给了全部 | 立刻返回 id；快照只有 last_n 行 |
| 2 | `test_failure_is_a_status_not_a_crash` | 任务异常炸了图 | status=failed，error 有文本 |
| 3 | `test_tools_start_and_query` | 工具 schema 不对 | start → output 可读 |

**114 + 3 = 117 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（03.4 收口时 117）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `submit(fn, *args)` | ✅ | 返回 task_id，立刻返回 |
| 2 输出收集 `_append` | ✅ | 每行进 `lines` |
| 3 `snapshot` 尾部切片 | ✅ | `last_n` 只给最后 N 行 |
| 4 `make_task_tools` | ✅ | `start_task`/`task_output` schema |
| 5 3 个用例 | ✅ | 117 passed |

## 5. 完整化与边界

### 5.1 坑：在图节点里同步跑长任务

第一版 `start_task` 直接调 `runner()`，图卡到任务结束。**规则**：工具只负责 `submit`，任务在线程里跑，输出靠快照读。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 任务持久化 | 进程退出任务就没了 | 04 篇 runs 表 |
| 进程池 | 线程够用 | 按需 |
| 输出落盘 | 快照够用 | 02.1 已有信封 |

### 5.3 下一章依赖

04.3 的 `RunRegistry.note()` 记录的是「一次图运行」的事件；本章记的是「一个后台任务」的输出，两者粒度不同。
