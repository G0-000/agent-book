# 第 07.7 章　跨进程恢复与副作用对账

[学习卡 07.7](%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.7.md)

[第 07 篇目录](../README.md#章节) · [前一章的进程内幂等键](../06-失败恢复与幂等/README.md) · [规划协作与副作用控制](../../知识进阶/07-规划协作与副作用控制.md)

订单写入收件箱，接着根据收据生成摘要。进程在两步之间被终止，下一进程凭什么知道哪一步能做？07.3 的成功产物和失败位置都跟着 Python 对象消失。这里给同一业务意图分配稳定的 `run_id`，把必要状态提交到磁盘。练习结束时，你能用收件箱的**行数**辨别一次重启是复用了产物，还是把订单写了第二遍。

## 先问接收方发生了什么

本地已存尝试号而工作进程消失，此时接收方可能已经处理。旧笔记《LangGraph 持久化与记忆管理》区分内存检查点和数据库检查点；后者提供从哪一步恢复的证据。对外投递还要多问一句。看到第一张收据，能断定是第一次调用写的吗？先保留这个问题，后面用两次进程中断来验。 [内存与持久检查点](../../../langgraph/%E8%AF%BE%E4%BB%B6/03-LangGraph%E6%8C%81%E4%B9%85%E5%8C%96%E4%B8%8E%E8%AE%B0%E5%BF%86%E7%AE%A1%E7%90%86.md)

## 0. 从 EvoFlow 的两个入口读起

在本地 EvoFlow 提交 `400459d13` 上沿两条路径阅读。第一条回答“谁能启动节点”，第二条回答“失联后谁来判定”。先看 `start` 以 `initial` 推进首波，再看巡检如何在用户暂停时停住、在需要重新调度时进入 `retry_wave`。下面的双库、同步收件箱和人工对账协议是本章教学扩展。上游重新调度一次，不能替这里的订单证明已经写入。

| 源码入口与实际调用 | 观察什么 | 本章落点与取舍 |
|---|---|---|
| [app_runner.dispatch_workflow_task_now](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/collab/app_runner.py#L54) → [workflow_runtime.start](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/collab/workflow_runtime.py#L25) → [workflow_scheduler.advance_dag](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/collab/workflow_scheduler.py#L98) | 入口按任务 ID 推进可运行的波次 | `durable_workflow.py` 的 `advance` 每次串行执行一个已满足直接依赖的步骤 |
| [step_runner.claim_subtasks_for_delegation](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/collab/step_runner.py#L25) → [runner_epoch.current_runner_epoch](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/collab/runner_epoch.py#L50) | 领取时写入 executing 和代际。部署提供共享启动标识时可跨进程比较，只有进程本地值时不能据此判定其他进程失效 | `run_journal.py` 的 `owned_journal` 使用同机文件锁；`attempt` 只标识一次步骤尝试 |
| [workflow_reconcile_tick](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/gateway/workflow_reconcile_runner.py#L39) → [reconcile_open_workflows](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/collab/workflow_reconciler.py#L497) → [reconcile_run](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/collab/workflow_reconciler.py#L456) → [reconcile_task](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/collab/workflow_reconciler.py#L342) → [retry_wave](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/collab/workflow_runtime.py#L54) 或 start | 扫描打开的运行，检查终态、暂停、代际或租约，按修复结果调度 | `durable_workflow.py` 的 `inspect/reconcile` 按指定运行和尝试处理回执。这里由调用者发起，不需要后台扫描器 |

前置为同一 `my-agent-flow/backend` 工程已完成 07.6；复用 07.1 的 `Step`。本章所有命令从这个 backend 运行，学习时不用准备服务账号。

## 1. 先画提交点

先把运行 ID 与版本、输入、节点及依赖一起绑定。新进程用相同身份重开，输入字典的键顺序可以不同。改金额、动作版本、计划版本或计划结构会引发冲突。动作的行为或依赖的外部配置发生实质变化时，维护者要更新版本。真正的新订单使用新的运行 ID。

| 持久步骤状态 | 已掌握的事实 | 下一次推进 |
|---|---|---|
| `pending` | 本步骤还没有提交调用意图 | 可以开始 |
| `uncertain` | 调用意图已提交，最终结果未确认。进程可能尚未调用，也可能已写入并返回 | 查看步骤和尝试编号，拿业务键向接收方核对。普通推进和显式重试都停住 |
| `failed` | 动作用 `NotApplied` 明确表示未生效，或对账得到未生效证明 | 显式 `advance(retry_failed=True)` 才开始新尝试 |
| `succeeded` | JSON 产物与成功标记在同一事务中提交 | 重开时读取产物。所有步骤成功即为运行终态 |

在纸上写下四个时刻：**意图提交之前 → 已提交意图、尚未调用 → 动作返回、尚未提交产物 → 产物已提交**。在中间两刻杀进程，工作流账本看起来可以完全一样。即使异常类型是网络超时，也不能据此推断写入失败。这个区分来自[事务检查点笔记的“事件回放与副作用重放”](../../知识进阶/04-事务检查点与恢复边界.md)。

**产物协议。** 接受 JSON 标量、列表和字符串键字典；拒绝非有限数、集合及有损键转换。JSON 的 `null` 是合法成功结果，步骤的状态用来区分“结果为 null”与“没有成功结果”。动作只获得自己的输入副本和按直接前置步骤 ID 分组的产物副本。进入调用前已固定顺序和版本，动作返回值编码失败也要停在不确定状态。[Python 3.12 JSON 参数与键转换](https://docs.python.org/3.12/library/json.html#basic-usage)

**业务键与对账。** 本例把运行 ID 和步骤 ID 编成 JSON 数组，例如 `["order-7","deliver"]`，重试沿用它。收件箱故意允许同键写多行，这让错误重放立即可见。若接收方自己支持去重，应把唯一业务键和实际写入放入接收方自己的原子操作。旧[任务队列笔记“注意事项与最佳实践”](../../../agent-learning/chapter_22_deployment/08_task_queue_cost.md)中的先查 Redis、发邮件、再写标记仍有确认窗口。本例只凭可核验的收据补记成功。远端请求可能仍在执行时，“暂时没查到”不足以证明未生效，保留 `uncertain` 等待业务负责人核实。

**为什么分两个库。** `owner.sqlite` 上的 `BEGIN IMMEDIATE` 在整个动作期间独占该运行的执行权；竞争者立即得到忙错误。另一个文件 `journal.sqlite` 只用短事务提交状态，所以动作中途退出后仍可读到意图。活着但卡住的进程仍持有锁，不能用超时猜测它已死亡。数据库须放在同机可靠文件系统，所有推进者使用同一根目录，运行期间保留锁文件。进程退出后系统回收锁，新进程才能作判断。这里验证的是进程终止，不包含磁盘损坏或多机接管。[SQLite 事务](https://www.sqlite.org/lang_transaction.html) · [SQLite 文件锁和恢复](https://www.sqlite.org/lockingv3.html)

### 一张收据能说明第几次尝试吗？ {#second-attempt}

设订单金额为 7。甲在第一次投递时写入，乙第一次在调用前退出、第二次才写入。把两组实验放在不同的空目录，接收方在两边写出的第一行可以**逐字节相同**。

| 从哪里读 | 例如 | 能回答的问题 |
|---|---|---|
| 动作的 `business_key`，收据的 `key` | `["order-7","deliver"]` 编码成的字符串 | 哪个订单的哪一步？重试沿用同一个键。 |
| 账本 `steps.deliver.attempt` | 甲为 1，乙为 2 | 第几次提交调用意图？即使没来得及调用，也已经加一。 |
| 收据的 `number` | 两边都是 1 | 这是收件箱第几张收据？收据只有 `key`、`amount`、`number`，没有 `attempt`。 |
| 账本 `steps.deliver.evidence.attempt` | 乙可能仍为 1 | 上一次核实的是哪一轮？开始第 2 次不会清掉第 1 次的结论。 |

**先定归属，再填结论。** 本实验的父进程等每个子进程结束才启动下一个。目录起初为空，只有这一个同步写者，文件写完并关闭才模拟丢回包。已知第 1 次在调用前退出且查无收据，已经录入未生效。第 2 次结束后，再看账本仍为 `uncertain` 的那一轮，按业务键重新读取接收方原件。

- 又在调用前退出，仍无同键记录。给第 2 次录入 `applied=False`，普通推进仍停在 `failed`。只有显式重试才产生第 3 次。
- 写入后丢回包，同键只有一行且金额为 7。给第 2 次录入 `applied=True` 和这张真实收据。下一步直接生成摘要，不能再投递。
- 只有旧说明、金额不符、同键多行，或旧写者还活着、远端队列可能迟到，都保留 `uncertain`。哪怕当前读到零行或一行，也不足以单独证明结果或归属。

把旧 `note` 配上刚读到的尝试号，会把上一次判断伪装成本次证据。`reconcile` 检查参数，`Journal.record` 核对步骤、尝试号和状态。两者都无法替调用者证实外部事实。下面让第一次判断保持原号，再增加一个必须显式指定本次尝试号的入口。

## 2. 从空文件写到账本与运行入口 {#implementation}

在已有工程中依次创建以下五个文件。第一组只接触 SQLite，第二组才会调用动作。原有 `Workflow.run/resume_from` 仍可用于只在一个对象内恢复的流程。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/plans/
│   ├── parser.py                  前置 Step
│   ├── run_journal.py             新建：取得执行权并提交状态
│   └── durable_workflow.py        新建：校验、推进、对账
└── tests/chapters/
    ├── durable_worker.py          新建：接收写入与故障退出的独立进程
    ├── test_ch07_07_durable.py    新建：从父进程核对收据和账本
    └── test_durable_plan_entry.py 新建：无效定义的动作与建库边界
```

### 2.1 创建账本入口，先拿锁再选中这份运行

根目录下以运行 ID 的摘要命名子目录，避免把业务 ID 当文件路径使用。完整运行身份另存一份并逐次比对。首次打开时，运行身份和全部 pending 步骤在同一事务内建立；开第二个进程不会看到只建了一半的计划。

`my-agent-flow/backend/packages/harness/myagentflow/plans/run_journal.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/plans/run_journal.py
"""一、文件说明
    单机运行账本。执行权跨越整个动作，状态提交只占一个短事务。

二、目录结构
    packages/harness/myagentflow/plans/
    ├── run_journal.py       ← 本文件：锁、运行身份、步骤记录与条件更新
    └── durable_workflow.py  动作调用与对账策略

三、关键方法
    RunBusy        同一运行已有持有者。
    RunConflict    同一运行 ID 与输入或计划不匹配。
    encode         用稳定 JSON 表示身份和产物。
    owned_journal  为指定运行取得执行权，初始化或校验账本。
    Journal        start 先记意图，record 条件提交，snapshot 查看步骤。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


class RunBusy(RuntimeError):
    """已有进程在推进或对账同一运行。"""


class RunConflict(ValueError):
    """同一运行 ID 已绑定其他输入或计划。"""


def encode(value: object) -> str:
    """生成稳定 JSON，拒绝非有限数以及往返后类型或键发生变化的值。"""
    text = json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))
    if json.loads(text) != value:
        raise ValueError("需要可无损往返的 JSON 值（列表、字符串键字典或标量）")
    return text


@contextmanager
def owned_journal(root: Path, run_id: str, identity: str, step_ids: tuple[str, ...]):
    """一份运行独占一个锁库；账本另用短事务，进程退出由系统释放锁。"""
    folder = root / hashlib.sha256(run_id.encode()).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "owner.sqlite", timeout=0)) as guard:
        try:
            guard.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode == sqlite3.SQLITE_BUSY:
                raise RunBusy(run_id) from exc
            raise
        with closing(sqlite3.connect(folder / "journal.sqlite")) as db:
            db.row_factory = sqlite3.Row
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS run (identity TEXT NOT NULL)")
                db.execute("""CREATE TABLE IF NOT EXISTS step (
                    id TEXT PRIMARY KEY, status TEXT NOT NULL, attempt INTEGER NOT NULL,
                    output TEXT, error TEXT, evidence TEXT)""")
                row = db.execute("SELECT identity FROM run").fetchone()
                if row is None:
                    db.execute("INSERT INTO run VALUES (?)", (identity,))
                    db.executemany(
                        "INSERT INTO step(id,status,attempt) VALUES (?,'pending',0)",
                        [(key,) for key in step_ids],
                    )
                elif row["identity"] != identity:
                    raise RunConflict("运行 ID 已绑定其他输入、计划或动作版本")
            yield Journal(db)


```

把下面一段追加到同一文件。先读 `start` 的条件更新，再读 `record` 的条件更新。前者在调用前增大尝试编号；后者只接收当前不确定尝试的结果。一次对账留下的证据带尝试编号，后续重试仍可辨认它属于哪一次。

`my-agent-flow/backend/packages/harness/myagentflow/plans/run_journal.py`

```python
class Journal:
    """仅在持有本运行独占权的上下文内使用。"""

    def __init__(self, db: sqlite3.Connection):
        """保存当前账本连接，生命周期由 owned_journal 管理。"""
        self.db = db

    def snapshot(self) -> dict:
        """从同一批持久步骤推导运行状态，避免最后一步与运行终态双写。"""
        rows = {}
        for row in self.db.execute("SELECT * FROM step ORDER BY rowid"):
            item = dict(row)
            if item["status"] == "succeeded":
                item["output"] = json.loads(item["output"])
            if item["evidence"] is not None:
                item["evidence"] = json.loads(item["evidence"])
            rows[item.pop("id")] = item
        status = next(
            (r["status"] for r in rows.values() if r["status"] != "succeeded"),
            "succeeded",
        )
        return {"status": status, "steps": rows}

    def start(self, key: str, attempt: int) -> None:
        """在业务调用前提交 uncertain；丢失进程时留下可辨认的尝试编号。"""
        with self.db:
            changed = self.db.execute(
                """UPDATE step SET status='uncertain', attempt=attempt+1,
                error='动作结果尚未确认' WHERE id=? AND attempt=? AND status IN ('pending','failed')""",
                (key, attempt),
            )
            if changed.rowcount != 1:
                raise ValueError("本次尝试不能开始")

    def record(
        self,
        key: str,
        attempt: int,
        status: str,
        *,
        output: str | None = None,
        error: str | None = None,
        evidence: str | None = None,
    ) -> None:
        """结果和状态一并提交；迟到的回执不能覆盖已完成或较新的尝试。"""
        with self.db:
            changed = self.db.execute(
                """UPDATE step SET status=?, output=?, error=?,
                evidence=COALESCE(?,evidence) WHERE id=? AND attempt=? AND status='uncertain'""",
                (status, output, error, evidence, key, attempt),
            )
            if changed.rowcount != 1:
                raise ValueError("步骤状态或尝试编号已改变")
```

在创建执行器之前，先检查同一输入能否写成稳定文本。

```bash
uv run python -c 'from myagentflow.plans.run_journal import encode; assert encode({"b":2,"a":1}) == encode({"a":1,"b":2})'
```

### 2.2 创建执行器，先固定图，再处理提交点

解析文本、构造持久工作流、首次访问账本是三个不同的时间点。文本歧义在第一处拒绝；绕过文本层直接传入悬空 Step，会在构造时拒绝。只有通过这两道检查，advance 才可能创建目录、打开账本并调用外部动作。

用显式版本将函数绑定到 07.1 的步骤 ID。构造阶段先检查缺失依赖、环和三个位置参数，输入立即编码。后续无需从函数名、闭包或 Python 对象地址猜测动作版本。

`my-agent-flow/backend/packages/harness/myagentflow/plans/durable_workflow.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/plans/durable_workflow.py
"""一、文件说明
    按已提交的步骤推进单机运行；遇到无法确认的外部写入便停下对账。

二、目录结构
    packages/harness/myagentflow/plans/
    ├── parser.py            上一章已定义的计划步骤 Step
    ├── workflow.py          07.3 的进程内运行入口
    ├── run_journal.py       执行权和状态提交
    └── durable_workflow.py  ← 本文件：推进、检查及对账

三、关键方法
    Action           将版本与实际调用函数配对。
    NotApplied       动作能证实本次未产生副作用时使用。
    DurableWorkflow  advance 推进；inspect 查看；reconcile 录入核实结果。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from graphlib import TopologicalSorter
from inspect import signature
from pathlib import Path

from myagentflow.plans.parser import Step
from myagentflow.plans.run_journal import encode, owned_journal


class NotApplied(Exception):
    """接收方明确拒绝或动作在写入前终止，显式重试才安全。"""


@dataclass(frozen=True)
class Action:
    """调用参数依次为稳定业务键、运行输入、直接前置产物。"""

    version: str
    invoke: Callable[[str, object, dict], object]


_MISSING = object()


class DurableWorkflow:
    """同一根目录及运行 ID 标识一份持久进度。"""

    def __init__(
        self,
        root: Path,
        run_id: str,
        plan: list[Step],
        actions: dict[str, Action],
        *,
        plan_version: str,
        inputs: object,
    ):
        """冻结图和输入，验证全部依赖、动作及版本后才允许出现外部写入。"""
        if not all(isinstance(v, str) and v.strip() for v in (run_id, plan_version)):
            raise ValueError("运行 ID 和计划版本均须为非空字符串")
        graph = {s.id: tuple(s.depends) for s in plan}
        if len(graph) != len(plan) or graph.keys() != actions.keys():
            raise ValueError("步骤 ID 须唯一且与动作一一对应")
        spec = []
        for step in plan:
            action = actions[step.id]
            if not all(
                isinstance(v, str) and v.strip() for v in (step.id, action.version)
            ):
                raise ValueError("步骤 ID 和动作版本均须为非空字符串")
            if set(step.depends) - graph.keys():
                raise ValueError("依赖指向未知步骤")
            signature(action.invoke).bind("key", None, {})
            spec.append([step.id, step.title, list(step.depends), action.version])
        self._order = tuple(TopologicalSorter(graph).static_order())
        self._graph = graph
        self._actions = dict(actions)
        self._root = Path(root).resolve()
        self._run_id = run_id
        self._inputs = encode(inputs)
        self._identity = encode(
            [1, run_id, plan_version, spec, json.loads(self._inputs)]
        )

    def _journal(self):
        """所有入口使用同一把运行锁及同一份身份校验。"""
        return owned_journal(self._root, self._run_id, self._identity, self._order)

    def inspect(self) -> dict:
        """取得锁后读取上次提交的记录，首次查看会建立 pending 账本。"""
        with self._journal() as journal:
            return journal.snapshot()

```

把下面的两个方法追加到同一文件，保留类内缩进。`advance` 先读回账本，跳过成功步骤。它只在动作函数自己报告 `NotApplied` 时标记已知失败。其余动作异常会保留错误、向首次调用者抛出；重开后能看到 uncertain。对账被单独设计成入口：补记让下游能读到真实产物，确认未生效只解封显式重试。两种处理都需要非空依据和对应的尝试编号。

`my-agent-flow/backend/packages/harness/myagentflow/plans/durable_workflow.py`

```python
    def advance(self, *, retry_failed: bool = False) -> dict:
        """跳过已成功步骤；只有已知未生效的失败才接受显式重试。"""
        with self._journal() as journal:
            steps = journal.snapshot()["steps"]
            for key in self._order:
                row = steps[key]
                status = row["status"]
                if status == "succeeded":
                    continue
                if status == "uncertain" or (status == "failed" and not retry_failed):
                    break
                # 每个消费者拿到独立副本。写入缓存的是 JSON 解码值，不能被动作污染。
                deps = {dep: steps[dep]["output"] for dep in self._graph[key]}
                upstream = json.loads(encode(deps))
                inputs = json.loads(self._inputs)
                business_key = encode([self._run_id, key])
                attempt = row["attempt"] + 1
                journal.start(key, row["attempt"])
                try:
                    value = self._actions[key].invoke(business_key, inputs, upstream)
                except NotApplied as exc:
                    journal.record(key, attempt, "failed", error=str(exc))
                    break
                except Exception as exc:
                    journal.record(
                        key, attempt, "uncertain", error=f"{type(exc).__name__}: {exc}"
                    )
                    raise
                try:
                    output = encode(value)
                except (TypeError, ValueError, RecursionError) as exc:
                    journal.record(
                        key, attempt, "uncertain", error=f"产物无法编码: {exc}"
                    )
                    break
                # SQLite 提交异常向调用方传播。下一进程以磁盘记录为准。
                journal.record(key, attempt, "succeeded", output=output)
                steps[key]["output"] = json.loads(output)
            return journal.snapshot()

    def reconcile(
        self,
        key: str,
        attempt: int,
        *,
        applied: bool,
        evidence: str,
        artifact: object = _MISSING,
    ) -> dict:
        """用指定尝试的回执补记成功，或用未生效证明解封显式重试。"""
        if type(attempt) is not int or attempt < 1:
            raise ValueError("对账须指明正整数尝试编号")
        if (
            type(applied) is not bool
            or not isinstance(evidence, str)
            or not evidence.strip()
        ):
            raise ValueError("对账须给出明确结论和依据")
        if applied != (artifact is not _MISSING):
            raise ValueError("已生效须填写实际产物，未生效不能填产物")
        decision = encode({"attempt": attempt, "applied": applied, "note": evidence})
        with self._journal() as journal:
            if applied:
                journal.record(
                    key,
                    attempt,
                    "succeeded",
                    output=encode(artifact),
                    evidence=decision,
                )
            else:
                journal.record(
                    key, attempt, "failed", error="已确认未生效", evidence=decision
                )
            return journal.snapshot()
```

### 2.3 创建离线工作进程

让第一步写一张收据，第二步取直接前置产物生成摘要。`lost-reply` 和 `lost-reply-retry` 都在写完后抛出异常，后者还会显式重试已经确认未生效的步骤。例子在新进程里重新构造动作，只有临时账本和业务收件箱能够穿过进程边界。收件箱中的每一行都表示一次写入。

`my-agent-flow/backend/tests/chapters/durable_worker.py`

```python
# my-agent-flow/backend/tests/chapters/durable_worker.py
"""一、文件说明
    07.7 的独立工作进程。模拟不可去重的本地收件箱，只写入传入的临时目录。

二、覆盖
    workflow      将写回执与生成摘要绑定为两步。
    inject_exit   在四种确定的提交边界退出。
    check_delivery  分清首次与复核，按业务键重新读回同步收件箱。
    main          推进、查看或按本地收件箱的实际记录对账。

三、运行
    uv run pytest tests/chapters/test_ch07_07_durable.py -q
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

from myagentflow.plans.durable_workflow import Action, DurableWorkflow, NotApplied
from myagentflow.plans.parser import Step
from myagentflow.plans.run_journal import Journal, RunBusy, RunConflict, encode


def append(path: Path, value: dict) -> None:
    """逐次留下可计数的业务记录，重复调用会产生两行。"""
    with path.open("a", encoding="utf-8") as stream:
        stream.write(encode(value) + "\n")


def receipts(root: Path) -> list[dict]:
    """读取已完成的本地写入；进程中断点安排在完整行关闭之后。"""
    path = root / "receipts.jsonl"
    return (
        [json.loads(line) for line in path.read_text().splitlines()]
        if path.exists()
        else []
    )


def order_amount(variant: str) -> int:
    """原订单与冲突样本分别为 7 和 8，建图和核对收据共用同一份约定。"""
    return 8 if variant == "input" else 7


def workflow(root: Path, mode: str, variant: str) -> DurableWorkflow:
    """以不变业务键重建写入与摘要动作；variant 用于制造身份冲突。"""

    def deliver(key, inputs, upstream):
        """写入一张真实收据；在指定模式下阻塞、抛错或返回非法产物。"""
        assert upstream == {}
        if mode == "hold":
            print("READY", flush=True)
            assert sys.stdin.readline().strip() == "GO"
        receipt = {
            "key": key,
            "amount": inputs["amount"],
            "number": len(receipts(root)) + 1,
        }
        append(root / "receipts.jsonl", receipt)
        if mode in {"lost-reply", "lost-reply-retry"}:
            raise OSError("回执传输中断")
        return {1, 2} if mode == "bad-output" else receipt

    def summarize(key, inputs, upstream):
        """只消费写入步骤的产物，显式拒绝发生在摘要生效前。"""
        append(root / "summary-attempts.jsonl", {"key": key, "received": upstream})
        if mode == "reject":
            raise NotApplied("操作已拒绝，本次未生成摘要")
        return [inputs["amount"], upstream["deliver"]["number"]]

    plan = [Step("deliver", "写收据"), Step("summary", "生成摘要", ["deliver"])]
    if variant == "edges":
        plan[1].depends = []
    actions = {
        "deliver": Action("v2" if variant == "action" else "v1", deliver),
        "summary": Action("v1", summarize),
    }
    return DurableWorkflow(
        root / "runs",
        "order-7",
        plan,
        actions,
        plan_version="v2" if variant == "plan" else "v1",
        inputs={"amount": order_amount(variant)},
    )


```

把下面的故障驱动追加到同一文件。`os._exit` 在测试约定的边界直接结束解释器。动作函数已返回但 `Journal.record` 还没运行的瞬间，可以精确截住。对账时在收件箱查真实业务键。这里能确认未生效的前提是本地同步调用已经停止，且不存在异步投递。

`my-agent-flow/backend/tests/chapters/durable_worker.py`

```python
def inject_exit(mode: str):
    """包住真实事务方法，在其调用前后退出；业务代码不含故障开关。"""
    start = Journal.start
    record = Journal.record

    def start_or_exit(journal, key, attempt):
        """在意图提交前或提交后、业务动作前终止进程。"""
        if mode == "before-intent":
            os._exit(71)
        start(journal, key, attempt)
        if mode in {"before-call", "before-call-retry"}:
            os._exit(72)

    def record_or_exit(journal, key, attempt, status, **details):
        """在写入动作返回后、结果落盘前或落盘后精确退出。"""
        if mode == "after-call" and key == "deliver" and status == "succeeded":
            os._exit(73)
        record(journal, key, attempt, status, **details)
        if (mode, key) in {("after-commit", "deliver"), ("after-terminal", "summary")}:
            os._exit(74)

    return patch.multiple(Journal, start=start_or_exit, record=record_or_exit)


```

### 2.4 追加按尝试核实的入口

继续追加到同一文件，顶格定义 `check_delivery` 和 `main`。旧命令 `confirm`、`absent` 只提交 1，即使此时已能查到第二次写入的收据，也会被账本拒绝。给旧命令加 `--attempt` 同样会拒绝。新命令先比较显式传入的编号和账本，检查上一次是否已确认未生效，再重读收件箱，生成这一次的依据。`inspect` 与提交之间可能发生变化，所以最终仍须由 `record` 做条件更新。

`recheck-absent` 要求没有同键收据，`recheck-confirm` 要求唯一收据且金额、流水号有效。这里由实验顺序保证同步写者已停，脚本没有探测异步队列的能力。模式名列在入口，防止把拼错的复核命令当成普通推进。

`my-agent-flow/backend/tests/chapters/durable_worker.py`

```python
def check_delivery(
    flow: DurableWorkflow, root: Path, mode: str, attempt: int | None, amount: int
) -> dict:
    """仅用于单一同步写者已经退出的实验。调用者先核实退出点，再指定判断。"""
    if mode in {"confirm", "absent"}:
        # 保留首次判断的身份，迟到时仍由 Journal.record 拒绝。
        if attempt is not None:
            raise ValueError("首次判断不能改绑，请重新取证")
        attempt = 1
        flow.inspect()  # 先检查运行身份，避免把输入冲突误报成收据错额。
    else:
        if attempt is None or attempt < 2:
            raise ValueError("复核须显式指定 --attempt，且至少为 2")
        row = flow.inspect()["steps"]["deliver"]
        # 只比较调用者给出的代次，不把当前代次赋给旧判断。
        if row["status"] != "uncertain" or row["attempt"] != attempt:
            raise ValueError("步骤状态或尝试编号已改变")
        prior = row["evidence"]
        if not prior or prior["attempt"] != attempt - 1 or prior["applied"] is not False:
            raise ValueError("缺少上一尝试未生效的依据")

    key = encode(["order-7", "deliver"])
    rows = receipts(root)
    if any(not isinstance(r, dict) or not isinstance(r.get("key"), str) for r in rows):
        raise ValueError("收据业务键无效，无法核实")
    found = [r for r in rows if r["key"] == key]
    note = f"第 {attempt} 次同步工作进程已退出，按业务键重查"
    if mode in {"confirm", "recheck-confirm"}:
        if len(found) != 1:
            raise ValueError("收据数目不足以确认")
        receipt = found[0]
        # 金额取自本次运行的输入约定。流水号描述收件顺序，不参与尝试号匹配。
        if type(receipt.get("amount")) is not int or receipt["amount"] != amount:
            raise ValueError("收据金额与订单不符")
        if type(receipt.get("number")) is not int or receipt["number"] < 1:
            raise ValueError("收据流水号无效")
        return flow.reconcile(
            "deliver", attempt, applied=True, artifact=receipt,
            evidence=f"{note}，唯一收据 #{receipt['number']}，金额 {amount}",
        )
    if found:
        raise ValueError("已查到收据，不能确认未生效")
    return flow.reconcile(
        "deliver", attempt, applied=False, evidence=f"{note}，未找到收据"
    )


def main(root: Path, mode: str, variant: str = "same", *, attempt: int | None = None) -> int:
    """旧命令只判断首次。复核命令需要显式传入独立核实的尝试号。"""
    flow = workflow(root, mode, variant)
    print(json.dumps({"pid": os.getpid(), "mode": mode}), flush=True)
    try:
        with inject_exit(mode):
            if mode in {"confirm", "absent", "recheck-confirm", "recheck-absent"}:
                result = check_delivery(flow, root, mode, attempt, order_amount(variant))
            elif attempt is not None:
                raise ValueError("只有复核命令可以指定尝试号")
            elif mode == "inspect":
                result = flow.inspect()
            else:
                result = flow.advance(
                    retry_failed=mode in {"retry", "before-call-retry", "lost-reply-retry"}
                )
    except RunBusy:
        print("BUSY", flush=True)
        return 23
    except OSError as exc:
        print(str(exc), flush=True)
        return 26
    except RunConflict:
        print("CONFLICT", flush=True)
        return 24
    except ValueError as exc:
        print(str(exc), flush=True)
        return 25
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="07.7 同步收件箱实验")
    parser.add_argument("root", type=Path)
    # 未知命令不能误入普通推进，尤其不能把拼错的复核当成新投递。
    parser.add_argument("mode", choices=(
        "inspect", "run", "retry", "hold", "reject", "bad-output",
        "before-intent", "before-call", "before-call-retry", "after-call",
        "after-commit", "after-terminal", "lost-reply", "lost-reply-retry",
        "confirm", "absent", "recheck-confirm", "recheck-absent",
    ))
    parser.add_argument("variant", nargs="?", default="same")
    parser.add_argument("--attempt", type=int, help="本次重新核实的尝试号")
    raise SystemExit(main(**vars(parser.parse_args())))
```

## 3. 从父进程观察恢复

创建测试文件。`launch` 用 `subprocess.run` 等到当前工作进程退出，校验退出码后才返回。先让摘要明确拒绝，查收据的数量、内容和下游收到的产物。随后在意图前或提交后退出，终态重投应只返回上一次的结果。

`my-agent-flow/backend/tests/chapters/test_ch07_07_durable.py`

```python
# my-agent-flow/backend/tests/chapters/test_ch07_07_durable.py
"""一、文件说明
    07.7 用不同 Python 子进程重开运行，分别检查账本、收件箱行数与退出码。

二、覆盖
    test_resume_failed       复用已提交产物，只重试已明确拒绝的摘要。
    test_restart_boundary    核对意图前、步骤提交后及终态后的退出。
    test_uncertain_receipt   写入后失联或序列化失败都要按回执对账。
    test_uncertain_absence   调用前退出需确认未生效；旧尝试的判断不能覆写新尝试。
    test_second_attempt      第二次未调用或写入失联，显式复核后只写一次。
    test_recheck_ambiguous   错额、重复收据都不能解除不确定状态。
    test_conflicting_recipe  四种身份冲突均在执行前拒绝。
    test_competing_process   同一运行只允许一个推进者，持有者死亡后可对账。
    test_identity_and_graph  图校验先于写入；输入键序无关，新 ID 是新运行。
    test_json_protocol       非法输入在写入前被拒绝，JSON 空值可正常补记。

三、运行
    uv run pytest tests/chapters/test_ch07_07_durable.py -q
"""

from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from myagentflow.plans.durable_workflow import Action, DurableWorkflow
from myagentflow.plans.parser import Step

WORKER = Path(__file__).with_name("durable_worker.py")


def command(root, mode, variant="same"):
    """同一目录复用同一运行 ID，每次返回新的解释器命令。"""
    return [sys.executable, str(WORKER), str(root), mode, variant]


def launch(root, mode, *options, variant="same", code=0):
    """记录实际 PID、输出、退出码；成功时解析最后一行状态。"""
    child = subprocess.run(
        [*command(root, mode, variant), *options],
        capture_output=True, text=True, timeout=15, check=False
    )
    print(
        f"{mode}/{variant} {options} exit={child.returncode}\n{child.stdout}{child.stderr}",
        flush=True,
    )
    assert child.returncode == code, child.stderr
    lines = child.stdout.splitlines()
    assert json.loads(lines[0])["mode"] == mode
    return json.loads(lines[-1]) if code == 0 else lines[-1]


def entries(root, name="receipts"):
    """读取业务接收记录，与工作流声称的成功独立核对。"""
    path = root / f"{name}.jsonl"
    return (
        [json.loads(line) for line in path.read_text().splitlines()]
        if path.exists()
        else []
    )


def test_resume_failed(tmp_path):
    """新进程读取失败原因，显式重试复用真实收据，再次运行不增加调用。"""
    before = launch(tmp_path, "reject")
    assert (
        before["status"] == "failed" and "已拒绝" in before["steps"]["summary"]["error"]
    )
    assert launch(tmp_path, "run") == before
    after = launch(tmp_path, "retry")
    assert after["status"] == "succeeded" and after["steps"]["summary"]["output"] == [
        7,
        1,
    ]
    assert launch(tmp_path, "retry") == after
    (receipt,) = entries(tmp_path)
    assert (
        receipt
        == before["steps"]["deliver"]["output"]
        == after["steps"]["deliver"]["output"]
    )
    attempts = entries(tmp_path, "summary-attempts")
    assert [row["received"] for row in attempts] == [{"deliver": receipt}] * 2
    assert (
        after["steps"]["deliver"]["attempt"] == 1
        and after["steps"]["summary"]["attempt"] == 2
    )


```

把下面的用例追加到同一文件。它们把“写入了但回执丢了”“尚未写但意图已记”“同一 ID 改了参数”分开核对。对第一次尝试作出的旧判断无法覆盖第二次不确定尝试。

`my-agent-flow/backend/tests/chapters/test_ch07_07_durable.py`

```python
@pytest.mark.parametrize(
    ("mode", "code", "saved", "writes"),
    [
        ("before-intent", 71, "pending", 0),
        ("after-commit", 74, "pending", 1),
        ("after-terminal", 74, "succeeded", 1),
    ],
)
def test_restart_boundary(tmp_path, mode, code, saved, writes):
    """按退出点区分未开始与已提交，重启及重复请求后真实收据都恰好一张。"""
    launch(tmp_path, mode, code=code)
    snapshot = launch(tmp_path, "inspect")
    assert snapshot["status"] == saved and len(entries(tmp_path)) == writes
    assert snapshot["steps"]["deliver"]["attempt"] == writes
    completed = launch(tmp_path, "run")
    assert completed["status"] == "succeeded" and completed["steps"]["summary"][
        "output"
    ] == [7, 1]
    assert launch(tmp_path, "run") == completed
    assert len(entries(tmp_path)) == len(entries(tmp_path, "summary-attempts")) == 1


@pytest.mark.parametrize(
    ("mode", "code", "message"),
    [
        ("after-call", 73, "尚未确认"),
        ("lost-reply", 26, "回执传输中断"),
        ("bad-output", 0, "产物无法编码"),
    ],
)
def test_uncertain_receipt(tmp_path, mode, code, message):
    """回执确实存在时停止自动重做；补记收据后下游才能看到该产物。"""
    launch(tmp_path, mode, code=code)
    blocked = launch(tmp_path, "inspect")
    assert (
        blocked["status"] == "uncertain"
        and message in blocked["steps"]["deliver"]["error"]
    )
    assert launch(tmp_path, "run") == launch(tmp_path, "retry") == blocked
    assert len(entries(tmp_path)) == 1 and not entries(tmp_path, "summary-attempts")
    assert "已查到收据" in launch(tmp_path, "absent", code=25)
    resolved = launch(tmp_path, "confirm")["steps"]["deliver"]
    assert resolved["evidence"] and resolved["output"] == entries(tmp_path)[0]
    assert "已改变" in launch(tmp_path, "confirm", code=25)
    assert launch(tmp_path, "run")["steps"]["summary"]["output"] == [7, 1]
    assert len(entries(tmp_path)) == 1


def test_uncertain_absence(tmp_path):
    """已提交意图但尚未调用也要核对；迟到的第一次核对不能解除第二次阻塞。"""
    launch(tmp_path, "before-call", code=72)
    assert launch(tmp_path, "retry")["status"] == "uncertain" and not entries(tmp_path)
    assert "不足" in launch(tmp_path, "confirm", code=25)
    assert launch(tmp_path, "absent")["steps"]["deliver"]["evidence"]
    assert launch(tmp_path, "run")["status"] == "failed"
    launch(tmp_path, "before-call-retry", code=72)
    assert "已改变" in launch(tmp_path, "absent", code=25)
    row = launch(tmp_path, "inspect")["steps"]["deliver"]
    assert (row["status"], row["attempt"]) == ("uncertain", 2)
    assert not entries(tmp_path)


@pytest.mark.parametrize("variant", ["input", "plan", "action", "edges"])
def test_conflicting_recipe(tmp_path, variant):
    """输入、计划版本、动作版本或依赖变化均拒绝复用已绑定的运行。"""
    launch(tmp_path, "after-call", code=73)
    before = launch(tmp_path, "inspect")
    assert launch(tmp_path, "confirm", variant=variant, code=24) == "CONFLICT"
    assert launch(tmp_path, "retry", variant=variant, code=24) == "CONFLICT"
    assert launch(tmp_path, "inspect") == before and len(entries(tmp_path)) == 1
    launch(tmp_path, "confirm")
    completed = launch(tmp_path, "run")
    assert launch(tmp_path, "run", variant=variant, code=24) == "CONFLICT"
    assert launch(tmp_path, "run") == completed and len(entries(tmp_path)) == 1


```

把下面的用例追加到同一文件。进程 A 发出 `READY` 表明它正在持锁执行，父进程此时才让 B 争用。放行 A 和杀死 A 各测一次，分别核对终态和接管后的对账。最后验证空值产物、图校验和新运行 ID。

`my-agent-flow/backend/tests/chapters/test_ch07_07_durable.py`

```python
@pytest.mark.parametrize("kill_owner", [False, True])
def test_competing_process(tmp_path, kill_owner):
    """管道就绪后第二进程争用，检查正常释放以及杀死持有者后的恢复。"""
    owner = subprocess.Popen(
        command(tmp_path, "hold"),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        # 超时只负责测试失败后的清理；进入竞争的条件是收到持锁动作发出的 READY。
        with ThreadPoolExecutor(1) as reader:
            try:
                header = reader.submit(owner.stdout.readline).result(timeout=10)
                ready = reader.submit(owner.stdout.readline).result(timeout=10)
                assert (
                    json.loads(header)["pid"] == owner.pid and ready.strip() == "READY"
                )
            except BaseException:
                owner.kill()
                raise
        assert launch(tmp_path, "run", code=23) == "BUSY"
        assert launch(tmp_path, "absent", code=23) == "BUSY"
        assert not entries(tmp_path)
        if kill_owner:
            owner.kill()
        stdout, stderr = owner.communicate(
            input=None if kill_owner else "GO\n", timeout=10
        )
        print(f"owner pid={owner.pid} exit={owner.returncode}\n{stdout}{stderr}")
        if kill_owner:
            assert (
                owner.returncode != 0
                and launch(tmp_path, "retry")["status"] == "uncertain"
            )
            assert launch(tmp_path, "absent")["status"] == "failed"
            assert launch(tmp_path, "retry")["status"] == "succeeded"
        else:
            assert owner.returncode == 0 and json.loads(stdout)["status"] == "succeeded"
        assert launch(tmp_path, "run")["steps"]["summary"]["output"] == [7, 1]
        assert len(entries(tmp_path)) == len(entries(tmp_path, "summary-attempts")) == 1
    finally:
        if owner.poll() is None:
            owner.kill()
        owner.communicate()


def test_json_protocol(tmp_path):
    """拒绝有损 JSON 输入；对账支持真实 null 产物并保留下游可辨的成功状态。"""

    def missing_receipt(key, inputs, upstream):
        """模拟动作已经返回但回执内容未知，须由接收方确认。"""
        raise OSError("无回执")

    args = (
        tmp_path,
        "null",
        [Step("one", "写入")],
        {"one": Action("1", missing_receipt)},
    )
    for bad in [float("nan"), {1: "value"}, ("tuple",), object()]:
        with pytest.raises((TypeError, ValueError)):
            DurableWorkflow(*args, plan_version="1", inputs=bad)
    assert not list(tmp_path.iterdir())
    flow = DurableWorkflow(*args, plan_version="1", inputs=None)
    with pytest.raises(OSError, match="无回执"):
        flow.advance()
    assert flow.inspect()["status"] == "uncertain"
    with pytest.raises(ValueError):
        flow.reconcile("one", 1, applied=True, evidence="缺产物")
    done = flow.reconcile(
        "one", 1, applied=True, artifact=None, evidence="收据记录为 null"
    )
    assert done["steps"]["one"]["output"] is None and done["status"] == "succeeded"
    assert flow.advance() == done


def test_identity_and_graph(tmp_path):
    """非法图在第一个动作前就失败；键序变化复用同一结果，新 ID 单独执行。"""
    invoked = []

    def echo(key, inputs, upstream):
        """保留实际收到的键和输入，区分缓存命中与新的逻辑运行。"""
        invoked.append(key)
        return inputs

    bound = {"one": Action("1", echo)}
    for bad in [
        [Step("one", "A", ["one"])],
        [Step("one", "A", ["missing"])],
        [Step("one", "A"), Step("one", "B")],
        [Step("other", "A")],
    ]:
        with pytest.raises(ValueError):
            DurableWorkflow(tmp_path, "A", bad, bound, plan_version="1", inputs={})
    assert not invoked and not list(tmp_path.iterdir())
    plan = [Step("one", "写入")]
    for run_id, data in [
        ("A", {"x": 1, "y": 2}),
        ("A", {"y": 2, "x": 1}),
        ("B", {"x": 1, "y": 2}),
    ]:
        flow = DurableWorkflow(
            tmp_path, run_id, plan, bound, plan_version="1", inputs=data
        )
        assert flow.advance()["steps"]["one"]["output"] == data
    assert list(map(json.loads, invoked)) == [["A", "one"], ["B", "one"]]


```

### 追加第二次尝试的两条路径 {#second-test}

继续向同一测试文件追加。先保留 `test_uncertain_absence` 的结尾，亲眼看到迟到判断被挡住。再用下面的测试独立重建两次中断。写入分支另开目录做首次写入对照，用 `read_bytes` 比较原件。最后把收据和摘要记录各解包成一个元素，多一行或少一行都会失败。

第二组反例只改临时目录里的数据。即使尝试号填对了，同键错额或重复两行时，两种结论都不能提交。

`my-agent-flow/backend/tests/chapters/test_ch07_07_durable.py`

```python
@pytest.mark.parametrize("written", [False, True], ids=["empty", "written"])
def test_second_attempt(tmp_path, written):
    """子进程逐个结束后再查同步收件箱。两个分支都先拒旧判断，再核实第 2 次。"""
    launch(tmp_path, "before-call", code=72)
    first = launch(tmp_path, "absent")["steps"]["deliver"]
    assert first["status"] == "failed" and not entries(tmp_path)
    assert first["evidence"]["attempt"] == 1 and first["evidence"]["applied"] is False

    if written:
        launch(tmp_path, "lost-reply-retry", code=26)
        # 在独立目录让第 1 次就写入。两张收据逐字节相同，无法从中读出尝试号。
        control = tmp_path / "first-write"
        launch(control, "lost-reply", code=26)
        assert launch(control, "inspect")["steps"]["deliver"]["attempt"] == 1
        assert (control / "receipts.jsonl").read_bytes() == (
            tmp_path / "receipts.jsonl"
        ).read_bytes()
        assert entries(tmp_path) == [{"key": '["order-7","deliver"]', "amount": 7, "number": 1}]
        old, opposite = "confirm", "absent"
    else:
        launch(tmp_path, "before-call-retry", code=72)
        assert not entries(tmp_path)
        old, opposite = "absent", "confirm"

    blocked = launch(tmp_path, "inspect")
    step = blocked["steps"]["deliver"]
    assert (step["status"], step["attempt"]) == ("uncertain", 2)
    assert step["evidence"] == first["evidence"] and step["output"] is None
    assert "已改变" in launch(tmp_path, old, code=25)
    assert "不能改绑" in launch(tmp_path, old, "--attempt", "2", code=25)
    mode = "recheck-" + old
    assert "显式" in launch(tmp_path, mode, code=25)
    assert "显式" in launch(tmp_path, mode, "--attempt", "1", code=25)
    assert "已改变" in launch(tmp_path, mode, "--attempt", "3", code=25)
    launch(tmp_path, "recheck-" + opposite, "--attempt", "2", code=25)
    assert launch(tmp_path, "retry") == launch(tmp_path, "run") == blocked
    assert not entries(tmp_path, "summary-attempts")

    # 此处的 2 来自本次受控实验。旧 note 仍指向 1，不能拿它解释第 2 次。
    checked = launch(tmp_path, mode, "--attempt", "2")
    row = checked["steps"]["deliver"]
    proof = row["evidence"]
    assert row["attempt"] == proof["attempt"] == 2 and proof["applied"] is written
    assert proof["note"] and proof["note"] != first["evidence"]["note"]
    assert not entries(tmp_path, "summary-attempts")
    if written:
        assert row["status"] == "succeeded" and row["output"] == entries(tmp_path)[0]
        assert checked["status"] == "pending"
        done = launch(tmp_path, "run")
    else:
        assert row["status"] == "failed" and row["output"] is None
        assert launch(tmp_path, "run") == checked and not entries(tmp_path)
        done = launch(tmp_path, "retry")

    assert done["status"] == "succeeded" and done["steps"]["summary"]["output"] == [7, 1]
    assert done["steps"]["deliver"]["attempt"] == (2 if written else 3)
    assert launch(tmp_path, "run") == done
    (receipt,) = entries(tmp_path)
    (summary,) = entries(tmp_path, "summary-attempts")
    assert summary["received"] == {"deliver": receipt} and receipt["number"] == 1


@pytest.mark.parametrize("duplicate", [False, True], ids=["amount", "duplicate"])
def test_recheck_ambiguous(tmp_path, duplicate):
    """仅在隔离的反例目录制造错额或多条记录。手中有正确尝试号依然不能下结论。"""
    launch(tmp_path, "before-call", code=72)
    launch(tmp_path, "absent")
    launch(tmp_path, "lost-reply-retry", code=26)
    before = launch(tmp_path, "inspect")
    (original,) = entries(tmp_path)
    rows = [original, dict(original, number=2)] if duplicate else [dict(original, amount=8)]
    path = tmp_path / "receipts.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    message = launch(tmp_path, "recheck-confirm", "--attempt", "2", code=25)
    assert ("数目" if duplicate else "金额") in message
    assert "已查到" in launch(tmp_path, "recheck-absent", "--attempt", "2", code=25)
    assert launch(tmp_path, "retry") == before and before["status"] == "uncertain"
    assert entries(tmp_path) == rows and not entries(tmp_path, "summary-attempts")
```

### 先检查动作计数，再检查账本目录是否存在

在原测试旁创建以下文件，保留两个入口各自的观测值。

新建 `my-agent-flow/backend/tests/chapters/test_durable_plan_entry.py`

```python
# my-agent-flow/backend/tests/chapters/test_durable_plan_entry.py
"""一、文件说明
    07.7 持久工作流入口的公开契约。

二、覆盖
    test_reject_before_journal_or_action()  验证文本歧义和手写悬空依赖都在建库及执行动作之前被拒绝。

三、运行
    uv run pytest tests/chapters/test_durable_plan_entry.py -q
"""
import pytest
from myagentflow.plans.durable_workflow import Action, DurableWorkflow
from myagentflow.plans.parser import Step, parse


def test_reject_before_journal_or_action(tmp_path):
    """验证文本歧义和手写悬空依赖都在建库及执行动作之前被拒绝。"""
    root = tmp_path / "runs"
    receipts = []
    actions = {k: Action("1", lambda key, data, deps: receipts.append(key))
               for k in ("s1", "s2", "s3")}
    def advance(steps):
        """经过正常构造与推进入口，同时覆盖可能写出账本的第一步。"""
        return DurableWorkflow(root, "发布", steps, actions, plan_version="1", inputs=None).advance()

    with pytest.raises(ValueError, match="歧义"):
        advance(parse("- [ ] 取数\n- [ ] 取数\n- [ ] 入库 depends: 取数"))
    # 直接构造 Step 绕过文本层时，持久入口仍会独立拒绝悬空边。
    with pytest.raises(ValueError, match="依赖"):
        advance([Step("s1", "取数"), Step("s2", "取数"), Step("s3", "入库", ["Missing"])])
    assert receipts == [] and not root.exists()
```

## 4. 运行与验收

1. 在 `my-agent-flow/backend` 运行定向测试。原 17 项和新增 4 项共 21 项。测试使用临时目录和本地 Python 子进程。

```bash
uv run pytest tests/chapters/test_ch07_07_durable.py tests/chapters/test_durable_plan_entry.py -q
```

2. 单看动作返回但未落盘的反例，在输出中找到退出码 73、两次被挡住的推进、一次补记成功和摘要产物 `[7, 1]`。观察各行 PID，确认重开使用了新的解释器。

```bash
uv run pytest tests/chapters/test_ch07_07_durable.py -q -s -k 'uncertain_receipt and after-call'
```

3. 在同一目录跟读两条第二次尝试及两条反例。先找第 1 次的退出码 72，再找第 2 次的 72 或 26。旧判断退出 25 后仍应看见 `attempt=2` 与旧 `evidence.attempt=1` 同时存在，摘要还没有执行。

```bash
uv run pytest tests/chapters/test_ch07_07_durable.py -q -s -k 'second_attempt or recheck_ambiguous'
```

4. 在同一 backend 运行累计回归，连同前章的内存恢复和显式 `input_steps` 一起检查。按当前正文从第二工程基线累建到这里共 70 项，修订前为 66 项。

```bash
uv run pytest -q
```

**改一处再试。** 在临时练习中把 `test_uncertain_receipt` 对账前预期收据行数从 1 改为 2，再运行第 2 条命令。断言应显示实际只有一张收据。恢复为 1 后重跑。这个观察独立于运行状态字符串。

### 手动走两条路径 {#replay}

在 `my-agent-flow/backend` 的同一个终端逐条执行，每次从新临时目录开始。用普通交互式 shell，遇到预期的非零退出码时继续下一行。不要并行运行这些命令。

```bash
lab=$(mktemp -d "${TMPDIR:-/tmp}/order-7.XXXXXX")
```

先做对照，再为两个分支分别制造第一次中断。表中预期栏开头的数字是**进程退出码**。命令返回 0 时仍要看步骤状态。

| 按顺序执行 | 预期观察 |
|---|---|
| `uv run python tests/chapters/durable_worker.py "$lab/first" lost-reply` | 26，首次写入后丢回包 |
| `uv run python tests/chapters/durable_worker.py "$lab/empty" before-call` | 72，意图已提交，尚未调用 |
| `uv run python tests/chapters/durable_worker.py "$lab/empty" absent` | 0，`failed`，证据为 1、false |
| `uv run python tests/chapters/durable_worker.py "$lab/written" before-call` | 72，另一份空目录 |
| `uv run python tests/chapters/durable_worker.py "$lab/written" absent` | 0，首次未生效 |

**路径 A · 再次未调用。** 第二次进程已退出。第 1 次的证明只解释第 1 次，即使这两次都没有写入也不能复用。

| 按顺序执行 | 预期观察 |
|---|---|
| `uv run python tests/chapters/durable_worker.py "$lab/empty" before-call-retry` | 72，第 2 次也停在调用前 |
| `uv run python tests/chapters/durable_worker.py "$lab/empty" absent` | 25，旧 1 被拒 |
| `uv run python tests/chapters/durable_worker.py "$lab/empty" inspect` | 0，当前尝试 2，旧证据 1 |
| `test ! -e "$lab/empty/receipts.jsonl"` | 0，本地收件箱尚未创建 |
| `uv run python tests/chapters/durable_worker.py "$lab/empty" recheck-absent --attempt 2` | 0，重查该键后记录 2、false |
| `uv run python tests/chapters/durable_worker.py "$lab/empty" run` | 0，仍是 `failed` |
| `uv run python tests/chapters/durable_worker.py "$lab/empty" retry` | 0，第 3 次才写入，摘要 `[7, 1]` |

**路径 B · 写入后丢回包。** 先确认旧判断被拒，再比较两个目录的收据。`number=1` 在两个目录都成立，不能拿它给本次判断编号。

| 按顺序执行 | 预期观察 |
|---|---|
| `uv run python tests/chapters/durable_worker.py "$lab/written" lost-reply-retry` | 26，第 2 次已写入 |
| `uv run python tests/chapters/durable_worker.py "$lab/written" confirm` | 25，旧 1 被拒 |
| `uv run python tests/chapters/durable_worker.py "$lab/written" inspect` | 0，仍为第 2 次 `uncertain` |
| `cat "$lab/written/receipts.jsonl"` | 只有订单 7 的一张收据，金额 7，流水号 1 |
| `cmp "$lab/first/receipts.jsonl" "$lab/written/receipts.jsonl"` | 0，无差异 |
| `uv run python tests/chapters/durable_worker.py "$lab/written" recheck-confirm --attempt 2` | 0，记录 2、true 和实际收据，摘要仍为 `pending` |
| `uv run python tests/chapters/durable_worker.py "$lab/written" run` | 0，投递仍为第 2 次，摘要 `[7, 1]` |
| `wc -l "$lab/empty/receipts.jsonl" "$lab/written/receipts.jsonl"` | 两个文件各一行 |

若把新命令的 `--attempt 2` 改成 `--attempt 3` 或直接省略，复核退出 25，未核实前运行 `retry` 也不会放行。回到[任务队列笔记的“注意事项与最佳实践”](../../../agent-learning/chapter_22_deployment/08_task_queue_cost.md)，把写收据换成发邮件，把提交成功换成写 Redis 标记。两步之间中断时，用路径 B 解释为什么仅凭本地没有成功标记就重发可能产生第二封邮件。

## 5. 怎么定位失败

| 表现 | 看哪个事实 | 如何处理 |
|---|---|---|
| 返回 `RunBusy` | 是否还有同一运行的推进者或对账者持锁 | 确认持有者结束后用同一 ID 再查看；保留原锁文件 |
| 抛出 `RunConflict` | 当前金额、图结构、动作版本是否与首次绑定一致 | 恢复原版本继续旧意图；新业务意图分配新运行 ID |
| `uncertain` 且能确认收据归属 | 同步写者已停，前次未生效，按业务键查到唯一且金额匹配的收据，另核账本尝试号 | `reconcile(applied=True, artifact=实际产物, ...)` 补记，再推进下游 |
| `uncertain` 且无法确定远端结果 | 接收方是否有权威查询，旧请求是否可能稍后生效 | 停住该步骤并对账；对确证未生效的尝试才录入 `applied=False` |
| 成功返回了不可编码对象 | 状态中的 error、接收方实际回执 | 提供符合 JSON 协议的真实产物。变更动作实现时更新版本，已绑定运行继续使用原约定 |

下一章[持久任务账本与认领代次](../08-持久任务账本与认领代次/README.md)要回答谁有权提交任务结果。进入 08 篇时区分**定时投递的身份**与**工作流的运行身份**。以上验证止于一个本机同步工作流；多机租约、外部服务去重及业务补偿需要各自的实现和证据。
