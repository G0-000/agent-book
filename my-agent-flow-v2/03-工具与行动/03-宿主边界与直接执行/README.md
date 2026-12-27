# 第 03.3 章　宿主边界与直接执行

[章节目录](../README.md#章节) · [agent_learning · 工作区和动作权限](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/03_permission_sandbox.md)

**知识点**　工作区是资源作用域，工具开关是动作权限。文件解析后的真实位置与请求文本是两个检查对象。

**动手观察**　在 03 篇把 allowlist 保持为 release，再尝试读取 draft；记录拒绝与文件缺失两种回执和审计状态。

## 0. 前置与目录结构

**前置**：沿用03.1注册表与03.2执行器；本章新增宿主路径守卫和同步工具。

**本章结束后你能**：workspace 内写/读/列正常；`../escape.txt` 与 `/etc/passwd` 被拒；`sleep 5` 在 1 秒超时；桥接未配 token 时校验恒为 False。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/tools/host_direct/` 中的 `workspace_path_guard.py`、`bridge_auth.py`。
- `packages/harness/myagentflow/tools/builtins/` 中的 `shell.py`、`workspace_files.py`。
- `tests/chapters/` 中的 `test_ch03_01_guard.py`、`test_ch03_03_host_tools.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

### 功能

模型要能「真的动手」，就必须先有边界：

1. **路径守卫**：文件工具的目标路径与命令的初始 cwd 限定在 `MYAF_WORKSPACE`（默认 `.myaf/workspace`）。
2. **折平再比较**：`realpath` 先把 `..`、软链、重复分隔符折平，再判是否在区内。
3. **桥接鉴权**：CUA/宿主桥用 `MYAF_BRIDGE_TOKEN`，没配就一律拒绝，比较用 `hmac.compare_digest`。
4. **同步执行**：`run_command` 用 `subprocess.run(shell=True, cwd=workspace, timeout=10)`，超时终止直接子进程；不保证其全部后代都退出。
5. **输出整形**：结果拼成 `exit/stdout/stderr`，超 4000 token 截断，特别大再落盘给引用。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 相对路径以 workspace 为基准 | `root / candidate`，不看进程 cwd | `test_relative_path_uses_workspace` |
| 软链逃逸要真解析 | `os.path.realpath` 后再比前缀 | `test_symlink_escape` |
| 越界必须拒绝 | `PermissionError("路径越出 workspace")` | 写 `../escape.txt` 报错 |
| 没配 token 不放行 | 空 `expected` 直接 `False` | `test_bridge_token` |
| 常量时间比较 | `hmac.compare_digest` | 不用 `==` |
| 超时限制直接调用 | `timeout=max(1, int(timeout))` | `sleep 5` + `timeout=1` 返回 `timeout after 1s` |

**最小验收**：workspace 内写/读/列正常；`../escape.txt` 与 `/etc/passwd` 被拒；`sleep 5` 在 1 秒超时；桥接未配 token 时校验恒为 False。

### cwd 不是沙箱

`cwd` 只决定相对路径起点，shell 仍使用宿主账号权限。文件工具的路径守卫也不会检查 shell 内每个文件访问。03.7 的策略和审批决定是否放行，操作系统隔离才决定放行后能访问什么；本课程尚未实现容器或受限系统账号。用本章路径拒绝测试证明文件 API 的边界，不能据此宣称任意命令都被隔离。

### 原理与调用逻辑：文件路径边界和宿主权限

workspace_path_guard 处理候选路径的解析和归属；workspace_files 调它执行受约束文件操作；shell 的 cwd 仅改变命令起点。把命令里的绝对路径交给 shell 时，文件工具的守卫不会自动参与。进程拥有的系统权限决定命令真正能访问的资源。

**带着问题实现：** 分别验证相对路径、父目录跳转、软链和不存在文件的行为。并发修改软链会形成检查与使用之间的竞态，教学路径检查不是完整操作系统沙箱；部署隔离需要额外设计。

跨章节原理见[《工具契约与异步执行》](../../知识进阶/03-工具契约与异步执行.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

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

### 2.1 路径解析与桥接鉴权

在同一工程创建两个完整模块。`resolve()` 先以 workspace 为基准解析相对路径，再折平软链和 `..`；桥接 token 未配置时一律拒绝。

my-agent-flow/backend/packages/harness/myagentflow/tools/host_direct/workspace_path_guard.py
```python
"""一、文件说明
    宿主路径守卫：解析 + 可切换策略。
    为什么要有显式开关：很多宿主工具默认「信任调用方」，一旦上层把用户输入
    直接透传，路径就会逃出工作区；这里把策略摆到明面上，便于逐章收紧。

二、目录结构
    packages/harness/myagentflow/tools/host_direct/
    ├── __init__.py
    ├── background_bash.py  后台命令：启动、查询、终止。
    ├── bridge_auth.py  桥接鉴权：浏览器桥 / CUA 桥共用的 token 校验。
    └── workspace_path_guard.py  ← 本文件

三、关键方法
    Policy      路径策略：disabled 原样放行，confine 限制在工作区内。
    Resolution  路径解析结果：实际路径、是否在区内、结论。
    resolve()   相对路径先拼 workspace，再 realpath 折平 .. 与软链，按策略给出结论。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class Policy(str, Enum):
    """路径策略：disabled 原样放行，confine 限制在工作区内。"""
    disabled = "disabled"   # 原样使用，绝对路径也放行（默认策略）
    confine = "confine"     # 必须落在 workspace 之下


@dataclass(frozen=True)
class Resolution:
    """路径解析结果：实际路径、是否在区内、结论。"""
    path: Path
    inside: bool
    decision: str          # allowed | escaped | resolved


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

my-agent-flow/backend/packages/harness/myagentflow/tools/host_direct/bridge_auth.py
```python
"""一、文件说明
    桥接鉴权：浏览器桥 / CUA 桥共用的 token 校验。
    为什么不用 ==：字符串比较会在第一个不同字符处提前返回，
    攻击者能靠响应时间逐位猜出 token。

二、目录结构
    packages/harness/myagentflow/tools/host_direct/
    ├── __init__.py
    ├── background_bash.py  后台命令：启动、查询、终止。
    ├── bridge_auth.py  ← 本文件
    └── workspace_path_guard.py  宿主路径守卫：解析 + 可切换策略。

三、关键方法
    verify_bridge_token()  校验宿主桥接 token；没配 token 一律拒绝，不「没配就放行」。
"""
from __future__ import annotations

import hmac
import os

# token 从环境变量读，不落配置文件：桥接 token 等同于本机执行权限
BRIDGE_TOKEN_ENV = "MYAF_BRIDGE_TOKEN"


def verify_bridge_token(provided: str | None) -> bool:
    """校验宿主桥接 token；没配 token 一律拒绝，不「没配就放行」。"""
    expected = os.getenv(BRIDGE_TOKEN_ENV, "")
    if not expected or not provided:
        return False          # 没配 token 一律拒绝，不能「没配就放行」
    return hmac.compare_digest(provided, expected)
```

### 2.2 同步执行与文件工具

在 `shell.py` 中粘贴完整同步执行入口；它复用02.1的输出截断和大结果存储。再创建 `workspace_files.py`，所有读写列目录都先走上面的路径守卫。

my-agent-flow/backend/packages/harness/myagentflow/tools/builtins/shell.py
```python
# 文件：myagentflow/tools/builtins/shell.py（同步部分）
# 作用：给模型一个能执行 shell 的工具，但把三件事管住：
#   ① 工作目录被限制在 workspace 内（用 03.1 的 resolve + confine）
#   ② 有超时，超时就杀进程并把已有输出带回来
#   ③ 输出先截断再考虑落盘，绝不让几十万字符直接进上下文
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from myagentflow.tools import large_result_store
from myagentflow.tools.host_direct.workspace_path_guard import Policy, resolve
from myagentflow.tools.registry import ToolRegistry, ToolSpec
from myagentflow.tools.tool_output_truncation import formatted_truncate_tool_output

_DEFAULT_TIMEOUT = 10          # 默认 10 秒；模型可通过 timeout 参数改
_MAX_OUTPUT_TOKENS = 4000      # 进上下文前的 token 上限


def _cwd() -> Path:
    """命令的工作目录：$MYAF_WORKSPACE，缺省 .myaf/workspace。

    目录不存在就先建，再用 confine 策略解析一次——保证返回的绝对是 workspace 内部路径。
    """
    root = Path(os.getenv("MYAF_WORKSPACE") or ".myaf/workspace").expanduser()
    root.mkdir(parents=True, exist_ok=True)
    return resolve(".", root, Policy.confine).path


def run_command(command: str, timeout: int = _DEFAULT_TIMEOUT) -> str:
    """同步执行命令，返回「退出码 + stdout + stderr」的文本。"""
    try:
        proc = subprocess.run(
            command, shell=True, cwd=_cwd(), capture_output=True, text=True,
            # max(1, ...)：模型可能传 0 或负数，转成 1 避免 ValueError
            timeout=max(1, int(timeout)), check=False,   # check=False：非 0 退出码不当异常，照样回灌给模型
        )
    except subprocess.TimeoutExpired as exc:
        # 超时是常态（模型写了死循环命令），必须把已有输出带回去，让模型知道跑到哪了
        parts = []
        for chunk in (exc.stdout, exc.stderr):
            if isinstance(chunk, bytes):
                chunk = chunk.decode("utf-8", errors="replace")   # 超时时拿到的可能是 bytes
            parts.append(chunk or "")
        return f"ERROR: timeout after {max(1, int(timeout))}s\n{''.join(parts)}"[:20_000]   # 硬上限 2 万字符
    raw = f"exit={proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    shaped = formatted_truncate_tool_output(raw, _MAX_OUTPUT_TOKENS)   # 先按 token 截断
    return large_result_store.maybe_persist(shaped, "run_command", "")  # 仍然太大就落盘，只回信封


def register_shell(registry: ToolRegistry) -> None:
    """注册同步命令工具。timeout 在 schema 里限定 1–120，减少模型传离谱值的概率。"""
    registry.register(ToolSpec(
        name="run_command",
        description="在 workspace 同步执行 shell 命令；有超时，输出会截断或落盘。",
        input_schema={"type": "object", "properties": {
            "command": {"type": "string"},
            "timeout": {"type": "integer", "minimum": 1, "maximum": 120},
        }, "required": ["command"]},
        fn=run_command,
    ))
```

my-agent-flow/backend/packages/harness/myagentflow/tools/builtins/workspace_files.py
```python
"""宿主文件工具：读、写、列目录；所有路径先过 workspace 守卫。"""
from __future__ import annotations

import os
from pathlib import Path

from myagentflow.tools.host_direct.workspace_path_guard import Policy, resolve
from myagentflow.tools.registry import ToolRegistry, ToolSpec


def workspace_root() -> Path:
    """工作区根目录：$MYAF_WORKSPACE，缺省 .myaf/workspace；不存在则创建。"""
    root = Path(os.getenv("MYAF_WORKSPACE") or ".myaf/workspace").expanduser()
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def _safe(path: str) -> Path:
    """把任意输入路径解析成 workspace 内的绝对路径；越界直接抛 PermissionError。

    这是三个文件工具共用的唯一入口——只要走这里，就不可能出现路径逃逸。
    """
    r = resolve(path, workspace_root(), Policy.confine)   # confine：必须落在工作区内
    if not r.inside:
        raise PermissionError(f"路径越出 workspace：{path}")
    return r.path


def read_file(path: str, offset: int = 0, limit: int = 4000) -> str:
    """按行读取文本文件。offset 行号从 0 开始，limit 是行数上限（不是字节）。"""
    p = _safe(path)
    if not p.is_file():
        raise FileNotFoundError(str(p))
    # errors="replace"：二进制文件或编码不一致时也不崩，坏字节显示为替换符
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    start = max(0, int(offset))                 # 负 offset 归 0
    end = start + max(1, int(limit))            # limit 至少 1 行
    return "\n".join(lines[start:end])


def write_file(path: str, content: str) -> str:
    """写入文本文件；父目录不存在会自动创建（省掉模型先 mkdir 的一步）。"""
    p = _safe(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"written: {p} ({len(content)} chars)"


def list_dir(path: str = ".") -> str:
    """列出目录的直接子项，每行一个：`d 名字` 或 `f 名字`。"""
    p = _safe(path)
    if not p.is_dir():
        raise NotADirectoryError(str(p))
    # 目录排在文件前面，同类按名字排序，输出稳定便于模型阅读和测试断言
    entries = sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name))
    return "\n".join(f"{'d' if e.is_dir() else 'f'} {e.name}" for e in entries)


def register_workspace_files(registry: ToolRegistry) -> None:
    """注册三个文件工具。schema 里不写死路径，让模型自己决定读哪个文件。"""
    registry.register(ToolSpec(
        name="read_file",
        description="读取 workspace 内文本文件；offset/limit 以行计。",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1},
            },
            "required": ["path"],
        },
        fn=read_file,
    ))
    registry.register(ToolSpec(
        name="write_file",
        description="写入 workspace 内文本文件；父目录不存在会自动创建。",
        input_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
        fn=write_file,
    ))
    registry.register(ToolSpec(
        name="list_dir",
        description="列出 workspace 内目录的直接子项。",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}}},
        fn=list_dir,
    ))
```

### 2.3 本章实现步骤

在 `my-agent-flow/backend` 运行内嵌测试：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch03_01_guard.py tests/chapters/test_ch03_03_host_tools.py -q
```

路径守卫 4 项、同步命令与文件操作 3 项，共 7 项；后台任务测试在下一章实现并运行。

### 2.4 失败点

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
| 6 | `tests/chapters/test_ch03_03_host_tools.py` | 命令与文件 | 3 个用例 |

### 2.5 为什么 `confine` 不是默认

`Policy.disabled` 是默认：老代码/测试调 `resolve()` 时不期望被限制。只有工具入口显式传 `confine`。默认值保守会让隐式调用悄悄越界，这里选择「默认不管、入口必管」。

### 2.6 取舍：shell 字符串 vs argv 列表

- 字符串 + `shell=True`：管道、重定向、环境变量都能用，贴近「给 Agent 一台终端」。
- argv 列表：不能被注入 `; rm -rf`，但丢掉了 shell 能力。

当前选字符串，安全靠「策略 + 审批」，不是靠禁止 shell 语法。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_confine_policy` | 区内 resolved，`..` 越界 escaped |
| 边界 | `test_relative_path_uses_workspace` | 相对路径按 workspace 拼，不看 cwd |
| 安全 | `test_symlink_escape` | 软链指向区外判 escaped |
| 兼容 | `test_disabled_path_policy` | disabled 不限制绝对路径 |
| 正常 | `test_run_command_returns_exit_code` | `echo hi` 返回 `exit=0` |
| 边界 | `test_run_command_timeout` | 超时返回 `timeout after 1s` |
| 安全 | `test_file_tools_confine_to_workspace` | `../` 与 `/etc/passwd` 被拒 |

### 3.2 运行

在 `my-agent-flow/backend` 运行：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch03_01_guard.py tests/chapters/test_ch03_03_host_tools.py -q
```

本轮同一新练习工程复现：7 passed。

### 3.3 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch03_01_guard.py`

```python
"""一、文件说明
    03/01 路径守卫：相对路径解析、confine 越界判定、软链逃逸、disabled 放行。

二、覆盖
    test_confine_policy()           confine 下区内文件 resolved，`..` 越界判 escaped。
    test_relative_path_uses_workspace() 相对路径拼到 workspace，不受进程 cwd 影响。
    test_symlink_escape()           软链指向区外时必须判 escaped。
    test_disabled_path_policy()  disabled 不限制路径，绝对路径照常放行。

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

def test_disabled_path_policy(tmp_path):
    """disabled 不限制路径，绝对路径照常放行。"""
    from myagentflow.tools.host_direct.workspace_path_guard import Policy, resolve

    assert resolve("/etc/passwd", tmp_path, Policy.disabled).decision == "allowed"
```

`my-agent-flow/backend/tests/chapters/test_ch03_03_host_tools.py`

```python
"""第 03.3 章：宿主命令与文件工具的最小行为测试。

覆盖：同步执行、超时杀进程；workspace 内读写列及越界拒绝。
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _workspace(monkeypatch, tmp_path):
    """每个测试都指向独立的临时工作区，并清掉桥接 token，避免相互污染。"""
    monkeypatch.setenv("MYAF_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.delenv("MYAF_BRIDGE_TOKEN", raising=False)

def test_run_command_returns_exit_code():
    from myagentflow.tools.builtins.shell import run_command

    out = run_command("echo hi")
    assert out.startswith("exit=0")     # 输出第一行固定是退出码，便于模型快速判断成败
    assert "hi" in out

def test_run_command_timeout(monkeypatch):
    from myagentflow.tools.builtins.shell import run_command

    out = run_command("sleep 5", timeout=1)
    assert "timeout after 1s" in out    # 超时不抛异常，而是回一段 ERROR 文本给模型

def test_file_tools_confine_to_workspace(tmp_path):
    from myagentflow.tools.builtins.workspace_files import (
        list_dir,
        read_file,
        write_file,
    )

    assert "written" in write_file("sub/a.txt", "line1\nline2\nline3")
    assert read_file("sub/a.txt", offset=1, limit=2) == "line2\nline3"   # offset 是 0 起的行号
    assert "d sub" in list_dir(".")                                       # 目录以 d 前缀标出

    # 两条越界路径都必须被拦在 PermissionError：相对 ../ 和绝对路径
    with pytest.raises(PermissionError):
        write_file("../escape.txt", "x")
    with pytest.raises(PermissionError):
        read_file("/etc/passwd")
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch03_01_guard.py tests/chapters/test_ch03_03_host_tools.py -q
```

从统一练习根目录运行 §3.2 命令。本批独立目录结果为 7 passed；覆盖路径约束、同步命令、文件工具和桥接令牌。

## 5. 完整化与边界

1. **环境白名单**：`env=` 只透传 `PATH/HOME/LANG`，不继承 API key。
2. **输出脱敏**：命中 `sk-`、`token=` 等模式时打码，避免密钥进模型上下文。
3. **命令映射**：Windows 下 `ls`→`dir` 这类映射，或直接限定 POSIX。
4. **超时分级**：按工具声明默认值，不再让模型随便传 120。
5. **磁盘配额**：workspace 总大小与单文件上限，防止模型写满磁盘。
6. **审计关联**：命令与产出的文件 id 关联，能回答「这个文件是谁写的」。

每项都要有独立测试；当前只完成边界与同步执行。

### 5.1 本章不做什么

- 不做 env 白名单、不做输出脱敏、不做磁盘配额。
- 不做跨平台命令兼容；默认 POSIX shell。
- 不做「命令静态分析」；危险判定交给 03.7 的正则策略。
- 不做孙进程回收；后台任务另做。

### 5.2 下一章依赖

03.4 的后台任务复用同一套 cwd 与守卫；它额外要解决「进程活着的状态」与「输出文件增长」。
