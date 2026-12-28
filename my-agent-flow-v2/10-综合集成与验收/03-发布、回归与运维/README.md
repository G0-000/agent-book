# 第 10.3 章　发布、回归与运维

[学习卡 10.3](%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.3.md)

[章节目录](../README.md#章节) · [agent_learning · 版本、产物与回归](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/03_containerization.md)

**知识点**　构建围绕可追溯版本、依赖和输出。回归报告把关键测试、版本来源与可回滚产物一起记录。

**动手观察**　把本地构建作为演习，记录版本源、制品与校验和应在哪里产生；沿原仓发布说明对照 CI 与更新清单。

[本篇导航](../README.md)

## 从回归日志到交付判断

子进程测试同时检查脚本退出码和首行输出，前者检查进程状态，后者检查是否走到预期入口。把两项与具体脚本、依赖锁版本记在一起；桌面制品则另记版本源、制品摘要和安装后启动证据。用这些列能指出发布前还缺哪次演练。

## 0. 前置与目录结构

**前置**：保留第二工程 `my-agent-flow/backend` 在 10.2 结束时的所有文件与测试。在同一目录按本页步骤累加。

**本章要观察的结果**　核对原件、替换件、缺失文件分别退出 0、1、2。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `tests/chapters/` 中的 `test_ch13_01_e2e.py`、`test_demos.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

把代码回归、打包验证和运行期排查做成可复现的发布记录。

- 测试通过反映某一提交的覆盖。
- 发版还要验证构建、包启动、数据兼容和回滚。
- 运维需要保留版本、日志和错误阶段。

### 发布前先固定可重现输入

首次从空目录安装会生成锁文件；以后复验应保留Python版本、uv.lock、配置样例与课程提交，使用锁定依赖同步。数据库变更先在副本验证迁移和回滚策略，备份恢复要真正读回。站点构建只证明文档能生成，不证明模型、渠道、MCP、Postgres或桌面功能已联调。[uv锁定与同步说明](https://docs.astral.sh/uv/concepts/projects/sync/)于2026-12-28复核。

### 原理与调用逻辑：发布的是代码与数据契约

回归检查正文可重建、真实工程可运行和构建产物可访问；迁移检查旧数据与旧事件兼容。代码回退无法自动恢复已经更改的数据，因此备份和恢复演练属于独立验收。

**带着问题实现：** 用固定版本从空目录复建，保存命令退出码和文件映射；再测产物与入口。发布到外部和本地构建是两件事，未实际发布不能把本地结果说成线上已更新。

跨章节原理见[《从教学闭环走向可维护系统》](../../知识进阶/10-从教学闭环走向可维护系统.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

先确认本项目的版本文件、构建入口与发布产物；再读取 [09.6 的本地诊断](../../09-产品化与治理/06-Trace、Eval%20与成本/README.md#implementation)：报告中给出 run_id、失败阶段和是否缺测；用量注明 fixture 或 provider。真实费率和健康服务各自验收。

| 环节 | 在源码里核对什么 |
|---|---|
| 版本来源 | 桌面版本号从 `evopanel/VERSION` 进入构建准备步骤。 |
| 安装包与校验 | Windows 工作流构建安装包，生成 SHA-256 并把制品上传到发行页。 |
| 客户端更新 | 发布说明描述何时刷新更新清单以及客户端读取顺序。 |

### 2.1 本章实现步骤

在 `my-agent-flow/backend/tests/chapters/test_demos.py` 先列出六个离线脚本与输出前缀，并写入隔离的 stub YAML；再用参数化子进程测试检查退出码和首行。运行 `uv run pytest tests/chapters/test_demos.py tests/chapters/test_ch13_01_e2e.py -q`，确认模型冒烟输出以 `echo:` 开头，其余五个以 `OK:` 开头。

下方先读关键逻辑。完整文件以本章注明的保存路径为准，已保存的测试可原样复用。

my-agent-flow/backend/tests/chapters/test_demos.py

```python
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = BACKEND_DIR / "scripts"
CASES = [
    ("ch01_model_smoke.py", "echo:"),
    ("ch01_agent_loop.py", "OK:"),
    ("ch02_context_demo.py", "OK:"),
    ("ch03_tool_demo.py", "OK:"),
    ("ch04_checkpoint_demo.py", "OK:"),
    ("ch05_memory_demo.py", "OK:"),
]
STUB_CONFIG = """\
log_level: info
primary_model: local
models:
  - name: local
    vendor: stub
    use: myagentflow.models.providers.stub:StubChatModel
    model: stub
    temperature: 0.0
checkpointer:
  type: memory
storage:
  backend: sqlite
  sqlite_path: data/app/test.sqlite
"""

@pytest.mark.parametrize(("script_name", "prefix"), CASES)
def test_demo_script_runs(script_name: str, prefix: str, tmp_path: Path) -> None:
    """子进程运行演示脚本：退出码 0，且首行以约定前缀开头。"""
    config_path = tmp_path / "config.yaml"
    config_path.write_text(STUB_CONFIG, encoding="utf-8")

    env = os.environ.copy()
    env["MYAGENTFLOW_CONFIG_PATH"] = str(config_path)
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / script_name)],
        check=False,
        cwd=BACKEND_DIR,
        env=env,
        input="你好\n",
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    first_line = proc.stdout.splitlines()[0] if proc.stdout.splitlines() else ""
    assert first_line.startswith(prefix), f"首行={first_line!r} 期望前缀={prefix!r}"
```

在临时环境先执行仿写回归，然后执行六个离线演示的测试入口。记录提交、依赖、命令、日志和退出码，另给安装包写一份启动和旧数据回读用例。

仿写代码对照见 [`t:test_demos.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_demos.py)、[`t:test_ch13_01_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch13_01_e2e.py)。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_demos.py tests/chapters/test_ch13_01_e2e.py -q
```

离线测试通过可证明教学基线。发行验收还需要真实构建物的冷启动、升级和回滚结果。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch13_01_e2e.py`

```python
"""一、文件说明
    13/01 全链路：计划 → 图 → 消息 → 记忆 → SSE。

二、覆盖
    ScriptedModel()    假模型：按顺序返回固定回复，保证测试可重复。
    test_full_chain()  计划依赖、图回复、消息落库、记忆与 SSE 全链路成立。

三、运行
    uv run pytest tests/chapters/test_ch13_01_e2e.py -q
"""

from __future__ import annotations


class ScriptedModel:
    """假模型：按顺序返回固定回复，保证测试可重复。"""

    def __init__(self):
        self.calls = 0

    def invoke(self, messages, *_a, **_k):
        from langchain_core.messages import AIMessage

        self.calls += 1
        return AIMessage(content="done")

def test_full_chain(monkeypatch, tmp_path):
    """计划依赖、图回复、消息落库、记忆与 SSE 全链路成立。"""
    from myagentflow.agents.lead_agent.graph import build_graph
    from myagentflow.agents.memory.agent_memory import AgentMemoryManager
    from myagentflow.persistence.chat_message_repositories import (
        append_message,
    )
    from myagentflow.plans.parser import parse
    from myagentflow.runtime.events import EventStream
    from myagentflow.tools.builtins.echo import register_echo
    from myagentflow.tools.registry import ToolRegistry

    plan = parse("- [ ] 读代码\n- [ ] 写实现 depends: 读代码")
    assert plan[1].depends == [plan[0].id]

    registry = ToolRegistry()
    register_echo(registry)
    graph = build_graph(ScriptedModel())
    out = graph.invoke({"messages": [{"role": "user", "content": "hi"}]})
    assert out["messages"][-1].content == "done"

    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "m.sqlite"))
    from myagentflow.persistence import db

    db.reset_db()
    append_message("t1", "user", "hi")
    append_message("t1", "assistant", "done")

    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path / "data"))
    from myagentflow.config.paths import reset_paths_cache

    reset_paths_cache()
    mem = AgentMemoryManager("planner")
    mem.add_to_task_history("t1", "user", "用户偏好中文")

    sse = EventStream().emit("done").to_sse()
    assert sse.startswith("id: 1")
```

`my-agent-flow/backend/tests/chapters/test_demos.py`

```python
"""一、文件说明
    篇级演示脚本（scripts/ch01–ch05）冒烟测试：子进程逐个运行，断言退出码 0 且首行前缀正确。

二、覆盖
    test_demo_script_runs[param]  ch01_model_smoke 首行 echo:（stub 回显）；ch01_agent_loop 与 ch02–05 首行 OK:。

三、运行
    uv run pytest tests/chapters/test_demos.py -q
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = BACKEND_DIR / "scripts"

# (脚本名, 首行前缀)。ch01_model_smoke 只验证 create_chat_model().invoke() 链路，
# 首行是 stub 回显的 echo:；其余脚本自带离线替身模型，自检通过后首行打印 OK:。
CASES = [
    ("ch01_model_smoke.py", "echo:"),
    ("ch01_agent_loop.py", "OK:"),
    ("ch02_context_demo.py", "OK:"),
    ("ch03_tool_demo.py", "OK:"),
    ("ch04_checkpoint_demo.py", "OK:"),
    ("ch05_memory_demo.py", "OK:"),
]

# 只含 stub provider 的离线配置：测试自给自足，不依赖本机 config.local.yaml。
STUB_CONFIG = """\
log_level: info
primary_model: local
models:
  - name: local
    vendor: stub
    use: myagentflow.models.providers.stub:StubChatModel
    model: stub
    temperature: 0.0
checkpointer:
  type: memory
storage:
  backend: sqlite
  sqlite_path: data/app/test.sqlite
"""

@pytest.mark.parametrize(("script_name", "prefix"), CASES)
def test_demo_script_runs(script_name: str, prefix: str, tmp_path: Path) -> None:
    """子进程运行演示脚本：退出码 0，且首行以约定前缀开头。"""
    config_path = tmp_path / "config.yaml"
    config_path.write_text(STUB_CONFIG, encoding="utf-8")

    env = os.environ.copy()
    env["MYAGENTFLOW_CONFIG_PATH"] = str(config_path)
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / script_name)],
        check=False,
        cwd=BACKEND_DIR,
        env=env,
        input="你好\n",
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    first_line = proc.stdout.splitlines()[0] if proc.stdout.splitlines() else ""
    assert first_line.startswith(prefix), f"首行={first_line!r} 期望前缀={prefix!r}"
```

### 核对候选制品的实际字节

原仓 Windows 构建任务在收集安装包时计算摘要并写入校验文件。这里模拟交付后的另一端：读者拿到候选文件和**构建时另存的**摘要，用两者核对文件是否发生变化。若现场对已替换的文件重新生成期望值，两边自然一致，检查便失去意义。这项练习检验本地字节一致性；发行方身份、安装启动和客户端更新分别需要其他证据。[EvoFlow 制品收集](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/.github/workflows/release-windows-public.yml#L161)

先保存核对命令，再保存其进程级测试。测试创建自己的临时制品，准备独立的构建期望值，依次核对原件、同名同长度的替换件和缺失文件。

新建 `my-agent-flow/backend/scripts/check_release_artifact.py`

```python
"""核对本地候选制品与构建时保存的 SHA-256；只读取指定文件。"""
import argparse
import hashlib
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("expected", help="来自构建记录的 64 位十六进制摘要")
    args = parser.parse_args()
    expected = args.expected.lower()
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        parser.error("预期摘要需要 64 个十六进制字符")
    try:
        # 流式读取，校验安装包时内存占用不随文件大小线性增长。
        with args.artifact.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError as error:
        print(f"无法读取 {args.artifact.name}：{error.strerror}", file=sys.stderr)
        return 2
    if digest != expected:
        print(f"摘要不一致：{args.artifact.name} {digest}", file=sys.stderr)
        return 1
    print(f"{digest}  {args.artifact.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

新建 `my-agent-flow/backend/tests/chapters/test_release_artifact.py`

```python
"""验证本地候选制品核对入口的输出与进程状态。"""
import hashlib
import subprocess
import sys
from pathlib import Path


def test_release_candidate_changes_after_build(tmp_path):
    script = Path(__file__).resolve().parents[2] / "scripts/check_release_artifact.py"
    candidate = tmp_path / "candidate.bin"
    original = b"local build\n"
    candidate.write_bytes(original)
    expected = hashlib.sha256(original).hexdigest()
    command = [sys.executable, str(script), str(candidate), expected]

    def check():
        return subprocess.run(command, check=False, capture_output=True, text=True, timeout=10)

    ok = check()
    assert ok.returncode == 0
    assert expected in ok.stdout and "candidate.bin" in ok.stdout

    # 保持同名、同长度，只有比较实际字节才能发现替换。
    candidate.write_bytes(original.upper())
    changed = check()
    assert changed.returncode == 1 and "不一致" in changed.stderr
    candidate.unlink()
    missing = check()
    assert missing.returncode == 2 and "无法读取" in missing.stderr
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch13_01_e2e.py tests/chapters/test_demos.py tests/chapters/test_release_artifact.py -q
```

用 [学习卡 10.3](./学习卡-10.3.md) 的单章实验对照实际回执，再运行累计测试。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch13_01_e2e.py tests/chapters/test_demos.py tests/chapters/test_release_artifact.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

本课程只复验文中代码与演示脚本；安装包、桌面自动更新和容器发布需另行实现并验收。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
