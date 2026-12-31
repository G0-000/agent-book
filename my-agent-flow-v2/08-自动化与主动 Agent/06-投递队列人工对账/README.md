# 第 08.6 章　投递队列人工对账

[学习卡 08.6](%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.6.md)

[本篇目录](../README.md#章节) · [前置 08.5 有界投递队列](../05-有界投递队列与受控退避/README.md) · [下一章 08.7 时隙与持久运行交接](../07-时隙与持久运行交接/README.md)

容量只有 1 格。周一的日报已经发出，渠道在返回收据前断开。周二的日报因此进不了队列。重开 SQLite 仍然满载。怎样在保留周一的业务键、正文和尝试历史的同时，为周二腾出名额？

## 人工结论也属于状态变更

读旧笔记《Human-in-the-Loop》的状态保存和恢复步骤。实际对账时，操作人看到的内容可能比数据库中的版本旧。将作用域、内容、版本及证据一起校验；审计和状态在同一事务落盘，才能回答“是谁依据哪张回执释放了队列容量”。 [暂停与恢复](../../../agent-learning/chapter_langgraph/05_human_in_the_loop.md)

## 沿调用链找到不确定性

从 EvoFlow 的自动化运行器读起。它从本次运行提取正文，将渠道、目标、标题和正文交给发送函数。跟进飞书分支，适配器等待渠道服务返回，再向上层返回成功。异常会进入外层重试。这条路径展示的是渠道调用及其本地返回值。[运行器的发送点](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/gateway/automation_runner.py#L1842) · [渠道入口](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/gateway/channel_result_push.py#L1062) · [异常重试](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/gateway/channel_result_push.py#L549)

08.5 用本地替身模拟这个边界。工作者先提交 running，再调用发送函数，再用第二个事务写收据。远端接受正文与本地提交收据分属两个系统，中间断连可能只丢了确认。替身调用一次后抛出超时，重开仍可观察到 uncertain；再调用 tick 也不会触碰这条记录。重读旧笔记的[常见坑](../../../my-agent-flow/08-自动化与主动Agent/04-通知投递与任务管理.md#常见坑)，把“渠道消息与任务中心状态不一致”具体化为这段窗口。[长任务队列与成本治理](../../../agent-learning/chapter_22_deployment/08_task_queue_cost.md#任务队列方案对比)讨论持久化作业状态；这里保留原行，才能在进程重启后辨认同一次业务意图。

下面的本地决议表与人工入口是教学扩展。HTTP 的幂等语义解释了自动重试所需的前提；仅凭超时，操作者无法推断对端未执行。本实验把两次本地写入放入同一个 SQLite 写事务，一个库只有一个并发写者。资料核对日期为 2026-12-28。[RFC 9110 §9.2.2](https://www.rfc-editor.org/rfc/rfc9110#section-9.2.2) · [SQLite 事务](https://www.sqlite.org/lang_transaction.html#deferred_immediate_and_exclusive_transactions)

## 先分清两份样本 {#two-samples}

| 实验 | 最后一次已提交的状态 | 重开后能做什么 |
|---|---|---|
| [08.5 学习卡](../05-有界投递队列与受控退避/学习卡-08.5.md) 的 `test_worker_exit` 在回调中硬退出 | `running`，还没有写回结果 | 保留占位，`pending(scope)` 查不到这条记录。即使手填快照，`resolve` 也会拒绝 |
| 本章第三步的 `blocked` 在另一临时库里模拟回执超时 | 回调抛出 `TimeoutError` 后结束，`tick` 捕获异常并提交 `uncertain` | 仍然占位，但能查到本次尝试，接下来可以核证 |

两次实验沿用同一份代码，各自从空库开始。不要把前一条改成后一条，也不要按年龄重发。回调结束只能说明本地调用已返回或抛错，收件事实仍要另查。

## 谁可以决定，决定什么

本机演练由受信任的调用方先确定操作者及其获准处理的工作区、账号、渠道、收件人四元组。每次查看和决议都显式传入这组范围。外部系统若开放入口，必须从登录身份和授权关系取得这些值。示例字符串只做记录，不能用请求中自报的身份或范围授权。

| 查看所见 | 操作前提 | 结果 |
|---|---|---|
| uncertain，收到对应渠道回执 | 人工核实收件范围、业务键、尝试号及原文，保存可复查的回执引用 | sent，释放名额 |
| uncertain，业务方明确决定终止 | 保存放弃授权的工单引用和理由，接受对端可能已收到这一事实 | abandoned，释放名额 |
| uncertain，只有口头猜测、空凭据或内容不符 | 留待补证；不要提交决议 | 保持 uncertain，继续占位 |
| running，包括进程退出后遗留的认领 | SQLite 无法判断发送者或远端请求是否仍活跃 | 列表不返回，决议拒绝；正常迟到的回执仍由工作者提交 |
| sent、abandoned 或其他终态 | 只允许重放已提交的相同决议 | 返回首次审计；不同决议拒绝 |

操作顺序是 **查看 → 核对外部记录 → 提交本地决议 → 查看审计 → 再尝试入队**。先用 pending(scope) 读取 ReviewItem；把当时看到的快照交给 resolve，不要在提交前自动刷新版本。resolve 读回当前行，比对范围、ID、attempt、业务键和完整正文。如果同一决议已提交，返回包含原时间的字典；否则检查状态，在同一事务中改变状态并插入审计行。调用链上没有 send。每条原投递只决议一次，原来的容量查询会自动排除两个终态，原业务键仍然有效。

## 本章目录与前置

完成 03 阶段基线至 08.5 后，在同一工程的 `my-agent-flow/backend` 继续。沿用 08.5 的 Scope、DeliveryQueue 和临时库测试习惯。本章只新建下面两个文件。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/automation/
│   ├── delivery_policy.py          # 已有，解释单次回执
│   ├── delivery_queue.py           # 已有，认领、发送、容量及去重
│   └── reconciliation.py           # 新建，查看与决议
└── tests/chapters/
    ├── test_ch08_05_delivery.py     # 保留
    └── test_ch08_06_reconciliation.py
```

## 逐步实现 {#implementation}

### 第一步　新建快照与只读查询

写入以下内容。首次构造 Reconciler 时在原数据库增建审计表，旧投递行无需迁移。pending 用独立连接取出四维范围内的 uncertain 行，排序后返回给操作者；冻结的快照持有当时所见的版本和原文。

my-agent-flow/backend/packages/harness/myagentflow/automation/reconciliation.py

```python
"""一、文件说明：本地操作者核对凭据后，关闭已经结束发送的 uncertain 尝试。
二、目录结构：packages/harness/myagentflow/automation/reconciliation.py 与 delivery_queue.py 共用一个数据库。
三、调用链：pending 返回范围内的快照；resolve 在原队列的写事务中核对快照、更新并保存审计。
调用方提供已获授权的范围、操作人和线下核实的凭据引用。本模块不连接渠道或身份服务。
"""

import sqlite3
from contextlib import closing
from dataclasses import dataclass

from .delivery_queue import DeliveryQueue, Scope


@dataclass(frozen=True)
class ReviewItem:
    """操作者看到的投递版本。保留原键和完整正文，以便与外部凭据逐项核实。"""

    scope: Scope
    record_id: int
    attempt: int
    intent: str
    body: str


class Reconciler:
    """为 08.5 的已有队列增加本地决议入口。原投递行持续承担去重职责。"""

    def __init__(self, queue: DeliveryQueue):
        """首次使用时增建审计表。一条原记录只允许一个最终决议，重开沿用该表。"""
        self.queue = queue
        with queue._write() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS resolution (
                record_id INTEGER PRIMARY KEY, scope TEXT NOT NULL, attempt INTEGER NOT NULL,
                intent TEXT NOT NULL, body TEXT NOT NULL, before_state TEXT NOT NULL,
                after_state TEXT NOT NULL, actor TEXT NOT NULL, reason TEXT NOT NULL,
                evidence TEXT NOT NULL, decided_at REAL NOT NULL)""")

    def pending(self, scope: Scope) -> list[ReviewItem]:
        """按已授权的四维范围列出未决快照；正在发送或进程死亡遗留的 running 均不可领取。"""
        with closing(sqlite3.connect(self.queue.path)) as db:
            rows = db.execute(
                """SELECT id,attempt,intent,body FROM delivery
                   WHERE scope=? AND state='uncertain' ORDER BY id""",
                (scope.encoded(),),
            )
            return [ReviewItem(scope, *row) for row in rows]

```

### 第二步　追加决议方法

接在同一类内，保留四格缩进。取得写锁后先查业务快照，再查旧审计。重复请求必须在检查终态之前处理，否则成功提交后因响应丢失而重试的操作者将收到错误。最后写状态与审计，两者随队列事务一同提交或回滚。

my-agent-flow/backend/packages/harness/myagentflow/automation/reconciliation.py

```python
    def resolve(
        self,
        scope: Scope,
        item: ReviewItem,
        decision: str,
        *,
        actor: str,
        reason: str,
        evidence: str,
    ) -> dict:
        """确认送达或明确放弃。重放相同请求返回第一次提交的审计，其他不匹配均报错。"""
        encoded = scope.encoded()
        if item.scope != scope or decision not in ("sent", "abandoned"):
            raise ValueError("invalid scope or decision")
        for value in (item.record_id, item.attempt):
            if type(value) is not int or not 1 <= value <= 2**63 - 1:
                raise ValueError("invalid record or attempt")
        for value in (item.intent, item.body, actor, reason, evidence):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("missing review field")

        # 先取得写锁再检查，两个操作者不能都基于同一个旧快照通过检查。
        with self.queue._write() as db:
            row = db.execute(
                """SELECT state FROM delivery
                   WHERE id=? AND scope=? AND attempt=? AND intent=? AND body=?""",
                (item.record_id, encoded, item.attempt, item.intent, item.body),
            ).fetchone()
            if row is None:
                raise ValueError("snapshot mismatch")

            prior = db.execute(
                "SELECT * FROM resolution WHERE record_id=?", (item.record_id,)
            ).fetchone()
            if prior is not None:
                request = (decision, actor, reason, evidence)
                stored = tuple(
                    prior[k] for k in ("after_state", "actor", "reason", "evidence")
                )
                if request != stored:
                    raise ValueError("conflicting resolution")
                return dict(prior)
            if row["state"] != "uncertain":
                raise ValueError("record is not uncertain")

            # 保留正文、业务键和尝试编号。若后面的 INSERT 或提交失败，状态也随事务回滚。
            db.execute(
                "UPDATE delivery SET state=?,reason='manual_resolution' WHERE id=?",
                (decision, item.record_id),
            )
            db.execute(
                """INSERT INTO resolution
                   (record_id,scope,attempt,intent,body,before_state,after_state,actor,reason,evidence,decided_at)
                   VALUES (?,?,?,?,?,'uncertain',?,?,?,?,?)""",
                (
                    item.record_id,
                    encoded,
                    item.attempt,
                    item.intent,
                    item.body,
                    decision,
                    actor,
                    reason,
                    evidence,
                    self.queue._now(),
                ),
            )
            return dict(
                db.execute(
                    "SELECT * FROM resolution WHERE record_id=?", (item.record_id,)
                ).fetchone()
            )
```

### 第三步　新建临时库和发送替身

在新的 `tmp_path` 下用 08.5 的队列发第一条通知。替身先记录调用再抛出超时。重开这个新库，确认下一条仍被拒绝，再构造 `Reconciler`，检查待核列表里恰有一条。这里的 `PROOF` 是测试预设的凭据，文末实验再把待核快照和替身的收件记录逐项比对。

my-agent-flow/backend/tests/chapters/test_ch08_06_reconciliation.py

```python
"""一、文件说明：从 08.5 的真实队列入口产生不明结果，再由两个独立连接核对提交结果。
二、目录结构：tests/chapters/test_ch08_06_reconciliation.py 对应 automation/reconciliation.py。
三、主要观察：临时库中的状态、审计行数和发送替身的调用记录，涵盖重启、竞争与回滚。
"""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from threading import Barrier

import pytest
from myagentflow.automation.delivery_queue import DeliveryQueue, Scope
from myagentflow.automation.reconciliation import Reconciler, ReviewItem

TEAM = Scope("w", "account", "stub", "room")
PROOF = {"actor": "reviewer", "reason": "matched record", "evidence": "local:case-7"}


def ledger(path):
    """另开连接，只观察已经对其他操作者可见的状态和审计条数。"""
    with closing(sqlite3.connect(path)) as db:
        return db.execute(
            "SELECT state FROM delivery ORDER BY id"
        ).fetchall(), db.execute("SELECT COUNT(*) FROM resolution").fetchone()[0]


@pytest.fixture
def blocked(tmp_path):
    """先用旧入口丢失回执、重开并重试入队，再打开新入口；验证原数据可以升级。"""
    path = tmp_path / "queue.db"
    q = DeliveryQueue(path, capacity=1)
    calls = []

    def lost(*args):
        """保留调用参数，模拟对端写入后收据在返回途中丢失。"""
        calls.append(args)
        raise TimeoutError

    assert q.enqueue(TEAM, "day", "日报") == "queued"
    assert q.tick(lost) == "uncertain"
    q = DeliveryQueue(path, capacity=1, clock=lambda: 42)
    assert q.enqueue(TEAM, "next", "第二份") == "full"
    r = Reconciler(q)
    (item,) = r.pending(TEAM)
    return q, r, item, calls


```

### 第四步　追加业务验收

分别走确认与放弃，核对审计全部字段，再用不同的时钟验证重放稳定。随后逐个改变范围、版本、内容和决议字段，检查原行与审计行数。

my-agent-flow/backend/tests/chapters/test_ch08_06_reconciliation.py

```python
@pytest.mark.parametrize("decision", ["sent", "abandoned"])
def test_resolution_survives_restart(blocked, decision):
    """两种决议都释放名额。重开后返回原审计时间；保留原键去重及异文冲突。"""
    q, r, item, calls = blocked
    record = r.resolve(TEAM, item, decision, **PROOF)
    assert record == dict(
        record_id=item.record_id,
        scope=TEAM.encoded(),
        attempt=1,
        intent="day",
        body="日报",
        before_state="uncertain",
        after_state=decision,
        decided_at=42,
        **PROOF,
    )
    restarted = DeliveryQueue(q.path, capacity=1, clock=lambda: 99)
    r = Reconciler(restarted)
    assert r.resolve(TEAM, item, decision, **PROOF) == record
    assert r.pending(TEAM) == []
    assert restarted.tick(lambda *args: calls.append(args)) is None
    assert ledger(q.path) == ([(decision,)], 1)
    assert restarted.enqueue(TEAM, "day", "日报") == "duplicate"
    assert restarted.enqueue(TEAM, "day", "改稿") == "conflict"
    assert restarted.enqueue(TEAM, "next", "第二份") == "queued"
    assert calls == [(TEAM, "day", "日报")]


@pytest.mark.parametrize("field", ["workspace", "account", "channel", "recipient"])
def test_scope_is_checked_at_lookup_and_write(blocked, field):
    """看不到其他范围的条目。即使抄到记录 ID 并伪造快照范围，SQL 比对仍会拒绝。"""
    q, r, item, _ = blocked
    other = replace(TEAM, **{field: "other"})
    assert r.pending(other) == []
    for snapshot in (item, replace(item, scope=other)):
        with pytest.raises(ValueError):
            r.resolve(other, snapshot, "sent", **PROOF)
    assert ledger(q.path) == ([("uncertain",)], 0)


@pytest.mark.parametrize(
    "change",
    [
        {"record_id": True},
        {"record_id": 2},
        {"attempt": 2},
        {"intent": "other"},
        {"body": "edited"},
    ],
)
def test_version_and_content(blocked, change):
    """拒绝非法编号、过期尝试和改过的内容；未决条目保持原样。"""
    q, r, item, _ = blocked
    with pytest.raises(ValueError):
        r.resolve(TEAM, replace(item, **change), "sent", **PROOF)
    assert ledger(q.path) == ([("uncertain",)], 0)


@pytest.mark.parametrize(
    "change",
    [
        {"actor": " "},
        {"reason": ""},
        {"evidence": None},
        {"decision": "pending"},
    ],
)
def test_incomplete_or_retry(blocked, change):
    """缺少凭据、原因或操作者，以及要求重新发送，均不能解除占位。"""
    q, r, item, _ = blocked
    with pytest.raises(ValueError):
        r.resolve(TEAM, item, **(dict(decision="sent", **PROOF) | change))
    assert q.enqueue(TEAM, "next", "第二份") == "full"
    assert ledger(q.path) == ([("uncertain",)], 0)


@pytest.mark.parametrize(
    "change",
    [
        {"actor": "second"},
        {"reason": "changed"},
        {"evidence": "case:9"},
        {"decision": "abandoned"},
    ],
)
def test_conflicting_replay(blocked, change):
    """只允许完全一致的重放，任何修改均保留首次提交的决议。"""
    q, r, item, _ = blocked
    first = r.resolve(TEAM, item, "sent", **PROOF)
    with pytest.raises(ValueError, match="conflicting"):
        r.resolve(TEAM, item, **(dict(decision="sent", **PROOF) | change))
    assert r.resolve(TEAM, item, "sent", **PROOF) == first
    assert ledger(q.path) == ([("sent",)], 1)


```

### 第五步　追加故障与竞争实验

审计插入触发异常时，从另一连接检查状态是否回滚。两个操作者同时决议时，检查一致请求是否共享结果、不同请求是否只有一个成功。最后在仍活跃的发送回调内尝试人工决议，核对正常回执是否仍能提交。

my-agent-flow/backend/tests/chapters/test_ch08_06_reconciliation.py

```python
def test_audit_failure_rolls_back_state(blocked):
    """在状态写入之后强制审计 INSERT 抛错；新连接仍见旧状态且容量未释放。"""
    q, r, item, _ = blocked
    with closing(sqlite3.connect(q.path)) as db:
        db.execute("""CREATE TRIGGER fail BEFORE INSERT ON resolution BEGIN
                      SELECT RAISE(ABORT, 'audit unavailable'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="audit unavailable"):
        r.resolve(TEAM, item, "sent", **PROOF)
    assert r.pending(TEAM) == [item]
    assert ledger(q.path) == ([("uncertain",)], 0)
    assert q.enqueue(TEAM, "next", "第二份") == "full"


@pytest.mark.parametrize("second", ["sent", "abandoned"])
def test_concurrent_reviews(blocked, second):
    """两个独立连接同时决议；一致时共享审计，不一致时只有一个提交成功。"""
    q, _, item, calls = blocked
    gate = Barrier(2, timeout=5)

    def decide(decision):
        """各自打开同一队列，等另一个操作者准备好后提交并记录结果。"""
        r = Reconciler(DeliveryQueue(q.path, capacity=1))
        gate.wait()
        try:
            return r.resolve(TEAM, item, decision, **PROOF)
        except ValueError as exc:
            assert str(exc) == "conflicting resolution"
            return None

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(decide, ["sent", second]))
    committed = [audit for audit in outcomes if audit is not None]
    assert len(committed) == (2 if second == "sent" else 1)
    assert all(audit == committed[0] for audit in committed)
    assert ledger(q.path) == ([(committed[0]["after_state"],)], 1)
    assert calls == [(TEAM, "day", "日报")]


def test_running_sender_is_excluded(tmp_path):
    """在发送回调仍活跃时用另一连接提交伪造决议；迟到的正常回执仍由工作者处理。"""
    from myagentflow.automation.delivery_policy import Receipt

    q = DeliveryQueue(tmp_path / "live.db", capacity=1)
    q.enqueue(TEAM, "day", "日报")
    r = Reconciler(q)

    def delayed(*args):
        """模拟工作者等回执期间有人尝试清理占位，只能继续等待。"""
        assert r.pending(TEAM) == []
        item = ReviewItem(TEAM, 1, 1, "day", "日报")
        with pytest.raises(ValueError, match="not uncertain"):
            r.resolve(TEAM, item, "abandoned", **PROOF)
        assert ledger(q.path) == ([("running",)], 0)
        return Receipt(200)

    assert q.tick(delayed) == "sent"
    assert ledger(q.path) == ([("sent",)], 0)
```

## 运行与验收

以下命令均在 `my-agent-flow/backend` 执行。

1. 用本地临时库走一次人工核对。示例中的回执引用和操作人都是模拟数据；实际确认时应先在获准访问的渠道记录中核实。观察第一次投递后的容量、最终审计和实际发送次数。

```bash
uv run python - <<'PYTHON'
from pathlib import Path
from tempfile import TemporaryDirectory
from myagentflow.automation.delivery_queue import DeliveryQueue, Scope
from myagentflow.automation.reconciliation import Reconciler

with TemporaryDirectory() as folder:
    queue = DeliveryQueue(Path(folder) / "demo.db", capacity=1)
    scope = Scope("team", "account", "stub", "room")
    received = []
    def lose_receipt(*message):
        received.append(message)
        raise TimeoutError

    queue.enqueue(scope, "day1", "周一日报")
    assert queue.tick(lose_receipt) == "uncertain"
    assert queue.enqueue(scope, "day2", "周二日报") == "full"
    review = Reconciler(queue)
    item, = review.pending(scope)
    assert received == [(item.scope, item.intent, item.body)]
    audit = review.resolve(scope, item, "sent", actor="学员", reason="匹配替身收件记录", evidence="stub:row-1")
    assert queue.tick(lose_receipt) is None
    print(audit["before_state"], audit["after_state"], queue.enqueue(scope, "day2", "周二日报"), len(received))
PYTHON
```

预期输出 `uncertain sent queued 1`。依次读作审计中的原状态、核证后状态、周二入队结果和周一的发送次数。反例见下方定向测试中的 `test_incomplete_or_retry`。空凭据会触发 `ValueError`，独立连接仍读到 `uncertain` 和零条审计，第二份仍是 `full`。

2. 执行本章定向测试。

```bash
uv run pytest tests/chapters/test_ch08_06_reconciliation.py -q
```

3. 检查本章两个新增文件。

```bash
uv run ruff check packages/harness/myagentflow/automation/reconciliation.py tests/chapters/test_ch08_06_reconciliation.py
```

4. 运行到本章为止的累计测试。

```bash
uv run pytest -q
```

验收时核对三件事：已决原行仍可去重，名额可用于新键，替身调用数仍为 1。审计记录是本地应用约定；能直接修改数据库的人仍可改写它。凭据引用须由操作者核实，本章没有远端验真、生产身份认证、遗留 running 的停工调查或重新排队入口。
