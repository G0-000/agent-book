# 第 05.4 章　异步抽取与更新队列

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 05.4](./学习卡-05.4.md)** · 上一章：[05.3 巩固、冲突与治理](../03-巩固、冲突与治理/README.md) · 下一章：[05.5 产物、事项与反思](../05-产物、事项与反思/README.md)

给同一任务发两次领取凭据，旧进程晚到一秒会怎样？本章在 `AgentFlowBot/backend` 先观察认领，再让进程在写第二条记忆时硬退出。重开库时能看到到底提交了哪些内容。

## 0. 前置与目录结构

05.1 已实现 `MemoryStore.upsert_atom` 和可嵌套的 `write_scope`，05.3 的事件可按掉落方回查事实来源。先读本页状态机，再按编号写文件。

```text
AgentFlowBot/backend/
├── packages/harness/agentflowbot/memory/
│   ├── transaction.py       已有，独立事务或保存点
│   ├── store.py             已有，atom 与首次来源
│   └── queue.py             本章新建，认领、抽取、批量落库
└── tests/memory/
    ├── test_ch05_04_queue.py  原入队、竞争、重试回归
    ├── test_queue_source.py   来源回查与旧任务迁移
    └── test_queue_recovery.py 进程、到期、失效写者、提交失败
```

## 1. 功能与知识点

2026-12-28 核对本机 EvoFlow 提交 `c09c3b8cc`。`MemoryUpdateQueue.add` 按线程积累上下文并重设定时器；`_process_queue` 在锁内取走待处理上下文，离开锁后调用 `MemoryUpdater.update_memory`。可以借用它“先交接输入，再执行慢操作”的分工。实际 AgentFlowBot `a9e2cc8` 使用无到期时间的 SQLite claimed 状态。本页的令牌、到期接管和整批提交是第一工程教学扩展。[EvoFlow 入队](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/agents/memory/queue.py#L43) · [释放队列锁后更新](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/agents/memory/queue.py#L115) · [更新入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/agents/memory/updater.py#L277)

另一工程 my-agent-flow `72aa94d` 的 `backend/packages/harness/myagentflow/memory/queue.py` 提供 `claim_due`、`save_atoms`、`apply_next` 与 `ack`，可记录候选并逐条推进游标。这里沿用第一工程的 `MemoryQueue(conn)` 和 `MemoryWorker.tick`，任务内全部候选一次提交。agent_learning“自动从对话中提取记忆”把对话输入与结构化候选分开；在本章，把模型输出作为待验证的数据，引用始终从入队记录取得。[阅读笔记对应小节](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/03_long_term_memory.md#自动从对话中提取记忆)

**先复盘两种丢失。** 工作进程认领后退出，数据库里的 claimed 可以一直存在。若每个 atom 自行提交，第二个候选失败时却可能留下第一个。前者要求限定所有权的有效期，后者要求明确持久化的提交点。租约决定谁能提交，事务决定哪些行一起提交。

| 当前状态 | 动作与条件 | 落库结果 |
|---|---|---|
| pending | 领取，或旧 claimed 已到期且 attempts < 3 | claimed，attempts 加一，生成新 token 和绝对到期时间 |
| claimed | 令牌相同、当前时间严格早于到期时间，所有候选写入成功 | 同一事务把任务标 done，清空租约 |
| claimed | 持有者抽取或写库失败，租约仍有效 | 低于第三次回到 pending，第三次标 failed，保留错误 |
| claimed | 已到期且用尽次数，另一个工作者调用正批量 claim | 转 failed；后续不会再次调模型 |
| done / failed | 继续领取 | 保持终态 |

## 2. 最小实现 {#implementation}

1. `enqueue(thread_id, text, source=…)` 保存原始输入并返回 job_id。这个 ID 表示任务，重试不改变它。
2. `claim(batch)` 在短事务内检查候选、推进 attempts、生成本次 token。写锁保证独立进程不能同时拿到同一代。到期时间相等就允许接管。
3. `tick(extractor)` 在领取事务结束后调用抽取器。一个任务可能产生零条或多条候选，也可能抛出异常。输入列表整体校验后才写第一条 atom。
4. `_finish` 在同一个 SQLite 连接中先检查令牌，逐条调用 05.1 的 `upsert_atom`，最后以当前时刻和令牌确认 done。任一次插入、更新或确认失败，保存点撤销整批。随后只允许仍有效的持有者记录失败。
5. 硬退出没有机会运行失败处理。SQLite 撤销未提交写入，已提交的认领留给下一次到期接管。旧模型迟到时，其成功结果或异常都不能污染新一代。

[01 抽取队列](./01-抽取队列.md) · [02 原有三个用例](./02-测试-3个用例.md) · [03 从任务回查来源](./03-从抽取任务回查来源.md) · [04 租约与事务验收](./04-验证租约接管与原子落库.md)

## 3. 内嵌测试

保留原有 3 项队列检查和 2 项真实来源检查。另有 12 项按用例收集的回归，包括硬退出码 17 与 29、旧进程返回成功或异常、两个进程竞争、非法候选、数据库拒写以及确认时刻刚好过期。成功时用新连接检查 atoms、status、attempts、token 和来源。失败时先看首次修改的旧 atom 是否也回到了原状态。

## 4. 验收

在本章累建的 `AgentFlowBot/backend` 执行。

1. 运行 17 项定向回归。

```bash
uv run pytest tests/memory/test_ch05_04_queue.py tests/memory/test_queue_source.py tests/memory/test_queue_recovery.py -q
```

2. 运行累计回归，预期 191 项通过。

```bash
make test
```

3. 检查本章代码。

```bash
make lint
```

## 5. 完整化与边界

默认租约 60 秒，每次认领消耗一次尝试，最多 3 次。租约没有心跳；进程活着也可能因模型耗时超过期限而丢失领取权。批内排在后面的任务也可能先过期。下一次正批量领取才处理到期行。减小 batch 或在实测耗时后选择租期；一直没有工作者时，数据库不会自己调度。

抽取器应只返回候选。硬退出或到期后它可能再次运行，外部模型可能重复收费；发送邮件、执行工具等外部副作用不在该事务内。本章以固定本地函数验收。一次原子提交覆盖一个任务，其他任务各自确认。队列和 store 必须使用同一连接，两个连接指向同一文件也会在领取前被拒绝。第五篇保留来源链，下一章沿用同一连接继续登记产物。
