# 第 03.4 章　后台任务与输出快照

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 03.4](./学习卡-03.4.md)** · 上一章：[03.3 宿主边界与直接执行](../03-宿主边界与直接执行/README.md) · 下一章：[03.5 浏览器与 Computer-Use](../05-浏览器与%20Computer-Use/README.md)

**一句话**：长任务放到线程里跑，立刻返回 task_id；输出按行收集，模型随时拿尾部快照，而不是等任务结束。

本章**新建 1 个模块**，收口线从 03.3 的 122 项增至 **128 项**（本章 6 项）。

## 0. 前置与目录结构

**前置**：03.1 `ToolSpec`；02.1 `maybe_persist`。

**本章结束后你能**：

- 说清 `submit` 为什么立刻返回而不是等任务结束
- 用 `snapshot(task_id, last_n=50)` 读最后 50 行
- 分别观察请求置位、收据关闭与线程退出，读出请求取消后仍然抛错的结果

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/tools/
└── ⏩ background.py              BackgroundTasks / TaskSnapshot / make_task_tools
tests/tools/
└── ⏩ test_ch03_04_background.py 6 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `background.py` | 线程池之外的轻量后台任务：提交、取消、输出快照、两个工具 | `tools/builtins/process_tool.py:44 ProcessSession`、`:101 _save_finished_record` |
| 2 | `test_ch03_04_background.py` | 6 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 任务与工具解耦 | `runner` 由调用方传入 | 工具层不知道任务内容，测试可注入假任务 |
| 快照是切片 | `lines[-last_n:]` | 长输出全给模型会撑爆上下文；尾部通常包含结论 |
| 失败是状态 | `except Exception` 记入 status/error | 后台异常没人接，会直接丢；记状态让模型能查 |

### 源码里的进程与本章的线程

EvoFlow 的 `_process_start` 把 `Popen` 留在 `ProcessSession`；`_process_wait` 等待子进程，`update_status` 从 `poll()` 读取退出码。`_process_kill` 调用进程句柄并自行记 `-1`，两条路径所得的数值含义不同。`_save_finished_record` 保存到当前进程的字典。[读启动路径](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/tools/builtins/process_tool.py#L245) · [读等待与终止](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/tools/builtins/process_tool.py#L355)

AgentFlowBot 的 `submit` 登记一个任务号，再启动守护线程。`cancel(task_id)` 设置请求位；工作函数是否在写入前检查 `should_cancel`，决定这次写入会不会发生。即使忽略请求并成功写入，正常返回时登记处仍会依据请求位写 `cancelled`。抛出普通异常则写 `failed` 和错误文本。[动手观察三个时刻](./02-测试-3个用例.md#cancel-checkpoint)

旧笔记“Agent 的长任务问题”提出先返回受理结果，再查询工作进展。本章保留这种分工，两端靠同一个内存登记处关联任务号。持久队列和跨进程工作者属于那篇笔记的部署场景。[长任务队列与成本治理](../../../agent-learning/chapter_22_deployment/08_task_queue_cost.md)

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 线程 vs 进程 | 线程 | GIL 限制 CPU 密集任务 | CPU 密集换 `ProcessPoolExecutor` |
| 按行收集 vs 整块 | 按行 | 无换行的输出会一行很长 | 按长度再切 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `submit(fn)` | 返回 task_id，立刻返回 | `process_tool.py:44` |
| 2 | 输出收集 `_append` | 每行进 `lines` | — |
| 3 | `snapshot` 尾部切片 | `last_n` 只给最后 N 行 | `process_tool.py:101` |
| 4 | `make_task_tools` | `start_task`/`task_output` schema | — |
| 5 | 在真实线程中设检查点 | 取消位、清理事件与线程存活可分别读取 | 本章教学实验 |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `background.py` | [01 后台任务](./01-后台任务.md) | `BackgroundTasks`、`submit`、`cancel`、`should_cancel`、`snapshot`、`TaskSnapshot`、`make_task_tools` |
| `test_ch03_04_background.py` | [02 输出与取消测试](./02-测试-3个用例.md) | 6 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（6 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_submit_returns_id_and_snapshot_is_a_slice` | submit 阻塞；快照给了全部 | 立刻返回 id；快照只有 last_n 行 |
| 2 | `test_failure_is_a_status_not_a_crash` | 任务异常炸了图 | status=failed，error 有文本 |
| 3 | `test_tools_start_and_query` | 工具查询路径断开 | start → output 可读 |
| 4–6 | `test_cancel_at_checkpoint` | 混淆请求、清理与退出 | 合作无写入，忽略写一行，抛错为 failed；三者都 join 后核对线程 |

03.3 累计 122 项，本章新增 6 项，累计 128 项。

## 4. 验收

在自己的 `AgentFlowBot/backend/` 运行本章定向回归，预期 6 项通过。

```bash
.venv/bin/python3.12 -m pytest tests/tools/test_ch03_04_background.py -q
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `submit(fn)` | ✅ | 返回 task_id，立刻返回 |
| 2 输出收集 `_append` | ✅ | 每行进 `lines` |
| 3 `snapshot` 尾部切片 | ✅ | `last_n` 只给最后 N 行 |
| 4 `make_task_tools` | ✅ | `start_task`/`task_output` schema |
| 5 6 个用例 | ✅ | 128 passed |

## 5. 完整化与边界

### 5.1 坑：在图节点里同步跑长任务

第一版 `start_task` 直接调 `runner()`，图卡到任务结束。**规则**：工具只负责 `submit`，任务在线程里跑，输出靠快照读。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 恢复后台线程 | 退出进程后，内存登记与线程随之消失 | 04 篇的 runs 表记录图运行，无法恢复这里的线程 |
| 进程池 | 线程够用 | 按需 |
| 输出落盘 | 快照够用 | 02.1 已有信封 |

### 5.3 下一章依赖

04.3 的 `RunRegistry.note()` 记录的是「一次图运行」的事件；本章记的是「一个后台任务」的输出，两者粒度不同。
