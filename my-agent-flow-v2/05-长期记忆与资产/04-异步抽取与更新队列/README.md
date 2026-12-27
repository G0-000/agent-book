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

> **复现状态**：本章尚未完成逐章空目录复现；具体缺口见逐章审计。

## 1. 功能与知识点

### 功能

记忆不该在回答链路上同步抽取，否则首字延迟翻倍；队列做三件事：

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
    K --> L[ack]
```

### 2.1 防抖合并

my-agent-flow/backend/packages/harness/myagentflow/memory/queue.py
```python
# 同键的队尾尚在防抖窗口时追加文本；已经被 worker 认领过的批次封存。
batches = self._items.setdefault((ns, thread_id), [])
if not batches or batches[-1].sealed:
    item = PendingUpdate(key=key, namespace=ns, thread_id=thread_id, text=body)
    batches.append(item)
else:
    item = batches[-1]
    item.text += f"\n{body}"
    item.rounds += 1
item.due_at = now + self.debounce_seconds
```

参考上游 `agents/memory/queue.py::_process_queue` 在锁内划出当前批次的做法。练习的 `claim_due` 封存队首，新到消息进入同键下一批；其他 thread 可独立处理。

尚未认领时，每次新消息都把到期时间往后推：连续对话期间不抽取，等用户停一下再一次性处理。

### 2.2 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/memory/worker.py` 创建或修改 `tick`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch05_04_updater.py tests/chapters/test_ch05_04_worker.py -q`，确认单次 tick 处理 1 项、写入 1 项，待处理数归零。

my-agent-flow/backend/packages/harness/myagentflow/memory/worker.py

```python
    def tick(self, now: float | None = None) -> dict[str, Any]:
        """跑一次到期批次；模型建不起来时保留队列，等下一轮。"""
        try:
        # 模型建不起来（缺 key、网络断）不是致命错误：队列留着，下一轮 tick 再试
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

- 抽取成功后保留结果与下一条待写位置。本进程内写库重试会跳过已经提交的 atom；模型失败则重新抽取。
- `stop(timeout)` 超时会抛出 `TimeoutError` 并保留活线程引用。待模型调用返回后可再次 stop，再启动新的 worker。
- 队列在进程内：重启丢未处理项；要做持久化得落表。
- `debounce_seconds=0`：每次入队立即可取，测试方便，线上会造成每轮一次抽取。
- 抽取模型和主模型共用：主模型限流时抽取也失败，任务会一直退避。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `memory/queue.py` | 防抖队列 | `PendingUpdate`、`MemoryUpdateQueue` |
| 2 | `memory/updater.py` | 抽取、校验、写回 | `extract_atoms`、`validate_atom`、`flush_queue` |
| 3 | `memory/facade.py` | 落库与噪声过滤 | `remember` |
| 4 | `tests/chapters/test_ch05_04_updater.py` | 队列与抽取 | 7 个用例 |

### 2.5 为什么队列不直接写库

写库是「模型产出 → 代码校验 → 存储」三级；队列只负责调度。把写库放进队列会让「抽取失败」和「写库失败」混在一起，退避策略也没法分开。

### 2.6 取舍：内存队列 vs 持久化队列

内存队列零依赖、延迟低；重启丢任务，也无法多 worker 消费。当前选内存，持久化列进完整化。


### 2.7 可直接保存的完整异步模块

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

import threading
import time
from dataclasses import dataclass, field


@dataclass
class PendingUpdate:
    """一段待抽取的文本；同 namespace + thread 合并成一条。"""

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


class MemoryUpdateQueue:
    """进程内防抖队列；跨进程需要换持久化实现。"""

    def __init__(self, *, debounce_seconds: float = 3.0, max_batch: int = 20) -> None:
        self.debounce_seconds = max(0.0, float(debounce_seconds))
        self.max_batch = max(1, int(max_batch))
        self._items: dict[tuple[str, str], list[PendingUpdate]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def make_key(namespace: str, thread_id: str) -> str:
        # 同一线程在不同命名空间里可以分别更新记忆，合并待处理文本时两个维度都要匹配。
        return f"{namespace}|{thread_id}"

    def enqueue(
        self,
        namespace: str,
        text: str,
        *,
        thread_id: str = "",
        now: float | None = None,
    ) -> PendingUpdate:
        """登记文本；同键再入队只追加内容并顺延到期时间。"""
        ns = (namespace or "").strip()
        if not ns:
            raise ValueError("namespace required")
        body = (text or "").strip()
        if not body:
            raise ValueError("text required")
        now = time.time() if now is None else float(now)
        key = self.make_key(ns, thread_id)
        with self._lock:
            batches = self._items.setdefault((ns, thread_id), [])
            if not batches or batches[-1].sealed:
                item = PendingUpdate(key=key, namespace=ns, thread_id=thread_id, text=body)
                batches.append(item)
            else:
                item = batches[-1]
                item.text += f"\n{body}"
                item.rounds += 1
            item.due_at = now + self.debounce_seconds
            return item

    def _ready(self, now: float) -> list[PendingUpdate]:
        # 只取每个键的队首。一个失败批次退避期间，同键较新的交换不会抢先覆盖偏好。
        heads = (batches[0] for batches in self._items.values())
        ready = (item for item in heads if not item.claimed and item.due_at <= now)
        return sorted(ready, key=lambda item: item.due_at)[:self.max_batch]

    def due(self, now: float | None = None) -> list[PendingUpdate]:
        """查看可处理队首，既不删除也不认领。"""
        with self._lock:
            return self._ready(time.time() if now is None else now)

    def claim_due(self, now: float | None = None) -> list[PendingUpdate]:
        """锁内认领并封存原文；抽取过程中到达的消息进入同键的新批次。"""
        with self._lock:
            ready = self._ready(time.time() if now is None else now)
            for item in ready:
                item.sealed = item.claimed = True
            return ready

    def ack(self, item: PendingUpdate) -> None:
        with self._lock:
            key = (item.namespace, item.thread_id)
            batches = self._items.get(key)
            if batches and batches[0] is item:
                batches.pop(0)
                if not batches:
                    del self._items[key]

    def fail(self, item: PendingUpdate) -> None:
        with self._lock:
            item.attempts += 1

    def retry_later(self, item: PendingUpdate, *, delay: float = 5.0, now: float | None = None) -> None:
        now = time.time() if now is None else now
        with self._lock:
            item.due_at = now + max(0.0, float(delay))
            item.claimed = False

    def pending_count(self) -> int:
        with self._lock:
            return sum(len(batches) for batches in self._items.values())

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
```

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
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from myagentflow.memory import facade
from myagentflow.memory.queue import MemoryUpdateQueue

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
                item.atoms = extract_atoms(model, item.text)
            if not item.atoms:
                stats["skipped"] += 1
            while item.next_atom < len(item.atoms):
                atom = item.atoms[item.next_atom]
                written = apply_atoms(item.namespace, [atom])
                item.next_atom += 1
                stats["written"] += len(written)
        except Exception:
            queue.fail(item)
            queue.retry_later(item, delay=retry_delay, now=now)
            stats["failed"] += 1
        else:
            queue.ack(item)
    return stats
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
            _queue = MemoryUpdateQueue()
        return _queue


def reset_queue() -> None:
    """测试用：丢掉当前队列，避免用例之间串批次。"""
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
    """进程内 daemon 线程；跨进程需要换持久化队列与租约。"""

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

`my-agent-flow/backend/packages/harness/myagentflow/config/app_config.py`（替换为完整配置文件）：
```python
"""根配置；MCP 与 memory 缺省均不启动外部进程。"""
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from myagentflow.config.checkpointer_config import CheckpointerConfig
from myagentflow.config.chat_config import ChatConfig
from myagentflow.config.memory_config import MemoryConfig
from myagentflow.config.mcp_config import McpConfig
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
@@ -163,3 +163,9 @@
     def on_final(text: str) -> None:
         _safe_append(body.thread_id, "assistant", text)
+        try:
+            from myagentflow.memory.namespaces import user_ns
+            from myagentflow.memory.worker import enqueue_exchange
+            enqueue_exchange(user_ns("default"), body.thread_id, body.text, text)
+        except Exception:
+            logger.exception("enqueue memory update failed: thread=%s", body.thread_id)
         _RUNS.finish(run.run_id, "finished")
```

`my-agent-flow/backend/app/gateway/main.py`

```python
"""课程 Gateway：保留已学路由并管理记忆 worker 生命周期。"""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from app.gateway.routers.cua import router as cua_router
from app.gateway.routers.approvals import router as approvals_router
from app.gateway.routers.chat import router as chat_router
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

worker 与聊天共用同一进程队列；入队失败只记日志，不改变成功回答。
## 3. 内嵌测试

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 防抖 | `test_debounce_merges_same_thread` | 同键合并、due_at 顺延、到期前不可取 |
| 出队 | `test_ack_and_retry` | due 不删、fail 计数、retry_later 重排、ack 清理 |
| 端到端 | `test_flush_writes_atoms_and_recallable` | 抽取 2 条、写 1 条、可召回 |
| 容错 | `test_extract_empty_and_bad_json` | `[]` 与非 JSON 都返回空 |
| 失败 | `test_flush_failure_keeps_item` | 模型抛错时任务保留并计数 |
| 并发与恢复 | 本章末尾三个新增用例 | 认领中到达新交换、部分写入后重试、停止超时与再次启动 |

### 3.2 运行

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch05_04_updater.py tests/chapters/test_ch05_04_worker.py -q
```

抽取与更新 7 项、worker 6 项，共 13 项。写入故障回归让临时 SQLite 拒绝第二条记录，恢复后核对每条记忆只写一次。

### 3.3 完整测试文件（可直接保存后运行）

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

import pytest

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


import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from langchain_core.messages import AIMessage
from myagentflow.memory import store
from myagentflow.memory.queue import MemoryUpdateQueue
from myagentflow.memory.worker import MemoryWorker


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

def test_enqueue_exchange_skips_empty_and_merges():
    """空回答不入队；同一会话连续两轮问答只占一条队列项。"""
    from myagentflow.memory import worker

    worker.reset_queue()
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
    item.due_at = 0  # 跳过防抖，模拟到期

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
    stats = w.tick(now=10)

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
        get_app_config,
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
```

## 4. 验收

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch05_04_updater.py backend/tests/chapters/test_ch05_04_worker.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

`/api/chat` 成功收尾时将用户消息和回答交给 `enqueue_exchange`。应用 lifespan 启停 `MemoryWorker`，按配置 `memory.worker_interval` 轮询，默认 5 秒。队列在进程内合并同一 subject 的上下文，worker 提取到期项、写入 atom 并确认处理。

持久化与跨进程认领、模型额度隔离和队列指标可以沿相同链路扩展。当前跨轮偏好的课堂用例使用替身和临时目录。

运行 §3 的两组测试，核对成功回调入队、空输入跳过、写入与确认、重复启动和停止，以及配置间隔注入。进程重启后仍保留未处理队列的能力需要额外的持久化方案和测试。

### 5.1 下一章依赖

05.5 的产物与事项会被抽取成记忆；如果抽取把「事项 ID」当事实写进 atom，巩固时会被合并掉。
