# 08.7 时隙与持久运行交接

09:00 的日报已经认领，但进程在开始求和前退出。下一次扫描看到这个分钟已被占用，从哪里找回当时的输入？本章的可观察目标是重开同一临时库，找到同一个运行号，算出 42。

**前置**　从 [08.6](../06-%E6%8A%95%E9%80%92%E9%98%9F%E5%88%97%E4%BA%BA%E5%B7%A5%E5%AF%B9%E8%B4%A6/README.md) 的工程继续。08.1 教规则和运行，08.2 教 cron 与分钟键，08.3、08.4 说明触发和通知的区别，08.5、08.6 处理外部回执不明。07.8 的租约与认领代次用于理解旧工作者为何会被拒绝。本章实现只导入 08.2 的 `matches`。旧库兼容测试另用 `claim_slot` 造一条旧记录。

回看 [08.2 的订单实验](../02-调度器与重启补偿/README.md#original-minute)。`Scheduler.catch_up_minutes` 选出的原分钟可还原成带时区的计划时刻。切换到本章方案时，把该时刻、同一规则区和固定输入交给 `SlotRuns.tick`，由它调用 `matches` 和 `admit`。不要先调用旧 `claim_slot` 占键。本章没有自动接入漏点扫描。`SlotRuns.due` 只查已受理的运行，与 08.2 判断本分钟是否到期的 `Scheduler.due` 分工不同。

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

从 `my-agent-flow/` 根目录看，本章读写三个文件。先读已有的分钟匹配，再按下文顺序新建实现和测试。

```text
my-agent-flow/
└── backend/
    ├── packages/harness/myagentflow/automation/
    │   ├── scheduler.py        （沿用 08.2）matches 判断本分钟是否命中
    │   └── slot_runs.py        （新增）受理时隙、授出租约、写回计算结果
    └── tests/chapters/
        └── test_slot_runs.py   （新增）让独立进程在指定提交边界退出，再开库检查
```

### 1 · 限定输入与时间

每个输入是非负 64 位整数，最多 64 个；用带时区时刻计算从纪元起的 UTC 分钟，避免浮点舍入。

新建 `my-agent-flow/backend/packages/harness/myagentflow/automation/slot_runs.py`

```python
"""一、文件说明
把一次命中的时隙和要计算的输入写在同一行。调度者退出后，工作者仍可凭运行号接手。
分钟键用于去重，租期用单机 UTC 整数秒比较。本章只在锁外计算固定整数之和。

二、目录结构
packages/harness/myagentflow/automation/
├── scheduler.py    原有 cron 与时区匹配
└── slot_runs.py    ← 本文件，保存时隙、快照、尝试与结果

三、关键方法
integer 校验 SQLite 可表示的整数。
name 限定永久规则 ID 的字节数。
snapshot 将有序输入编码为可比较的 JSON。
minute_of 将带时区的时刻归入 UTC 分钟。
SlotRuns 管理同一库中的规则开关和运行记录。
enable 设置新时隙的受理开关。
tick 匹配 cron，命中时交给 admit。
admit 创建 pending 行或返回相同快照的原运行号。
write 为一次状态变化划定写事务。
read 按号查看已经提交的行。
due 列出一批可尝试的运行号。
claim 检查资格并发放有期限的代次。
finish 核对代次、状态和时间后写回。
work 用已授租的输入求和，返回最新记录。
"""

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
    """只接受 minimum 至 MAX 的 Python int，原值返回；拒绝 bool 和超范围值，以免输入悄悄改变。"""
    if type(value) is not int or not minimum <= value <= MAX:
        raise ValueError("需要范围内的整数")
    return value


def name(rule):
    """按 UTF-8 编码检查规则 ID 为 1 至 128 字节；返回原字符串，作为时隙键的一部分。"""
    if not isinstance(rule, str) or not 1 <= len(rule.encode()) <= 128:
        raise ValueError("规则标识须为 1 至 128 字节")
    return rule


def snapshot(values):
    """把 1 至 64 个非负整数按原顺序编码成紧凑 JSON；重投时用这串文本核对输入。"""
    # 闭合的输入协议限制编码与计算成本。先查长度，再逐项检查。
    if type(values) is not tuple or not 1 <= len(values) <= 64:
        raise ValueError("需要 1 至 64 个整数")
    return json.dumps([integer(v) for v in values], separators=(",", ":"))


def minute_of(when):
    """把带时区的时刻换算成从 Unix 纪元起的 UTC 整数分钟；无时区或纪元以前的输入会被拒绝。"""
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
        """打开 path 对应的库，在写事务中建表和到期索引。clock 提供可信的 Unix 整数秒。"""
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
        """取得写锁后交出连接，调用者正常返回才提交。锁忙等待 0.25 秒，超时或提交失败向上传递。"""
        # 有限等待；任何异常（包括提交失败）都向上传递。关闭连接回滚未提交事务。
        with closing(sqlite3.connect(self.path, timeout=0.25)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()

    def enable(self, rule, enabled):
        """按规则 ID 保存布尔开关。暂停只影响下一次新受理；已存运行仍可按快照推进。"""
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
        """用规则 ID 和分钟查原行；版本与快照相同返回原号，冲突则报错。新键的开关检查和插入共用一个写事务。"""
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
        """用独立连接读取已提交的一行，返回字段字典。未知运行号抛出 KeyError。"""
        with closing(sqlite3.connect(self.path, timeout=0.25)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM slot_runs WHERE id=?", (run_id,)).fetchone()
            if not row:
                raise KeyError(run_id)
            return dict(row)

    def due(self, limit=16):
        """按 eligible 秒和运行号稳定排序，返回至多 limit 个候选 ID。扫描不占有运行，竞争者仍须 claim。"""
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
        """在写锁内比较当前秒与 eligible。每次授租先扣一次预算，返回代次和输入；无资格或耗尽时返回 None。"""
        with self.write() as db:
            # 取得写锁再读时钟。eligible 是 pending 的可运行时刻或 running 的到期秒。
            now = integer(self.clock())
            row = db.execute(
                "SELECT * FROM slot_runs WHERE id=? AND eligible<=?", (run_id, now)
            ).fetchone()
            if not row:
                return None
            # 最后一代若崩溃，时间流逝只会让行可见；再次 claim 才把它移出到期索引。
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
        """持有效代次且租约尚未到期才能更新。True 表示本次写入成功；False 表示未匹配有效持有者，不能发布本次计算。"""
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
            # 等号归接管方。更新一行即同时提交结果和状态；零行表示本次结果须丢弃。
            count = db.execute(
                """UPDATE slot_runs SET state=?,eligible=?,result=?
                WHERE id=? AND state='running' AND attempt=? AND eligible>?""",
                (state, 0 if state == "pending" else None, result, run_id, token, now),
            ).rowcount
            return count == 1

    def work(self, run_id):
        """领到租约后在锁外求和。超出可存范围用 None 报告失败；最后回读已提交状态，接管者也可能已经推进该行。"""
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
"""一、文件说明
08.7 的进程实验共用临时 SQLite 文件。父进程经管道等候子进程就绪，再指定执行次序；
租期由传入的整数时钟推进。退出码标记故障位置，重开后的数据库行给出持久化证据。

二、覆盖
test_admission_crash 在受理提交前（71）和提交后、执行前（72）退出。
test_two_schedulers 放行两个调度者，比较运行号与业务行数。
test_takeover 比较授租后退出（73）与旧持有者存活时的接管。
test_lost_reply 完成提交后退出（74），重新受理并读取原结果。
test_pause_and_snapshot 核对暂停、跨时区分钟键和固定输入。
test_bounds_and_busy 区分非法输入、租期越界和写锁竞争。
test_budget 验证计算失败及最后一代过期后的收尾。
test_scan_and_legacy 保留旧槽位的人工核对边界，检查扫描上限。

三、运行
在 my-agent-flow/backend 下执行 uv run pytest tests/chapters/test_slot_runs.py -q。
"""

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
    """用同一带时区分钟、版本 1 和输入 (20, 22) 命中 cron，以便比较重放时的运行号。"""
    return store.tick(rule, WHEN, "* * * * *", "UTC", 1, (20, 22))


def child(path, action, run_id):
    """在独立解释器连库，报告 ready 后等待 go；按 action 停在受理、授租或结果提交边界。"""
    store = SlotRuns(path, clock=lambda: 100)
    print("ready", flush=True)
    assert input() == "go"
    if action == "before":
        original = store.write

        @contextmanager
        def interrupted():
            """让 INSERT 在原事务中执行，然后在原上下文提交之前退出 71；重开库应看不到该行。"""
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
    """等子进程输出屏障或回执，最多 12 秒。超时让测试失败，避免一直等待。"""
    assert select.select([proc.stdout], [], [], 12)[0], "子进程未抵达屏障"
    return proc.stdout.readline().strip()


def send(proc, message):
    """把一条控制消息写入并立即刷新管道，让子进程跨过对应屏障。"""
    proc.stdin.write(message + "\n")
    proc.stdin.flush()


@contextmanager
def worker(path, action, run_id=""):
    """启动同一个测试文件作为独立进程；收到 ready 才交给父测试，退出上下文时回收进程。"""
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
    """为每个用例建独立临时库，启用 daily，将初始时钟固定在第 100 秒。"""
    path = tmp_path / "schedule.sqlite"
    store = SlotRuns(path, clock=lambda: 100)
    store.enable("daily", True)
    return path, store


def evidence(path, codes):
    """用另一条连接读取所有运行行；随子进程退出码打印，并把行交给断言。"""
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
    """比较提交两侧的退出点。71 后应无行；72 后只留下可执行的 pending 行，重开后得到 42。"""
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
    """等两个解释器都就绪再放行。同槽应收到两个相同回执，库中只有一个候选运行。"""
    path, store = setup
    with worker(path, "race") as first, worker(path, "race") as second:
        for proc in (first, second):
            send(proc, "go")
        receipts = [line(p) for p in (first, second)]
        codes = [p.wait(timeout=12) for p in (first, second)]
    # 管道只约束起跑点。无论谁先得到写锁，都应读到同一行的 ID。
    assert codes == [0, 0] and receipts == store.due() * 2
    assert len(evidence(path, codes)) == 1


@pytest.mark.parametrize("action", ["claim", "stale"])
def test_takeover(setup, action):
    """在第 130 秒接管第一代租约。检查死亡或仍存活的持有者都无法妨碍第二代，另一规则仍待处理。"""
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
            # 第一代自己的时钟仍是 100；即使自认未过期，旧代次也无法覆盖新持有者。
            assert line(proc) == "false"
            assert proc.wait(timeout=12) == 0
        assert successor.finish(run_id, token, sum(values))
    assert successor.read(run_id)["result"] == 42
    assert successor.read(other)["state"] == "pending"
    evidence(path, [proc.returncode])


def test_lost_reply(setup):
    """工作者提交完成后退出 74。用同一键重开，只能读到原运行号、第一次尝试及结果 42。"""
    path, store = setup
    run_id = accept(store)
    with worker(path, "lost", run_id) as proc:
        send(proc, "go")
        assert proc.wait(timeout=12) == 74
    reopened = SlotRuns(path)
    assert accept(reopened) == run_id
    assert reopened.work(run_id) == store.read(run_id)
    # attempt 仍为 1，说明此次回读没有再授租；这里只验证同库计算。
    assert evidence(path, [74])[0][5:] == ("done", 1, None, 42)


def test_pause_and_snapshot(setup):
    """暂停后允许读取同槽同快照并完成原任务；异快照或新的分钟被拒，未命中 cron 时不建行。"""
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
    """分别触发输入错误、写锁忙和不可表示的租期；检查失败前后的候选或持久行一致。"""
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
    """溢出的和消耗两次机会；另一个运行连续租期届满后，由下一次 claim 写入失败终态。"""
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
    """已有旧槽位缺少输入时拒绝受理；新槽位按索引顺序限量返回，批量超过 64 则拒绝。"""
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
