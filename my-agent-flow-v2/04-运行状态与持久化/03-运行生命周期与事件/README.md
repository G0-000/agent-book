# 第 04.3 章　运行生命周期与事件

[章节目录](../README.md#章节) · [agent_learning · 状态机和事件序号](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/05_observability.md)

**知识点**　run_id 标识一次执行，序号标识执行中的位置。客户端重连时可以请求某个序号之后的内容。

**动手观察**　跑 04 篇并将 after 改为 2，验证结果为空。再从原仓追停止请求如何把运行状态过渡到结束。

在 04.1 的来源审批上补生命周期验证。两种公开命名都先等在同一个服务端暂停点；拒绝、截止时间到达和取消应结束原动作。两个继续请求相遇时，用客户端调用次数检查是否只有一个请求领取原动作。

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线的事件流与04.2 checkpoint；本章为thread/run建立生命周期状态和取消边界。

**本章结束后你能**：同 thread 第二次 start 抛错，finish 后可再开；cancel 后 finish 仍是 cancelled；取消别的 thread 的 run 不受影响。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/session_execution/` 中的 `lifecycle.py`。
- `app/gateway/routers/` 中的 `chat.py`。
- `tests/chapters/` 中的 `test_ch02_02_lifecycle.py` 、`test_http_approval_continue.py` 和从 03.7 继续追加的 `test_approval_backpressure.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

### 功能

一次 run 从「接单」到「收尾」必须有唯一状态，不能出现「流断了但状态还在 running」：

1. **单活**：同 thread 已有 running 时，`start()` 抛错，`/api/chat` 转 409。
2. **取消**：`cancel(run_id)` 只对 running 生效，返回 bool；`is_cancelled` 由流层轮询。
3. **终态**：`finish(run_id, status)` 只接受 `finished/cancelled/error`；取消过的 run 不许报 finished。
4. **断开兜底**：流生成器 `finally` 里若仍 running，置 `cancelled`。
5. **事件**：`token/tool/done/error/cancelled` 五类，每类带递增 `seq`。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 单活是正确性要求 | 两条 run 会抢写同一 checkpoint | `test_one_active_run_per_thread` |
| 取消优先 | `cancelled` 覆盖 `finished` | `test_cancel_wins_over_finish` |
| 取消按 run 隔离 | 只查目标 run 的 event | `test_cancel_is_per_run` |
| 幂等收尾 | 取消不存在/已结束返回 False，不抛 | `test_cancel_unknown_and_done` |
| 状态必须落终态 | 流结束/失败/断开三处都 `finish` | `chat.py` 的 `on_final/on_error/finally` |
| 终态白名单 | `ALLOWED_END` 不含 `failed` | 避免「取消」和「出错」混成一个词 |

**最小验收**：同 thread 第二次 start 抛错，finish 后可再开；cancel 后 finish 仍是 cancelled；取消别的 thread 的 run 不受影响。

### 原理与调用逻辑：终态不能随意覆盖

RunRegistry记录运行标识和生命周期，图事件描述执行进展。取消请求与执行结束可能竞争，需规定哪些转换合法；done后到达的迟发取消不能把成功改成cancelled，异常也不能漏掉清理。

**带着问题实现：** 检查开始、增量、完成、取消和失败的真实事件序列。遇到客户端断线先确认产品约定是否继续后台运行，再判断进程资源是否应释放；不能把断线统一计成成功。

跨章节原理见[《事务检查点与恢复边界》](../../知识进阶/04-事务检查点与恢复边界.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[POST /api/chat] --> B{RunRegistry.start}
    B -- 已有活跃 --> C[409]
    B -- 成功 --> D[run_id + running]
    D --> E[stream_graph]
    E --> F{should_cancel?}
    F -- 是 --> G[emit cancelled + finish cancelled]
    F -- 否 --> H[token/tool 事件]
    H --> I{结束方式}
    I -- 正常 --> J[on_final + finish finished]
    I -- 异常 --> K[on_error + finish error]
    I -- 客户端断开 --> L[finally + finish cancelled]
    M[POST /api/chat/cancel] --> N[cancel run_id]
    N --> F
```

### 2.1 run 注册、单活与取消

在 `session_execution/lifecycle.py` 新建完整模块。注册表按 thread 保证只有一个活动 run；取消只标记目标 run，`finish("finished")` 不能覆盖已经发生的取消。

my-agent-flow/backend/packages/harness/myagentflow/session_execution/lifecycle.py
```python
"""单活 run 注册、按 run 取消与幂等终态收尾。"""
import threading
import time
import uuid
from dataclasses import dataclass, field

ALLOWED_END = {"finished", "error", "cancelled"}


@dataclass
class RunRecord:
    run_id: str
    thread_id: str
    status: str = "running"
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    cancelled: threading.Event = field(default_factory=threading.Event)


class RunRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._runs: dict[str, RunRecord] = {}

    def active_for_thread(self, thread_id: str) -> RunRecord | None:
        with self._lock:
            return next((r for r in self._runs.values()
                         if r.thread_id == thread_id and r.status == "running"), None)

    def start(self, thread_id: str) -> RunRecord:
        with self._lock:
            active = next((r for r in self._runs.values()
                           if r.thread_id == thread_id and r.status == "running"), None)
            if active is not None:
                raise RuntimeError(f"线程 {thread_id} 已有活跃 run：{active.run_id}")
            rec = RunRecord(uuid.uuid4().hex, thread_id)
            self._runs[rec.run_id] = rec
            return rec

    def is_cancelled(self, run_id: str) -> bool:
        with self._lock:
            rec = self._runs.get(run_id)
            return bool(rec and rec.cancelled.is_set())

    def cancel(self, run_id: str) -> bool:
        with self._lock:
            rec = self._runs.get(run_id)
            if rec is None or rec.status != "running":
                return False
            if rec.cancelled.is_set():
                return False
            # 停止请求先占住本 thread。流结束后 finish 才允许下一轮进入。
            rec.cancelled.set()
            return True

    def finish(self, run_id: str, status: str = "finished") -> None:
        """白名单外拒绝；已取消记录保持 cancelled，其他终态只写一次。"""
        if status not in ALLOWED_END:
            raise ValueError(f"非法终态：{status}")
        with self._lock:
            rec = self._runs.get(run_id)
            if rec is None or rec.status != "running":
                return
            if rec.cancelled.is_set():
                status = "cancelled"
            rec.status = status
            rec.ended_at = time.time()
```

单活由 `start()` 在锁内检查并登记；取消先设置停止标志，收尾前同一 thread 的 POST 仍返回 409，其他 thread 可继续；终态只写一次。`is_cancelled()` 可直接交给03篇阶段基线 `stream_graph(should_cancel=...)`，`cancel()` 则作为 `/api/chat/cancel` 的最小状态接点。

上游 `app/gateway/routers/chat_sessions.py::stop_session_execution_route` 把停止交给运行层。练习在 SSE 收尾时释放 thread，已登记的后台任务在取消和错误两条路径都会停止。

取消标记一旦置上就不可逆；即使模型正常答完，也只能记为 `cancelled`。本节注册表提供的是进程内状态；HTTP 路由接线如下，run 状态保留至本进程结束。本页测试同时走注册表和 HTTP 网关。真实图使用离线模型，异常回归会启动并回收一个本机短时等待进程。预算耗尽和工具参数损坏两组回归都会关闭并重开 SQLite 检查点，用逐个核对调用 ID 的离线模型确认下一轮可以继续。

### 2.4 失败点

- 进程重启：`RunRegistry` 是内存表，所有 run 消失；前端看到的 running 变孤儿。
- 取消延迟：只有流层在下一个图事件前检查；工具长阻塞期间取消不生效。
- 事件不持久：刷新页面后看不到历史事件，只能看消息表。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `session_execution/lifecycle.py` | run 注册与终态 | `RunRecord`、`RunRegistry`、`ALLOWED_END` |
| 2 | `runtime/events.py` | 事件与 SSE | `StreamEvent`、`EventStream` |
| 3 | `runtime/streaming.py` | 取消检查与收尾 | `stream_graph` |
| 4 | `app/gateway/routers/chat.py` | start/cancel/finish 接线 | `_RUNS`、`/chat/cancel` |
| 5 | `backend/tests/chapters/test_ch02_02_lifecycle.py` | 注册表和 HTTP 边界 | 10 个用例 |

### 2.5 暂停时谁持有运行

从 POST /api/chat 进入 running；工具请求审批时发 approval_pending，图仍占有该线程，工具次数为零。批准接口只改变单据。继续请求只需 thread_id、approval_id；原任务重新进入策略检查，通过后才执行工具。下一次调用仍可能需要新的审批。最终文本归档后进入 finished。

同一个单号再次或并发领取返回 409。拒绝、到期或取消结束等待，释放线程且不写助手消息。单据到点使用 deadline 的半开区间；未入场的动作在处理函数前还会核对一次。主动取消已开始的同步外部动作只能请求停止，不能撤销已发生的效果。重启丢失协程、运行与单据；已有消息表或 SQLite 检查点无法重建这个等待器。


状态机要先定义所有迁移边；当前只有「running → 三终态」，用 `status` 字符串 + 白名单就够。加超时扫描时再考虑显式状态机。

### 2.6 取舍：进程内表 vs 数据库

进程内表简单，但重启丢；数据库表能查历史，但要处理「孤儿 running」。当前选进程内，孤儿检测列进完整化。

04.1 给每个请求分配独立编号。现在由 RunRegistry 统一分配，审批与取消共用这个编号。用户在取消接口收到成功响应时，本轮已有的待审和已批准单都已作废。

保留 04.2 的读取逻辑，给聊天入口注册 run，将工具结果和取消接到 03.4 的后台任务表。

`my-agent-flow/backend/app/gateway/routers/chat.py`

```diff
--- a/app/gateway/routers/chat.py
+++ b/app/gateway/routers/chat.py
@@ -12,17 +12,23 @@

 import logging

-from fastapi import APIRouter
+from fastapi import APIRouter, HTTPException
 from fastapi.responses import StreamingResponse
 from myagentflow.agents.lead_agent.graph import build_graph
 from myagentflow.models import factory
+from myagentflow.runtime.background_run_links import BackgroundRunLinks
 from myagentflow.runtime.streaming import stream_graph
+from myagentflow.sandbox.approvals import get_approval_store
+from myagentflow.session_execution.lifecycle import RunRegistry
+from myagentflow.tools.builtins.shell import stop_background_command
 from pydantic import BaseModel

 from app.gateway import approval_turns

 router = APIRouter()
 router.include_router(approval_turns.router)
+_RUNS = RunRegistry()
+_LINKS = BackgroundRunLinks()
 logger = logging.getLogger(__name__)


@@ -144,27 +150,66 @@
     executor = ToolExecutor(tools, [AuditMiddleware(), PolicyMiddleware(get_approval_store())])
     from myagentflow.agents.checkpointer import get_checkpointer

-    return build_graph(create_chat_model(), get_checkpointer(), tools=tools, tool_executor=executor)
+    return build_graph(create_chat_model(), get_checkpointer(), tools=tools, tool_executor=executor, on_tool_result=_LINKS.remember_tool_result)


 @router.post("/chat")
 async def chat(body: ChatIn) -> StreamingResponse:
-    from uuid import uuid4
-
     approval_turns.require_idle(body.thread_id)
     graph = create_chat_graph()
-    config = {"configurable": {"thread_id": body.thread_id, "approval_id": body.approval_id, "run_id": uuid4().hex}}
+    config = {"configurable": {"thread_id": body.thread_id, "approval_id": body.approval_id}}
     history = _history_from_table(body.thread_id)
     state = _initial_state(graph, config, body.thread_id, body.text, history)
+    try:
+        run = _RUNS.start(body.thread_id)
+    except RuntimeError as exc:
+        raise HTTPException(status_code=409, detail=str(exc)) from exc
+    config["configurable"]["run_id"] = run.run_id
     _safe_append(body.thread_id, "user", body.text)

     def on_final(text: str) -> None:
         _safe_append(body.thread_id, "assistant", text)
-
-    from myagentflow.sandbox.approvals import get_approval_store
-
-    run_id = config["configurable"]["run_id"]
+        _RUNS.finish(run.run_id, "finished")
+
+    def abort_run(status: str) -> None:
+        try:
+            get_approval_store().cancel_run(run.run_id)
+            _LINKS.cancel_run(run.run_id, stop_background_command)
+        finally:
+            _RUNS.finish(run.run_id, status)
+
+    def on_cancel() -> None:
+        if run.status == "running":
+            _RUNS.cancel(run.run_id)
+            abort_run("cancelled")
+
+    async def generate():
+        try:
+            async for part in stream_graph(
+                graph, state, config, on_final=on_final,
+                on_error=lambda _: abort_run("error"),
+                should_cancel=lambda: _RUNS.is_cancelled(run.run_id), on_cancel=on_cancel,
+            ):
+                yield part
+        finally:
+            if run.status == "running":
+                on_cancel()
+
     return approval_turns.start_turn(
-        body.thread_id, run_id, stream_graph(graph, state, config, on_final=on_final),
-        lambda: get_approval_store().cancel_run(run_id),
+        body.thread_id, run.run_id, generate(), on_cancel, lambda: _RUNS.is_cancelled(run.run_id)
     )
+
+
+class CancelIn(BaseModel):
+    thread_id: str
+
+
+@router.post("/chat/cancel")
+async def cancel_chat(body: CancelIn):
+    run = _RUNS.active_for_thread(body.thread_id)
+    if run is None or not _RUNS.cancel(run.run_id):
+        raise HTTPException(status_code=404, detail="没有可取消的运行")
+    get_approval_store().cancel_run(run.run_id)
+    _LINKS.cancel_run(run.run_id, stop_background_command)
+    await approval_turns.stop_waiting(body.thread_id, run.run_id)
+    return {"ok": True, "run_id": run.run_id}
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_one_active_run_per_thread` | 同线程第二次 start 拒绝，收尾后可再开 |
| 取消 | `test_cancel_wins_over_finish` | 取消后 finish 仍为 cancelled |
| 隔离 | `test_cancel_is_per_run` | 取消只影响目标 run |
| 幂等 | `test_cancel_unknown_and_done` | 不存在/已收尾返回 False，不抛 |

### 3.2 运行

在 `my-agent-flow/backend` 运行：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch02_02_lifecycle.py -q
```

预期 `10 passed`，涵盖注册表、并发取消、异常回收、损坏的工具调用以及耗尽工具预算后的下一轮。

### 3.3 完整测试文件（可直接保存后运行）

本块完整创建本章测试模块。pytest、消息类型和线程测试依赖集中在模块顶部；按是否已经收到 ToolMessage 决定何时模拟模型中断。保留 RuntimeError 才能实测流式错误及后台清理。

`my-agent-flow/backend/tests/chapters/test_ch02_02_lifecycle.py`

```python
"""一、文件说明
    02/02 run 生命周期：线程内单活、取消优先。

二、覆盖
    test_one_active_run_per_thread()  同线程第二次 start 抛 RuntimeError，finish 后可再开。
    test_cancel_wins_over_finish()    cancel 后即使再 finish，状态仍是 cancelled。
    test_cancel_is_per_run()          取消只影响目标 run，不误伤别的线程。
    test_cancel_unknown_and_done()    取消不存在/已收尾的 run 返回 False，不抛异常。

三、运行
    uv run pytest tests/chapters/test_ch02_02_lifecycle.py -q
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage


def test_one_active_run_per_thread():
    """同线程第二次 start 抛 RuntimeError，finish 后可再开。"""
    from myagentflow.session_execution.lifecycle import RunRegistry

    reg = RunRegistry()
    r1 = reg.start("t1")
    with pytest.raises(RuntimeError):
        reg.start("t1")
    reg.finish(r1.run_id)
    reg.start("t1")  # 收尾后可以再开

def test_cancel_wins_over_finish():
    """cancel 后即使再 finish，状态仍是 cancelled。"""
    from myagentflow.session_execution.lifecycle import RunRegistry

    reg = RunRegistry()
    r = reg.start("t2")
    assert reg.cancel(r.run_id) is True
    reg.finish(r.run_id, "finished")
    assert reg._runs[r.run_id].status == "cancelled"

def test_cancel_is_per_run():
    """取消只影响目标 run：另一个线程的 run 仍然能正常收尾。"""
    from myagentflow.session_execution.lifecycle import RunRegistry

    reg = RunRegistry()
    r1 = reg.start("t1")
    r2 = reg.start("t2")
    assert reg.cancel(r1.run_id) is True
    assert reg.is_cancelled(r1.run_id) is True
    assert reg.is_cancelled(r2.run_id) is False
    reg.finish(r2.run_id)
    assert reg._runs[r2.run_id].status == "finished"

def test_cancel_unknown_and_done():
    """取消不存在的 run 或已收尾的 run 都返回 False。"""
    from myagentflow.session_execution.lifecycle import RunRegistry

    reg = RunRegistry()
    assert reg.cancel("no-such-run") is False
    r = reg.start("t3")
    reg.finish(r.run_id)
    assert reg.cancel(r.run_id) is False





@pytest.fixture
def offline_chat(tmp_path, monkeypatch):
    from myagentflow.agents.checkpointer import reset_checkpointer
    from myagentflow.persistence import db

    from app.gateway.main import create_app
    from app.gateway.routers import chat

    for name, path in (("MYAF_DB_PATH", "messages.sqlite"), ("MYAF_WORKSPACE", "workspace"),
                       ("MYAF_DATA_DIR", "data"), ("MYAF_MEMORY_DB", "memory.sqlite")):
        monkeypatch.setenv(name, str(tmp_path / path))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    db.reset_db()
    reset_checkpointer()

    def connect(invoke):
        class Offline:
            def bind_tools(self, schemas):
                return self

            def invoke(self, messages):
                return invoke(messages)

        monkeypatch.setattr(chat, "create_chat_model", Offline)
        return TestClient(create_app())

    yield connect
    reset_checkpointer()
    db.reset_db()


def test_cancel_holds_thread_until_old_stream_exits(offline_chat):
    from myagentflow.sandbox.approvals import get_approval_store

    from app.gateway.routers import chat

    entered, release = threading.Event(), threading.Event()
    seen = []

    def model(messages):
        text = messages[-1].content
        seen.append((text, [m.content for m in messages]))
        if text == "等候":
            entered.set()
            assert release.wait(8)
        return AIMessage(content="回复" + text)

    with offline_chat(model) as client, ThreadPoolExecutor(max_workers=1) as pool:
        def post(thread_id, text):
            return client.post("/api/chat", json={"thread_id": thread_id, "text": text})

        pending = pool.submit(post, "busy", "等候")
        try:
            assert entered.wait(5)
            # 在活跃 run 下批准预览单；取消响应返回时，待执行的批准已经撤销。
            run = chat._RUNS.active_for_thread("busy")
            store = get_approval_store()
            ap = store.create(run.run_id, "preview", {})
            store.resolve(ap.id, "approved")
            assert client.post("/api/chat/cancel", json={"thread_id": "busy"}).status_code == 200
            assert store.get(ap.id).status == "cancelled"
            assert post("other", "平行").status_code == 200
            assert post("busy", "争用").status_code == 409
        finally:
            release.set()
        cancelled = pending.result(timeout=8).text
        assert "event: cancelled" in cancelled and "event: done" not in cancelled
        assert "event: done" in post("busy", "恢复").text
        history = client.get("/api/sessions/busy/messages").json()["messages"]
    assert [r["content"] for r in history] == ["等候", "恢复", "回复恢复"]
    assert dict(seen)["平行"] == ["平行"]
    assert "平行" not in dict(seen)["恢复"]


def test_model_error_reaps_its_background_process(offline_chat):
    from myagentflow.tools.builtins.shell import stop_background_command
    from myagentflow.tools.host_direct.background_bash import get_task

    started = []

    def model(messages):
        if not isinstance(messages[-1], ToolMessage):
            return AIMessage(content="", tool_calls=[{"name": "start_background_command",
                             "args": {"command": "exec sleep 20"}, "id": "local-wait"}])
        task_id = messages[-1].content.splitlines()[0].removeprefix("started: ")
        started.append(get_task(task_id))
        raise RuntimeError("模型暂时不可用")

    try:
        with offline_chat(model) as client:
            reply = client.post("/api/chat", json={"thread_id": "error-job", "text": "后台等待"})
            assert "event: error" in reply.text and "event: done" not in reply.text
            assert len(started) == 1 and started[0].status == "cancelled"
            assert started[0].proc.wait(timeout=2) != 0
            rows = client.get("/api/sessions/error-job/messages").json()["messages"]
            assert [row["role"] for row in rows] == ["user"]
    finally:
        for task in started:
            if task is not None and task.proc.poll() is None:
                stop_background_command(task.task_id)
                task.proc.wait(timeout=2)


def test_malformed_call_with_text_does_not_finish_chat(offline_chat):
    def model(messages):
        return AIMessage(content="暂不能交付", invalid_tool_calls=[
            {"name": "echo", "args": "{", "id": "malformed", "error": "参数不完整"}])

    with offline_chat(model) as client:
        reply = client.post("/api/chat", json={"thread_id": "invalid", "text": "执行"})
        assert "event: error" in reply.text and "event: done" not in reply.text
        rows = client.get("/api/sessions/invalid/messages").json()["messages"]
        assert [r["role"] for r in rows] == ["user"]


def test_tool_failure_and_budget_allow_next_turn(offline_chat):
    attempts = []

    def model(messages):
        if messages[-1].content == "下一轮":
            return AIMessage(content="可以继续")
        if isinstance(messages[-1], ToolMessage):
            assert messages[-1].content.startswith("ERROR:")
            attempts.append(messages[-1].tool_call_id)
        return AIMessage(content="仍需工具", tool_calls=[{"name": "unknown_local_tool",
                         "args": {}, "id": f"attempt-{len(attempts)}"}])

    with offline_chat(model) as client:
        def post(text):
            return client.post("/api/chat", json={"thread_id": "tool-budget", "text": text})
        exhausted = post("重试").text
        assert "event: error" in exhausted and "event: done" not in exhausted
        assert len(set(attempts)) == 4
        assert "event: done" in post("下一轮").text
        rows = client.get("/api/sessions/tool-budget/messages").json()["messages"]
        assert [row["content"] for row in rows] == ["重试", "下一轮", "可以继续"]




def test_model_protocol_after_exhausted_budget(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from myagentflow.agents.checkpointer import reset_checkpointer
    from myagentflow.persistence import db

    from app.gateway.main import create_app
    from app.gateway.routers import chat

    class Model:
        def bind_tools(self, tools):
            return self

        def invoke(self, messages):
            pending = set()
            for message in messages:
                if isinstance(message, ToolMessage):
                    pending.remove(message.tool_call_id)
                else:
                    assert not pending, "上轮缺少工具调用的结果"
                    if isinstance(message, AIMessage):
                        pending.update(c["id"] for c in message.tool_calls)
            if messages[-1].content == "恢复":
                return AIMessage(content="恢复成功")
            n = sum(isinstance(m, ToolMessage) for m in messages)
            return AIMessage(content="", tool_calls=[{"id": f"c{n}", "name": "echo", "args": {"text":"本地"}}])

    for key, name in (("MYAF_DB_PATH","chat.db"), ("MYAF_MEMORY_DB","memory.db"),
                      ("MYAF_CHECKPOINT_SQLITE_PATH","checkpoint.db"), ("MYAF_DATA_DIR","data")):
        monkeypatch.setenv(key, str(tmp_path/name))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "sqlite")
    monkeypatch.setattr(chat, "create_chat_model", Model)
    reset_checkpointer()
    db.reset_db()
    try:
        with TestClient(create_app()) as client:
            first = client.post("/api/chat", json={"thread_id":"budget-reopen", "text":"用工具"})
            assert "event: error" in first.text and "event: done" not in first.text
        reset_checkpointer()
        with TestClient(create_app()) as client:
            second = client.post("/api/chat", json={"thread_id":"budget-reopen", "text":"恢复"})
            assert "event: done" in second.text and "恢复成功" in second.text
            rows = client.get("/api/sessions/budget-reopen/messages").json()["messages"]
            assert [r["content"] for r in rows] == ["用工具", "恢复", "恢复成功"]
    finally:
        db.reset_db()
        reset_checkpointer()


def test_reopen_after_unparseable_call(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage
    from myagentflow.agents.checkpointer import reset_checkpointer
    from myagentflow.persistence import db

    from app.gateway.main import create_app
    from app.gateway.routers import chat

    class Model:
        def bind_tools(self, schemas):
            return self

        def invoke(self, messages):
            assert not any(getattr(m, "invalid_tool_calls", ()) for m in messages), "历史含坏参数"
            if messages[-1].content == "解析失败":
                return AIMessage(content="暂存文字", invalid_tool_calls=[
                    {"name": "echo", "args": "{", "id": "bad", "error": "参数不完整"}])
            return AIMessage(content="重新开始")

    for key, name in (("MYAF_DB_PATH","chat.db"), ("MYAF_MEMORY_DB","memory.db"),
                      ("MYAF_CHECKPOINT_SQLITE_PATH","checkpoint.db"), ("MYAF_DATA_DIR","data")):
        monkeypatch.setenv(key,str(tmp_path/name))
    monkeypatch.setenv("MYAF_CHECKPOINTER","sqlite")
    monkeypatch.setattr(chat, "create_chat_model", Model)
    reset_checkpointer()
    db.reset_db()
    try:
        with TestClient(create_app()) as client:
            first = client.post("/api/chat",json={"thread_id":"bad-history","text":"解析失败"})
        reset_checkpointer()
        with TestClient(create_app()) as client:
            second = client.post("/api/chat",json={"thread_id":"bad-history","text":"重开"})
            assert "event: done" in second.text and "重新开始" in second.text
            assert "event: error" in first.text and "event: done" not in first.text
            rows = client.get("/api/sessions/bad-history/messages").json()["messages"]
            assert [r["content"] for r in rows] == ["解析失败","重开","重新开始"]
    finally:
        db.reset_db()
        reset_checkpointer()
```

### 核对继续、冲突与取消

创建测试时，先准备仅记录 plan、mark、预览及 answer 的替身，再从首段 SSE 取单号。阻塞预览处理函数能让第二个继续请求在第一个仍在运行时到达。最后从真实消息表检查问题和回答的条数。

`my-agent-flow/backend/tests/chapters/test_http_approval_continue.py`

```python
# my-agent-flow/backend/tests/chapters/test_http_approval_continue.py
"""一、文件说明
    从本地 HTTP 聊天、决定、继续和取消入口驱动真实图与策略，仅替换模型和外部工具。
二、覆盖
    双工具批次、并发领取、错误身份/参数、拒绝、到期和取消，使用处理函数次数和实际消息表验收。
三、运行
    uv run pytest tests/chapters/test_http_approval_continue.py -q
"""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from myagentflow.agents.checkpointer import reset_checkpointer
from myagentflow.mcp import assembly
from myagentflow.models import factory
from myagentflow.persistence import db
from myagentflow.persistence.chat_message_repositories import list_messages
from myagentflow.sandbox import approvals
from myagentflow.tools.registry import ToolSpec

from app.gateway.main import create_app
from app.gateway.routers import chat

TOOL = "mcp__lesson__preview"


@pytest.fixture
def lab(tmp_path, monkeypatch, record_property):
    """每次建立独立的消息库、检查点、审批时钟和记录器。事件控制并发顺序。"""
    for name in ("MYAF_DB_PATH", "MYAF_MEMORY_DB", "MYAF_WORKSPACE", "MYAF_DATA_DIR"):
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    monkeypatch.setenv("MYAF_MCP_ALLOW", "")
    config = tmp_path / "config.yaml"
    config.write_text("models: [{name: stub, vendor: stub, use: 'myagentflow.models.providers.stub:StubChatModel', model: stub}]\nprimary_model: stub\n")
    monkeypatch.setenv("MYAGENTFLOW_CONFIG_PATH", str(config))
    clock = [100.0]
    monkeypatch.setattr(approvals, "_STORE", approvals.ApprovalStore(clock=lambda: clock[0]))
    counts = []
    entered, release = Event(), Event()
    release.set()

    class Model:
        """一次提出两个工具调用，读到原批次结果后直接作答。"""
        def bind_tools(self, schemas):
            return self

        def invoke(self, messages):
            if isinstance(messages[-1], ToolMessage):
                assert [m.tool_call_id for m in messages[-2:]] == ["first", "second"]
                counts.append("answer")
                return AIMessage(content="收到 " + messages[-1].content)
            counts.append("plan")
            return AIMessage(content="", tool_calls=[
                {"id": "first", "name": "lesson_mark", "args": {}},
                {"id": "second", "name": TOOL, "args": {"value": ["原稿"]}},
            ])

    def preview(value):
        """只有走到真实注册表的处理函数才加一；并发测试在这里暂时阻塞。"""
        counts.append(value)
        entered.set()
        assert release.wait(5)
        return value[0]

    def register(registry):
        """本地计数函数代替远端服务；审批策略、分发和消息归档仍走项目代码。"""
        registry.register(ToolSpec("lesson_mark", "标记", {}, lambda: counts.append("mark")))
        registry.register(ToolSpec(TOOL, "预览", {}, preview))

    monkeypatch.setattr(factory, "create_chat_model", Model)
    monkeypatch.setattr(assembly, "register_configured_mcp_tools", register)
    reset_checkpointer()
    db.reset_db()
    try:
        with TestClient(create_app()) as client:
            yield client, counts, clock, entered, release
    finally:
        record_property("handler_trace", json.dumps(counts, ensure_ascii=False))
        release.set()
        reset_checkpointer()
        db.reset_db()


def pause(client, thread="demo"):
    """从真实首段 SSE 取回服务端颁发的编号，尚无最终回答。"""
    response = client.post("/api/chat", json={"thread_id": thread, "text": "预览"})
    assert response.status_code == 200 and "event: approval_pending" in response.text, response.text
    assert "event: done" not in response.text
    frame = next(part for part in response.text.split("\n\n") if "event: approval_pending" in part)
    data = json.loads(next(line[6:] for line in frame.splitlines() if line.startswith("data: ")))
    run = chat._RUNS.active_for_thread(thread)
    assert data["run_id"] == run.run_id
    return run, {"thread_id": thread, "approval_id": data["approval_id"]}


def decide(client, ticket, decision="approved", **fields):
    """旧决定接口支持省略 run_id；传入时必须与单据一致。"""
    return client.post("/api/approvals/" + ticket["approval_id"], json={"decision": decision, **fields})


def resume(client, ticket, **fields):
    """继续入口接受严格的请求体。"""
    return client.post("/api/chat/continue", json={**ticket, **fields})


def test_resume_runs_original_batch_once(lab):
    """先到者进入处理函数，后到者在首个请求仍未返回时得到冲突。"""
    client, counts, _, entered, release = lab
    run, ticket = pause(client)
    assert counts == ["plan", "mark"]
    assert resume(client, ticket).status_code == 409
    assert decide(client, ticket).json()["status"] == "approved"
    release.clear()
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(resume, client, ticket)
        try:
            assert entered.wait(5)
            assert resume(client, ticket).status_code == 409
        finally:
            release.set()
        response = first.result(timeout=5)
    assert "event: done" in response.text
    assert resume(client, ticket).status_code == 409
    assert run.status == "finished" and chat._RUNS.active_for_thread("demo") is None
    assert counts == ["plan", "mark", ["原稿"], "answer"]
    assert [row["content"] for row in list_messages("demo")] == ["预览", "收到 原稿"]


@pytest.mark.parametrize("ending", ["rejected", "expired", "cancel_pending", "cancel_approved"])
def test_closed_approval_never_enters_handler(lab, ending):
    """拒绝、到点或撤销后处理次数为零，线程释放，消息表只有最初的问题。"""
    client, counts, clock, _, _ = lab
    run, ticket = pause(client)
    if ending in {"expired", "cancel_approved"}:
        assert decide(client, ticket).json()["status"] == "approved"
    if ending == "rejected":
        assert decide(client, ticket, "rejected").json()["status"] == "rejected"
    elif ending == "expired":
        clock[0] = approvals.get_approval_store().get(ticket["approval_id"]).deadline
    else:
        assert client.post("/api/chat/cancel", json={"thread_id": "demo"}).status_code == 200
    assert resume(client, ticket).status_code == 409
    assert counts == ["plan", "mark"]
    assert run.status == "cancelled" and chat._RUNS.active_for_thread("demo") is None
    assert [row["content"] for row in list_messages("demo")] == ["预览"]


def test_thread_run_and_args_cannot_replace_pause(lab):
    """两条真实运行交叉提交单号，原单仍可由原线程继续一次。"""
    client, counts, _, _, _ = lab
    first, ticket = pause(client, "one")
    other, second = pause(client, "two")
    assert decide(client, ticket, run_id=other.run_id).status_code == 409
    assert decide(client, ticket, run_id=first.run_id).status_code == 200
    assert resume(client, second, approval_id=ticket["approval_id"]).status_code == 409
    for extra in ({"args": {"value": ["改稿"]}}, {"tool": "lesson_mark"}, {"run_id": other.run_id}):
        assert resume(client, ticket, **extra).status_code == 422
    assert counts == ["plan", "mark", "plan", "mark"]
    assert "event: done" in resume(client, ticket).text
    assert decide(client, second, "rejected").status_code == 200
    assert counts == ["plan", "mark", "plan", "mark", ["原稿"], "answer"]


def test_idle_expiry_finishes_without_another_request(lab, monkeypatch):
    """无人点击继续时也释放占用；用可控时钟把截止边界安排在开始等待的一刻。"""
    client, counts, clock, _, _ = lab
    store = approvals.get_approval_store()
    ended = Event()
    states = []
    finish = chat._RUNS.finish

    def timeout(ticket):
        """用与建单相同的时钟触发定时器到点分支。"""
        clock[0] = store.get(ticket).deadline
        return 0

    def observe(run_id, status="finished"):
        """记录真实收尾调用，用事件等候，无需猜测后台图的调度时间。"""
        finish(run_id, status)
        states.append(status)
        ended.set()

    monkeypatch.setattr(store, "remaining", timeout)
    monkeypatch.setattr(chat._RUNS, "finish", observe)
    response = client.post("/api/chat", json={"thread_id": "idle-expiry", "text": "预览"})
    assert "event: approval_pending" in response.text
    assert ended.wait(5) and states == ["cancelled"]
    assert counts == ["plan", "mark"]
    assert [row["content"] for row in list_messages("idle-expiry")] == ["预览"]


def test_run_cancel_signal_prevents_approved_resume(lab):
    """在撤单前已经存在的运行取消信号也足以阻止继续。"""
    client, counts, _, _, _ = lab
    run, ticket = pause(client)
    assert decide(client, ticket).json()["status"] == "approved"
    assert chat._RUNS.cancel(run.run_id)
    assert resume(client, ticket).status_code == 409
    assert counts == ["plan", "mark"] and run.status == "cancelled"


def test_cancel_during_registration_revokes_late_ticket(lab, monkeypatch):
    """取消抵达建单之前，让已在工作线程中的策略返回，检验单号和工具次数。"""
    client, counts, _, _, _ = lab
    entered, release, created = Event(), Event(), Event()
    store = approvals.get_approval_store()
    register = store.pending_for

    def delayed(*args):
        """两个事件把取消请求精确安插在建单之前。"""
        entered.set()
        assert release.wait(5)
        ap = register(*args)
        created.set()
        return ap

    monkeypatch.setattr(store, "pending_for", delayed)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.post, "/api/chat", json={"thread_id": "early-cancel", "text": "预览"})
        try:
            assert entered.wait(5)
            run = chat._RUNS.active_for_thread("early-cancel")
            assert client.post("/api/chat/cancel", json={"thread_id": "early-cancel"}).status_code == 200
        finally:
            release.set()
        response = first.result(timeout=5)
    assert created.wait(5) and "event: approval_pending" not in response.text
    assert counts == ["plan", "mark"] and run.status == "cancelled"
    assert store.list_pending(run.run_id) == []
```

在 `my-agent-flow/backend` 执行。合法继续只有一个预览；拒绝、过期、两种取消各为零，换线程、附带替换参数及并发后到者被拒绝。

```bash
uv run pytest tests/chapters/test_http_approval_continue.py -q
```

### 让旧响应的发送与两次审批真正交错

在 03.7 的测试文件末尾追加两部分。先构造真实 ASGI HTTP 请求，把响应体的每次发送交给可暂停的回调。这一步可以准确区分“迭代器已经取帧”和“传输层已完成发送”。

`my-agent-flow/backend/tests/chapters/test_approval_backpressure.py`

```python


async def streaming_post(app, path, body, on_frame):
    """真实 ASGI 2.4 请求，直接控制传输层 send 何时接受每个响应体。"""
    raw = json.dumps(body).encode()
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1", "method": "POST", "scheme": "http", "path": path,
        "raw_path": path.encode(), "query_string": b"", "root_path": "",
        "headers": [(b"content-type", b"application/json")],
        "client": ("127.0.0.1", 0), "server": ("lesson", 80),
    }

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            assert message["status"] == 200
        elif message.get("body"):
            await on_frame(message["body"].decode())

    await app(scope, receive, send)
```

再追加流式模型和断言。模型先产生三个 token，只有第三个已被背压挡住才提出两个工具调用。第一个响应的审批帧仍在发送时，第二个响应开始；分别让旧响应正常结束和断开。三段的最后事件应为 approval_pending、approval_pending、done，两个工具参数各记录一次，消息库仅有原问题和最终回答。若结束旧段意外取消后段，核对发送失败时清理的是哪一段的所有者。

`my-agent-flow/backend/tests/chapters/test_approval_backpressure.py`

```python


@pytest.mark.asyncio
@pytest.mark.parametrize("old_disconnect", [False, True])
async def test_asgi_slow_send_two_approvals_and_archive(monkeypatch, tmp_path, old_disconnect):
    """阻塞旧响应的首 token 和审批帧；真实图在两次续办后只归档一问一答。"""
    from myagentflow.agents.checkpointer import reset_checkpointer
    from myagentflow.config.app_config import reset_app_config
    from myagentflow.mcp import assembly
    from myagentflow.models import factory
    from myagentflow.persistence import db
    from myagentflow.persistence.chat_message_repositories import list_messages
    from myagentflow.tools.registry import ToolSpec

    from app.gateway.main import create_app
    from app.gateway.routers import chat

    for name in ("MYAF_DB_PATH", "MYAF_MEMORY_DB", "MYAF_DATA_DIR", "MYAF_WORKSPACE"):
        monkeypatch.setenv(name, str(tmp_path / name))
    config = tmp_path / "offline.yaml"
    config.write_text("models: [{name: stub, vendor: stub, use: 'myagentflow.models.providers.stub:StubChatModel', model: stub}]\nprimary_model: stub\n")
    monkeypatch.setenv("MYAGENTFLOW_CONFIG_PATH", str(config))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    monkeypatch.setenv("MYAF_MCP_ALLOW", "")
    reset_app_config()
    reset_checkpointer()
    db.reset_db()
    plan_ready = Event()
    release_send, old_can_finish = asyncio.Event(), asyncio.Event()
    second_can_finish = asyncio.Event()
    boundaries = asyncio.Queue(maxsize=1)
    issued = asyncio.Event()
    calls = []
    by_segment = [[], [], []]
    tasks = []
    tool = "mcp__lesson__record"

    class Model(BaseChatModel):
        """只输出三段文本、两个工具请求与一个最终回答，不连接模型服务。"""
        @property
        def _llm_type(self):
            return "offline-stream"

        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, messages, **kwargs):
            raise AssertionError("验收必须经过流式模型回调")

        def _stream(self, messages, **kwargs):
            if isinstance(messages[-1], ToolMessage):
                assert [m.tool_call_id for m in messages[-2:]] == ["c1", "c2"]
                calls.append("answer")
                yield ChatGenerationChunk(message=AIMessageChunk(content="已记录"))
                return
            calls.append("plan")
            for word in ["甲", "乙", "丙"]:
                yield ChatGenerationChunk(message=AIMessageChunk(content=word))
            assert plan_ready.wait(5)
            chunks = [{"name": tool, "args": json.dumps({"n": n}), "id": f"c{n}", "index": n - 1}
                      for n in (1, 2)]
            yield ChatGenerationChunk(message=AIMessageChunk(content="", tool_call_chunks=chunks))

    def register(registry):
        """注册两个调用共同使用的无副作用处理函数，参数标记原来的批次位置。"""
        registry.register(ToolSpec(tool, "本地记录", {}, lambda n: calls.append(n) or n))

    async def observe_publish(self, frame):
        """只在第三个 token 确实等待普通名额时放行模型，后续审批不能抢先写。"""
        if '丙' in frame.text:
            assert self.credit.locked() and self.output.qsize() == 1
            plan_ready.set()
        if frame.approval_id:
            issued.set()
        await original_publish(self, frame)

    original_publish = gateway._Turn.publish
    monkeypatch.setattr(gateway._Turn, "publish", observe_publish)
    monkeypatch.setattr(factory, "create_chat_model", Model)
    monkeypatch.setattr(assembly, "register_configured_mcp_tools", register)
    monkeypatch.setattr(approvals, "_STORE", approvals.ApprovalStore())
    app = create_app()

    async def record(segment, frame):
        event = next(s[7:] for s in frame.splitlines() if s.startswith("event: "))
        data = json.loads(next(s[6:] for s in frame.splitlines() if s.startswith("data: ")))
        by_segment[segment].append((event, data))
        if data.get("text") == "甲":
            await release_send.wait()
        if event == "approval_pending":
            boundaries.put_nowait(data)
            if segment == 0:
                await old_can_finish.wait()
                if old_disconnect:
                    raise OSError("旧响应在交接后断开")
            else:
                await second_can_finish.wait()

    def start(segment, path, body):
        """每段发送独立阻塞；同一应用实例的其他请求仍然能进入。"""
        task = asyncio.create_task(streaming_post(app, path, body, lambda s: record(segment, s)))
        tasks.append(task)
        return task

    try:
        async with asyncio.timeout(10), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://lesson"
        ) as client:
            first = start(0, "/api/chat", {"thread_id": "asgi", "text": "记录"})
            await issued.wait()
            turn = gateway._active["asgi"]
            run = chat._RUNS.active_for_thread("asgi")
            assert calls == ["plan"] and turn.producer_blocked
            ticket = {"thread_id": "asgi", "approval_id": turn.waiting}
            decision = "/api/approvals/" + turn.waiting
            assert (await client.post(decision, json={"decision": "approved"})).status_code == 200
            assert (await client.post("/api/chat/continue", json=ticket)).status_code == 409
            release_send.set()
            assert (await boundaries.get())["approval_id"] == ticket["approval_id"]
            middle = start(1, "/api/chat/continue", ticket)
            second = await boundaries.get()
            assert calls == ["plan", 1] and second["approval_id"] != ticket["approval_id"]
            assert second["run_id"] == run.run_id
            old_can_finish.set()
            if old_disconnect:
                with pytest.raises(ClientDisconnect):
                    await first
            else:
                await first
            assert "asgi" in gateway._active
            assert (await client.post("/api/approvals/" + second["approval_id"], json={"decision": "approved"})).status_code == 200
            await start(2, "/api/chat/continue", {"thread_id": "asgi", "approval_id": second["approval_id"]})
            second_can_finish.set()
            await middle
        ordered = [data["seq"] for segment in by_segment for _, data in segment]
        assert ordered == list(range(1, len(ordered) + 1))
        assert [data["text"] for ev, data in by_segment[0] if ev == "token"] == ["甲", "乙", "丙"]
        assert [s[-1][0] for s in by_segment] == ["approval_pending", "approval_pending", "done"]
        assert calls == ["plan", 1, 2, "answer"] and run.status == "finished"
        assert [row["content"] for row in list_messages("asgi")] == ["记录", "已记录"]
        assert "asgi" not in gateway._active and turn.output.empty() and not turn.credit.locked()
        print(json.dumps({"旧段断连": old_disconnect, "各段事件": by_segment, "调用": calls,
                          "终态": run.status, "归档": [r["content"] for r in list_messages("asgi")]},
                         ensure_ascii=False))
    finally:
        plan_ready.set()
        release_send.set()
        old_can_finish.set()
        second_can_finish.set()
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        reset_app_config()
        reset_checkpointer()
        db.reset_db()
```

在 `my-agent-flow/backend` 运行，预期该文件共 7 项通过。这里通过实际聊天、审批、继续路由和 LangGraph 验证 ASGI 背压，模型和工具均使用本地替身。

```bash
uv run pytest tests/chapters/test_approval_backpressure.py -q
```

### 验证终止和并发继续

在 04.1 已建的同一测试文件末尾追加下面的用例。让测试时钟到达原单截止时刻；在并发场景用事件停在客户端入口，第二个继续请求此时应得到 409。

`my-agent-flow/backend/tests/chapters/test_http_mcp_origin.py`

```python


@pytest.mark.parametrize("prefix", [None, "catalog__"])
@pytest.mark.parametrize("ending", ["rejected", "expired", "cancelled"])
def test_closed_mount_never_calls_client(chat_lab, prefix, ending):
    http, pause, thread, peer, clock = chat_lab
    ticket = pause()
    if ending == "cancelled":
        assert http.post("/api/chat/cancel", json={"thread_id": thread}).status_code == 200
    else:
        decision = "rejected" if ending == "rejected" else "approved"
        assert http.post("/api/approvals/" + ticket.id, json={"decision": decision}).status_code == 200
        if ending == "expired":
            clock[0] = ticket.deadline
    resume = {"thread_id": thread, "approval_id": ticket.id}
    assert http.post("/api/chat/continue", json=resume).status_code == 409
    assert peer.calls == [] and [m["content"] for m in list_messages(thread)] == ["预览"]


def test_same_mount_accepts_only_original_continuation(chat_lab, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    http, pause, thread, peer, _clock = chat_lab
    ticket = pause()
    decision = "/api/approvals/" + ticket.id
    assert http.post(decision, json={"decision": "approved", "run_id": "other"}).status_code == 409
    assert http.post(decision, json={"decision": "approved", "run_id": ticket.run_id}).status_code == 200
    resume = {"thread_id": thread, "approval_id": ticket.id}
    assert http.post("/api/chat/continue", json={**resume, "args": {"page": 3}}).status_code == 422
    entered, release = Event(), Event()
    original = peer.call_tool

    def hold(name, args):
        entered.set()
        assert release.wait(5)
        return original(name, args)

    monkeypatch.setattr(peer, "call_tool", hold)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(http.post, "/api/chat/continue", json=resume)
        try:
            assert entered.wait(5)
            assert http.post("/api/chat/continue", json=resume).status_code == 409
        finally:
            release.set()
        assert "event: done" in first.result(timeout=5).text
    assert peer.calls == [("preview", {"page": 2})]
```

在 `my-agent-flow/backend` 运行，预期整份文件 9 项通过。拒绝、过期和取消均保持 0 次，并发批准继续只有 1 次。

```bash
uv run pytest tests/chapters/test_http_mcp_origin.py -q
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch02_02_lifecycle.py -q
```

### 4.1 验收

按§3.2命令运行；预期 `10 passed`。失败时检查终态白名单、取消幂等和 thread_id。

### 4.2 空目录验收命令

空目录仍沿用03篇阶段基线初始化的工程；按§3.2命令运行，不在 backend 子目录重复拼接 backend 路径。

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

1. **超时扫描**：定时把超过 N 分钟的 running 置 error/timeout，并发事件。
2. **run 持久化**：落表，支持「重启后查昨天那次为什么失败」。
3. **心跳**：长工具期间更新 `last_event_at`，超时判定才准。
4. **跨进程**：多 worker 下用数据库或 Redis 做单活锁。
5. **取消即断**：工具层支持取消信号，而不是等下一个图事件。
6. **事件回放**：按 `run_id` 存事件，支持断线重连 `Last-Event-ID`。

每项都要有独立测试；当前只完成最小状态机。

### 5.1 本章不做什么

- 不做超时扫描、不做 run 持久化、不做跨进程单活。
- 不做心跳与事件回放。
- 取消不能中断正在执行的同步工具。
- 不做 run 历史查询接口。

### 5.2 下一章依赖

04.4 的分享要把「某次 run 的对话」导出给别人；它只能读消息表与检查点，不能依赖 run 内存状态。

## 审计补充：过期流镜像清理 {#audit-stream-mirror}

上游 `app/gateway/run_status_reconcile.py::wait_and_reconcile_on_startup` 启动协调时调用 `sweep_expired_stream_mirrors_on_startup()`，将过期且空闲的流镜像交持久层清理，并返回分类统计 `dict[str,int]`。活动中的会话不是空闲清理目标；持久层异常需单独识别。仿写 `session_execution/lifecycle.py::RunRegistry` 管本地 run 状态，没有持久流镜像 sweep。用活动会话与过期空闲会话说明清理条件、计数及失败分支。本轮只核实源码符号，未运行清理用例。详见[覆盖矩阵 04.3](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。
