# 第 08.5 章　有界投递队列与受控退避

[学习卡 08.5](%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.5.md)

[本篇目录](../README.md#章节) · [前置 08.4 通知投递](../04-通知投递与任务管理/README.md) · [知识进阶](../../知识进阶/08-时间调度投递与背压.md#背压与退避)

一份日报已经算好。群 A 收到了，群 B 返回限流，重启后该重新生成日报，还是只把保存的正文投给 B？本章从 08.4 已完成的项目继续，给每份正文和收件范围建立一条持久记录。全部实验只用临时文件、本地函数和可拨动的时钟。

## 先确认失败属于哪种情况

容量限定的是还要占用处理机会的消息。显式拒绝、建议稍后重试和确认丢失分别需要终止、按期限重新排队和保留不确定状态。观察工作者中止时的 running 行；它可能仍有外部副作用，队列不能单凭它很旧就再次发出。

## 先沿 EvoFlow 看一次真实发送

1. 在自动化直接执行路径，`_run_one_task_direct_langgraph` 取运行结果，按任务配置解析目的地，选出推送正文，调用 `push_markdown_result`，把返回的结果记入本次运行。生成和投递在这里分叉：重复前者可能再次耗费模型配额，且正文可能改变。[自动化运行器](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/gateway/automation_runner.py#L1825)
2. `push_markdown_result` 检查渠道、目标、正文。飞书分支调用渠道服务；其他支持的渠道经总线发布。服务缺失或渠道未运行可以直接返回失败。[渠道入口](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/gateway/channel_result_push.py#L1062)
3. `_push_with_retry` 捕获发送异常后最多再等 2 秒、6 秒各试一次。如果回调正常返回失败元组，该层原样返回。总线返回和收件人实际读到消息代表不同的确认边界。[外层重试](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/gateway/channel_result_push.py#L549)

| 源码入口 | 学习项目落点 | 可观察的范围 |
|---|---|---|
| automation_runner.py 的运行结果 | 08.2 `Scheduler`、`claim_slot` 和 08.4 `Notifier.send` | 调度器选时，独立函数认领原分钟。通知器同步调用渠道，进程内只记已成功的键 |
| channel_result_push.py 的渠道与目标 | 本章 delivery_queue.py 的 Scope、enqueue、tick | 教学扩展：保存生成结果、收件范围和下一次投递时间 |
| channel_result_push.py 的发送结果 | 本章 delivery_policy.py 的 classify | 本地替身按回执分类；真实网络和供应商协议需要另行适配 |

## 先算清容量，再决定何时认领

假设容量为 2，两个日报挤满队列时，新日报得到 `full`，上游可以稍后用原键再提交。把容量翻倍只能容纳更大的突发；每秒生成 10 条、发送 2 条，持续输入仍会造成积压。吞吐量取决于发送耗时和并发数。重读[任务队列方案对比](../../../agent-learning/chapter_22_deployment/08_task_queue_cost.md#任务队列方案对比)：本地练习需要把作业的产生与处理分离，用 SQLite 的单写事务即可演示竞争，不必启动消息代理。旧版[通知投递的常见坑](../../../my-agent-flow/08-自动化与主动Agent/04-通知投递与任务管理.md#常见坑)可对照 08.4 的成功后去重。

| 状态 | 占容量 | 下次 tick |
|---|---|---|
| pending | 是，包括退避中 | 当前 Unix 时间达到 next_attempt_at 才能认领 |
| running | 是 | 已认领；进程死亡也维持阻塞 |
| uncertain | 是 | 响应丢失、未知回执，留给人工查证 |
| sent / failed | 否 | 终止；保留原键、正文、attempt 和 reason |

稳定键表示同一次业务意图，例如日报的计划日期和规则版本；范围由工作区、账号、渠道和收件人组成。一个范围一个键只接受第一份正文。相同请求即使满载仍返回 duplicate，改变正文返回 conflict。终态释放活动名额，但历史仍占磁盘，本章没有历史清理或字节配额。队列容量也不控制多个数据库的总并发。

发送前要在一次写事务里选一条已到期记录，递增 attempt，提交 running 后才调用发送函数。网络等待不持有写锁。回执更新要求 id、状态和 attempt 同时匹配；本章没有租约续领或异步回调 API。确认丢失时，数据库无法证明对端没收到。人工应先比对稳定键、范围、对端收据，再决定如何处置；本章先保留只读观察。[08.6 投递队列人工对账](../06-投递队列人工对账/README.md)只受理已写回的 `uncertain`。硬退出遗留的 `running` 继续占位，下一章会另建一份回调已结束的超时样本。[SQLite 事务与单写者，核对于 2026-12-28](https://www.sqlite.org/lang_transaction.html#deferred_immediate_and_exclusive_transactions)

## 时间、抖动与失败分类

本地发送契约用 200 表示业务已确认，用 403 表示明确拒收，用 429 表示明确限流且未入对端队列。适配真实渠道必须先查清这种保证。未知状态、超时、连接中断都可能发生在对方写入以后。上一轮生成完成的正文应原样重用。

第一次尝试编号 1，第 n 次明确限流后，指数窗口为 min(60, 2 的 n 次方) 秒。注入 0 到 1 的随机数，将本地等待均匀分布在窗口后半段，分散同时醒来的任务。Retry-After 给出的秒数是下限，可大于 60 秒；两种延迟取较大者，从收到拒收回执的时刻起算，向上取整。达到总尝试预算直接 failed。RFC 另允许 HTTP-date。本练习仅接收 ASCII 十进制非负整秒，支持 0 到 999999999，其余提示终止并记录原因，避免猜测后提前发送。[RFC 9110 §10.2.3，核对于 2026-12-28](https://www.rfc-editor.org/rfc/rfc9110#section-10.2.3)

持久化期限使用 Unix 墙钟，跨进程可比较。比较时钟回拨后等待其追上旧期限；若发送期间回拨，以认领和回执时刻的较大值为基准。墙钟向前跳可能让记录提前达到日历期限；真实耗时应另用 monotonic 的差值观测。该时钟的起点未定义，不能把其绝对读数当作 Unix 秒保存。[Python time，核对于 2026-12-28](https://docs.python.org/3/library/time.html#time.monotonic)

## 从零实现 {#implementation}

沿 03 阶段基线到 08.4 的练习工程继续。下面各步工作目录均为 `my-agent-flow/backend`。新增 automation/delivery_policy.py 和同目录的 delivery_queue.py，测试放在 tests/chapters/test_ch08_05_delivery.py。发送入口是调用者显式调用 tick；演练不启动后台轮询，也不加载 09 的渠道代码。

### 第一步　把一次回执变成可保存的决定

先写纯策略模块。它接收有契约的回执、尝试序号、接收时刻和随机源，返回状态、绝对期限与原因。只在需要退避时取随机数。

my-agent-flow/backend/packages/harness/myagentflow/automation/delivery_policy.py

```python
"""一、文件说明
    把本地发送替身的一次回执转换成终态或下次可认领时间。
二、目录结构
    automation/delivery_policy.py 由同目录 delivery_queue.py 调用。
三、关键方法
    classify 根据明确回执、尝试序号和接收时刻产生状态、期限、原因。
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Receipt:
    """适配器契约：200 表示已确认，403/429 表示明确拒收，其余含义未知。"""

    status: int
    retry_after: str | None = None


@dataclass(frozen=True)
class Decision:
    """持久化回执；仅 pending 带下一次的绝对 Unix 秒。"""

    state: str
    due: int | None
    reason: str


def classify(reply, attempt, limit, received_at, jitter):
    """仅对确定未投递的 429 退避；非法服务期限转失败供人工处理。"""
    if not isinstance(reply, Receipt):
        return Decision("uncertain", None, "missing_receipt")
    if reply.status == 200:
        return Decision("sent", None, "confirmed")
    if reply.status == 403:
        return Decision("failed", None, "forbidden")
    if reply.status != 429:
        return Decision("uncertain", None, "unknown_response")
    if attempt >= limit:
        return Decision("failed", None, "attempt_limit")
    minimum = 0
    if reply.retry_after is not None:
        value = reply.retry_after
        if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
            return Decision("failed", None, "invalid_retry_after")
        digits = value.lstrip("0") or "0"
        if len(digits) > 9:
            return Decision("failed", None, "unsupported_retry_after")
        minimum = int(digits)
    # 等幅抖动：指数窗口的后半段，最长 60 秒。服务方给出的下限可超过窗口。
    window = min(60, 2**attempt)
    fraction = jitter()
    if not 0 <= fraction <= 1:
        raise ValueError("jitter must be in [0, 1]")
    delay = max(minimum, window * (1 + fraction) / 2)
    return Decision("pending", math.ceil(received_at + delay), "rate_limited")
```

查看第一次限流与禁止发送各自留下的结果，预期为 170 和 forbidden。

```bash
uv run python -c 'from myagentflow.automation.delivery_policy import Receipt, classify; print(classify(Receipt(429, "70"), 1, 4, 100, lambda: 0).due, classify(Receipt(403), 1, 4, 100, lambda: 0).reason)'
```

### 第二步　保存范围、正文和活动名额

新建队列模块，先写到 enqueue。读旧键、查容量、插入是同一事务；若先在事务外数行，两位生产者可能同时看到最后一格。独立连接打开同一文件时必须传一致的容量和预算。

my-agent-flow/backend/packages/harness/myagentflow/automation/delivery_queue.py

```python
"""一、文件说明
    保存已生成的通知，原子入队和认领。每次 tick 最多调用一次本地发送函数。
二、目录结构
    automation/delivery_queue.py 使用 delivery_policy.py，独立于同步 notify.py。
三、关键方法
    DeliveryQueue.enqueue 返回入队结果；tick 返回投递状态或空闲时的 None。
"""

import json
import math
import random
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass

from .delivery_policy import Decision, classify


@dataclass(frozen=True)
class Scope:
    """冻结生成时的工作区、账号、渠道、收件人，编码时保留字段边界。"""

    workspace: str
    account: str
    channel: str
    recipient: str

    def encoded(self):
        """使用有序 JSON 数组避免拼接标识时发生分隔符碰撞。"""
        parts = (self.workspace, self.account, self.channel, self.recipient)
        if not all(isinstance(s, str) and s.strip() for s in parts):
            raise ValueError("empty scope component")
        return json.dumps(parts, ensure_ascii=False)


class DeliveryQueue:
    """一个本地文件对应一个队列，首次创建时固定容量与尝试预算。"""

    def __init__(
        self,
        path,
        *,
        capacity=16,
        max_attempts=4,
        clock=time.time,
        jitter=random.random,
    ):
        """检查所有参与者使用同一策略；重新打开时保留已有认领和期限。"""
        for value, upper in ((capacity, 2**31 - 1), (max_attempts, 32)):
            if type(value) is not int or not 1 <= value <= upper:
                raise ValueError("queue setting out of range")
        self.path = path
        self.clock = clock
        self.jitter = jitter
        with self._write() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS policy (capacity INTEGER, attempts INTEGER)"
            )
            settings = db.execute("SELECT capacity, attempts FROM policy").fetchone()
            if settings is None:
                db.execute("INSERT INTO policy VALUES (?,?)", (capacity, max_attempts))
            elif tuple(settings) != (capacity, max_attempts):
                raise ValueError("existing queue has different settings")
            db.execute("""CREATE TABLE IF NOT EXISTS delivery (
                id INTEGER PRIMARY KEY, scope TEXT NOT NULL, intent TEXT NOT NULL, body TEXT NOT NULL,
                state TEXT NOT NULL, attempt INTEGER NOT NULL, next_attempt_at INTEGER, reason TEXT,
                UNIQUE(scope, intent))""")
            db.execute(
                "CREATE INDEX IF NOT EXISTS delivery_due ON delivery(state, next_attempt_at, id)"
            )
        self.capacity = capacity
        self.max_attempts = max_attempts

    @contextmanager
    def _write(self):
        """读容量或读候选前先取得 SQLite 写锁；出错回滚，返回前提交。"""
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            yield db

    def _now(self):
        """限制到可持久化的 Unix 秒范围，并拒绝 NaN、无穷值和布尔值。"""
        value = self.clock()
        if type(value) not in (int, float) or not 0 <= value <= 253402300799:
            raise ValueError("invalid Unix time")
        return value

    def enqueue(self, scope, key, body):
        """同范围同键先核对原文，再检查未决行数量；拒绝时不写投递行。"""
        encoded = scope.encoded()
        if not all(isinstance(s, str) and s.strip() for s in (key, body)):
            raise ValueError("missing key or body")
        with self._write() as db:
            old = db.execute(
                "SELECT body FROM delivery WHERE scope=? AND intent=?", (encoded, key)
            ).fetchone()
            if old is not None:
                return "duplicate" if old["body"] == body else "conflict"
            used = db.execute(
                "SELECT count(*) FROM delivery WHERE state IN ('pending','running','uncertain')"
            ).fetchone()[0]
            if used >= self.capacity:
                return "full"
            db.execute(
                """INSERT INTO delivery(scope,intent,body,state,attempt,next_attempt_at)
                       VALUES (?,?,?,'pending',0,?)""",
                (encoded, key, body, math.floor(self._now())),
            )
            return "queued"

```

### 第三步　追加单步认领、发送和回执

将下面方法按原缩进追加到同一个 DeliveryQueue 类。排序键先取最早到期，再取最早入库。正常返回 sent、pending、failed、uncertain 之一；空闲返回 None。传输异常 OSError（含 TimeoutError）落为 uncertain；适配器自身的程序错误向调用者抛出，保留 running 供查证。若进程在调用发送后、落回执前消失，数据库仍保留 running。

my-agent-flow/backend/packages/harness/myagentflow/automation/delivery_queue.py

```python
    def tick(self, send):
        """先提交 running，再发送；遗留的 running 表示需查证，永不自动抢回。"""
        with self._write() as db:
            started = self._now()
            row = db.execute(
                """SELECT * FROM delivery WHERE state='pending' AND next_attempt_at<=?
                             ORDER BY next_attempt_at,id LIMIT 1""",
                (started,),
            ).fetchone()
            if row is None:
                return None
            attempt = row["attempt"] + 1
            db.execute(
                """UPDATE delivery SET state='running', attempt=?, next_attempt_at=NULL,
                       reason='awaiting_receipt' WHERE id=?""",
                (attempt, row["id"]),
            )
        try:
            reply = send(Scope(*json.loads(row["scope"])), row["intent"], row["body"])
        except OSError as exc:  # 超时、断连等传输异常无法证明对端未收到。
            outcome = Decision("uncertain", None, type(exc).__name__)
        else:
            outcome = classify(
                reply,
                attempt,
                self.max_attempts,
                max(started, self._now()),
                self.jitter,
            )
        with self._write() as db:
            changed = db.execute(
                """UPDATE delivery SET state=?,next_attempt_at=?,reason=?
                                 WHERE id=? AND state='running' AND attempt=?""",
                (outcome.state, outcome.due, outcome.reason, row["id"], attempt),
            )
            if changed.rowcount != 1:
                raise RuntimeError("stale receipt")
        return outcome.state
```

### 第四步　读出积压和失败原因

下面整块可重复运行。它创建一个新临时目录，输出数据库路径；两个工作键各认领一次，一次明确拒收，一次回执丢失。第一条 SQL 按状态数积压，第二条读失败原因、次数和期限。实际排查可用同样的只读查询打开自己的练习库。

```bash
uv run python - <<'PYTHON'
from contextlib import closing
from pathlib import Path
from tempfile import mkdtemp
import sqlite3
from myagentflow.automation.delivery_queue import DeliveryQueue, Scope
from myagentflow.automation.delivery_policy import Receipt

path = Path(mkdtemp()) / "delivery.sqlite"
queue = DeliveryQueue(path, capacity=2, clock=lambda: 100)
scope = Scope("work", "demo", "local", "room")
for key in ("daily", "weekly"):
    assert queue.enqueue(scope, key, "report") == "queued"
assert queue.tick(lambda *_: Receipt(403)) == "failed"
assert queue.tick(lambda *_: None) == "uncertain"
print(path)
with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
    print(db.execute("SELECT state,count(*) FROM delivery GROUP BY state").fetchall())
    print(db.execute("SELECT intent,attempt,next_attempt_at,reason FROM delivery ORDER BY id").fetchall())
PYTHON
```

预期 failed、uncertain 各 1，两个 attempt 均为 1，期限为空。若队列一直满，先数 pending、running、uncertain。若看到 running，检查工作者是否仍在发送；仅凭记录年龄不能重投。

### 第五步　把时间线和竞争变成断言

写入以下测试文件。先核对可见行为，再检查数据库中的回执与尝试次数。竞争实验让两个线程各自用独立 SQLite 连接；子进程实验在回调中硬退出。成功状态仅证明本地替身按契约返回。

my-agent-flow/backend/tests/chapters/test_ch08_05_delivery.py

```python
"""一、文件说明
    用临时文件、可拨动的时钟与本地发送替身观测队列状态和调用次数。
二、目录结构
    tests/chapters/test_ch08_05_delivery.py 对应 automation/delivery_queue.py。
三、关键方法
    分别检验入队、退避、阻塞、重启与两个连接竞争最后一个名额或同一份正文。
"""

import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from threading import Barrier

import pytest
from myagentflow.automation.delivery_policy import Receipt
from myagentflow.automation.delivery_queue import DeliveryQueue, Scope

TEAM = Scope("work", "acct", "chat", "room")


def ledger(path):
    """另开只读连接，读出提交后的正文、尝试序号、期限和分类。"""
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute(
            "SELECT body,state,attempt,next_attempt_at,reason FROM delivery ORDER BY id"
        ).fetchall()


@pytest.mark.parametrize("field", ["workspace", "account", "channel", "recipient"])
def test_scope_capacity(tmp_path, field):
    """逐个改变范围维度；满载时同键仍能去重，冲突和拒绝均不产生写入。"""
    path = tmp_path / "queue.db"
    queue = DeliveryQueue(path, capacity=2, clock=lambda: 100)
    assert queue.enqueue(TEAM, "run7", "first") == "queued"
    assert (
        queue.enqueue(replace(TEAM, **{field: "other"}), "run7", "second") == "queued"
    )
    before = ledger(path)
    assert queue.enqueue(TEAM, "run7", "first") == "duplicate"
    assert queue.enqueue(TEAM, "run7", "edited") == "conflict"
    assert queue.enqueue(TEAM, "run8", "next") == "full"
    assert ledger(path) == before
    calls = []

    def accept(scope, key, body):
        """在外部调用期间重开连接验证 running 仍占用容量。"""
        assert queue.enqueue(scope, "new", "blocked") == "full"
        calls.append((scope, key, body))
        return Receipt(200)

    assert queue.tick(accept) == "sent"
    assert calls == [(TEAM, "run7", "first")]
    assert queue.enqueue(TEAM, "run7", "first") == "duplicate"
    assert queue.enqueue(TEAM, "run8", "next") == "queued"


def test_schedule_restart(tmp_path):
    """回执晚于认领；超窗口的 Retry-After 优先，回拨时等待原期限。"""
    path = tmp_path / "queue.db"
    clock = [100.25]
    calls = []

    def send(scope, key, body):
        """首次回执前推进时钟，第二次投递成功，并记录两次的原始范围与正文。"""
        calls.append((scope, key, body))
        if len(calls) == 1:
            clock[0] = 105.25
            return Receipt(429, "70")
        return Receipt(200)

    queue = DeliveryQueue(path, clock=lambda: clock[0], jitter=lambda: 0)
    assert queue.enqueue(TEAM, "slot", "summary") == "queued"
    assert queue.tick(send) == "pending"
    queue = DeliveryQueue(path, clock=lambda: clock[0])
    assert ledger(path) == [("summary", "pending", 1, 176, "rate_limited")]
    for clock[0] in (90, 175.99):
        assert queue.tick(send) is None
        assert len(calls) == 1
    clock[0] = 176
    assert queue.tick(send) == "sent"
    assert queue.tick(send) is None
    assert calls == [(TEAM, "slot", "summary")] * 2


@pytest.mark.parametrize(
    "fraction,delays", [(0, [1, 2, 4, 8, 16, 30, 30]), (1, [2, 4, 8, 16, 32, 60, 60])]
)
def test_finite_series(tmp_path, fraction, delays):
    """将抖动钉在两端，逐次检查指数、封顶和最后一次失败释放容量。"""
    path = tmp_path / "q"
    now = [0]
    queue = DeliveryQueue(
        path, capacity=1, max_attempts=8, clock=lambda: now[0], jitter=lambda: fraction
    )
    queue.enqueue(TEAM, "k", "v")
    calls = []

    def reject(*args):
        """拒收并记录调用时刻；用零秒提示验证本地抖动下限。"""
        calls.append(now[0])
        return Receipt(429, "0")

    for attempt, delay in enumerate(delays, 1):
        assert queue.tick(reject) == "pending"
        assert ledger(path)[0][2:] == (attempt, now[0] + delay, "rate_limited")
        assert queue.tick(reject) is None
        now[0] += delay
    assert queue.tick(reject) == "failed"
    assert queue.tick(reject) is None
    assert len(calls) == 8 and ledger(path)[0][2:] == (8, None, "attempt_limit")
    assert queue.enqueue(TEAM, "k2", "v") == "queued"


@pytest.mark.parametrize(
    "reply,state,reason",
    [
        (Receipt(403), "failed", "forbidden"),
        (Receipt(500), "uncertain", "unknown_response"),
        (None, "uncertain", "missing_receipt"),
        (TimeoutError(), "uncertain", "TimeoutError"),
        *[
            (Receipt(429, hint), "failed", "invalid_retry_after")
            for hint in ("-1", "1.5", "３", "", "Fri, 31 Dec 1999 23:59:59 GMT")
        ],
        (Receipt(429, "1000000000"), "failed", "unsupported_retry_after"),
    ],
)
def test_terminal(tmp_path, reply, state, reason):
    """对端可能已收到时保留容量；永久拒收或坏提示可追踪且不再自动发送。"""
    path = tmp_path / "q"
    queue = DeliveryQueue(path, capacity=1)
    queue.enqueue(TEAM, "k", "v")
    calls = []

    def deliver(*args):
        """先记录对端调用，再模拟响应丢失、明确拒收或无法解释的结果。"""
        calls.append(args)
        if isinstance(reply, Exception):
            raise reply
        return reply

    assert queue.tick(deliver) == state
    assert DeliveryQueue(path, capacity=1).tick(deliver) is None
    assert calls == [(TEAM, "k", "v")] and ledger(path)[0][1:] == (
        state,
        1,
        None,
        reason,
    )
    assert queue.enqueue(TEAM, "next", "v") == (
        "full" if state == "uncertain" else "queued"
    )


def test_worker_exit(tmp_path):
    """子进程在发送回调中退出；新进程视角可读遗留认领，禁止再投。"""
    path = tmp_path / "q"
    queue = DeliveryQueue(path, capacity=1)
    queue.enqueue(TEAM, "k", "v")
    code = (
        "from myagentflow.automation.delivery_queue import DeliveryQueue; import os,sys; "
        "DeliveryQueue(sys.argv[1],capacity=1).tick(lambda *args: os._exit(17))"
    )
    assert (
        subprocess.run(
            [sys.executable, "-c", code, os.fspath(path)], check=False, timeout=10
        ).returncode
        == 17
    )
    reopened = DeliveryQueue(path, capacity=1)
    assert reopened.tick(lambda *_: pytest.fail("unexpected resend")) is None
    assert ledger(path)[0][1:] == ("running", 1, None, "awaiting_receipt")
    assert reopened.enqueue(TEAM, "next", "v") == "full"


def test_racing_connections(tmp_path):
    """两个独立连接同时争一格容量，再争同一条到期记录；发送仅调用一次。"""
    path = tmp_path / "q"
    queues = [DeliveryQueue(path, capacity=1) for _ in range(2)]
    gate = Barrier(2, timeout=5)
    calls = []

    def put(i):
        """对齐两个生产者的开始时刻，提交不同业务键。"""
        gate.wait()
        return queues[i].enqueue(TEAM, str(i), "v")

    def claim(i):
        """对齐两个工作者，以发送列表长度核对唯一认领。"""
        gate.wait()
        return queues[i].tick(send)

    def send(*args):
        """保存这次实际调用，返回已确认的收据。"""
        calls.append(args)
        return Receipt(200)

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(put, range(2))) == ["full", "queued"]
        assert set(pool.map(claim, range(2))) == {None, "sent"}
    assert len(calls) == len(ledger(path)) == 1


@pytest.mark.parametrize(
    "option,value",
    [
        ("capacity", 0),
        ("capacity", True),
        ("max_attempts", 0),
        ("max_attempts", 33),
    ],
)
def test_settings(tmp_path, option, value):
    """拒绝无意义的容量或次数以及重开时不一致的策略。"""
    path = tmp_path / "q"
    with pytest.raises(ValueError):
        DeliveryQueue(path, **{option: value})
    DeliveryQueue(path)
    with pytest.raises(ValueError, match="different"):
        DeliveryQueue(path, capacity=1)


def test_bad_inputs(tmp_path):
    """校验入队参数与时钟；坏随机源不能让一条已认领消息重新进入待发集。"""
    path = tmp_path / "q"
    queue = DeliveryQueue(path, clock=lambda: float("nan"))
    for scope, key, body in [
        (TEAM, "", "ok"),
        (TEAM, "k", ""),
        (replace(TEAM, account=""), "k", "v"),
        (TEAM, "k", "v"),
    ]:
        with pytest.raises(ValueError):
            queue.enqueue(scope, key, body)
    assert not ledger(path)
    queue = DeliveryQueue(path, clock=lambda: 3, jitter=lambda: -1)
    queue.enqueue(TEAM, "k", "v")
    with pytest.raises(ValueError, match="jitter"):
        queue.tick(lambda *_: Receipt(429))
    assert queue.tick(lambda *_: pytest.fail("unexpected resend")) is None


def test_adapter_bug_stays_claimed(tmp_path):
    """适配器实现错误向调用者暴露；重开后保留原认领，禁止自动再发。"""
    path = tmp_path / "q"
    queue = DeliveryQueue(path)
    queue.enqueue(TEAM, "k", "v")

    def broken(*args):
        """模拟发送期间的程序错误，无法确认外部副作用。"""
        raise RuntimeError("adapter bug")

    with pytest.raises(RuntimeError, match="adapter bug"):
        queue.tick(broken)
    assert ledger(path)[0][1:] == ("running", 1, None, "awaiting_receipt")
    assert DeliveryQueue(path).tick(broken) is None
```

1. 运行本章定向用例，预期 25 项通过。

```bash
uv run pytest tests/chapters/test_ch08_05_delivery.py -q
```

2. 对新增模块和测试执行静态检查。

```bash
uv run ruff check packages/harness/myagentflow/automation/delivery_policy.py packages/harness/myagentflow/automation/delivery_queue.py tests/chapters/test_ch08_05_delivery.py
```

3. 保留前置测试，运行当前阶段累计套件。

```bash
uv run pytest -q
```

**动手改一处。** 在第四步中把第一份回执改成 Receipt(429, "70")，时钟保持 100。预期 pending 一条，next_attempt_at 为 170；第二次 tick 仍能处理另一条已到期的记录。可在 test_schedule_restart 中对照 175.99 和 176 两次调用，说明为何向上取整。

**完成标准。** 能说明 full、conflict、duplicate 的调用方处理，读出 attempt 和 next_attempt_at，并用发送次数判断成功、永久失败、结果不明三种终局。单机本地文件、注入时钟和本地替身是本次验收范围。多机协调、断电、真实 HTTP 传输、生产容量和延迟需另测。
