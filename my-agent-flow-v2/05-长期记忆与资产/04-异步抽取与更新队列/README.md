# 第 05.4 章　异步抽取与更新队列

[章节目录](../README.md#章节) · [agent_learning · 异步队列和重试](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md)

**知识点**　请求结束后可把抽取交给后台；队列和 worker 决定如何隔离失败、重试和收尾。

**动手观察**　运行 worker 用例并挑一个失败断言，画出入队、认领、处理、回写各步。标出哪一步失败后允许重试。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 04.4 章建好 `backend/packages/harness/myagentflow/collab/shares.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：同 thread 两次入队 → 一条 item、`due_at` 顺延；到期后 `flush_queue` 抽 2 条、只写 1 条（一条空内容被丢），且可用关键词召回。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── memory/
    │               └── queue.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            ├── test_ch05_04_updater.py    ← 本章测试
            └── test_ch05_04_worker.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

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

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:agents/memory/queue.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/memory/queue.py) → [`h:agents/memory/updater.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/memory/updater.py) → [`h:agents/middlewares/memory_middleware.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/middlewares/memory_middleware.py)

先修知识与实验：[agent_learning · 异步队列和重试](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md) · [篇级代码](../../05-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E4%B8%8E%E8%B5%84%E4%BA%A7/README.md#章节)

**与 EvoFlow 的差异**：

EvoFlow 的 MemoryUpdater 链还包含：会话结束触发、抽取去重、冲突写回、任务状态表、多 worker 租约、失败告警。本章只做「防抖 + 抽取 + 写回 + 退避」。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[聊天/工具写入点] --> B[queue.enqueue namespace text thread]
    B --> C{同键已存在?}
    C -- 是 --> D[追加文本 + due_at 顺延]
    C -- 否 --> E[新建 PendingUpdate]
    D --> F[worker/tick]
    E --> F
    F --> G[queue.due now]
    G --> H[extract_atoms model]
    H --> I{异常?}
    I -- 是 --> J[fail + retry_later]
    I -- 否 --> K[validate/apply_atoms]
    K --> L[ack]
```

### 3.1 防抖合并

my-agent-flow/backend/packages/harness/myagentflow/memory/queue.py
```python
item = self._items.get(key)
if item is None:
    item = PendingUpdate(key=key, namespace=ns, thread_id=thread_id, text=body)
    self._items[key] = item
else:
    item.text = f"{item.text}\n{body}" if item.text else body
    item.rounds += 1
item.due_at = now + self.debounce_seconds
```

每次新消息都把到期时间往后推：连续对话期间不抽取，等用户停一下再一次性处理。

### 3.2 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/memory/worker.py` 创建或修改 `tick`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch05_04_updater.py tests/chapters/test_ch05_04_worker.py -q`，确认单次 tick 处理 1 项、写入 1 项，待处理数归零。

my-agent-flow/backend/packages/harness/myagentflow/memory/worker.py

```python
    def tick(self, now: float | None = None) -> dict[str, Any]:
        """跑一次到期批次；模型建不起来时保留队列，等下一轮。"""
        try:
            model = self._model_factory()
        except Exception:
            logger.exception("memory worker: model unavailable")
            return {"processed": 0, "written": 0, "failed": 0, "skipped": 0}
        stats = flush_queue(self.queue, model, now=now)
        self.last_stats = stats
        return stats
```

### 3.3 抽取协议

my-agent-flow/backend/packages/harness/myagentflow/memory/updater.py
```python
reply = model.invoke([
    SystemMessage(content=_EXTRACT_PROMPT),
    HumanMessage(content=f"对话记录：\n{body}"),
])
atoms = [a for a in (validate_atom(r) for r in _parse_json_array(str(content))) if a]
```

`_parse_json_array` 先找 ```json 围栏，再退化到首个 `[...]`；两次都失败返回空列表，不抛异常——抽取失败不等于系统失败。

### 3.4 失败点

- 队列在进程内：重启丢未处理项；要做持久化得落表。
- `debounce_seconds=0`：每次入队立即可取，测试方便，线上会造成每轮一次抽取。
- 抽取模型和主模型共用：主模型限流时抽取也失败，任务会一直退避。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `memory/queue.py` | 防抖队列 | `PendingUpdate`、`MemoryUpdateQueue` |
| 2 | `memory/updater.py` | 抽取、校验、写回 | `extract_atoms`、`validate_atom`、`flush_queue` |
| 3 | `memory/facade.py` | 落库与噪声过滤 | `remember` |
| 4 | `tests/chapters/test_ch05_04_updater.py` | 队列与抽取 | 5 个用例 |

### 3.5 为什么队列不直接写库

写库是「模型产出 → 代码校验 → 存储」三级；队列只负责调度。把写库放进队列会让「抽取失败」和「写库失败」混在一起，退避策略也没法分开。

### 3.6 取舍：内存队列 vs 持久化队列

内存队列零依赖、延迟低；重启丢任务，也无法多 worker 消费。当前选内存，持久化列进完整化。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 防抖 | `test_debounce_merges_same_thread` | 同键合并、due_at 顺延、到期前不可取 |
| 出队 | `test_ack_and_retry` | due 不删、fail 计数、retry_later 重排、ack 清理 |
| 端到端 | `test_flush_writes_atoms_and_recallable` | 抽取 2 条、写 1 条、可召回 |
| 容错 | `test_extract_empty_and_bad_json` | `[]` 与非 JSON 都返回空 |
| 失败 | `test_flush_failure_keeps_item` | 模型抛错时任务保留并计数 |

### 4.2 运行

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch05_04_updater.py tests/chapters/test_ch05_04_worker.py -q
```

抽取、更新与 worker 测试合计 10 项。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch05_04_updater.py`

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
    from myagentflow.memory import updater

    assert updater.extract_atoms(FakeExtractModel("[]"), "没有值得记的内容") == []
    assert updater.extract_atoms(FakeExtractModel("这不是 JSON"), "x") == []

def test_flush_failure_keeps_item():
    from myagentflow.memory import updater
    from myagentflow.memory.queue import MemoryUpdateQueue

    class Boom:
        def invoke(self, *_a, **_kw):
            raise RuntimeError("model down")

    q = MemoryUpdateQueue(debounce_seconds=0)
    q.enqueue("user:u1", "x", thread_id="t1", now=0)
    stats = updater.flush_queue(q, Boom(), now=0)

    assert stats["failed"] == 1 and stats["processed"] == 1
    assert q.pending_count() == 1
    assert q.due(now=100)[0].attempts == 1
```

`backend/tests/chapters/test_ch05_04_worker.py`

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
    def __init__(self, payload: Any):
        self.payload = payload

    def invoke(self, *_a, **_kw):
        body = self.payload if isinstance(self.payload, str) else json.dumps(self.payload)
        return AIMessage(content=body)

class StreamModel(BaseChatModel):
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
    monkeypatch.setenv("MYAF_MEMORY_DB", str(tmp_path / "memory.sqlite"))
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")

    from myagentflow.memory import worker

    worker.stop_worker()
    worker.reset_queue()

def test_enqueue_exchange_skips_empty_and_merges():
    from myagentflow.memory import worker

    worker.reset_queue()
    assert worker.enqueue_exchange("user:u1", "t1", "问题", "   ") is None
    assert worker.get_queue().pending_count() == 0

    worker.enqueue_exchange("user:u1", "t1", "问题一", "回答一")
    worker.enqueue_exchange("user:u1", "t1", "问题二", "回答二")
    assert worker.get_queue().pending_count() == 1

def test_worker_tick_writes_atoms_and_acks(monkeypatch, tmp_path):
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
    _reset_worker(monkeypatch, tmp_path)

    from myagentflow.memory import worker

    w = worker.MemoryWorker(lambda: ExtractModel("[]"), interval=60)
    assert w.start() is True
    assert w.start() is False
    w.stop()
    assert w._thread is None

def test_chat_final_enqueues_memory(monkeypatch, tmp_path):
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

    get_app_config()  # 先建立缓存路径，set_app_config 的注入才能被读到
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
```

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch05_04_updater.py backend/tests/chapters/test_ch05_04_worker.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

`/api/chat` 成功收尾时将用户消息和回答交给 `enqueue_exchange`。应用 lifespan 启停 `MemoryWorker`，按配置 `memory.worker_interval` 轮询，默认 5 秒。队列在进程内合并同一 subject 的上下文，worker 提取到期项、写入 atom 并确认处理。

持久化与跨进程认领、模型额度隔离和队列指标可以沿相同链路扩展。当前跨轮偏好的课堂用例使用替身和临时目录。

运行 §4 的两组测试，核对成功回调入队、空输入跳过、写入与确认、重复启动和停止，以及配置间隔注入。进程重启后仍保留未处理队列的能力需要额外的持久化方案和测试。

### 6.1 下一章依赖

05.5 的产物与事项会被抽取成记忆；如果抽取把「事项 ID」当事实写进 atom，巩固时会被合并掉。
