# 第 04.3 章　运行生命周期与事件

[章节目录](../README.md#章节) · [agent_learning · 状态机和事件序号](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/05_observability.md)

**知识点**　run_id 标识一次执行，序号标识执行中的位置。客户端重连时可以请求某个序号之后的内容。

**动手观察**　跑 04 篇并将 after 改为 2，验证结果为空。再从原仓追停止请求如何把运行状态过渡到结束。

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线的事件流与04.2 checkpoint；本章为thread/run建立生命周期状态和取消边界。

**本章结束后你能**：同 thread 第二次 start 抛错，finish 后可再开；cancel 后 finish 仍是 cancelled；取消别的 thread 的 run 不受影响。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/session_execution/` 中的 `lifecycle.py`。
- `app/gateway/routers/` 中的 `chat.py`。
- `tests/chapters/` 中的 `test_ch02_02_lifecycle.py`。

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
            rec.cancelled.set()
            rec.status = "cancelled"
            rec.ended_at = time.time()
            return True

    def finish(self, run_id: str, status: str = "finished") -> None:
        """白名单外拒绝；已取消记录保持 cancelled，其他终态只写一次。"""
        if status not in ALLOWED_END:
            raise ValueError(f"非法终态：{status}")
        with self._lock:
            rec = self._runs.get(run_id)
            if rec is None or rec.status != "running":
                return
            if rec.cancelled.is_set() and status == "finished":
                status = "cancelled"
            rec.status = status
            rec.ended_at = time.time()
```

单活由 `start()` 在锁内检查并登记；取消只处理仍在运行的记录，终态不会被第二次写入。`is_cancelled()` 可直接交给03篇阶段基线 `stream_graph(should_cancel=...)`，`cancel()` 则作为 `/api/chat/cancel` 的最小状态接点。

取消标记一旦置上就不可逆；即使模型正常答完，也只能记为 `cancelled`。本节注册表提供的是进程内状态；HTTP 路由与数据库持久化还需在聊天 Gateway 中接入，本页测试只验证生命周期模块本身。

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
| 5 | `backend/tests/chapters/test_ch02_02_lifecycle.py` | 四种状态行为 | 4 个用例 |

### 2.5 为什么不用「一个全局 run 状态机」

状态机要先定义所有迁移边；当前只有「running → 三终态」，用 `status` 字符串 + 白名单就够。加超时扫描时再考虑显式状态机。

### 2.6 取舍：进程内表 vs 数据库

进程内表简单，但重启丢；数据库表能查历史，但要处理「孤儿 running」。当前选进程内，孤儿检测列进完整化。

保留 04.2 的读取逻辑，给聊天入口注册 run，将工具结果和取消接到 03.4 的后台任务表。

`my-agent-flow/backend/app/gateway/routers/chat.py`

```diff
--- a/app/gateway/routers/chat.py
+++ b/app/gateway/routers/chat.py
@@ -3,7 +3,10 @@

 import logging

-from fastapi import APIRouter
+from fastapi import APIRouter, HTTPException
+from myagentflow.session_execution.lifecycle import RunRegistry
+from myagentflow.runtime.background_run_links import BackgroundRunLinks
+from myagentflow.tools.builtins.shell import stop_background_command
 from fastapi.responses import StreamingResponse
 from pydantic import BaseModel
 from myagentflow.agents.lead_agent.graph import build_graph
@@ -11,6 +14,8 @@
 from myagentflow.runtime.streaming import stream_graph

 router = APIRouter()
+_RUNS = RunRegistry()
+_LINKS = BackgroundRunLinks()
 logger = logging.getLogger(__name__)


@@ -132,7 +137,7 @@
     executor = ToolExecutor(tools, [AuditMiddleware(), PolicyMiddleware(get_approval_store())])
     from myagentflow.agents.checkpointer import get_checkpointer

-    return build_graph(create_chat_model(), get_checkpointer(), tools=tools, tool_executor=executor)
+    return build_graph(create_chat_model(), get_checkpointer(), tools=tools, tool_executor=executor, on_tool_result=_LINKS.remember_tool_result)


 @router.post("/chat")
@@ -141,12 +146,44 @@
     config = {"configurable": {"thread_id": body.thread_id, "approval_id": body.approval_id}}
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
+        _RUNS.finish(run.run_id, "finished")

-    return StreamingResponse(
-        stream_graph(graph, state, config, on_final=on_final),
-        media_type="text/event-stream",
-    )
+    def on_cancel() -> None:
+        _LINKS.cancel_run(run.run_id, stop_background_command)
+        _RUNS.finish(run.run_id, "cancelled")
+
+    async def generate():
+        try:
+            async for part in stream_graph(
+                graph, state, config, on_final=on_final,
+                on_error=lambda _: _RUNS.finish(run.run_id, "error"),
+                should_cancel=lambda: _RUNS.is_cancelled(run.run_id), on_cancel=on_cancel,
+            ):
+                yield part
+        finally:
+            if run.status == "running":
+                on_cancel()
+
+    return StreamingResponse(generate(), media_type="text/event-stream")
+
+
+class CancelIn(BaseModel):
+    thread_id: str
+
+
+@router.post("/chat/cancel")
+def cancel_chat(body: CancelIn):
+    run = _RUNS.active_for_thread(body.thread_id)
+    if run is None or not _RUNS.cancel(run.run_id):
+        raise HTTPException(status_code=404, detail="没有可取消的运行")
+    _LINKS.cancel_run(run.run_id, stop_background_command)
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

历史测试结果（未由本轮复跑）：`4 passed`。

### 3.3 完整测试文件（可直接保存后运行）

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

import pytest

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
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch02_02_lifecycle.py -q
```

### 4.1 验收

按§3.2命令运行；预期 `4 passed`。失败时检查终态白名单、取消幂等和 thread_id。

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
