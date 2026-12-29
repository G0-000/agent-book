# 08.7 时隙与持久运行交接

09:00 的日报已经认领，但进程在开始求和前退出。下一次扫描看到这个分钟已被占用，从哪里找回当时的输入？本章的可观察目标是重开同一临时库，找到同一个运行号，算出 42。

**前置**　从 [08.6](../06-%E6%8A%95%E9%80%92%E9%98%9F%E5%88%97%E4%BA%BA%E5%B7%A5%E5%AF%B9%E8%B4%A6/README.md) 的工程继续。08.1 教规则和运行，08.2 教 cron 与分钟键，08.3、08.4 说明触发和通知的区别，08.5、08.6 处理外部回执不明。07.8 的租约与认领代次用于理解旧工作者为何会被拒绝。本章只导入 08.2 的 `matches`。

## 从上游调用链找到崩溃窗口

从[网关调度循环](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L2167)跟到 [认领仓储](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/automation_repositories.py#L223)。仓储插入时隙后返回认领结果，网关再[派发执行](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L2207)。读仓储第 283–299 行：已过期的认领会记为 `abandoned`，返回未获授，不会自动再跑。08.2 的教学简化只写规则和分钟。首次返回 True 后关库，即使业务从未执行，再次打开认领也只得到 False。

旧笔记[《长任务队列与成本治理》“长任务”](../../../agent-learning/chapter_22_deployment/08_task_queue_cost.md)第 19 行把快速受理、持久排队、工作者和结果落库拆开。本章借这个分工，把“这个分钟归谁”和“以后该做什么”合并为一行。旧 AgentFlow [调度语义对齐说明](../../../agent-flow/doc-code/scheduler/%E8%AF%AD%E4%B9%89%E5%AF%B9%E9%BD%90%E8%AF%B4%E6%98%8E.md)中“定时触发”区分了时间判断与计划执行。内存队列中的输入不会随时隙认领一起落盘。

## 先画出一次提交

|谁在行动|输入 → 持久变化|若立刻退出|
|---|---|---|
|调度者 tick → matches → admit|规则永久 ID、带时区时刻、可信配置版本、整数元组 → 唯一 UTC 分钟键和 pending 运行|提交前回滚，提交后由 due 找回|
|工作者 due → claim|每批至多 64 个候选，逐个按当前库状态裁决 → running、代次、到期秒|到期可以获授下一代|
|工作者 work → finish|锁外计算固定快照之和 → 在一个 UPDATE 中写结果与 done|回复丢失时用原时隙或运行号读取结果|

两个规则可以在同一分钟执行。永久规则 ID 不能分配给另一项业务。配置的发布者负责给变更分配新版本；受理事务把版本和输入固定下来。重投已有键时先比对两者，再返回原 ID。暂停与新受理争用同一写事务：暂停先提交就拒绝新键，受理先提交就保留原工作。恢复不读取今日的新配置。

pending 可立即领取；running 在 `now < eligible` 时才允许同代提交，等号归接管方。每次获授先消耗一次预算，到期和计算失败共用两次机会。最后一次持有者崩溃时，扫描者再次 claim 才将其转为 failed。done 与 failed 都退出扫描。一次扫描只处理有索引的到期候选；调用方按批推进，无全历史分钟回扫。

SQLite 同一时刻只有一个写事务。锁忙最多等待 250 毫秒后向调用者报告；只有读取到已有键并比对相同才算重复。可信单机墙钟必须一致，回拨会延迟接管。核读于 2026-12-29。[SQLite 事务 §2.2](https://www.sqlite.org/lang_transaction.html)

## 从现有 backend 增加两个文件

实现文件放入已有 automation 包，实验放入已有 chapters 测试目录。保持 08.2 的旧入口；切换规则前须停旧调度者。同库发现旧 slots 只有键时转人工核对。新旧调度者同时管理同一规则、跨库迁移、外部投递均超出此契约。

### 1 · 限定输入与时间

每个输入是非负 64 位整数，最多 64 个；用带时区时刻计算从纪元起的 UTC 分钟，避免浮点舍入。

新建 `my-agent-flow/backend/packages/harness/myagentflow/automation/slot_runs.py`

```python
"""08.7 单机可信调度者的持久交接。每次操作独立连接，所有时间均为 UTC 秒。"""

import json
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from uuid import uuid4

from .scheduler import matches

MAX = (1 << 63) - 1
BUDGET = 2
LEASE = 30


def integer(value, minimum=0):
    if type(value) is not int or not minimum <= value <= MAX:
        raise ValueError("需要范围内的整数")
    return value


def name(rule):
    if not isinstance(rule, str) or not 1 <= len(rule.encode()) <= 128:
        raise ValueError("规则标识须为 1 至 128 字节")
    return rule


def snapshot(values):
    # 闭合的输入协议限制编码与计算成本。先查长度，再逐项检查。
    if type(values) is not tuple or not 1 <= len(values) <= 64:
        raise ValueError("需要 1 至 64 个整数")
    return json.dumps([integer(v) for v in values], separators=(",", ":"))


def minute_of(when):
    if not isinstance(when, datetime) or when.utcoffset() is None:
        raise ValueError("需要带时区的时刻")
    delta = when.astimezone(UTC) - datetime(1970, 1, 1, tzinfo=UTC)
    return integer(delta.days * 1440 + delta.seconds // 60)


```

### 2 · 建表、启停和受理

唯一索引保护同一规则同一分钟。enable 与 admit 在库内串行，查询旧运行的分支优先于停用判断。

追加 `my-agent-flow/backend/packages/harness/myagentflow/automation/slot_runs.py`

```python
class SlotRuns:
    """rule 为永久规则 ID。修改规则的调度者递增 version，传入实际命中的输入。"""

    def __init__(self, path, clock=None):
        self.path = path
        self.clock = clock if clock is not None else lambda: time.time_ns() // 10**9
        with self.write() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS slot_rules(rule TEXT PRIMARY KEY, enabled INTEGER NOT NULL)"
            )
            # 同一行同时表示时隙及运行，无需跨表协调或预分配运行编号。
            db.execute("""CREATE TABLE IF NOT EXISTS slot_runs(
                id TEXT PRIMARY KEY, rule TEXT NOT NULL REFERENCES slot_rules(rule),
                minute INTEGER NOT NULL, version INTEGER NOT NULL, inputs TEXT NOT NULL,
                state TEXT NOT NULL, attempt INTEGER NOT NULL, eligible INTEGER, result INTEGER,
                UNIQUE(rule, minute))""")
            db.execute("""CREATE INDEX IF NOT EXISTS slot_due ON slot_runs(eligible, id)
                          WHERE eligible IS NOT NULL""")

    @contextmanager
    def write(self):
        # 有限等待；任何异常（包括提交失败）都向上传递。关闭连接回滚未提交事务。
        with closing(sqlite3.connect(self.path, timeout=0.25)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()

    def enable(self, rule, enabled):
        if type(enabled) is not bool:
            raise ValueError("enabled 需要布尔值")
        with self.write() as db:
            db.execute(
                """INSERT INTO slot_rules VALUES (?,?) ON CONFLICT(rule)
                          DO UPDATE SET enabled=excluded.enabled""",
                (name(rule), enabled),
            )

    def tick(self, rule, when, cron, zone, version, values):
        """调度入口：08.2 只判定 cron，认领权与输入由 admit 一次提交。"""
        minute = minute_of(when)
        if matches(cron, minute * 60, zone):
            return self.admit(rule, when, version, values)
        return None

    def admit(self, rule, when, version, values):
        key = name(rule), minute_of(when)
        expected = integer(version, 1), snapshot(values)
        with self.write() as db:
            old = db.execute(
                "SELECT id,version,inputs FROM slot_runs WHERE rule=? AND minute=?", key
            ).fetchone()
            if old:
                if tuple(old)[1:] != expected:
                    raise ValueError("同一时隙的规则版本或输入冲突")
                return old["id"]
            allowed = db.execute(
                "SELECT enabled FROM slot_rules WHERE rule=?", (rule,)
            ).fetchone()
            if not allowed or not allowed[0]:
                raise ValueError("规则未启用")
            legacy = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='slots'"
            ).fetchone()
            if (
                legacy
                and db.execute(
                    "SELECT 1 FROM slots WHERE rule=? AND minute=?", key
                ).fetchone()
            ):
                raise ValueError("旧认领缺少输入快照，需人工核对")
            run_id = uuid4().hex
            db.execute(
                "INSERT INTO slot_runs VALUES (?,?,?,?,?,'pending',0,0,NULL)",
                (run_id, *key, *expected),
            )
            return run_id

```

### 3 · 扫描、授租和提交

读取候选并不授予执行权。claim 在写事务内重新判断，finish 同时匹配运行、状态、代次和有效期。

追加 `my-agent-flow/backend/packages/harness/myagentflow/automation/slot_runs.py`

```python
    def read(self, run_id):
        with closing(sqlite3.connect(self.path, timeout=0.25)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM slot_runs WHERE id=?", (run_id,)).fetchone()
            if not row:
                raise KeyError(run_id)
            return dict(row)

    def due(self, limit=16):
        if integer(limit, 1) > 64:
            raise ValueError("一批至多 64 条")
        with closing(sqlite3.connect(self.path, timeout=0.25)) as db:
            return [
                row[0]
                for row in db.execute(
                    "SELECT id FROM slot_runs WHERE eligible<=? ORDER BY eligible,id LIMIT ?",
                    (integer(self.clock()), limit),
                )
            ]

    def claim(self, run_id):
        with self.write() as db:
            # 取得写锁再读时钟。eligible 是 pending 的可运行时刻或 running 的到期秒。
            now = integer(self.clock())
            row = db.execute(
                "SELECT * FROM slot_runs WHERE id=? AND eligible<=?", (run_id, now)
            ).fetchone()
            if not row:
                return None
            if row["attempt"] >= BUDGET:
                db.execute(
                    "UPDATE slot_runs SET state='failed', eligible=NULL WHERE id=?",
                    (run_id,),
                )
                return None
            if now > MAX - LEASE:
                raise OverflowError("租期超出 SQLite 整数范围")
            token = row["attempt"] + 1
            db.execute(
                "UPDATE slot_runs SET state='running',attempt=?,eligible=? WHERE id=?",
                (token, now + LEASE, run_id),
            )
            return token, tuple(json.loads(row["inputs"]))

    def finish(self, run_id, token, result):
        # None 表示计算失败。每次授租已消耗一次预算，包括持有者随后崩溃。
        integer(token, 1)
        if result is not None:
            integer(result)
        with self.write() as db:
            now = integer(self.clock())
            state = (
                "done"
                if result is not None
                else ("failed" if token >= BUDGET else "pending")
            )
            count = db.execute(
                """UPDATE slot_runs SET state=?,eligible=?,result=?
                WHERE id=? AND state='running' AND attempt=? AND eligible>?""",
                (state, 0 if state == "pending" else None, result, run_id, token, now),
            ).rowcount
            return count == 1

    def work(self, run_id):
        grant = self.claim(run_id)
        if grant:
            token, inputs = grant
            # claim 已提交并关闭连接。Python 整数求和无截断，超出存储范围进入失败路径。
            total = sum(inputs)
            self.finish(run_id, token, total if total <= MAX else None)
        return self.read(run_id)
```

### 4 · 搭建独立解释器和管道屏障

工作者先报告 ready，等待父进程放行。before 在真实 INSERT 与 commit 之间硬退出。

新建 `my-agent-flow/backend/tests/chapters/test_slot_runs.py`

```python
"""08.7：进程仅在显式管道屏障放行后继续；时钟用整数驱动，不等待租期。"""

import json
import os
import select
import sqlite3
import subprocess
import sys
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from myagentflow.automation.scheduler import claim_slot
from myagentflow.automation.slot_runs import MAX, SlotRuns

WHEN = datetime(2026, 12, 29, tzinfo=UTC)


def accept(store, rule="daily"):
    return store.tick(rule, WHEN, "* * * * *", "UTC", 1, (20, 22))


def child(path, action, run_id):
    store = SlotRuns(path, clock=lambda: 100)
    print("ready", flush=True)
    assert input() == "go"
    if action == "before":
        original = store.write

        @contextmanager
        def interrupted():
            with original() as conn:
                yield conn
                # INSERT 已执行，原上下文还未 commit。
                os._exit(71)

        store.write = interrupted
    if action in {"before", "after", "race"}:
        receipt = accept(store)
        if action == "after":
            os._exit(72)
        print(receipt, flush=True)
    elif action == "claim":
        assert store.claim(run_id)[0] == 1
        os._exit(73)
    elif action == "stale":
        token, values = store.claim(run_id)
        print("leased", flush=True)
        assert input() == "finish"
        print(json.dumps(store.finish(run_id, token, sum(values))), flush=True)
    elif action == "lost":
        assert store.work(run_id)["state"] == "done"
        os._exit(74)


def line(proc):
    assert select.select([proc.stdout], [], [], 12)[0], "子进程未抵达屏障"
    return proc.stdout.readline().strip()


def send(proc, message):
    proc.stdin.write(message + "\n")
    proc.stdin.flush()


@contextmanager
def worker(path, action, run_id=""):
    args = [sys.executable, str(Path(__file__).resolve()), str(path), action, run_id]
    with subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as proc:
        try:
            assert line(proc) == "ready"
            yield proc
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=12)


@pytest.fixture
def setup(tmp_path):
    path = tmp_path / "schedule.sqlite"
    store = SlotRuns(path, clock=lambda: 100)
    store.enable("daily", True)
    return path, store


def evidence(path, codes):
    with closing(sqlite3.connect(path)) as conn:
        rows = conn.execute("SELECT * FROM slot_runs ORDER BY rule,minute").fetchall()
    print(json.dumps({"exit": codes, "rows": rows}, ensure_ascii=False))
    return rows


```

### 5 · 在每个故障点重开临时库

用父进程读回 SQLite 行与子进程退出码，另让第一代保持存活，直到第二代认领才允许它写回。

追加 `my-agent-flow/backend/tests/chapters/test_slot_runs.py`

```python
@pytest.mark.parametrize("action,code", [("before", 71), ("after", 72)])
def test_admission_crash(setup, action, code):
    path, _ = setup
    with worker(path, action) as proc:
        send(proc, "go")
        assert proc.wait(timeout=12) == code
    store = SlotRuns(path, clock=lambda: 100)
    rows = evidence(path, [code])
    assert len(rows) == int(action == "after")
    if rows:
        assert rows[0][5:] == ("pending", 0, 0, None)
        assert store.due() == [rows[0][0]]
        assert store.work(rows[0][0])["result"] == 42


def test_two_schedulers(setup):
    path, store = setup
    with worker(path, "race") as first, worker(path, "race") as second:
        for proc in (first, second):
            send(proc, "go")
        receipts = [line(p) for p in (first, second)]
        codes = [p.wait(timeout=12) for p in (first, second)]
    assert codes == [0, 0] and receipts == store.due() * 2
    assert len(evidence(path, codes)) == 1


@pytest.mark.parametrize("action", ["claim", "stale"])
def test_takeover(setup, action):
    path, store = setup
    run_id = accept(store)
    store.enable("other", True)
    other = accept(store, "other")
    with worker(path, action, run_id) as proc:
        send(proc, "go")
        if action == "claim":
            assert proc.wait(timeout=12) == 73
        else:
            assert line(proc) == "leased"
        assert store.claim(run_id) is None
        successor = SlotRuns(path, clock=lambda: 130)
        token, values = successor.claim(run_id)
        assert token == 2
        if action == "stale":
            send(proc, "finish")
            assert line(proc) == "false"
            assert proc.wait(timeout=12) == 0
        assert successor.finish(run_id, token, sum(values))
    assert successor.read(run_id)["result"] == 42
    assert successor.read(other)["state"] == "pending"
    evidence(path, [proc.returncode])


def test_lost_reply(setup):
    path, store = setup
    run_id = accept(store)
    with worker(path, "lost", run_id) as proc:
        send(proc, "go")
        assert proc.wait(timeout=12) == 74
    reopened = SlotRuns(path)
    assert accept(reopened) == run_id
    assert reopened.work(run_id) == store.read(run_id)
    assert evidence(path, [74])[0][5:] == ("done", 1, None, 42)


def test_pause_and_snapshot(setup):
    _, store = setup
    assert store.tick("daily", WHEN, "0 8 * * *", "Asia/Tokyo", 1, (1,)) is None
    assert store.due() == []
    run_id = accept(store)
    store.enable("daily", False)
    assert (
        store.admit("daily", WHEN.astimezone(timezone(timedelta(hours=9))), 1, (20, 22))
        == run_id
    )
    for version, values in [(1, (42,)), (2, (20, 22))]:
        with pytest.raises(ValueError, match="冲突"):
            store.admit("daily", WHEN, version, values)
    with pytest.raises(ValueError, match="启用"):
        store.admit("daily", WHEN + timedelta(minutes=1), 1, (3,))
    assert store.work(run_id)["result"] == 42


def test_bounds_and_busy(setup):
    path, store = setup
    for when, version, values in [
        (WHEN.replace(tzinfo=None), 1, (1,)),
        (WHEN, MAX + 1, (1,)),
        (WHEN, 1, (1,) * 65),
        (WHEN, 1, (False,)),
        (WHEN, 1, (MAX + 1,)),
    ]:
        with pytest.raises(ValueError):
            store.admit("daily", when, version, values)
    with closing(sqlite3.connect(path)) as writer:
        writer.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            accept(store)
    assert store.due() == []
    run_id = accept(store)
    before = store.read(run_id)
    with pytest.raises(OverflowError):
        SlotRuns(path, clock=lambda: MAX).claim(run_id)
    with pytest.raises(ValueError):
        SlotRuns(path, clock=lambda: float("nan")).claim(run_id)
    assert store.read(run_id) == before


def test_budget(setup):
    path, store = setup
    run_id = store.admit("daily", WHEN, MAX, (MAX, 1))
    assert store.work(run_id)["state"] == "pending"
    assert store.work(run_id)["state"] == "failed"
    assert store.due() == [] and store.work(run_id)["attempt"] == 2
    second = store.admit("daily", WHEN + timedelta(minutes=1), 1, (3,))
    assert store.claim(second)[0] == 1
    assert SlotRuns(path, clock=lambda: 130).claim(second)[0] == 2
    end = SlotRuns(path, clock=lambda: 160)
    assert not end.finish(second, 2, 3)
    assert end.claim(second) is None and end.read(second)["state"] == "failed"


def test_scan_and_legacy(setup):
    path, store = setup
    assert claim_slot(path, "daily", WHEN, "* * * * *")
    with pytest.raises(ValueError, match="旧认领"):
        accept(store)
    assert store.due() == []
    ids = [
        store.admit("daily", WHEN + timedelta(minutes=i), 1, (i,)) for i in range(1, 5)
    ]
    assert store.due(2) == sorted(ids)[:2]
    with pytest.raises(ValueError):
        store.due(65)


if __name__ == "__main__":
    child(*sys.argv[1:])
```

## 运行、观察与排错

在 `my-agent-flow/backend` 执行，预期 10 项通过。

```bash
uv run pytest tests/chapters/test_slot_runs.py -q
```

将学习卡中的 before 和 after 并排读：71 对应库中零行，72 对应一行 pending。将接管时刻由 130 改为 129，预期仍得不到第二代；还原后再跑。完成回包丢失对应退出 74，重开后应见 done、attempt=1、result=42。

若看不到 pending，先核对是否用了相同数据库文件和规则时区。若看到 running，先读 eligible 和 attempt，再查当前受信时钟；不要通过删行或改时钟强行接管。若结果超过有符号整数上限，计算按失败消耗预算。锁忙与输入冲突分别处理；数据库异常应保留原错误。

本地求和可以重新计算，接收者已经收到的通知则不能据此重发。断电耐久性、网络文件系统、多主机时钟、长期持续积压的公平性未验证。进程实验使用支持 POSIX 管道的环境。

[学习卡 08.7](学习卡-08.7.md) · [进入 09.1](../../09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86/01-Gateway%20%E4%B8%8E%E8%81%8A%E5%A4%A9%20API/README.md)
