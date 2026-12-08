# 第 03.3 章　宿主边界与直接执行

[章节目录](../README.md#章节) · [agent_learning · 工作区和动作权限](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/03_permission_sandbox.md)

**知识点**　工作区是资源作用域，工具开关是动作权限。文件解析后的真实位置与请求文本是两个检查对象。

**动手观察**　在 03 篇把 allowlist 保持为 release，再尝试读取 draft；记录拒绝与文件缺失两种回执和审计状态。

## 0. 前置与目录结构

**前置**：沿用01.1的工程与01.5的工具图；03.1提供 `ToolRegistry`，03.2提供可选 `ToolExecutor`。本章新增workspace路径守卫与同步宿主工具。

**本章结束后你能**：workspace 内写/读/列正常；`../escape.txt` 与 `/etc/passwd` 被拒；`sleep 5` 在 1 秒超时；桥接未配 token 时校验恒为 False。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── tools/
    │               └── host_direct/
    │                   └── workspace_path_guard.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            ├── test_ch03_01_guard.py    ← 本章测试
            └── test_ch03_03_host_tools.py    ← 本章测试
```

> **复现状态**：本章完整闭环尚未在独立目录复现；本页仍有依赖或接线缺口，见[逐章复现缺口审计](../../00-%E6%80%BB%E8%A7%88/%E8%BF%87%E7%A8%8B%E8%AE%B0%E5%BD%95/%E9%80%90%E7%AB%A0%E5%A4%8D%E7%8E%B0%E7%BC%BA%E5%8F%A3%E5%AE%A1%E8%AE%A1-20261208.md)。本章后续测试命令引用仓库用例时，不代表正文代码已闭环。

## 1. 功能与知识点

### 功能

模型要能「真的动手」，就必须先有边界：

1. **路径守卫**：所有文件与命令的 cwd 都限定在 `MYAF_WORKSPACE`（默认 `.myaf/workspace`）。
2. **折平再比较**：`realpath` 先把 `..`、软链、重复分隔符折平，再判是否在区内。
3. **桥接鉴权**：CUA/宿主桥用 `MYAF_BRIDGE_TOKEN`，没配就一律拒绝，比较用 `hmac.compare_digest`。
4. **同步执行**：`run_command` 用 `subprocess.run(shell=True, cwd=workspace, timeout=10)`，超时杀进程。
5. **输出整形**：结果拼成 `exit/stdout/stderr`，超 4000 token 截断，特别大再落盘给引用。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 相对路径以 workspace 为基准 | `root / candidate`，不看进程 cwd | `test_relative_path_uses_workspace` |
| 软链逃逸要真解析 | `os.path.realpath` 后再比前缀 | `test_symlink_escape` |
| 越界必须拒绝 | `PermissionError("路径越出 workspace")` | 写 `../escape.txt` 报错 |
| 没配 token 不放行 | 空 `expected` 直接 `False` | `test_bridge_token` |
| 常量时间比较 | `hmac.compare_digest` | 不用 `==` |
| 超时是硬边界 | `timeout=max(1, int(timeout))` | `sleep 5` + `timeout=1` 返回 `timeout after 1s` |

**最小验收**：workspace 内写/读/列正常；`../escape.txt` 与 `/etc/passwd` 被拒；`sleep 5` 在 1 秒超时；桥接未配 token 时校验恒为 False。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:sandbox/tools.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/sandbox/tools.py) → [`h:sandbox/security.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/sandbox/security.py) → [`h:tools/arg_coerce.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/arg_coerce.py)

先修知识与实验：[agent_learning · 工作区和动作权限](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/03_permission_sandbox.md) · [篇级代码](../../03-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8/README.md#章节)

**与 EvoFlow 的差异**：

EvoFlow 的宿主层还做：cwd/env 白名单、命令超时分级、输出脱敏、跨平台命令映射。本章只做「confine + 超时 + 截断/落盘」。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[模型 tool_call] --> B[ToolExecutor]
    B --> C{工具类型}
    C -- run_command --> D[run_command]
    D --> E[resolve cwd workspace confine]
    E --> F[subprocess.run timeout]
    F --> G[truncate + maybe_persist]
    C -- read/write/list --> H[_safe path]
    H --> I{inside?}
    I -- 否 --> J[PermissionError]
    I -- 是 --> K[文件操作]
```

### 3.1 路径解析

my-agent-flow/backend/packages/harness/myagentflow/tools/host_direct/workspace_path_guard.py
```python
root = Path(os.path.realpath(str(workspace)))
candidate = Path(os.path.expanduser(path))
if not candidate.is_absolute():
    candidate = root / candidate
target = Path(os.path.realpath(str(candidate)))
inside = target == root or root in target.parents
```

只用字符串 `startswith` 判前缀会放过 `/ws2` 这种「前缀相同但不在区内」的路径，也会被软链绕过。`realpath` + `parents` 是更稳的判定。

### 3.2 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/tools/host_direct/workspace_path_guard.py` 创建或修改 `resolve`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch03_01_guard.py tests/chapters/test_ch03_03_host_tools.py -q`，确认相对路径拼到 workspace，不受进程 cwd 影响。

my-agent-flow/backend/packages/harness/myagentflow/tools/host_direct/workspace_path_guard.py

```python
def resolve(path: str, workspace: str | Path, policy: Policy = Policy.disabled) -> Resolution:
    """相对路径先拼 workspace，再 realpath 折平 .. 与软链，按策略给出结论。

    相对路径必须以 workspace 为基准：否则进程 cwd 不同，同一输入会落到不同文件，
    confine 的判断也跟着漂移。
    """
    root = Path(os.path.realpath(str(workspace)))
    candidate = Path(os.path.expanduser(path))
    if not candidate.is_absolute():
        candidate = root / candidate
    # realpath 先把 `..`、软链、重复分隔符全部折平，再做前缀比较
    target = Path(os.path.realpath(str(candidate)))
    inside = target == root or root in target.parents
    if policy is Policy.disabled:
        return Resolution(target, inside, "allowed")
    return Resolution(target, inside, "resolved" if inside else "escaped")
```

### 3.3 同步执行

my-agent-flow/backend/packages/harness/myagentflow/tools/builtins/shell.py
```python
proc = subprocess.run(command, shell=True, cwd=_cwd(), capture_output=True,
                      text=True, timeout=max(1, int(timeout)), check=False)
raw = f"exit={proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
shaped = formatted_truncate_tool_output(raw, _MAX_OUTPUT_TOKENS)
return large_result_store.maybe_persist(shaped, "run_command", "")
```

`check=False`：退出码交给模型判断，不把非零退出当异常。很多命令用退出码表达「没找到匹配」，这不等于工具坏了。

### 3.4 失败点

- `shell=True`：命令字符串里的 `|`、`&&`、重定向都生效；安全靠策略层（03.7）而非解析。
- 超时只杀 `subprocess.run` 的子进程，它自己再 fork 的孙进程可能残留（后台任务见 03.4）。
- workspace 不存在：`mkdir(parents=True, exist_ok=True)` 自动建。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `tools/host_direct/workspace_path_guard.py` | 路径解析与策略 | `Policy`、`Resolution`、`resolve` |
| 2 | `tools/host_direct/bridge_auth.py` | 桥接 token | `verify_bridge_token` |
| 3 | `tools/builtins/shell.py` | 同步命令 | `run_command` |
| 4 | `tools/builtins/workspace_files.py` | 读/写/列目录 | `read_file`、`write_file`、`list_dir` |
| 5 | `tests/chapters/test_ch03_01_guard.py` | 守卫四类 | 4 个用例 |
| 6 | `tests/chapters/test_ch03_03_host_tools.py` | 命令与文件 | 5 个用例 |

### 3.5 为什么 `confine` 不是默认

`Policy.disabled` 是默认：老代码/测试调 `resolve()` 时不期望被限制。只有工具入口显式传 `confine`。默认值保守会让隐式调用悄悄越界，这里选择「默认不管、入口必管」。

### 3.6 取舍：shell 字符串 vs argv 列表

- 字符串 + `shell=True`：管道、重定向、环境变量都能用，贴近「给 Agent 一台终端」。
- argv 列表：不能被注入 `; rm -rf`，但丢掉了 shell 能力。

当前选字符串，安全靠「策略 + 审批」，不是靠禁止 shell 语法。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_confine_policy` | 区内 resolved，`..` 越界 escaped |
| 边界 | `test_relative_path_uses_workspace` | 相对路径按 workspace 拼，不看 cwd |
| 安全 | `test_symlink_escape` | 软链指向区外判 escaped |
| 兼容 | `test_disabled_follows_evoflow` | disabled 不限制绝对路径 |
| 正常 | `test_run_command_returns_exit_code` | `echo hi` 返回 `exit=0` |
| 边界 | `test_run_command_timeout` | 超时返回 `timeout after 1s` |
| 安全 | `test_file_tools_confine_to_workspace` | `../` 与 `/etc/passwd` 被拒 |
| 正常 | `test_background_lifecycle` | 后台启停与快照（03.4 共用） |

### 4.2 运行

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch03_01_guard.py tests/chapters/test_ch03_03_host_tools.py -q
```

历史测试结果（未由本轮复跑）：4 + 5 = 9 passed。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch03_01_guard.py`

```python
"""一、文件说明
    03/01 路径守卫：相对路径解析、confine 越界判定、软链逃逸、disabled 放行。

二、覆盖
    test_confine_policy()           confine 下区内文件 resolved，`..` 越界判 escaped。
    test_relative_path_uses_workspace() 相对路径拼到 workspace，不受进程 cwd 影响。
    test_symlink_escape()           软链指向区外时必须判 escaped。
    test_disabled_follows_evoflow()  disabled 不限制路径，绝对路径照常放行。

三、运行
    uv run pytest tests/chapters/test_ch03_01_guard.py -q
"""

from __future__ import annotations

def test_confine_policy(tmp_path):
    """confine 下区内文件 resolved，`..` 越界判 escaped。"""
    from myagentflow.tools.host_direct.workspace_path_guard import Policy, resolve

    ws = tmp_path / "ws"
    ws.mkdir()
    inside = resolve(str(ws / "a.txt"), ws, Policy.confine)
    assert inside.decision == "resolved" and inside.inside

    outside = resolve(str(ws / ".." / "x.txt"), ws, Policy.confine)
    assert outside.decision == "escaped"

def test_relative_path_uses_workspace(tmp_path):
    """相对路径拼到 workspace，不受进程 cwd 影响。"""
    from myagentflow.tools.host_direct.workspace_path_guard import Policy, resolve

    ws = tmp_path / "ws"
    (ws / "sub").mkdir(parents=True)
    result = resolve("sub/a.txt", ws, Policy.confine)
    assert result.inside is True
    assert result.path == (ws / "sub" / "a.txt").resolve()

def test_symlink_escape(tmp_path):
    """软链指向区外时必须判 escaped：只查字符串前缀拦不住。"""
    from myagentflow.tools.host_direct.workspace_path_guard import Policy, resolve

    ws = tmp_path / "ws"
    outside = tmp_path / "outside"
    ws.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("x", encoding="utf-8")
    (ws / "link").symlink_to(outside)

    result = resolve("link/secret.txt", ws, Policy.confine)
    assert result.inside is False
    assert result.decision == "escaped"

def test_disabled_follows_evoflow(tmp_path):
    """disabled 不限制路径，绝对路径照常放行。"""
    from myagentflow.tools.host_direct.workspace_path_guard import Policy, resolve

    assert resolve("/etc/passwd", tmp_path, Policy.disabled).decision == "allowed"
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

预期：`5 passed`。失败时先查：`MYAF_WORKSPACE` 是否指向存在的目录、`realpath` 是否在 macOS 上把 `/tmp` 折成 `/private/tmp`（前缀比较要用解析后的 root）。

### 5.2 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch03_01_guard.py backend/tests/chapters/test_ch03_03_host_tools.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

1. **环境白名单**：`env=` 只透传 `PATH/HOME/LANG`，不继承 API key。
2. **输出脱敏**：命中 `sk-`、`token=` 等模式时打码，避免密钥进模型上下文。
3. **命令映射**：Windows 下 `ls`→`dir` 这类映射，或直接限定 POSIX。
4. **超时分级**：按工具声明默认值，不再让模型随便传 120。
5. **磁盘配额**：workspace 总大小与单文件上限，防止模型写满磁盘。
6. **审计关联**：命令与产出的文件 id 关联，能回答「这个文件是谁写的」。

每项都要有独立测试；当前只完成边界与同步执行。

### 6.1 本章不做什么

- 不做 env 白名单、不做输出脱敏、不做磁盘配额。
- 不做跨平台命令兼容；默认 POSIX shell。
- 不做「命令静态分析」；危险判定交给 03.7 的正则策略。
- 不做孙进程回收；后台任务另做。

### 6.2 下一章依赖

03.4 的后台任务复用同一套 cwd 与守卫；它额外要解决「进程活着的状态」与「输出文件增长」。
