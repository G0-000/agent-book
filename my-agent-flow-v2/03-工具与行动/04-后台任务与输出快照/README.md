# 第 03.4 章　后台任务与输出快照

[章节目录](../README.md#章节) · [agent_learning · 后台状态与输出引用](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md)

**知识点**　任务 ID 回答「运行在哪」，输出引用回答「去哪读结果」。把长输出保存为可回读的产物，模型只需要有限摘要。

**动手观察**　读后台状态接口与长结果存储入口，画出启动、进度、完成三个事件。用测试输出里已存在的任务 ID 或快照验证你画的路径。

## 0. 前置与目录结构

**前置**：沿用03.3的workspace与同步命令边界；本章增加后台任务ID、状态和输出快照，不依赖长期记忆。

**本章结束后你能**：启动 `echo bg-done` → 读到 `bg-done` 且状态离开 running；启动 `sleep 30` → stop 后状态 `cancelled`。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── tools/
    │               └── builtins/
    │                   └── shell.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            ├── test_ch03_02_host_direct.py    ← 本章测试
            └── test_ch03_03_host_tools.py    ← 本章测试
```

> **复现状态**：本章完整闭环尚未在独立目录复现；本页仍有依赖或接线缺口，见[逐章复现缺口审计](../../00-%E6%80%BB%E8%A7%88/%E8%BF%87%E7%A8%8B%E8%AE%B0%E5%BD%95/%E9%80%90%E7%AB%A0%E5%A4%8D%E7%8E%B0%E7%BC%BA%E5%8F%A3%E5%AE%A1%E8%AE%A1-20261208.md)。本章后续测试命令引用仓库用例时，不代表正文代码已闭环。

## 1. 功能与知识点

### 功能

模型启动长命令后不能等它跑完；后台任务提供三件事：

1. **启动**：`Popen(shell=True, cwd=workspace, stdout=日志文件, start_new_session=True)`，立即返回 task id + 输出路径。
2. **读快照**：只读日志尾部 8KB，标 `truncated`，并顺手把已退出进程的 `running` 刷成 `completed/failed`。
3. **停止**：`proc.kill()` + 置 `cancelled`、`exit_code=-1`；已结束的任务再停是 no-op。

任务表是进程内 `dict`，`list_tasks(running_only, thread_id)` 供面板查询。

**与01.6取消的边界**：01.6在图事件边界检查run取消标志并发 `cancelled`；本章 `stop_task(task_id)` 终止后台子进程并把任务状态改为 `cancelled`。正文目前没有把一个run绑定到它启动的task_id，也没有把 `/api/chat/cancel` 接到 `stop_task`；不能把取消图流说成已停止后台进程。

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

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`g:routers/background_bash.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/background_bash.py) → [`h:tools/large_result_store.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/large_result_store.py) → [`h:tools/tool_output_truncation.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/tool_output_truncation.py)

先修知识与实验：[agent_learning · 后台状态与输出引用](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md) · [篇级代码](../../03-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8/README.md#章节)

**与 EvoFlow 的差异**：

EvoFlow 的后台任务还做：心跳、孤儿回收、按 thread 配额、输出增量游标、退出码事件推送。本章只做「启动 + 尾部快照 + 停止」。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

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

### 3.1 启动

my-agent-flow/backend/packages/harness/myagentflow/tools/builtins/shell.py
```python
out_path = (_cwd() / ".myaf" / "background" / f"{task_id}.log")
fh = out_path.open("wb")
proc = subprocess.Popen(command, shell=True, cwd=_cwd(), stdout=fh,
                        stderr=subprocess.STDOUT, start_new_session=True)
fh.close()
```

父进程立刻关掉句柄：文件已经在子进程里打开，父进程不需要一直持有。不关的话 Windows 上会锁文件、POSIX 上会泄漏 fd。

### 3.2 快照

my-agent-flow/backend/packages/harness/myagentflow/tools/host_direct/background_bash.py
```python
raw = task.output_path.read_bytes()
if len(raw) > BACKGROUND_BASH_OUTPUT_MAX_BYTES:
    truncated = True
    raw = raw[-BACKGROUND_BASH_OUTPUT_MAX_BYTES:]
```

读尾部而不是头部：后台任务的价值在「最新的报错」，头部往往是启动横幅。

### 3.3 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/tools/host_direct/background_bash.py` 创建或修改 `read_output_snapshot`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch03_02_host_direct.py tests/chapters/test_ch03_03_host_tools.py -q`，确认输出超过 8KB 只回尾部并标 truncated。

my-agent-flow/backend/packages/harness/myagentflow/tools/host_direct/background_bash.py

```python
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

### 3.4 失败点

- 输出路径所在目录不可写：`mkdir` 或 `open` 抛错，任务根本没起来。
- 进程启动即失败：日志里通常有 `command not found`，状态在下次读时变 `failed`。
- 任务表是进程内内存：服务重启后 `get_task` 找不到，日志文件还在但失去索引。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `tools/host_direct/background_bash.py` | 任务表、状态、快照 | `BackgroundBashTask`、`stop_task`、`read_output_snapshot` |
| 2 | `tools/builtins/shell.py` | 工具层启动/读取/停止 | `start_background_command`、`get_background_output` |
| 3 | `app/gateway/routers/chat.py` | 注册 shell 工具 | `register_shell(tools)` |
| 4 | `tests/chapters/test_ch03_02_host_direct.py` | 任务表行为 | 4 个用例 |
| 5 | `tests/chapters/test_ch03_03_host_tools.py` | 工具层生命周期 | 2 个后台用例 |

### 3.5 为什么状态要懒刷新

没有后台线程轮询：只有人读的时候才 `poll()`。省一个线程，代价是「不读就不知道已结束」。对 Agent 足够——它读输出时状态自然更新。

### 3.6 取舍：进程内表 vs 持久化

进程内表简单，重启丢失；持久化要处理「进程已死但状态是 running」的孤儿。本章先接受丢失，孤儿检测列进完整化。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_register_get_list` | 登记/取/过滤/摘要形状 |
| 正常 | `test_stop_task` | kill 后置 cancelled，重复 stop 幂等 |
| 边界 | `test_read_output_snapshot` | 超 8KB 只回尾部且标 truncated |
| 安全 | `test_bridge_token` | 未配 token 拒绝，配了常量时间比对 |
| 接线 | `test_background_lifecycle`（工具层） | 启动 → 读 → 状态离开 running |
| 接线 | `test_background_stop`（工具层） | 停止长任务 |

### 4.2 运行

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch03_02_host_direct.py tests/chapters/test_ch03_03_host_tools.py -q
```

历史测试结果（未由本轮复跑）：4 + 5 = 9 passed。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch03_02_host_direct.py`

```python
"""一、文件说明
    03/02 宿主侧：后台任务表（登记/停止/输出快照）与桥接 token 校验。

二、覆盖
    test_register_get_list()       任务登记、按 id 取、running_only 过滤、摘要形状。
    test_stop_task()               停止运行中的进程并置 cancelled，重复 stop 幂等。
    test_read_output_snapshot()    输出超过 8KB 只回尾部并标 truncated。
    test_bridge_token()            没配 token 一律拒绝；配了才按常量时间比对。

三、运行
    uv run pytest tests/chapters/test_ch03_02_host_direct.py -q
"""

from __future__ import annotations

import subprocess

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
```

`backend/tests/chapters/test_ch03_03_host_tools.py`

```python
"""第 03.3 / 03.4 章：宿主命令与文件工具的最小行为测试。

覆盖：
- run_command：同步执行、退出码、超时杀进程
- 文件工具：读写列目录都限定在 workspace 内，越界路径被拒
- 后台任务：启动 → 读输出 → 停止，工具层与任务表状态一致
"""

from __future__ import annotations

import json
import time

import pytest

@pytest.fixture(autouse=True)
def _workspace(monkeypatch, tmp_path):
    monkeypatch.setenv("MYAF_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.delenv("MYAF_BRIDGE_TOKEN", raising=False)

def test_run_command_returns_exit_code():
    from myagentflow.tools.builtins.shell import run_command

    out = run_command("echo hi")
    assert out.startswith("exit=0")
    assert "hi" in out

def test_run_command_timeout(monkeypatch):
    from myagentflow.tools.builtins.shell import run_command

    out = run_command("sleep 5", timeout=1)
    assert "timeout after 1s" in out

def test_file_tools_confine_to_workspace(tmp_path):
    from myagentflow.tools.builtins.workspace_files import (
        list_dir,
        read_file,
        write_file,
    )

    assert "written" in write_file("sub/a.txt", "line1\nline2\nline3")
    assert read_file("sub/a.txt", offset=1, limit=2) == "line2\nline3"
    assert "d sub" in list_dir(".")

    with pytest.raises(PermissionError):
        write_file("../escape.txt", "x")
    with pytest.raises(PermissionError):
        read_file("/etc/passwd")

def test_background_lifecycle():
    from myagentflow.tools.builtins.shell import (
        get_background_output,
        start_background_command,
    )

    started = start_background_command("echo bg-done")
    task_id = started.splitlines()[0].split(": ", 1)[1]

    # 等进程把输出写进文件，再读快照
    deadline = time.time() + 5
    snap: dict = {}
    while time.time() < deadline:
        snap = json.loads(get_background_output(task_id))
        if snap["status"] != "running":
            break
        time.sleep(0.05)

    assert "bg-done" in snap["output"]
    assert snap["status"] in {"completed", "resultPending"}

def test_background_stop():
    from myagentflow.tools.builtins.shell import (
        start_background_command,
        stop_background_command,
    )

    started = start_background_command("sleep 30")
    task_id = started.splitlines()[0].split(": ", 1)[1]

    stopped = stop_background_command(task_id)
    assert "cancelled" in stopped or "completed" in stopped
```

## 5. 验收

### 5.1 验收

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch03_03_host_tools.py -q
```

预期：`5 passed`。失败时先查：日志文件是否真的写进 `.myaf/background/`、`sleep` 是否被杀（`start_new_session` 后 `kill` 只杀直接子进程）、读取是否发生在进程退出前导致状态仍 running。

### 5.2 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch03_02_host_direct.py backend/tests/chapters/test_ch03_03_host_tools.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

1. **孤儿回收**：服务启动时扫描「状态 running 但 pid 不存在」的任务，置 `unknown`。
2. **启动事件**：任务一启动就发事件，前端不必轮询。
3. **增量读取**：按字节游标读新增内容，而不是每次重读尾部。
4. **配额**：每 thread 同时运行任务上限、单任务输出文件上限（滚动截断）。
5. **持久化**：任务表落 SQLite，重启后仍能查到输出路径与终态。
6. **环境隔离**：后台任务同样要 env 白名单（03.3 完整化项）。

每项都要有独立测试；当前只完成最小生命周期。

### 6.1 本章不做什么

- 不做孤儿回收、不做持久化任务表。
- 不做增量输出、不做输出滚动上限。
- 不做启动事件推送；只能轮询 `get_background_output`。
- 不做线程/进程配额。

### 6.2 下一章依赖

03.5 的 CUA 会话同样是「长生命周期对象」；它不能复用本任务表，因为它还需要保存「当前画面」和动作历史。
