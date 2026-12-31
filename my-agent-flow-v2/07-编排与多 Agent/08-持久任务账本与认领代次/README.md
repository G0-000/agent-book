# 07.8 持久任务账本与认领代次

名为 worker 的进程拿到任务，停顿到租约过期。另一同名进程接手后，第一个又醒来。谁能提交答案？本章用两张表解释每一次准许或拒绝。

## 从 EvoFlow 的回收入口读起

沿 [reclaim_zombie_tasks](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/collab/task_reclaim.py#L255) 进入[候选扫描](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/collab/task_reclaim.py#L183)。扫描加载项目，用 [classify_zombie_reclaim](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/collab/task_reclaim.py#L85) 按任务状态、进度及停滞时间分类。执行分支 [_apply_reclaim_row](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/collab/task_reclaim.py#L216) 先调用 [set_task_state](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/admin/tasks.py#L1084)。若遇到捕获的 ValidationError，则通过 [patch_collab_main_task_in_project_storage](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/collab/storage.py#L738) 加锁再读项目，合并任务字段并调用 save_project。上游有自己的业务状态与持久化路径。下面另建 SQLite 教学扩展，专门验证一次认领的有效期。

先完成 [07.2 内存账本](../02-协作账本与任务中心/README.md)，再从 [07.7](../07-跨进程恢复与副作用对账/README.md) 的 backend 继续。07.2 在认领时比较版本，但 heartbeat 只收任务号和 owner。实验中第一次认领是版本 1，回收后同名认领是版本 3，旧调用仍把新记录的 last_seen 从 20 改成 99。这就是 ABA 问题：名字又回到了 A，执行权已经换过一次。

[旧笔记 18.3「明确的输入/输出契约」](../../../agent-learning/chapter_18_multi_agent/03_role_assignment.md)要求说明角色接收什么、交付什么。这里把责任人细分到一次认领：输入是内容与授予代号，输出是绑定该代的确定性计算结果。代号供协作进程核对执行权，可信本机调用者与库文件权限是前提。

## 给每次转移定条件

| 操作 | 数据库中的条件 | 成功后能观察到什么 |
|---|---|---|
| 创建 | 任务号首次出现 | ready，版本 0；同号同内容重读，同号异内容冲突 |
| 认领 | ready 且 version 等于读取值 | running，版本加一，写 owner 与到期秒 |
| 心跳 | running，任务、owner、代号匹配且当前秒小于期限 | 同一代，期限重设为当前秒加正整数 TTL |
| 回收 | running，指定代号匹配且当前秒大于等于期限 | ready，版本加一，清 owner 和期限 |
| 完成 | 与心跳相同 | done，结果与事件同事务提交，保留最后的 owner 和代号 |

同代、同一提交者重交完全相同的文本结果时读回原快照。异结果冲突。完成后禁止续租或回收。所有文本按原值比较，拒绝空白输入。任务不删除，版本只在认领和回收时递增。

先用 BEGIN IMMEDIATE 取得写权，再从账本配置的时钟取整秒，运行条件 UPDATE 并检查行数。锁内写事件，提交后才返回。两个进程即使都读到版本 0，后写者也会重新检查 WHERE。若长时间无法取得写权，驱动可以报忙，此时应重新读状态。官方事务 §2.1–2.2 核读于 2026-12-29。[SQLite Transaction](https://www.sqlite.org/lang_transaction.html)

**代次的最后一步。** SQLite 的有符号整数最大值为 `2**63 - 1`。在上限上执行 SQL 加一会得到浮点结果，声明 INTEGER 的列也可能存入 REAL。认领和回收先校验调用者传入的代次并在 Python 中计算后继，然后用原值作条件更新。传入最大代次时，无法表示后继，直接抛出 `OverflowError`，任务行和事件逐行保持原样；这个异常说明输入代次没有后继，不能据此推断任务当前状态。越界输入仍抛出 `ValueError`。[SQLite 运算符 §2，2026-12-29 核对](https://www.sqlite.org/lang_expr.html#operators)

最后一次合法认领仍可在到期前心跳和完成，因为这两步沿用已获授的代次。重开库后，同代同结果仍可读回，异结果仍冲突。若最大代次的认领已过期，该任务只能保留原状态供核查，无法再回收；若最后一次合法回收得到 ready，也无法再认领。临时库夹具直接设置接近上限的初值，以三次测试覆盖两条递增路径和终态重交。

默认时钟读取同一主机 Unix 秒，持久 deadline 可跨进程重启比较。前提是墙钟可信且向前。大幅向前校时会提前回收，回拨会延迟回收，甚至使尚未回收的租约重新满足时间条件。测试在同一逻辑时间轴注入秒数，无需等待真实租期。

## 沿一次恢复走到结果

1. 两个工作者分别 get，向父进程报告版本 0，都就绪后才放行。获准者保存返回的 version=1，另一方得到 Conflict。
2. 认领在第 10 秒提交，TTL 为 5。第 14 秒仍可续租，到第 15 秒原期限已过。回收把版本变为 2，同名工作者再认领得到 3。
3. 旧进程即使活着，也只能拿自己保存的 1 调用 heartbeat 或 complete，更新行数为 0。新持有者用 3 提交 6×7 的字符串结果。另一个任务的结果 6 独立提交。
4. 将获准者改为认领后退出 73，新进程只打开原库，就能读到版本 1。它在逻辑期限到达后回收和重新认领。结果和五条持久事件可按任务号核对。

## 文件与动手顺序 {#implementation}

在 `my-agent-flow/backend` 按顺序保存三个文件页，前两步共同组成同一个类。

1. [任务快照与原子事件](01-任务快照与原子事件.md)　`my-agent-flow/backend/packages/harness/myagentflow/collab/durable_ledger.py`
2. [认领续租回收与完成](02-认领续租回收与完成.md)　`my-agent-flow/backend/packages/harness/myagentflow/collab/durable_ledger.py`
3. [双进程屏障与故障验收](03-双进程屏障与故障验收.md)　`my-agent-flow/backend/tests/chapters/test_durable_task_ledger.py`

## 运行与排错

在 `my-agent-flow/backend` 验证本章，预期 16 项通过。

```bash
uv run pytest tests/chapters/test_durable_task_ledger.py -q
```

再运行累计回归，按当前正文从第二工程基线累建到 07.8 应有 86 项通过。早期手写版为 79 项，[07.4 新增 3 项](../04-子代理、隔离与结果汇总/README.md#summary-evidence)后为 82 项，[07.7 第二次取证](../07-跨进程恢复与副作用对账/README.md#second-test)又新增 4 项。

```bash
uv run pytest -q
```

从[学习卡](学习卡-07.8.md)看两个进程的退出码与库行。若两个认领都获授，先确认双方打开同一路径，再检查 UPDATE 是否带所见版本。若到期瞬间还能完成，检查对 deadline 的严格小于比较。若终态重交多出第二条 complete 事件，检查重读分支是否经过 _record。

**动手改一次**　把崩溃恢复用例中的首次回收从第 14 秒改到 15 秒。原来的 conflict 断言应失败。还原后再看同一时刻允许回收、拒绝旧代提交的理由。

**外部写入边界**　代号只能拦住检查它的资源。被回收的工作者可能已向外部发过请求。可接读 [10.11 同库业务幂等](../../10-综合集成与验收/11-业务幂等与崩溃重放/README.md)、[10.12 请求身份](../../10-综合集成与验收/12-受信请求与持久恢复/README.md)、[10.13 接收方查询](../../10-综合集成与验收/13-接收方查询与未知结果对账/README.md) 和 [10.14 封存](../../10-综合集成与验收/14-未发出意图的受控封存/README.md)，理解各自能恢复哪一段。上述章节均非本章运行依赖。
