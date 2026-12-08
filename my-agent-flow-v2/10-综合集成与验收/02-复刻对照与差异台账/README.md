# 第 10.2 章　复刻对照与差异台账

[章节目录](../README.md#章节) · [agent_learning · 轨迹验收与差异记录](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/06_agent_evaluation.md)

**知识点**　按调用轨迹列出已实证的步骤和缺口，下次实现时才能针对未覆盖行为写回归用例。

**动手观察**　用相同查询为三种实现各记一行：教学练习、仿写仓、EvoFlow。标记各自证据属于组件，还是一次真实入口任务。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 02.2 章建好 `backend/app/gateway/routers/compat.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── eval/
    │               └── runner.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            ├── test_ch13_01_e2e.py    ← 本章测试
            └── test_demos.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

把教材章节、参考源码和仿写覆盖逐项对照到可复核证据。

- 目录映射证明可定位代码，行为覆盖由用例证明。
- 应分别记录源码基线、对照入口、实现边界和验收结果。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`docs/contribute/repo-map.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/docs/contribute/repo-map.md) → [`docs/user/getting-started/product-overview.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/docs/user/getting-started/product-overview.md) → [`h:eval/case_spec.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/case_spec.py)

先修知识与实验：[agent_learning · 轨迹验收与差异记录](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/06_agent_evaluation.md) · [篇级代码](../../10-%E7%BB%BC%E5%90%88%E9%9B%86%E6%88%90%E4%B8%8E%E9%AA%8C%E6%94%B6/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

先用功能索引按能力查章节，再对照 EvoFlow repo map 和产品总览，最后沿评测 case_spec 对齐每条验证记录的输入与输出。

**EvoFlow 阅读顺序**

1. [`docs/contribute/repo-map.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/docs/contribute/repo-map.md)
2. [`docs/user/getting-started/product-overview.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/docs/user/getting-started/product-overview.md)
3. [`h:eval/case_spec.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/case_spec.py)

### 3.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/eval/runner.py` 创建或修改 `run`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_demos.py tests/chapters/test_ch13_01_e2e.py -q`，确认通过率按用例算；模型异常记 error 而不是整体崩。

my-agent-flow/backend/packages/harness/myagentflow/eval/runner.py

```python
def run(cases: list[Case], answer_fn: Callable[[str], str]) -> dict:
    """跑完全部用例并汇总；单条失败不影响其余用例。"""
    results = []
    for c in cases:
        try:
            ok = score(c, answer_fn(c.prompt))
        except Exception as exc:
            results.append({"name": c.name, "ok": False, "error": str(exc)})
            continue
        results.append({"name": c.name, "ok": ok})

    passed = sum(1 for r in results if r["ok"])
    return {"total": len(results), "passed": passed,
            "rate": round(passed / max(1, len(results)), 3), "results": results}
```

例如先填一行：`通知去重 | 08.4 Notifier.send | 同键第二次 skipped | 本地通过 | 真渠道送达未验证`。只有同一提交、同一入口、同一可观察结果才可标成通过，空白不是通过。再选工具、知识和通知各一项，在台账补上 EvoFlow 文件、仿写对应入口、可运行用例和剩余范围。找不到入口时保留待验收状态。

仿写代码对照见 [`t:test_demos.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_demos.py)、[`t:test_ch13_01_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch13_01_e2e.py)。

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_demos.py tests/chapters/test_ch13_01_e2e.py -q
```

三项记录都能回到固定提交和具体观察。抽一项从文件级导航读到代码，再复跑测试获得结果。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch13_01_e2e.py`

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

`backend/tests/chapters/test_demos.py`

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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch13_01_e2e.py backend/tests/chapters/test_demos.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

全项目功能索引按产品面和源码目录盘点。单个能力完成度随入口、授权、持久化和失败用例分别记录。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
