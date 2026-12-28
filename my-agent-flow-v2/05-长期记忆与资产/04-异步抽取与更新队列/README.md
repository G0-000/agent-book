# 第 05.4 章　异步抽取与更新队列

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 05.4](./学习卡-05.4.md)** · 上一章：[05.3 巩固、冲突与治理](../03-巩固、冲突与治理/README.md) · 下一章：[05.5 产物、事项与反思](../05-产物、事项与反思/README.md)

**一句话**：抽取不阻塞对话：文本先入 `memory_jobs`，worker 每次 `tick()` 领一批、调 extractor 写 atom，失败三次放弃。

本章定向 5 项，从空目录累建至此共 179 项。

队列是一条可核对的来源链。入口知道外部消息 ID 时把它随任务保存；没有外部 ID 时，worker 只能指出实际领取的 memory_jobs 行。抽取器负责从文本提炼内容，不能凭输出中的字符串替任务认证来源。先用合并事件读回已删行的 source，再用占位参数查询该 job 的 thread_id、text 与 status。

先迁移 memory_jobs 的可空 source，再从 enqueue → claim → tick 跟一次真实的任务标识。最后让两条抽取结果经 05.3 合并，重开只读连接，由事件定位任务原文。一个任务可能生成多个事实；复用相同事实时保留首次入库的出处。 [从抽取任务回查来源](./03-从抽取任务回查来源.md)

## 0. 前置与目录结构

**前置**：05.1 `MemoryStore.upsert_atom()`；04.1 的连接。

**本章结束后你能**：

- 用 `enqueue/claim/complete` 走一遍
- 解释两个 worker 为什么领不到同一任务（状态在 SQL 里原子更新）
- 说出失败三次后任务状态

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/memory/
└── ⏩ queue.py                    memory_jobs 表 / MemoryQueue / MemoryWorker
tests/memory/
├── ⏩ test_ch05_04_queue.py       3 个用例
└── ⏩ test_queue_source.py
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `queue.py` | `memory_jobs` 表、队列操作、worker 单步消费 | `memory/` 的异步更新管线 |
| 2 | `test_ch05_04_queue.py` | 3 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 先入队再处理 | `enqueue` 只写一行 | 对话路径不等模型抽取 |
| 原子领取 | `UPDATE ... SET status='running' WHERE job_id=? AND status='pending'`，看 rowcount | 两个 worker 同时领，只有一个 UPDATE 成功 |
| 失败上限 | `attempts >= max_attempts` → failed | 坏文本不该无限重试 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 内存队列 vs 表 | 表 | 多一次写 | 重启不丢 |
| 重试策略 | 立即重试 | 无退避 | 需要时加 next_run_at |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | 建表 | status pending/running/done/failed、attempts | `memory/` |
| 2 | `claim` | `UPDATE ... WHERE status='pending' LIMIT batch` 后标 running | — |
| 3 | `complete/fail` | fail 到 3 次变 failed | — |
| 4 | `tick(extractor)` | 返回 {'done': n, 'failed': m} | — |
| 5 | 原 3 项与新增 2 项 | 179 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `queue.py` | [01 抽取队列](./01-抽取队列.md) | `MemoryQueue.enqueue/claim/complete/fail/stats/jobs`、`MemoryWorker.tick`、`Extractor` |
| `test_ch05_04_queue.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |
| `test_queue_source.py` | [从抽取任务回查来源](./03-从抽取任务回查来源.md) | 从抽取任务回查来源 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_enqueue_claim_complete_round_trip` | 入队后领不到；完成后状态不对 | claim 1 条；complete 后 done |
| 2 | `test_two_workers_never_claim_the_same_job` | 两个 worker 领到同一任务 | 各自领到不同 job_id |
| 3 | `test_failure_retries_then_gives_up` | 失败无限重试 | 第 3 次后 status=failed |

原 3 项与新增 2 项一起验收，当前工程累计 179 项。

## 4. 验收

1. 在读者工程 `AgentFlowBot/backend` 运行定向用例。

```bash
uv run pytest tests/memory/test_ch05_04_queue.py tests/memory/test_queue_source.py -q
```

2. 在同目录运行累计回归。

```bash
make test
```

3. 检查代码。

```bash
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 建表 | ✅ | status pending/running/done/failed、attempts |
| 2 `claim` | ✅ | `UPDATE ... WHERE status='pending' LIMIT batch` 后标 running |
| 3 `complete/fail` | ✅ | fail 到 3 次变 failed |
| 4 `tick(extractor)` | ✅ | 返回 {'done': n, 'failed': m} |
| 5 原 3 项与新增 2 项 | ✅ | 179 passed |

## 5. 完整化与边界

### 5.1 坑：先 SELECT 再 UPDATE 领任务

两个 worker 同时 SELECT 到同一行，再各自 UPDATE 都成功。**规则**：领取用一条带状态条件的 UPDATE，并检查 `rowcount`。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 优先级队列 | FIFO | 按需 |
| 定时触发 | 由调用方决定何时 tick | 08 篇 |

### 5.3 下一章依赖

05.5 的 `add_reflection()` 也可以由 worker 在抽取后写入；08 篇的定时任务会负责周期性 `tick()`。
