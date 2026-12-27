# 第 05.4 章　异步抽取与更新队列

[章节目录](../README.md#章节) · [agent_learning · 异步队列和重试](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md)

**知识点**　请求结束后可把抽取交给后台；队列和 worker 决定如何隔离失败、重试和收尾。

**动手观察**　运行 worker 用例并挑一个失败断言，画出入队、认领、处理、回写各步。标出哪一步失败后允许重试。

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线与已完成的前序章节，在 `my-agent-flow/backend` 同一工程中按本页目录树新建/修改文件。01–02 的 `AgentFlowBot` 代码不是本工程依赖；尚未学习的后续章节不作前置。

**本章结束后你能**：同 thread 两次入队 → 一条 item、`due_at` 顺延；到期后 `flush_queue` 抽 2 条、只写 1 条（一条空内容被丢），且可用关键词召回。

**本章目录结构**（相对练习根目录；“本章新建/修改”为本页步骤，“本章正文测试”为可保存测试，其余为前文依赖）：

```text
├── backend/
│   ├── packages/
│   │   └── harness/
│   │       └── myagentflow/
│   │           └── memory/
│   │               ├── store.py ← 追加同库事务入口
│   │               ├── queue.py ← 本章新建/修改
│   │               ├── updater.py ← 本章新建/修改
│   │               └── worker.py ← 本章新建/修改
│   ├── app/
│   │   ├── gateway/main.py ← 本章接 worker lifespan
│   │   └── gateway/routers/chat.py ← 本章在 on_final 入队
│   └── tests/
│       └── chapters/
│           ├── test_ch05_04_updater.py ← 本章正文测试
│           └── test_ch05_04_worker.py ← 本章正文测试
└── config.yaml ← 前文已建/本章复用
```

> **复现状态**：从 03 篇基线累计到本章。§3 的重启测试会启动独立 Python 进程并在写入中途退出。

## 1. 功能与知识点

### 功能

记忆不该在回答链路上同步抽取，否则会增加请求等待时间，增幅应实测；队列和 worker 配合完成以下步骤：

1. **防抖合并**：同 `namespace + thread` 的多次入队合成一条，`due_at` 顺延（默认 3 秒）。
2. **到期出队**：`due(now)` 只取到期项，**不出队**；`ack()` 才删，失败还能重试。
3. **抽取**：`extract_atoms(model, text)` 让模型只输出 JSON 数组，代码做字段校验。
4. **写回**：`apply_atoms()` 逐条 `facade.remember`，低置信度由门面丢弃。
5. **失败退避**：`fail()` 计数 + `retry_later()` 重排，不丢任务。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 防抖不是节流 | 同键入队只追加内容并顺延 due_at | `test_debounce_merges_same_thread` |
| 出队要显式 ack | `due` 不删，`ack` 才删 | `test_ack_and_retry` |
| 模型只产 JSON | 抽取 prompt 固定字段，代码校验 | `validate_atom` |
| 容错优先级 | JSON 围栏/裸数组都能解，失败返回 [] | `test_extract_empty_and_bad_json` |
| 单条失败不拖批次 | `flush_queue` 逐条 try，失败只影响自己 | `test_flush_failure_keeps_item` |
| 写回可观测 | `apply_atoms` 返回真实落库 id | `test_flush_writes_atoms_and_recallable` |

**最小验收**：同 thread 两次入队 → 一条 item、`due_at` 顺延；到期后 `flush_queue` 抽 2 条、只写 1 条（一条空内容被丢），且可用关键词召回。

### 持久化批次为何还需要游标与租约

批次记录回答“还有什么没做”；游标回答“哪些 atom 已提交”；租约令牌回答“谁仍有权写回”。本章把单个 atom 和游标放进同一事务，避免只写一半；租期过后旧 worker 可能仍在运行，所以写回还要核验令牌。租约并不取消旧模型调用，模型完成而结果尚未保存时仍可能重复生成。按本章重启用例逐项观察，边界总图见[可靠运行导读](../../00-总览/从闭环到可靠运行.md#恢复边界)。

### 原理与调用逻辑：异步任务的提交点

enqueue_exchange产生待抽取工作，MemoryWorker消费，extract_atoms把模型结果转成候选，apply_atoms写库。先确认聊天是否已归档，再确认队列与逐项游标是否持久化；耗时模型调用不要长期占住写事务。

**带着问题实现：** 分别在归档后、候选生成后、某个atom提交后中断，用新进程验证遗漏与重复。只重建MemoryWorker对象不能覆盖进程中断；恢复测试还应检查原用例与来源关联。

跨章节原理见[《记忆的生命周期与知识治理》](../../知识进阶/05-记忆的生命周期与知识治理.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[聊天/工具写入点] --> B[queue.enqueue namespace text thread]
    B --> C{同键已存在?}
    C -- 是 --> D[追加文本 + due_at 顺延]
    C -- 否 --> E[新建 PendingUpdate]
    D --> F[worker/tick]
    E --> F
    F --> G[claim_due 锁内认领并封存]
    G --> H[extract_atoms model]
    H --> I{异常?}
    I -- 是 --> J[fail + retry_later]
    I -- 否 --> K[从未写入的第一条继续 apply_atoms]
    K -- 写入失败 --> J
    K --> L[atom 和游标一起提交]
    L --> M[ack 删除已完成批次]
```

### 2.1 防抖合并

my-agent-flow/backend/packages/harness/myagentflow/memory/queue.py
```python
# 在 enqueue 的写事务中查找尚可合并的批次。认领时 sealed 变为 1，
# 后续轮次会新建一行，让旧 worker 继续处理已封存的原文。
row = conn.execute(
    "SELECT id FROM memory_update_batches WHERE namespace=? AND thread_id=? AND sealed=0",
    (ns, thread_id),
).fetchone()
```

参考上游 `agents/memory/queue.py::_process_queue` 在线程锁内划出当前批次的做法。练习的 `claim_due` 封存队首，新到消息进入同键下一批；其他 thread 可独立处理。

尚未认领时，每次新消息都把到期时间往后推：连续对话期间不抽取，等用户停一下再一次性处理。

### 2.2 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/memory/worker.py` 观察 `tick` 如何调用抽取器。此处是局部导读，完整文件在 §2.7。完成 §2.8 后，从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch05_04_updater.py tests/chapters/test_ch05_04_worker.py -q`，确认单次 tick 处理 1 项、写入 1 项，待处理数归零。

my-agent-flow/backend/packages/harness/myagentflow/memory/worker.py

```python
    def tick(self, now: float | None = None) -> dict[str, Any]:
        """跑一次到期批次；模型建不起来时保留队列，等下一轮。"""
        try:
            # 模型创建失败时保留队列，下一轮 tick 再试
            model = self._model_factory()
        except Exception:
            logger.exception("memory worker: model unavailable")
            return {"processed": 0, "written": 0, "failed": 0, "skipped": 0}
        stats = flush_queue(self.queue, model, now=now)
        self.last_stats = stats
        return stats
```

### 2.3 抽取协议

my-agent-flow/backend/packages/harness/myagentflow/memory/updater.py
```python
# 文件职责：updater.py；本段实现“2.3 抽取协议”涉及的输入、输出和边界处理。
reply = model.invoke([
# 抽取走「一次 invoke」：把整段对话丢给模型，要求它只回 JSON 数组
    SystemMessage(content=_EXTRACT_PROMPT),
    HumanMessage(content=f"对话记录：\n{body}"),
])
atoms = [a for a in (validate_atom(r) for r in _parse_json_array(str(content))) if a]
# 三件事串成一条管线：取文本 → 解析 JSON → 逐条校验；校验失败返回 None 被过滤掉，
# 所以「模型多写了几个字段」不会拖垮整批写入
```

`_parse_json_array` 先找 ```json 围栏，再退化到首个 `[...]`；两次都失败返回空列表，不抛异常——抽取失败不等于系统失败。

### 2.4 失败点

- 抽取成功后保留结果与下一条待写位置。应用队列把 atom 和游标放进同一 SQLite 事务，恢复时从最近一次提交的位置继续。抽取结果尚未落库时会重新调用模型。
- `stop(timeout)` 超时会抛出 `TimeoutError` 并保留活线程引用。待模型调用返回后可再次 stop，再启动新的 worker。
- 认领令牌的租期为 60 秒。worker 中途退出后，下次到期轮询可接手；迟到的旧令牌不能写回或删除新持有者的批次。
- `debounce_seconds=0`：每次入队立即可取，测试方便，线上会造成每轮一次抽取。
- 抽取模型和主模型共用：主模型限流时抽取也失败，任务会一直退避。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `memory/queue.py` | 防抖队列 | `PendingUpdate`、`MemoryUpdateQueue` |
| 2 | `memory/updater.py` | 抽取、校验、写回 | `extract_atoms`、`validate_atom`、`flush_queue` |
| 3 | `memory/facade.py` | 落库与噪声过滤 | `remember` |
| 4 | `tests/chapters/test_ch05_04_updater.py` | 队列与抽取 | 9 个用例 |

### 2.5 为什么队列不直接写库

写库是「模型产出 → 代码校验 → 存储」三级；队列只负责调度。把写库放进队列会让「抽取失败」和「写库失败」混在一起，退避策略也没法分开。

### 2.6 取舍：内存队列 vs 持久化队列

直接构造 `MemoryUpdateQueue()` 会建立独立内存队列，适合用显式时间测试防抖。应用入口 `worker.get_queue()` 开启持久化，在与 atom 相同的记忆库中保存原文、抽取结果和游标。新 worker 会再次读取未确认批次。上游的防抖队列使用进程内列表；这里的落表与租约是仿写扩展。[EvoFlow 队列](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/agents/memory/queue.py#L115) · [SQLite 事务说明](https://www.sqlite.org/lang_transaction.html)


### 2.7 可直接保存的完整异步模块

先修改 05.1 已建的记忆仓储。下面的差异让队列写游标和门面写 atom 复用同一条连接；异常退出会把两项一起回滚。

`my-agent-flow/backend/packages/harness/myagentflow/memory/store.py`

```diff
--- a/packages/harness/myagentflow/memory/store.py
+++ b/packages/harness/myagentflow/memory/store.py
@@ -33,6 +33,7 @@
 import os
 import re
 import sqlite3
+import threading
 import uuid
 from collections.abc import Iterator
 from contextlib import contextmanager
@@ -101,9 +102,31 @@
     return p


+_transaction_state = threading.local()
+
+
+@contextmanager
+def memory_transaction() -> Iterator[sqlite3.Connection]:
+    """让当前线程的记忆操作共用写事务，便于将 atom 与抽取游标一并提交。"""
+    with _db() as conn:
+        if getattr(_transaction_state, "conn", None) is conn:
+            yield conn
+            return
+        conn.execute("BEGIN IMMEDIATE")
+        _transaction_state.conn = conn
+        try:
+            yield conn
+        finally:
+            del _transaction_state.conn
+
+
 @contextmanager
 def _db() -> Iterator[sqlite3.Connection]:
     """每次操作开一条连接；短事务，避免长连接在测试/多线程里串状态。"""
+    active = getattr(_transaction_state, "conn", None)
+    if active is not None:
+        yield active
+        return
     conn = sqlite3.connect(str(_db_path()), check_same_thread=False)
     conn.row_factory = sqlite3.Row
     try:
```


以下按顺序保存为完整文件；前文片段用于解释局部逻辑，复现时以这里的整文件为准。

`my-agent-flow/backend/packages/harness/myagentflow/memory/queue.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/memory/queue.py
"""一、文件说明
    长期记忆的异步更新队列：防抖合并，按时间到期出队。
    为什么不让聊天请求里直接写记忆：抽取要额外调一次模型，放在回答链路上会拖慢首字；
    而且同一 thread 连着几轮都在聊同一件事，逐轮抽取会写一堆重复 atom。

二、目录结构
    packages/harness/myagentflow/memory/
    ├── store.py           atom 存储
    ├── facade.py          对外的 remember/recall/consolidate
    ├── consolidate.py     巩固与合并
    ├── queue.py           ← 本文件：防抖队列
    └── updater.py         抽取 + 写回

三、关键方法
    MemoryUpdateQueue.enqueue()  登记一段待抽取文本；同键合并、重置到期时间
    MemoryUpdateQueue.due()      取出到期批次；不出队，等 ack 才删
    MemoryUpdateQueue.ack()      抽取成功后出队；失败由调用方决定重试或丢弃
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
import weakref
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from myagentflow.memory import store


@dataclass
class PendingUpdate:
    """读取时的快照。批次 ID 和认领令牌共同标识一次有效处理。"""

    key: str
    namespace: str
    thread_id: str
    text: str = ""
    rounds: int = 0
    attempts: int = 0
    due_at: float = 0.0
    extra: dict = field(default_factory=dict)
    sealed: bool = False
    claimed: bool = False
    atoms: list[dict] | None = None
    next_atom: int = 0
    batch_id: int = 0
    token: str = ""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_update_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    namespace TEXT NOT NULL, thread_id TEXT NOT NULL, text TEXT NOT NULL,
    due_at REAL NOT NULL, rounds INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0, sealed INTEGER NOT NULL DEFAULT 0,
    token TEXT NOT NULL DEFAULT '', lease_until REAL NOT NULL DEFAULT 0,
    atoms TEXT, next_atom INTEGER NOT NULL DEFAULT 0
)
"""


class MemoryUpdateQueue:
    """独立练习队列默认驻内存；聊天与 worker 的共享队列使用同一个记忆库。"""

    def __init__(self, *, debounce_seconds: float = 3.0, max_batch: int = 20,
                 persistent: bool = False) -> None:
        self.debounce_seconds = max(0.0, float(debounce_seconds))
        self.max_batch = max(1, int(max_batch))
        self._lock = threading.Lock()
        self._local = None
        if not persistent:
            self._local = sqlite3.connect(":memory:", check_same_thread=False)
            self._local.row_factory = sqlite3.Row
            weakref.finalize(self, self._local.close)

    @property
    def persistent(self) -> bool:
        """教学用内存队列独享连接；只有持久队列能与记忆回执共享写事务。"""
        return self._local is None

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        # 持久队列复用 atom 仓储事务；模型调用在事务之外。
        if self._local is None:
            with store.memory_transaction() as conn:
                conn.execute(_SCHEMA)
                yield conn
        else:
            with self._lock, self._local as conn:
                conn.execute(_SCHEMA)
                yield conn

    @staticmethod
    def make_key(namespace: str, thread_id: str) -> str:
        return f"{namespace}|{thread_id}"

    def _item(self, row: sqlite3.Row) -> PendingUpdate:
        return PendingUpdate(
            key=self.make_key(row["namespace"], row["thread_id"]),
            namespace=row["namespace"], thread_id=row["thread_id"], text=row["text"],
            rounds=row["rounds"], attempts=row["attempts"], due_at=row["due_at"],
            sealed=bool(row["sealed"]), claimed=bool(row["token"]),
            atoms=json.loads(row["atoms"]) if row["atoms"] is not None else None,
            next_atom=row["next_atom"], batch_id=row["id"], token=row["token"],
        )

    def enqueue(self, namespace: str, text: str, *, thread_id: str = "",
                now: float | None = None) -> PendingUpdate:
        ns, body = (namespace or "").strip(), (text or "").strip()
        if not ns or not body:
            raise ValueError("namespace and text required")
        due = (time.time() if now is None else now) + self.debounce_seconds
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT id FROM memory_update_batches WHERE namespace=? AND thread_id=? AND sealed=0",
                (ns, thread_id),
            ).fetchone()
            if row:
                batch_id = row["id"]
                conn.execute("UPDATE memory_update_batches SET text=text || char(10) || ?, "
                             "rounds=rounds+1, due_at=? WHERE id=?", (body, due, batch_id))
            else:
                batch_id = conn.execute(
                    "INSERT INTO memory_update_batches(namespace,thread_id,text,due_at) VALUES(?,?,?,?)",
                    (ns, thread_id, body, due),
                ).lastrowid
            return self._item(conn.execute("SELECT * FROM memory_update_batches WHERE id=?",
                                           (batch_id,)).fetchone())

    def _ready(self, conn: sqlite3.Connection, now: float) -> list[PendingUpdate]:
        # 每个线程只取最早批次，即使新批次先到期也不能越过正在退避的队首。
        rows = conn.execute("""
            SELECT * FROM memory_update_batches
            WHERE id IN (SELECT min(id) FROM memory_update_batches GROUP BY namespace, thread_id)
              AND due_at<=? AND (token='' OR lease_until<=?)
            ORDER BY due_at, id LIMIT ?
        """, (now, now, self.max_batch))
        return [self._item(row) for row in rows]

    def due(self, now: float | None = None) -> list[PendingUpdate]:
        with self._transaction() as conn:
            return self._ready(conn, time.time() if now is None else now)

    def claim_due(self, now: float | None = None) -> list[PendingUpdate]:
        now = time.time() if now is None else now
        with self._transaction() as conn:
            items = self._ready(conn, now)
            for item in items:
                item.token = uuid.uuid4().hex
                item.claimed = item.sealed = True
                conn.execute("UPDATE memory_update_batches SET sealed=1, token=?, lease_until=? "
                             "WHERE id=?", (item.token, now + 60, item.batch_id))
            return items

    def save_atoms(self, item: PendingUpdate, atoms: list[dict]) -> None:
        """先保存抽取结果；重启后的 worker 取相同的列表和顺序。"""
        with self._transaction() as conn:
            changed = conn.execute("UPDATE memory_update_batches SET atoms=? WHERE id=? AND token=?",
                                   (json.dumps(atoms), item.batch_id, item.token))
            if changed.rowcount != 1:
                raise RuntimeError("抽取批次已交给其他 worker")
        item.atoms = atoms

    def apply_next(self, item: PendingUpdate, write: Callable) -> list[str]:
        """持久队列在同一事务中写一条 atom 并移动游标；任一步失败都会回滚。"""
        with self._transaction() as conn:
            changed = conn.execute(
                "UPDATE memory_update_batches SET next_atom=next_atom+1 "
                "WHERE id=? AND token=? AND next_atom=?", (item.batch_id, item.token, item.next_atom),
            )
            if changed.rowcount != 1:
                raise RuntimeError("抽取批次或游标已改变")
            written = write(item.namespace, [item.atoms[item.next_atom]])
        item.next_atom += 1
        return written

    def ack(self, item: PendingUpdate) -> None:
        with self._transaction() as conn:
            conn.execute("DELETE FROM memory_update_batches WHERE id=? AND token=?",
                         (item.batch_id, item.token))

    def fail(self, item: PendingUpdate) -> None:
        with self._transaction() as conn:
            result = conn.execute("UPDATE memory_update_batches SET attempts=attempts+1 "
                                  "WHERE id=? AND token=?", (item.batch_id, item.token))
            item.attempts += result.rowcount

    def retry_later(self, item: PendingUpdate, *, delay: float = 5.0, now: float | None = None) -> None:
        due = (time.time() if now is None else now) + max(0.0, delay)
        with self._transaction() as conn:
            changed = conn.execute("UPDATE memory_update_batches SET due_at=?, lease_until=0, token='' "
                                   "WHERE id=? AND token=?", (due, item.batch_id, item.token))
        if changed.rowcount:
            item.due_at, item.claimed, item.token = due, False, ""

    def pending_count(self) -> int:
        with self._transaction() as conn:
            return conn.execute("SELECT count(*) FROM memory_update_batches").fetchone()[0]

    def clear(self) -> None:
        with self._transaction() as conn:
            conn.execute("DELETE FROM memory_update_batches")
```

每个队列项独立推进。提取器或原子写入器出错，保留队列游标，登记失败并安排下次执行；只有完整处理后才 ack。日志记录异常类型，队列统计仍区分失败与跳过。

`my-agent-flow/backend/packages/harness/myagentflow/memory/updater.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/memory/updater.py
"""一、文件说明
    记忆抽取与写回：把一段对话压成几条 atom，再交给 facade 落库。
    为什么不让模型直接写 SQLite：模型只产出 JSON，字段校验和写库在代码里做，
    低置信度噪声、超长内容、非法 layer 都不能进库。

二、目录结构
    packages/harness/myagentflow/memory/
    ├── queue.py    ← 防抖队列
    └── updater.py  ← 本文件：抽取 prompt + JSON 校验 + 写回

三、关键方法
    extract_atoms()  调模型抽 atom；容忍 ```json 围栏，解析失败返回空列表
    apply_atoms()    逐条校验后写库，低置信度由 facade 自行丢弃
    flush_queue()    取到期项 → 抽取 → 写回 → ack；失败退避
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from myagentflow.memory import facade
from myagentflow.memory.queue import MemoryUpdateQueue

logger = logging.getLogger(__name__)

_EXTRACT_PROMPT = (
    "你是记忆抽取器。从对话里抽“以后还用得上”的稳定事实，不要抽寒暄和临时状态。\n"
    "只输出 JSON 数组，每项字段：content（一句话事实）、layer（semantic/episodic）、"
    "kind（fact/preference/decision）、importance（0~1）、confidence（0~1）、"
    "subject_key（可选，同一主题的稳定键）。\n"
    "没有可记内容就输出 []。不要解释，不要 Markdown 以外的东西。"
)

_VALID_LAYERS = {"semantic", "episodic", "procedural"}
_VALID_KINDS = {"fact", "preference", "decision", "event", "task"}
_MAX_CONTENT = 600
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def _parse_json_array(text: str) -> list[dict[str, Any]]:
    """先按围栏取，再退化到首个 [ ... ]；解析失败返回空列表。"""
    raw = str(text or "").strip()
    candidates = [m.strip() for m in _FENCE.findall(raw)]
    if not candidates and raw:
        start, end = raw.find("["), raw.rfind("]")
        if start != -1 and end > start:
            candidates.append(raw[start : end + 1])
    for cand in candidates:
        try:
            data = json.loads(cand)
        except json.JSONDecodeError:
            continue
        if isinstance(data, list):
            return [d for d in data if isinstance(d, dict)]
    return []


def _clamp01(value: Any, default: float) -> float:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    return min(1.0, max(0.0, f))


def validate_atom(raw: dict[str, Any]) -> dict[str, Any] | None:
    """字段校验：缺 content 或 layer/kind 非法就丢弃，不做“猜一个”。"""
    content = str(raw.get("content") or "").strip()
    if not content:
        return None
    if len(content) > _MAX_CONTENT:
        content = content[:_MAX_CONTENT]
    layer = str(raw.get("layer") or "semantic").lower()
    kind = str(raw.get("kind") or "fact").lower()
    # 内容为空会在上面丢弃。这里处理的是有内容但分类未知的条目，分别回退到 semantic 和 fact。
    if layer not in _VALID_LAYERS:
        layer = "semantic"
    if kind not in _VALID_KINDS:
        kind = "fact"
    return {
        "content": content,
        "layer": layer,
        "kind": kind,
        "importance": _clamp01(raw.get("importance"), 0.5),
        "confidence": _clamp01(raw.get("confidence"), 0.7),
        "subject_key": str(raw.get("subject_key") or "").strip()[:120],
    }


def extract_atoms(model: Any, text: str) -> list[dict[str, Any]]:
    """调模型抽 atom；模型抛错由调用方处理，这里只做协议容错。"""
    body = str(text or "").strip()
    if not body:
        return []
    reply = model.invoke([
        SystemMessage(content=_EXTRACT_PROMPT),
        HumanMessage(content=f"对话记录：\n{body}"),
    ])
    content = getattr(reply, "content", reply)
    if isinstance(content, list):
        content = "".join(str(p) for p in content)
    atoms = [a for a in (validate_atom(r) for r in _parse_json_array(str(content))) if a]
    return atoms


def apply_atoms(namespace: str, atoms: list[dict[str, Any]], *, source: str = "extract") -> list[str]:
    """写回 atom；返回真实落库的 id 列表，被 facade 判噪声的不会出现。"""
    written: list[str] = []
    for a in atoms:
        atom_id = facade.remember(
            namespace,
            a["content"],
            layer=a["layer"],
            kind=a["kind"],
            importance=a["importance"],
            confidence=a["confidence"],
            subject_key=a["subject_key"],
            source=source,
        )
        if atom_id:
            written.append(atom_id)
    return written


def flush_queue(
    queue: MemoryUpdateQueue,
    model: Any,
    *,
    now: float | None = None,
    retry_delay: float = 5.0,
) -> dict[str, Any]:
    """跑一批到期项；一条失败不影响同批其它项。"""
    batch = queue.claim_due(now)
    stats = {"processed": 0, "written": 0, "failed": 0, "skipped": 0}
    for item in batch:
        stats["processed"] += 1
        try:
            if item.atoms is None:
                queue.save_atoms(item, extract_atoms(model, item.text))
            if not item.atoms:
                stats["skipped"] += 1
            while item.next_atom < len(item.atoms):
                stats["written"] += len(queue.apply_next(item, apply_atoms))
        except Exception as exc:
            logger.warning("memory update deferred: %s", type(exc).__name__)
            queue.fail(item)
            queue.retry_later(item, delay=retry_delay, now=now)
            stats["failed"] += 1
        else:
            queue.ack(item)
    return stats
```


先保存抽取意图与跨库转交代码。应用库中的回答和意图同事务提交。记忆库中的事件回执与入队也同事务提交，两次提交之间可安全重试。

`my-agent-flow/backend/packages/harness/myagentflow/memory/exchange_outbox.py`

```python
"""在应用库保存抽取意图，再可靠地交给另一个 SQLite 文件中的记忆队列。"""
from __future__ import annotations

import uuid

from myagentflow.memory import store
from myagentflow.memory.queue import MemoryUpdateQueue
from myagentflow.persistence.chat_message_repositories import insert_message
from myagentflow.persistence.db import db_connection_lock, get_db

_OUTBOX = """
CREATE TABLE IF NOT EXISTS memory_exchange_outbox (
    event_id TEXT NOT NULL UNIQUE, namespace TEXT NOT NULL,
    thread_id TEXT NOT NULL, body TEXT NOT NULL
)
"""


def archive_exchange(namespace: str, thread_id: str, question: str, answer: str) -> None:
    """成功回答和抽取意图同生共灭；空回答延用聊天网关的跳过规则。"""
    if not answer.strip():
        return
    body = f"用户：{question.strip()}\n助手：{answer.strip()}"
    with db_connection_lock():
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(_OUTBOX)
            insert_message(db, thread_id, "assistant", answer)
            # 新建唯一事件号。会话删除重建后 seq 可以复用，不能仅凭 seq 去重。
            db.execute("INSERT INTO memory_exchange_outbox VALUES (?, ?, ?, ?)",
                       (uuid.uuid4().hex, namespace, thread_id, body))


def relay_exchanges(queue: MemoryUpdateQueue, *, limit: int = 32) -> int:
    """按归档顺序转交一页意图。queue 必须是共享持久队列，回执与入队才能共同提交。"""
    if limit < 1:
        raise ValueError("limit 必须为正整数")
    if not queue.persistent:
        raise ValueError("转交需要持久队列")
    with db_connection_lock():
        db = get_db()
        db.execute(_OUTBOX)
        rows = db.execute("SELECT event_id, namespace, thread_id, body FROM memory_exchange_outbox "
                          "ORDER BY rowid LIMIT ?", (limit,)).fetchall()
    for event_id, namespace, thread_id, body in rows:
        # 第一笔事务在记忆库中。入队失败时回滚回执；入队成功后即使进程退出也能识别重放。
        with store.memory_transaction() as target:
            target.execute("CREATE TABLE IF NOT EXISTS memory_exchange_receipts "
                           "(event_id TEXT PRIMARY KEY NOT NULL)")
            fresh = target.execute("INSERT OR IGNORE INTO memory_exchange_receipts VALUES (?)", (event_id,))
            if fresh.rowcount:
                queue.enqueue(namespace, body, thread_id=thread_id)
        # 第二笔事务只删除源待办。获取应用库的锁前已释放记忆库写锁。
        with db_connection_lock():
            db = get_db()
            with db:
                db.execute("DELETE FROM memory_exchange_outbox WHERE event_id=?", (event_id,))
    return len(rows)
```

`my-agent-flow/backend/packages/harness/myagentflow/memory/worker.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/memory/worker.py
"""一、文件说明
    记忆抽取后台 worker：定时把到期批次交给 updater，失败退避。
    为什么需要它：队列只是「待办清单」，没有 worker 就永远等不到下一次抽取；
    放在聊天请求里又会把抽取延迟加给用户。

二、目录结构
    packages/harness/myagentflow/memory/
    ├── queue.py    防抖队列
    ├── updater.py  抽取 + 写回
    └── worker.py   ← 本文件：进程内后台线程 + 聊天入队入口

三、关键方法
    enqueue_exchange()  一轮问答结束后入队；空回答不入队
    MemoryWorker.start()  幂等启动；重复调用返回 False
    MemoryWorker.stop()   停止并等待线程退出
    MemoryWorker.tick()   跑一次到期批次；测试可直接调用，不必等线程
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from myagentflow.memory.exchange_outbox import relay_exchanges
from myagentflow.memory.queue import MemoryUpdateQueue
from myagentflow.memory.updater import flush_queue

logger = logging.getLogger(__name__)

_queue: MemoryUpdateQueue | None = None
_queue_lock = threading.Lock()
_worker: MemoryWorker | None = None
_worker_lock = threading.Lock()


def get_queue() -> MemoryUpdateQueue:
    """进程内单例队列；聊天与 worker 必须用同一个，否则入队后没人消费。"""
    global _queue
    with _queue_lock:
        if _queue is None:
            _queue = MemoryUpdateQueue(persistent=True)
        return _queue


def reset_queue() -> None:
    """丢掉单例引用；下次从同一个 SQLite 文件继续。"""
    global _queue
    with _queue_lock:
        _queue = None


def enqueue_exchange(
    namespace: str,
    thread_id: str,
    user_text: str,
    assistant_text: str,
) -> Any | None:
    """一轮问答结束后登记待抽取文本；空回答直接跳过，不产生空批次。"""
    body = (assistant_text or "").strip()
    if not body:
        return None
    text = f"用户：{(user_text or '').strip()}\n助手：{body}"
    return get_queue().enqueue(namespace, text, thread_id=thread_id)


class MemoryWorker:
    """进程内后台线程；重启后按 SQLite 租约继续处理未确认的批次。"""

    def __init__(
        self,
        model_factory: Callable[[], Any],
        *,
        interval: float | None = None,
        queue: MemoryUpdateQueue | None = None,
    ) -> None:
        self._model_factory = model_factory
        if interval is None:
            from myagentflow.config.app_config import get_app_config

            interval = get_app_config().memory.worker_interval
        self.interval = max(0.1, float(interval))
        self.queue = queue or get_queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._start_lock = threading.Lock()
        self.last_stats: dict[str, Any] | None = None

    def start(self) -> bool:
        """幂等启动；已经在跑就返回 False，避免测试或热重载叠出多条线程。"""
        with self._start_lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._run,
                name="myaf-memory-worker",
                daemon=True,
            )
            self._thread.start()
            return True

    def stop(self, timeout: float = 2.0) -> None:
        with self._start_lock:
            self._stop.set()
            thread = self._thread
            if thread is not None:
                thread.join(timeout=timeout)
                if thread.is_alive():
                    raise TimeoutError("记忆 worker 仍在完成当前批次")
            self._thread = None

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.tick()
            except Exception:  # 后台线程不能因为一次失败就死掉
                logger.exception("memory worker tick failed")

    def tick(self, now: float | None = None) -> dict[str, Any]:
        """跑一次到期批次；模型建不起来时保留队列，等下一轮。"""
        if self.queue.persistent:
            # 先交接未入队的问答。应用库短时不可读时，记忆库已有的批次仍可继续抽取。
            try:
                relay_exchanges(self.queue)
            except Exception:
                logger.exception("memory worker: source outbox unavailable")
        try:
            model = self._model_factory()
        except Exception:
            logger.exception("memory worker: model unavailable")
            return {"processed": 0, "written": 0, "failed": 0, "skipped": 0}
        # tick 处理本轮到期的任务并保存统计；后台循环和直接调用 tick 的测试走同一条处理路径。
        stats = flush_queue(self.queue, model, now=now)
        self.last_stats = stats
        return stats


def start_worker(
    model_factory: Callable[[], Any],
    *,
    interval: float | None = None,
) -> MemoryWorker:
    """取全局 worker 并启动；模型工厂延迟到 tick 时才调用。

    interval 缺省读 config.yaml 的 ``memory.worker_interval``（部署可调，不硬编码）。
    """
    global _worker
    with _worker_lock:
        if _worker is None:
            _worker = MemoryWorker(model_factory, interval=interval)
        if not _worker.start() and _worker._stop.is_set():
            raise RuntimeError("上一记忆 worker 仍在收尾")
        return _worker


def stop_worker() -> None:
    global _worker
    with _worker_lock:
        if _worker is not None:
            _worker.stop()
            _worker = None
```

### 2.8 接入 04.3 聊天收尾与应用 lifespan

`my-agent-flow/backend/packages/harness/myagentflow/config/memory_config.py`
```python
"""后台记忆 worker 的运行配置。"""
from pydantic import BaseModel, Field


class MemoryConfig(BaseModel):
    worker_interval: float = Field(default=5.0, gt=0)
```

#### 替换为完整配置文件

`my-agent-flow/backend/packages/harness/myagentflow/config/app_config.py`
```python
"""根配置；MCP 与 memory 缺省均不启动外部进程。"""
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from myagentflow.config.chat_config import ChatConfig
from myagentflow.config.checkpointer_config import CheckpointerConfig
from myagentflow.config.mcp_config import McpConfig
from myagentflow.config.memory_config import MemoryConfig
from myagentflow.config.storage_config import StorageConfig


class ModelEntry(BaseModel):
    name: str = "offline"
    provider: str = "stub"
    model: str = "offline"
    api_key: str = ""
    base_url: str = ""


class AppConfig(BaseModel):
    app: dict[str, Any] = Field(default_factory=dict)
    checkpointer: CheckpointerConfig = Field(default_factory=CheckpointerConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    chat: ChatConfig = Field(default_factory=ChatConfig)
    models: list[ModelEntry] = Field(default_factory=lambda: [ModelEntry()])
    mcp: McpConfig = Field(default_factory=McpConfig)


def load_app_config(path: str | Path = "config.yaml") -> AppConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return AppConfig.model_validate(data)


_CONFIG: AppConfig | None = None


def get_app_config() -> AppConfig:
    global _CONFIG
    if _CONFIG is None:
        import os
        config_path = Path(os.getenv("MYAGENTFLOW_CONFIG_PATH", "config.yaml"))
        _CONFIG = load_app_config(config_path) if config_path.exists() else AppConfig()
    return _CONFIG


def set_app_config(config: AppConfig) -> None:
    global _CONFIG
    _CONFIG = config


def reset_app_config() -> None:
    global _CONFIG
    _CONFIG = None
```



从 04.4 与 05.2 的网关继续，依次合入下面两个增量。它们只加入回答收尾入队和 worker lifespan；保留原 run_id、取消、工具观察、数据库回读与所有路由。

`my-agent-flow/backend/app/gateway/routers/chat.py`

```diff
--- a/app/gateway/routers/chat.py
+++ b/app/gateway/routers/chat.py
@@ -161,7 +161,19 @@
     _safe_append(body.thread_id, "user", body.text)

     def on_final(text: str) -> None:
-        _safe_append(body.thread_id, "assistant", text)
+        try:
+            from myagentflow.memory.exchange_outbox import (
+                archive_exchange,
+                relay_exchanges,
+            )
+            from myagentflow.memory.namespaces import user_ns
+            from myagentflow.memory.worker import get_queue
+
+            archive_exchange(user_ns("default"), body.thread_id, body.text, text)
+            relay_exchanges(get_queue())
+        except Exception:
+            # 回答仍可返回；归档已提交时，worker 会从源待办继续转交。
+            logger.exception("archive or memory relay failed: thread=%s", body.thread_id)
         _RUNS.finish(run.run_id, "finished")

     def abort_run(status: str) -> None:
```

`my-agent-flow/backend/app/gateway/main.py`

```python
"""课程 Gateway：保留已学路由并管理记忆 worker 生命周期。"""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.gateway.routers.approvals import router as approvals_router
from app.gateway.routers.chat import router as chat_router
from app.gateway.routers.cua import router as cua_router
from app.gateway.routers.sessions import router as sessions_router
from app.gateway.routers.shares import router as shares_router


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    del app
    from myagentflow.memory.worker import start_worker, stop_worker

    def _model_factory():
        from myagentflow.models.factory import create_chat_model
        return create_chat_model()

    start_worker(_model_factory)
    try:
        yield
    finally:
        stop_worker()


def create_app() -> FastAPI:
    app = FastAPI(title="my-agent-flow", lifespan=_lifespan)
    app.get("/health")(lambda: {"ok": True})
    app.include_router(cua_router, prefix="/api")
    app.include_router(approvals_router, prefix="/api")
    app.include_router(chat_router, prefix="/api")
    app.include_router(sessions_router, prefix="/api")
    app.include_router(shares_router, prefix="/api")
    return app


app = create_app()
```

聊天先提交回答与抽取意图，随后尝试转交；目标库故障时，下一次 worker.tick 会重试，已有回答仍可读。若源事务本身失败，则两者同时回滚并记日志，本章保留原先的流式回答策略。
## 3. 内嵌测试

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 防抖 | `test_debounce_merges_same_thread` | 同键合并、due_at 顺延、到期前不可取 |
| 出队 | `test_ack_and_retry` | due 不删、fail 计数、retry_later 重排、ack 清理 |
| 端到端 | `test_flush_writes_atoms_and_recallable` | 抽取 2 条、写 1 条、可召回 |
| 容错 | `test_extract_empty_and_bad_json` | `[]` 与非 JSON 都返回空 |
| 失败 | `test_flush_failure_keeps_item` | 模型抛错时任务保留并计数 |
| 并发与恢复 | 认领、部分提交和 worker 停止用例 | 认领中到达新交换、部分写入后重试、停止超时与再次启动 |

### 3.2 运行

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch05_04_updater.py tests/chapters/test_ch05_04_worker.py -q
```

在本节列出的两个测试文件中逐项验证抽取、worker 和跨库转交。写入故障回归让临时 SQLite 拒绝第二条记录，恢复后核对每条记忆只写一次。

### 3.3 完整测试文件（可直接保存后运行）

队列及断点测试共享文件顶部的一次 json 导入。测试中只比较真实读回的队列状态；此处给出完整测试文件。

`my-agent-flow/backend/tests/chapters/test_ch05_04_updater.py`

```python
"""第 05.4 章：记忆异步抽取与更新队列的最小行为测试。

覆盖：
- 防抖：同 namespace+thread 连续入队合并成一条，到期时间顺延
- 到期出队：due 不删，ack 才删；失败退避仍留在队列
- 抽取：JSON 围栏可解析；非法字段丢弃；空结果不写库
- 写回：flush_queue 真写进 atom，可被关键词召回
"""

from __future__ import annotations

import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from langchain_core.messages import AIMessage
from myagentflow.memory import store
from myagentflow.memory.queue import MemoryUpdateQueue
from myagentflow.memory.worker import MemoryWorker


class FakeExtractModel:
    """按脚本返回 JSON；用来验证解析与写回，不验证模型质量。"""

    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def invoke(self, messages, *_a, **_kw):
        from langchain_core.messages import AIMessage

        self.calls += 1
        body = self.payload if isinstance(self.payload, str) else json.dumps(self.payload)
        return AIMessage(content=body)

@pytest.fixture(autouse=True)
def _memory_db(monkeypatch, tmp_path):
    monkeypatch.setenv("MYAF_MEMORY_DB", str(tmp_path / "memory.sqlite"))

def test_debounce_merges_same_thread():
    """窗口内两次入队合并成一条：正文拼接、rounds=1、到期时间顺延到 104。"""
    from myagentflow.memory.queue import MemoryUpdateQueue

    q = MemoryUpdateQueue(debounce_seconds=3)
    q.enqueue("user:u1", "第一轮：我在写 my-agent-flow", thread_id="t1", now=100)
    item = q.enqueue("user:u1", "第二轮：用 sqlite 做记忆", thread_id="t1", now=101)

    assert item.rounds == 1
    assert "第一轮" in item.text and "第二轮" in item.text
    assert item.due_at == 104
    assert q.due(now=103) == []
    assert [i.key for i in q.due(now=104)] == ["user:u1|t1"]

def test_ack_and_retry():
    """失败不删：fail + retry_later 后仍在队列，到达退避时间才能再取；ack 才真正出队。"""
    from myagentflow.memory.queue import MemoryUpdateQueue

    q = MemoryUpdateQueue(debounce_seconds=0)
    q.enqueue("user:u1", "a", thread_id="t1", now=0)
    item = q.due(now=0)[0]

    q.fail(item)
    q.retry_later(item, delay=5, now=0)
    assert item.attempts == 1
    assert q.due(now=4) == []
    assert q.due(now=5) == [item]

    q.ack(item)
    assert q.pending_count() == 0

def test_flush_writes_atoms_and_recallable():
    from myagentflow.memory import facade, updater
    from myagentflow.memory.namespaces import user_ns
    from myagentflow.memory.queue import MemoryUpdateQueue

    ns = user_ns("u1")
    model = FakeExtractModel(
        '```json\n[{"content":"用户在复刻 my-agent-flow 的 Agent 运行时",'
        '"layer":"semantic","kind":"fact","importance":0.8,"confidence":0.9,'
        '"subject_key":"project:my-agent-flow"},'
        '{"content":"","layer":"semantic"}]\n```'
    )
    q = MemoryUpdateQueue(debounce_seconds=0)
    q.enqueue(ns, "聊了很久 my-agent-flow 的运行时", thread_id="t1", now=10)

    stats = updater.flush_queue(q, model, now=10)

    assert stats["written"] == 1 and stats["processed"] == 1
    assert q.pending_count() == 0
    hits = facade.recall([ns], "my-agent-flow 运行时")
    assert any("my-agent-flow" in h["content"] for h in hits)

def test_extract_empty_and_bad_json():
    """模型返回空数组或非 JSON 时都返回空列表，不抛异常。"""
    from myagentflow.memory import updater

    assert updater.extract_atoms(FakeExtractModel("[]"), "没有值得记的内容") == []
    assert updater.extract_atoms(FakeExtractModel("这不是 JSON"), "x") == []

def test_flush_failure_keeps_item():
    """模型抛错时 failed=1 且条目留在队列，attempts 递增，供下轮重试。"""
    from myagentflow.memory import updater
    from myagentflow.memory.queue import MemoryUpdateQueue

    class Boom:
        """必失败模型：验证 flush 的异常路径。"""
        def invoke(self, *_a, **_kw):
            raise RuntimeError("model down")

    q = MemoryUpdateQueue(debounce_seconds=0)
    q.enqueue("user:u1", "x", thread_id="t1", now=0)
    stats = updater.flush_queue(q, Boom(), now=0)

    assert stats["failed"] == 1 and stats["processed"] == 1
    assert q.pending_count() == 1
    assert q.due(now=100)[0].attempts == 1





def test_arrival_during_extraction_preserves_both_exchanges(monkeypatch, tmp_path):
    monkeypatch.setenv("MYAF_MEMORY_DB", str(tmp_path / "memory.sqlite"))
    entered, release = threading.Event(), threading.Event()
    calls = []

    class Model:
        def invoke(self, messages):
            text = messages[-1].content
            calls.append(text)
            if len(calls) == 1:
                entered.set()
                assert release.wait(5)
            return AIMessage(content=json.dumps([{"content": text}]))

    q = MemoryUpdateQueue(debounce_seconds=0)
    w = MemoryWorker(Model, interval=60, queue=q)
    q.enqueue("user:a", "第一轮", thread_id="t", now=0)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(w.tick, now=0)
        try:
            assert entered.wait(5)
            q.enqueue("user:a", "第二轮", thread_id="t", now=1)
            other = w.tick(now=1)
        finally:
            release.set()
        assert pending.result(timeout=5)["written"] == 1
    assert other["processed"] == 0
    assert w.tick(now=1)["written"] == 1
    assert q.pending_count() == 0
    assert len(calls) == 2 and "第一轮" not in calls[1]
    assert {a["content"] for a in store.list_namespace_atoms("user:a")} == {
        "对话记录： 第一轮", "对话记录： 第二轮"}


def test_partial_sqlite_failure_retries_only_unwritten_atoms(monkeypatch, tmp_path):
    path = tmp_path / "memory.sqlite"
    monkeypatch.setenv("MYAF_MEMORY_DB", str(path))
    calls = []
    class Model:
        def invoke(self, messages):
            text = messages[-1].content
            calls.append(text)
            words = ["甲", "暂缓"] if "第一批" in text else ["乙"]
            return AIMessage(content=json.dumps([{"content": word} for word in words]))

    store.ensure_namespace("user:a")
    with sqlite3.connect(path) as conn:
        conn.execute("""CREATE TRIGGER pause_one BEFORE INSERT ON mem_atoms
                        WHEN NEW.content='暂缓' BEGIN SELECT RAISE(ABORT, '磁盘写入失败'); END""")
    q = MemoryUpdateQueue(debounce_seconds=0)
    w = MemoryWorker(Model, queue=q, interval=60)
    q.enqueue("user:a", "第一批", thread_id="t1", now=0)
    q.enqueue("user:a", "第二批", thread_id="t2", now=0)
    assert w.tick(now=0) == {"processed": 2, "written": 2, "failed": 1, "skipped": 0}
    assert q.pending_count() == 1 and w.tick(now=4)["processed"] == 0
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TRIGGER pause_one")
    assert w.tick(now=5)["written"] == 1
    assert q.pending_count() == 0 and len(calls) == 2
    assert sorted(a["content"] for a in store.list_namespace_atoms("user:a")) == ["乙", "暂缓", "甲"]


def test_restart_rolls_back_atom_and_resumes_saved_cursor(tmp_path, monkeypatch):
    """子进程写第二条时退出；新 worker 读取已提交的游标，继续同一份抽取结果。"""
    import os
    import subprocess
    import sys
    import textwrap

    from myagentflow.memory import store, updater, worker

    monkeypatch.setenv("MYAF_MEMORY_DB", str(tmp_path / "restart.sqlite"))
    script = textwrap.dedent("""
        import os
        from langchain_core.messages import AIMessage
        from myagentflow.memory import updater, worker

        class Model:
            def invoke(self, messages):
                return AIMessage(content='[{"content":"甲"},{"content":"乙"}]')

        original = updater.apply_atoms
        def interrupt_after_write(namespace, atoms):
            result = original(namespace, atoms)
            if any(atom["content"] == "乙" for atom in atoms):
                os._exit(73)
            return result

        updater.apply_atoms = interrupt_after_write
        queue = worker.get_queue()
        queue.enqueue("user:restart", "偏好", thread_id="t", now=0)
        updater.flush_queue(queue, Model(), now=10)
    """)
    child = subprocess.run([sys.executable, "-c", script], check=False, env=os.environ.copy(), timeout=20)
    assert child.returncode == 73
    worker.reset_queue()
    try:
        queue = worker.get_queue()
        assert queue.pending_count() == 1
        assert [r["content"] for r in store.list_namespace_atoms("user:restart")] == ["甲"]

        class NoSecondExtraction:
            def invoke(self, *_args):
                raise AssertionError("恢复时应使用已持久化的抽取结果")

        assert updater.flush_queue(queue, NoSecondExtraction(), now=1000)["written"] == 1
        assert sorted(r["content"] for r in store.list_namespace_atoms("user:restart")) == ["乙", "甲"]
        assert queue.pending_count() == 0
    finally:
        worker.reset_queue()


def test_expired_worker_cannot_commit_over_new_owner(tmp_path, monkeypatch):
    """旧 worker 较迟返回时，令牌阻止它覆盖接手者的结果或删除其批次。"""
    from myagentflow.memory.queue import MemoryUpdateQueue

    monkeypatch.setenv("MYAF_MEMORY_DB", str(tmp_path / "lease.sqlite"))
    first = MemoryUpdateQueue(persistent=True, debounce_seconds=0)
    second = MemoryUpdateQueue(persistent=True, debounce_seconds=0)
    first.enqueue("user:a", "第一轮", thread_id="same", now=0)
    old, = first.claim_due(now=0)
    second.enqueue("user:a", "第二轮", thread_id="same", now=1)
    assert second.claim_due(now=59) == []
    current, = second.claim_due(now=60)
    with pytest.raises(RuntimeError):
        first.save_atoms(old, [{"content": "迟到"}])
    first.retry_later(old, delay=1000, now=60)
    first.ack(old)
    assert second.pending_count() == 2
    second.ack(current)
    following, = second.claim_due(now=61)
    assert following.text == "第二轮"
```

`my-agent-flow/backend/tests/chapters/test_ch05_04_worker.py`

```python
"""05.4：抽取队列接上聊天入口与后台 worker。

覆盖：
- 一轮问答结束后入队；空回答不入队
- worker.tick 真能抽取、写回并 ack
- start 幂等，stop 后线程退出
- /api/chat 的 on_final 会入队（HTTP 路径，不是只测模块）
"""

from __future__ import annotations

import json
from typing import Any, ClassVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult


class ExtractModel:
    """抽取用假模型：按给定 payload 返回 JSON，不关心真实推理。"""
    def __init__(self, payload: Any):
        self.payload = payload

    def invoke(self, *_a, **_kw):
        body = self.payload if isinstance(self.payload, str) else json.dumps(self.payload)
        return AIMessage(content=body)

class StreamModel(BaseChatModel):
    """聊天用假模型：固定回「记一下」，只为驱动 /api/chat 走完流程。"""
    calls: ClassVar[int] = 0

    @property
    def _llm_type(self) -> str:
        return "stream"

    def bind_tools(self, tools: Any, **kwargs: Any) -> StreamModel:
        del tools, kwargs
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        del messages, stop, run_manager, kwargs
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="记一下"))])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        del messages, stop, run_manager, kwargs
        for ch in "记一下":
            yield ChatGenerationChunk(message=AIMessageChunk(content=ch))

def _reset_worker(monkeypatch, tmp_path):
    """重置队列与 worker 单例，并切到临时库，避免用例间串状态。"""
    monkeypatch.setenv("MYAF_MEMORY_DB", str(tmp_path / "memory.sqlite"))
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")

    from myagentflow.memory import worker

    worker.stop_worker()
    worker.reset_queue()

def test_enqueue_exchange_skips_empty_and_merges(monkeypatch, tmp_path):
    """空回答不入队；同一会话连续两轮问答只占一条队列项。"""
    from myagentflow.memory import worker

    _reset_worker(monkeypatch, tmp_path)
    assert worker.enqueue_exchange("user:u1", "t1", "问题", "   ") is None
    assert worker.get_queue().pending_count() == 0

    worker.enqueue_exchange("user:u1", "t1", "问题一", "回答一")
    worker.enqueue_exchange("user:u1", "t1", "问题二", "回答二")
    assert worker.get_queue().pending_count() == 1

def test_worker_tick_writes_atoms_and_acks(monkeypatch, tmp_path):
    """tick 一次：抽取出 atom 写库、队列清空、新记忆能被关键词召回。"""
    _reset_worker(monkeypatch, tmp_path)

    from myagentflow.memory import facade, worker
    from myagentflow.memory.namespaces import user_ns

    ns = user_ns("u1")
    item = worker.enqueue_exchange(ns, "t1", "我在写 my-agent-flow", "收到，记下了")
    assert item is not None
    # 用已登记的截止时刻驱动 tick，免等待且保留真实的 SQLite 状态。

    model = ExtractModel([
        {
            "content": "用户正在写 my-agent-flow 的 Agent 运行时",
            "layer": "semantic",
            "kind": "fact",
            "confidence": 0.9,
            "subject_key": "project:my-agent-flow",
        }
    ])
    w = worker.MemoryWorker(lambda: model, interval=60, queue=worker.get_queue())
    stats = w.tick(now=item.due_at)

    assert stats["processed"] == 1
    assert stats["written"] == 1
    assert worker.get_queue().pending_count() == 0
    hits = facade.recall([ns], "my-agent-flow 运行时")
    assert any("my-agent-flow" in h["content"] for h in hits)

def test_worker_start_is_idempotent_and_stops(monkeypatch, tmp_path):
    """start 幂等（第二次返回 False），stop 后线程引用清空。"""
    _reset_worker(monkeypatch, tmp_path)

    from myagentflow.memory import worker

    w = worker.MemoryWorker(lambda: ExtractModel("[]"), interval=60)
    assert w.start() is True
    assert w.start() is False
    w.stop()
    assert w._thread is None

def test_chat_final_enqueues_memory(monkeypatch, tmp_path):
    """关键：HTTP 路径上的 on_final 也会入队，不是只有直接调函数才生效。"""
    _reset_worker(monkeypatch, tmp_path)

    from myagentflow.agents.checkpointer import reset_checkpointer
    from myagentflow.persistence import db

    db.reset_db()
    reset_checkpointer()

    monkeypatch.setattr("myagentflow.models.factory.create_chat_model", lambda: StreamModel())

    from fastapi.testclient import TestClient

    from app.gateway.main import create_app

    client = TestClient(create_app())
    response = client.post("/api/chat", json={"thread_id": "t-mem", "text": "你好"})
    assert response.status_code == 200

    from myagentflow.memory import worker

    assert worker.get_queue().pending_count() == 1

    db.reset_db()
    reset_checkpointer()
    worker.reset_queue()

def test_worker_interval_defaults_to_config(monkeypatch, tmp_path):
    """interval 缺省读 config.yaml 的 memory.worker_interval；显式传参优先。"""
    _reset_worker(monkeypatch, tmp_path)

    from myagentflow.config.app_config import (
        AppConfig,
        reset_app_config,
        set_app_config,
    )
    from myagentflow.config.memory_config import MemoryConfig
    from myagentflow.memory import worker

    try:
        set_app_config(AppConfig(memory=MemoryConfig(worker_interval=1.5)))
        w = worker.MemoryWorker(lambda: None, queue=worker.get_queue())
        assert w.interval == 1.5
        set_app_config(AppConfig())
        w2 = worker.MemoryWorker(lambda: None, queue=worker.get_queue())
        assert w2.interval == 5.0
        w3 = worker.MemoryWorker(lambda: None, interval=60, queue=worker.get_queue())
        assert w3.interval == 60
    finally:
        reset_app_config()


import threading

import pytest
from myagentflow.memory.queue import MemoryUpdateQueue
from myagentflow.memory.worker import MemoryWorker


def test_worker_shutdown_does_not_lose_live_thread():
    entered, release = threading.Event(), threading.Event()
    class Model:
        def invoke(self, messages):
            entered.set()
            assert release.wait(5)
            return AIMessage(content="[]")

    q = MemoryUpdateQueue(debounce_seconds=0)
    q.enqueue("user:a", "待处理", now=0)
    w = MemoryWorker(Model, queue=q, interval=0.1)
    assert w.start()
    thread = w._thread
    try:
        assert entered.wait(5)
        with pytest.raises(TimeoutError):
            w.stop(timeout=0.01)
        assert thread.is_alive() and w._thread is thread
        assert w.start() is False
    finally:
        release.set()
        w.stop()
        thread.join(timeout=2)
    assert not thread.is_alive() and q.pending_count() == 0
    assert w.start()
    w.stop()


def test_worker_recovers_archived_answer_after_queue_outage(monkeypatch, tmp_path):
    """聊天成功后立刻关闭库连接；新的 worker 必须能从磁盘找回未入队的问答。"""
    from fastapi.testclient import TestClient
    from myagentflow.agents.checkpointer import reset_checkpointer
    from myagentflow.memory import worker
    from myagentflow.memory.queue import MemoryUpdateQueue
    from myagentflow.persistence import db
    from myagentflow.persistence.chat_message_repositories import list_messages

    from app.gateway.main import create_app

    _reset_worker(monkeypatch, tmp_path)
    db.reset_db()
    reset_checkpointer()
    monkeypatch.setattr("myagentflow.models.factory.create_chat_model", lambda: StreamModel())
    try:
        def offline(*args, **kwargs):
            raise OSError("暂时不能写记忆库")

        with monkeypatch.context() as fault:
            fault.setattr(MemoryUpdateQueue, "enqueue", offline)
            response = TestClient(create_app()).post("/api/chat", json={"thread_id": "recover", "text": "请记住"})
            assert response.status_code == 200
            assert [r["role"] for r in list_messages("recover")] == ["user", "assistant"]
        db.reset_db()
        worker.reset_queue()
        fresh = worker.MemoryWorker(lambda: ExtractModel("[]"), interval=60)
        assert fresh.tick(now=float("inf"))["processed"] == 1
        assert fresh.tick(now=float("inf"))["processed"] == 0
    finally:
        db.reset_db()
        reset_checkpointer()
        worker.reset_queue()


def test_source_ack_failure_cannot_enqueue_twice_after_restart(tmp_path, monkeypatch):
    """子进程在源确认处退出。新进程读源待办时，记忆库的回执应阻止重复合并。"""
    import os
    import subprocess
    import sys

    from myagentflow.memory import worker
    from myagentflow.memory.exchange_outbox import relay_exchanges
    from myagentflow.persistence import db

    _reset_worker(monkeypatch, tmp_path)
    db.reset_db()
    code = """
import os
from myagentflow.memory.exchange_outbox import archive_exchange, relay_exchanges
from myagentflow.memory.worker import get_queue
from myagentflow.persistence.db import get_db
archive_exchange('user:test', 't', '问', '答')
conn = get_db()
conn.create_function('stop_here', 0, lambda: os._exit(72))
conn.execute('CREATE TEMP TRIGGER stop BEFORE DELETE ON memory_exchange_outbox '
             'BEGIN SELECT stop_here(); END')
relay_exchanges(get_queue())
"""
    try:
        dead = subprocess.run([sys.executable, "-c", code], check=False, env=os.environ.copy(), timeout=15)
        assert dead.returncode == 72
        queue = worker.get_queue()
        assert relay_exchanges(queue) == 1
        assert relay_exchanges(queue) == 0
        [item] = queue.due(now=float("inf"))
        assert (item.rounds, item.text) == (0, "用户：问\n助手：答")
    finally:
        db.reset_db()
        worker.reset_queue()


def test_failed_intent_rolls_back_assistant_archive(monkeypatch, tmp_path):
    """故意拒绝同一事务中的第二次插入，第一笔 assistant 归档也必须回滚。"""
    import sqlite3

    import pytest
    from myagentflow.memory.exchange_outbox import archive_exchange
    from myagentflow.persistence import db
    from myagentflow.persistence.chat_message_repositories import list_messages

    _reset_worker(monkeypatch, tmp_path)
    db.reset_db()
    try:
        archive_exchange("user:test", "t", "第一个问题", "第一个回答")
        db.get_db().execute("CREATE TEMP TRIGGER reject BEFORE INSERT ON memory_exchange_outbox "
                            "BEGIN SELECT RAISE(ABORT, '拒绝意图'); END")
        with pytest.raises(sqlite3.IntegrityError, match="拒绝意图"):
            archive_exchange("user:test", "t", "第二个问题", "第二个回答")
        assert [row["content"] for row in list_messages("t")] == ["第一个回答"]
    finally:
        db.reset_db()
```

## 4. 验收

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch05_04_updater.py tests/chapters/test_ch05_04_worker.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

`/api/chat` 成功收尾时将用户消息和回答交给 `enqueue_exchange`。应用 lifespan 启停 `MemoryWorker`，按配置 `memory.worker_interval` 轮询，默认 5 秒。队列在记忆库内合并同一 namespace 与 thread 的未封存轮次，worker 提取到期项、写入 atom 并确认处理。

先观察每个键的队首，再量测模型耗时和退避次数。长时间超过租期可能重复调用模型；令牌和游标控制哪次结果能提交。当前跨轮偏好的课堂用例使用替身和临时目录。

运行 §3 的两组测试，核对成功回调入队、空输入跳过、写入与确认、重复启动和停止，以及配置间隔注入。最后运行写入中途退出和租约交接用例，检查新进程只续写余下的 atom，旧令牌写回被拒绝。模拟记忆库短时不可写，再重开连接执行 worker.tick；检查已归档问答被转交一次。再让子进程在删除源待办前退出，验证目标库回执能阻止重复入队。旧归档没有抽取意图，升级时不回填；两库要配套备份，回执会随已转交问答数增长。

### 5.1 下一章依赖

05.5 的产物与事项会被抽取成记忆；如果抽取把「事项 ID」当事实写进 atom，巩固时会被合并掉。
