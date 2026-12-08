# 第 03.4 章　后台任务与输出快照

[章节目录](../README.md#章节) · [agent_learning · 后台状态与输出引用](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md)

**知识点**　任务 ID 回答「运行在哪」，输出引用回答「去哪读结果」。把长输出保存为可回读的产物，模型只需要有限摘要。

**动手观察**　读后台状态接口与长结果存储入口，画出启动、进度、完成三个事件。用测试输出里已存在的任务 ID 或快照验证你画的路径。

## 0. 前置与目录结构

**前置**：沿用03.3宿主工具、01.5工具图及01.6事件流；本章接入后台任务，并将图运行取消映射到stop_task。持久化run状态由04.3完成。

**本章结束后你能**：启动 `echo bg-done` → 读到 `bg-done` 且状态离开 running；启动 `sleep 30` → stop 后状态 `cancelled`。

**本章目录结构**（相对练习根目录；“本章新建/修改”为本页步骤，“本章正文测试”为可保存测试，其余为前文依赖）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           ├── runtime/
    │           │   ├── background_run_links.py ← 本章新建/修改
    │           │   └── chat_run.py ← 本章新建/修改
    │           └── tools/
    │               ├── builtins/
    │               │   └── shell.py ← 本章新建/修改
    │               └── host_direct/
    │                   └── background_bash.py ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch03_02_host_direct.py ← 本章正文测试
```

> **复现状态**：本章正文测试已在独立练习目录复现；未闭合功能见逐章审计。

## 1. 功能与知识点

### 功能

模型启动长命令后不能等它跑完；后台任务提供三件事：

1. **启动**：`Popen(shell=True, cwd=workspace, stdout=日志文件, start_new_session=True)`，立即返回 task id + 输出路径。
2. **读快照**：只读日志尾部 8KB，标 `truncated`，并顺手把已退出进程的 `running` 刷成 `completed/failed`。
3. **停止**：`proc.kill()` + 置 `cancelled`、`exit_code=-1`；已结束的任务再停是 no-op。

任务表是进程内 `dict`，`list_tasks(running_only, thread_id)` 供面板查询。

**与01.6取消的连接**：工具返回 `started: <task_id>` 后，图的 `on_tool_result` 按 `run_id` 记录 task_id。01.6 的流在取消边界调用 `on_cancel`，本章回调取出该 run 的 task_id 并调用 `stop_background_command`，再由 `stream_graph` 发出 `cancelled`。这里验证图事件回调的最小接点；持久化 run 状态仍由04.3实现。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 输出不能全量回灌 | 只读尾部 `8192` 字节 | `test_read_output_snapshot` |
| 状态由轮询刷新 | 读输出时 `proc.poll()` 判结束 | `test_background_lifecycle` |
| 停止不动终态 | 只对 `running` 任务 `kill` | `test_stop_task` 再停不改退出码 |
| 输出落文件不落内存 | `stdout=fh`，进程退出后文件仍在 | 重启后仍可读文件 |
| 独立进程组 | `start_new_session=True` | 终端 Ctrl-C 不连带后台任务 |
| 面板要「可取消」标志 | `cancellable = status == running` | `task_to_summary` |

**最小验收**：启动 `echo bg-done` → 读到 `bg-done` 且状态离开 running；启动 `sleep 30` → stop 后状态 `cancelled`。

## 2. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[start_background_command] --> B[new_task_id]
    B --> C[Popen 输出到 .myaf/background/id.log]
    C --> D[register_task]
    D --> E[返回 task_id + 输出路径]
    E --> F[get_background_output]
    F --> G{proc.poll 有退出码?}
    G -- 有 --> H[mark completed/failed]
    G -- 无 --> I[保持 running]
    H --> J[read_output_snapshot 尾部 8KB]
    I --> J
    E --> K[stop_background_command]
    K --> L[kill + cancelled]
```

### 2.1 任务表、输出快照与停止

在03.3已经创建的目录中，将任务生命周期完整放入 `background_bash.py`。它保存 task_id、进程和日志路径；读取时只返回日志尾部，并刷新已结束进程的状态。

my-agent-flow/backend/packages/harness/myagentflow/tools/host_direct/background_bash.py
```python
"""一、文件说明
    后台命令任务表：登记、查询、停止、输出快照。
    为什么只做「内存表」：本章先把任务生命周期与 404/409 语义讲清；
    真正的进程启动在工具层，落库/跨进程查询属于后续 Gateway 章节。

二、目录结构
    packages/harness/myagentflow/tools/host_direct/
    ├── __init__.py
    ├── background_bash.py  ← 本文件：后台任务登记与查询
    ├── bridge_auth.py      桥接鉴权：浏览器桥 / CUA 桥共用的 token 校验
    └── workspace_path_guard.py  宿主路径守卫：解析 + 可切换策略

三、关键方法
    BackgroundBashTask      一次后台命令的事实：id、命令、输出文件、状态、进程。
    new_task_id()           生成 12 位十六进制任务 id。
    register_task()         登记任务；同 id 覆盖（重放/恢复时用）。
    get_task()              按 id 取任务；不存在返回 None。
    mark()                  改状态与退出码，只在首次结束时写 ended_at。
    stop_task()             杀进程并置 cancelled；不存在返回 None。
    list_tasks()            列任务，可按 running_only / thread_id 过滤。
    task_to_summary()       给状态面板的最小摘要。
    read_output_snapshot()  读输出文件尾部（最多 8192 字节），标是否截断。
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

# 输出只回灌尾部 8KB：后台任务可能跑几小时，全量塞回模型会撑爆上下文
BACKGROUND_BASH_OUTPUT_MAX_BYTES = 8192


@dataclass
class BackgroundBashTask:
    """一次后台命令的事实：id、命令、输出文件、状态、进程。"""
    task_id: str
    command: str
    description: str
    output_path: Path
    status: str = "running"          # running | completed | failed | stopped | cancelled
    exit_code: int | None = None
    error: str = ""
    proc: object | None = None
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    thread_id: str = ""


_LOCK = threading.Lock()
_TASKS: dict[str, BackgroundBashTask] = {}


def new_task_id() -> str:
    """生成 12 位十六进制任务 id。"""
    return uuid.uuid4().hex[:12]


def register_task(task: BackgroundBashTask) -> None:
    """登记任务；同 id 覆盖（重放/恢复时用）。"""
    with _LOCK:
        _TASKS[task.task_id] = task


def get_task(task_id: str) -> BackgroundBashTask | None:
    """按 id 取任务；不存在返回 None。"""
    with _LOCK:
        return _TASKS.get(task_id)


def mark(
    task: BackgroundBashTask,
    *,
    status: str,
    exit_code: int | None = None,
    error: str = "",
) -> None:
    """改状态与退出码，只在首次结束时写 ended_at。"""
    task.status = status
    task.exit_code = exit_code
    if error:
        task.error = error
    if status != "running" and task.ended_at is None:
        task.ended_at = time.time()


def stop_task(task_id: str) -> BackgroundBashTask | None:
    """杀进程并置 cancelled；不存在返回 None。

    只停止 running 的任务：已结束的任务再 stop 是 no-op，不该改掉真实退出码。
    """
    task = get_task(task_id)
    if task is None:
        return None
    proc = task.proc
    if proc is not None and task.status == "running":
        try:
            proc.kill()  # type: ignore[attr-defined]
        except Exception as exc:
            task.error = str(exc)
        mark(task, status="cancelled", exit_code=-1)
    return task


def list_tasks(*, running_only: bool = False, thread_id: str | None = None) -> list[BackgroundBashTask]:
    """列任务，可按 running_only / thread_id 过滤。"""
    with _LOCK:
        items = list(_TASKS.values())
    if thread_id:
        tid = thread_id.strip()
        items = [t for t in items if not t.thread_id or t.thread_id == tid]
    if running_only:
        items = [t for t in items if t.status == "running"]
    items.sort(key=lambda t: t.started_at)
    return items


def task_to_summary(task: BackgroundBashTask) -> dict:
    """给状态面板的最小摘要。"""
    return {
        "workId": task.task_id,
        "kind": "bash",
        "title": (task.description or task.command or task.task_id)[:200],
        "status": "running" if task.status == "running" else (
            "cancelled" if task.status in {"stopped", "cancelled"} else (
                "failed" if task.status == "failed" else "resultPending"
            )
        ),
        "startedAt": int(task.started_at * 1000),
        "endedAt": int(task.ended_at * 1000) if task.ended_at else None,
        "cancellable": bool(task.status == "running"),
        "command": task.command,
        "outputPath": str(task.output_path),
        "exitCode": task.exit_code,
    }


def read_output_snapshot(task: BackgroundBashTask) -> dict:
    """读输出文件尾部（最多 8192 字节），标是否截断。"""
    text = ""
    truncated = False
    try:
        raw = task.output_path.read_bytes() if task.output_path.is_file() else b""
        if len(raw) > BACKGROUND_BASH_OUTPUT_MAX_BYTES:
            truncated = True
            raw = raw[-BACKGROUND_BASH_OUTPUT_MAX_BYTES:]
        text = raw.decode("utf-8", errors="replace")
    except OSError as exc:
        return {"kind": "read_failed", "workId": task.task_id, "code": str(exc)}

    status_map = {
        "running": "running",
        "completed": "completed",
        "failed": "failed",
        "stopped": "cancelled",
        "cancelled": "cancelled",
    }
    return {
        "kind": "output",
        "workId": task.task_id,
        "status": status_map.get(task.status, "completed"),
        "output": text,
        "truncated": truncated,
        "outputPath": str(task.output_path),
    }
```

### 2.2 接到 shell 工具

将03.3的 `shell.py` 整个模块替换为下方版本；保留同步命令入口，并加入后台启动、读取和停止。启动时在 workspace 建日志文件并立即返回任务 id。

my-agent-flow/backend/packages/harness/myagentflow/tools/builtins/shell.py
```python
"""宿主命令工具：同步执行、后台启动、读输出、停止。"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from myagentflow.tools import large_result_store
from myagentflow.tools.host_direct import background_bash as bg
from myagentflow.tools.host_direct.workspace_path_guard import Policy, resolve
from myagentflow.tools.registry import ToolRegistry, ToolSpec
from myagentflow.tools.tool_output_truncation import formatted_truncate_tool_output

_DEFAULT_TIMEOUT = 10
_MAX_OUTPUT_TOKENS = 4000


def _cwd() -> Path:
    """命令工作目录：$MYAF_WORKSPACE（缺省 .myaf/workspace），并强制落在工作区内。"""
    root = Path(os.getenv("MYAF_WORKSPACE") or ".myaf/workspace").expanduser()
    root.mkdir(parents=True, exist_ok=True)
    return resolve(".", root, Policy.confine).path


def run_command(command: str, timeout: int = _DEFAULT_TIMEOUT) -> str:
    """在工作区同步执行命令；超时杀进程，输出截断后回灌。"""
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=_cwd(),
            capture_output=True,
            text=True,
            timeout=max(1, int(timeout)),   # 模型可能传 0/负数，兜到至少 1 秒
            check=False,                     # 非 0 退出码不算异常，照样回灌
        )
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or "") + (exc.stderr or "")
        return f"ERROR: timeout after {timeout}s\n{out}"[:20_000]   # 截断到 2 万字符，防止超时同时吐出巨量输出
    raw = f"exit={proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    shaped = formatted_truncate_tool_output(raw, _MAX_OUTPUT_TOKENS)   # 第一道：按 token 截断
    return large_result_store.maybe_persist(shaped, "run_command", "")  # 第二道：还太大就落盘


def start_background_command(command: str, description: str = "", thread_id: str = "") -> str:
    """启动后台命令，输出写文件；返回 task id 与输出路径。

    关键：输出重定向到文件而不是管道，这样主进程退出后子进程仍能继续写，
    也避免管道缓冲区写满导致子进程卡死。
    """
    task_id = bg.new_task_id()
    out_dir = _cwd() / ".myaf" / "background"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{task_id}.log"
    fh = out_path.open("wb")                     # 以二进制打开：stdout/stderr 都是字节流
    proc = subprocess.Popen(
        command,
        shell=True,
        cwd=_cwd(),
        stdout=fh,                               # 输出直接落文件
        stderr=subprocess.STDOUT,                # stderr 合并进同一文件，顺序不乱
        start_new_session=True,                  # 独立会话：父进程退出/收到信号不影响它
    )
    fh.close()                                   # 子进程已持有 fd，父进程这边要及时关
    task = bg.BackgroundBashTask(
        task_id=task_id,
        command=command,
        description=description,
        output_path=out_path,
        proc=proc,                               # 保留句柄，停止/查询状态要用
        thread_id=thread_id,
    )
    bg.register_task(task)
    return f"started: {task_id}\noutput: {out_path}"


def get_background_output(task_id: str) -> str:
    """读任务输出尾部；顺便用 poll() 刷新一次真实状态。"""
    task = bg.get_task(task_id)
    if task is None:
        raise KeyError(f"未知后台任务：{task_id}")
    if task.status == "running" and task.proc is not None:
        rc = task.proc.poll()      # None = 还在跑；非 None = 已退出并拿到退出码
        if rc is not None:
            bg.mark(task, status="completed" if rc == 0 else "failed", exit_code=rc)
    snap = bg.read_output_snapshot(task)
    return json.dumps(snap, ensure_ascii=False)   # 结构化成 JSON，前端与模型都好吃


def stop_background_command(task_id: str) -> str:
    """停止后台任务。未知 id 抛 KeyError（由上层决定回灌还是中断）。"""
    task = bg.stop_task(task_id)
    if task is None:
        raise KeyError(f"未知后台任务：{task_id}")
    return f"{task.task_id}: {task.status}"


def register_shell(registry: ToolRegistry) -> None:
    """注册 4 个命令工具：同步跑、后台起、读输出、停任务。"""
    registry.register(ToolSpec(
        name="run_command",
        description="在 workspace 同步执行 shell 命令；有超时，输出会截断/落盘。",
        input_schema={
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "timeout": {"type": "integer", "minimum": 1, "maximum": 120},
            },
            "required": ["command"],
        },
        fn=run_command,
    ))
    registry.register(ToolSpec(
        name="start_background_command",
        description="在 workspace 启动后台命令，立即返回 task id。",
        input_schema={
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "description": {"type": "string"},   # 给状态面板显示的人类可读标题
                "thread_id": {"type": "string"},     # 归属会话，便于按会话过滤任务
            },
            "required": ["command"],
        },
        fn=start_background_command,
    ))
    registry.register(ToolSpec(
        name="get_background_output",
        description="读取后台任务输出尾部，并刷新运行状态。",
        input_schema={
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
            "required": ["task_id"],
        },
        fn=get_background_output,
    ))
    registry.register(ToolSpec(
        name="stop_background_command",
        description="停止后台任务。",
        input_schema={
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
            "required": ["task_id"],
        },
        fn=stop_background_command,
    ))
```

### 2.3 把后台任务接到 run 取消

新建下方 `background_run_links.py`。图在工具成功返回后记录 task_id；流收到取消时只停止该 run 启动的任务。01.5 已给 `build_graph` 留出 `on_tool_result` 接口，01.6 已提供 `stream_graph` 的 `should_cancel` 与 `on_cancel`。

my-agent-flow/backend/packages/harness/myagentflow/runtime/background_run_links.py
```python
# 文件职责：background_run_links.py；本段实现“2.3 把后台任务接到 run 取消”涉及的输入、输出和边界处理。
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Callable


class BackgroundRunLinks:
    def __init__(self) -> None:
        self._tasks: dict[str, set[str]] = defaultdict(set)

    def remember_tool_result(self, name: str, args: dict, output: Any, config: dict) -> None:
        if name != "start_background_command":
            return
        run_id = str(((config or {}).get("configurable") or {}).get("run_id") or "")
        match = re.search(r"(?m)^started:\s*([a-zA-Z0-9_-]+)\s*$", str(output))
        if run_id and match:
            self._tasks[run_id].add(match.group(1))

    def task_ids(self, run_id: str) -> set[str]:
        return set(self._tasks.get(run_id, set()))

    def cancel_run(self, run_id: str, stop_task: Callable[[str], Any]) -> list[str]:
        task_ids = sorted(self._tasks.pop(run_id, set()))
        for task_id in task_ids:
            stop_task(task_id)
        return task_ids
```

建图时传 `on_tool_result=links.remember_tool_result`；流式执行时把 run id 固定在闭包中，并将取消回调接到 `stop_background_command`：

my-agent-flow/backend/packages/harness/myagentflow/runtime/chat_run.py
```python
# 文件职责：chat_run.py；显式接收01.5已教的模型和注册表，建立单次运行的图与取消接点。
from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from myagentflow.agents.lead_agent.graph import build_graph
from myagentflow.runtime.background_run_links import BackgroundRunLinks
from myagentflow.runtime.streaming import stream_graph
from myagentflow.tools.builtins.shell import stop_background_command


class ChatRun:
    """将模型、工具图和一次流式运行的取消边界接在一起。"""

    def __init__(self, model: Any, registry: Any) -> None:
        # model 与 registry 由01.1/03.1创建；这里不依赖全局变量。
        self.links = BackgroundRunLinks()
        self.graph = build_graph(
            model,
            tools=registry,
            on_tool_result=self.links.remember_tool_result,
        )

    async def stream(
        self,
        run_id: str,
        thread_id: str,
        inputs: dict[str, Any],
        config: dict[str, Any] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> AsyncIterator[str]:
        """保留调用方配置，并确保图回调和取消回调使用相同run/thread ID。"""
        run_config = dict(config or {})
        configurable = dict(run_config.get("configurable") or {})
        configurable.update(run_id=run_id, thread_id=thread_id)
        run_config["configurable"] = configurable

        async for event in stream_graph(
            self.graph,
            inputs,
            config=run_config,
            should_cancel=should_cancel,
            on_cancel=lambda: self.links.cancel_run(run_id, stop_background_command),
        ):
            yield event
```

取消接线的完整行为测试放在§3.3唯一可保存的测试文件中，避免先贴函数片段、后又重复贴整份文件。测试通过 `ChatRun` 走建图、工具结果回调和 `stream_graph` 取消边界。
### 2.4 本章实现步骤

按顺序保存 `background_bash.py`、替换 `shell.py`、创建 `background_run_links.py`，最后将回调接入建图和流式调用。再运行下方本章测试；03.3同步命令、文件测试已在前一章运行，不重复执行。

### 2.5 失败点

- 输出路径所在目录不可写：`mkdir` 或 `open` 抛错，任务根本没起来。
- 进程启动即失败：日志里通常有 `command not found`，状态在下次读时变 `failed`。
- 任务表是进程内内存：服务重启后 `get_task` 找不到，日志文件还在但失去索引。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `tools/host_direct/background_bash.py` | 任务表、状态、快照 | `BackgroundBashTask`、`stop_task`、`read_output_snapshot` |
| 2 | `tools/builtins/shell.py` | 工具层启动/读取/停止 | `start_background_command`、`get_background_output` |
| 3 | `tests/chapters/test_ch03_02_host_direct.py` | 任务表及工具层生命周期 | 6 个用例 |

### 2.6 为什么状态要懒刷新

没有后台线程轮询：只有人读的时候才 `poll()`。省一个线程，代价是「不读就不知道已结束」。对 Agent 足够——它读输出时状态自然更新。

### 2.7 取舍：进程内表 vs 持久化

进程内表简单，重启丢失；持久化要处理「进程已死但状态是 running」的孤儿。本章先接受丢失，孤儿检测列进完整化。

## 3. 内嵌测试

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_register_get_list` | 登记/取/过滤/摘要形状 |
| 正常 | `test_stop_task` | kill 后置 cancelled，重复 stop 幂等 |
| 边界 | `test_read_output_snapshot` | 超 8KB 只回尾部且标 truncated |
| 安全 | `test_bridge_token` | 未配 token 拒绝，配了常量时间比对 |
| 接线 | `test_background_lifecycle` | 启动 → 读 → 状态离开 running |
| 接线 | `test_background_stop` | 停止活动任务后状态为 cancelled |
| 集成 | `test_cancelled_graph_run_stops_its_background_task` | 图启动任务后，01.6取消回调确实调用 `stop_background_command` |

### 3.2 运行

从 `my-agent-flow` 项目根目录运行：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch03_02_host_direct.py -q
```

预期：`7 passed`，包括图事件流取消后停止对应后台任务。

### 3.3 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch03_02_host_direct.py`

```python
"""一、文件说明
    03/02 宿主侧：后台任务表（登记/停止/输出快照）与桥接 token 校验。

二、覆盖
    test_register_get_list()       任务登记、按 id 取、running_only 过滤、摘要形状。
    test_stop_task()               停止运行中的进程并置 cancelled，重复 stop 幂等。
    test_read_output_snapshot()    输出超过 8KB 只回尾部并标 truncated。
    test_bridge_token()            没配 token 一律拒绝；配了才按常量时间比对。
    test_background_lifecycle()   启动 → 读输出 → 终态。
    test_background_stop()        停止活动任务并回报 cancelled。
    test_cancelled_graph_run_stops_its_background_task() 取消图运行时杀掉本run后台进程。

三、运行
    uv run pytest tests/chapters/test_ch03_02_host_direct.py -q
"""

from __future__ import annotations

import asyncio
import subprocess
from langchain_core.messages import AIMessage, HumanMessage
from myagentflow.runtime.chat_run import ChatRun

def test_register_get_list(tmp_path):
    """任务登记、按 id 取、running_only 过滤、摘要形状。"""
    from myagentflow.tools.host_direct.background_bash import (
        BackgroundBashTask,
        get_task,
        list_tasks,
        mark,
        new_task_id,
        register_task,
        task_to_summary,
    )

    task = BackgroundBashTask(
        task_id=new_task_id(),
        command="sleep 1",
        description="demo",
        output_path=tmp_path / "out.log",
        thread_id="t1",
    )
    register_task(task)
    assert get_task(task.task_id) is task
    assert task in list_tasks(running_only=True)
    summary = task_to_summary(task)
    assert summary["status"] == "running" and summary["cancellable"] is True

    mark(task, status="completed", exit_code=0)
    assert list_tasks(running_only=True) == []
    assert task_to_summary(task)["status"] == "resultPending"

def test_stop_task(tmp_path):
    """停止运行中的进程并置 cancelled，重复 stop 幂等。"""
    from myagentflow.tools.host_direct.background_bash import (
        BackgroundBashTask,
        new_task_id,
        register_task,
        stop_task,
    )

    proc = subprocess.Popen(["sleep", "5"])
    task = BackgroundBashTask(
        task_id=new_task_id(),
        command="sleep 5",
        description="stop me",
        output_path=tmp_path / "out.log",
        proc=proc,
    )
    register_task(task)

    stopped = stop_task(task.task_id)
    assert stopped is not None
    assert stopped.status == "cancelled"
    proc.wait(timeout=5)
    assert proc.returncode is not None

    # 再停一次：已经是终态，不能再改退出码
    assert stop_task(task.task_id).exit_code == -1

def test_read_output_snapshot(tmp_path):
    """输出超过 8KB 只回尾部并标 truncated。"""
    from myagentflow.tools.host_direct.background_bash import (
        BACKGROUND_BASH_OUTPUT_MAX_BYTES,
        BackgroundBashTask,
        new_task_id,
        read_output_snapshot,
    )

    out = tmp_path / "out.log"
    payload = "a" * (BACKGROUND_BASH_OUTPUT_MAX_BYTES + 100)
    out.write_text(payload, encoding="utf-8")
    task = BackgroundBashTask(
        task_id=new_task_id(), command="echo", description="big", output_path=out
    )
    snap = read_output_snapshot(task)
    assert snap["truncated"] is True
    assert len(snap["output"]) == BACKGROUND_BASH_OUTPUT_MAX_BYTES
    assert snap["output"].endswith("a")

def test_bridge_token(monkeypatch):
    """没配 token 一律拒绝；配了才按常量时间比对。"""
    from myagentflow.tools.host_direct.bridge_auth import verify_bridge_token

    monkeypatch.delenv("MYAF_BRIDGE_TOKEN", raising=False)
    assert verify_bridge_token("anything") is False

    monkeypatch.setenv("MYAF_BRIDGE_TOKEN", "s3cret")
    assert verify_bridge_token("s3cret") is True
    assert verify_bridge_token("wrong") is False
    assert verify_bridge_token(None) is False

def test_background_lifecycle(monkeypatch, tmp_path):
    import json
    import time
    from myagentflow.tools.builtins.shell import start_background_command, get_background_output

    monkeypatch.setenv("MYAF_WORKSPACE", str(tmp_path / "workspace"))
    started = start_background_command("echo bg-done")
    task_id = started.splitlines()[0].split(": ", 1)[1]
    deadline = time.time() + 5
    while time.time() < deadline:
        snap = json.loads(get_background_output(task_id))
        if snap["status"] != "running":
            break
        time.sleep(0.05)
    assert "bg-done" in snap["output"]
    assert snap["status"] in {"completed", "failed"}

def test_background_stop(monkeypatch, tmp_path):
    from myagentflow.tools.builtins.shell import start_background_command, stop_background_command
    from myagentflow.tools.host_direct.background_bash import get_task

    monkeypatch.setenv("MYAF_WORKSPACE", str(tmp_path / "workspace"))
    started = start_background_command("exec sleep 30")
    task_id = started.splitlines()[0].split(": ", 1)[1]
    stopped = stop_background_command(task_id)
    assert stopped.endswith("cancelled")
    assert get_task(task_id).status == "cancelled"

def test_cancelled_graph_run_stops_its_background_task(tmp_path):
    """经 ChatRun 真实图与01.6流取消边界，停止本run登记的后台进程。"""
    from myagentflow.tools.host_direct.background_bash import (
        BackgroundBashTask, get_task, register_task,
    )
    task_id = "task-cancel-03-4"
    class FakeProcess:
        def __init__(self): self.killed = False
        def kill(self): self.killed = True
    proc = FakeProcess()
    register_task(BackgroundBashTask(task_id=task_id, command="sleep 30",
        description="fake", output_path=tmp_path / "fake.log", proc=proc))
    class Model:
        def bind_tools(self, schemas): return self
        def invoke(self, messages):
            if any(getattr(m, "type", "") == "tool" for m in messages):
                return AIMessage(content="完成")
            return AIMessage(content="", tool_calls=[{"name": "start_background_command",
                "args": {"command": "sleep 30"}, "id": "call-bg"}])
    class Tools:
        def schemas(self): return [{"name": "start_background_command"}]
        def call(self, name, args): return f"started: {task_id}\noutput: {tmp_path / 'fake.log'}"
    run = ChatRun(Model(), Tools())
    async def collect():
        frames = []
        async for frame in run.stream("r1", "t1", {"messages": [HumanMessage(content="start")]},
                should_cancel=lambda: bool(run.links.task_ids("r1"))):
            frames.append(frame)
        return frames
    frames = asyncio.run(collect())
    assert proc.killed is True
    assert get_task(task_id).status == "cancelled"
    assert any("event: cancelled" in frame for frame in frames)


```


## 4. 验收

从统一练习根目录运行 §3.2 命令，预期 7 passed；确认启动、快照读取、停止与图取消接线按测试断言结束。

## 5. 完整化与边界

1. **孤儿回收**：服务启动时扫描「状态 running 但 pid 不存在」的任务，置 `unknown`。
2. **启动事件**：任务一启动就发事件，前端不必轮询。
3. **增量读取**：按字节游标读新增内容，而不是每次重读尾部。
4. **配额**：每 thread 同时运行任务上限、单任务输出文件上限（滚动截断）。
5. **持久化**：任务表落 SQLite，重启后仍能查到输出路径与终态。
6. **环境隔离**：后台任务同样要 env 白名单（03.3 完整化项）。

每项都要有独立测试；当前只完成最小生命周期。

### 5.1 本章不做什么

- 不做孤儿回收、不做持久化任务表。
- 不做增量输出、不做输出滚动上限。
- 不做启动事件推送；只能轮询 `get_background_output`。
- 不做线程/进程配额。

### 5.2 下一章依赖

03.5 的 CUA 会话同样是「长生命周期对象」；它不能复用本任务表，因为它还需要保存「当前画面」和动作历史。
