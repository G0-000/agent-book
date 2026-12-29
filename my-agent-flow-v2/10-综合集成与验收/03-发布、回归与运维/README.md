# 第 10.3 章　发布、回归与运维

[学习卡 10.3](%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.3.md)

[章节目录](../README.md#章节) · [agent_learning · 版本、产物与回归](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/03_containerization.md)

**知识点**　构建围绕可追溯版本、依赖和输出。回归报告把关键测试、版本来源与可回滚产物一起记录。本章还从运行前受理清单与运行后归档分别求任务完成率和尝试成功率。

**动手观察**　把本地构建作为演习，记录版本源、制品与校验和应在哪里产生；沿原仓发布说明对照 CI 与更新清单。

[本篇导航](../README.md)

## 从回归日志到交付判断

子进程测试同时检查脚本退出码和首行输出，前者检查进程状态，后者检查是否走到预期入口。把两项与具体脚本、依赖锁版本记在一起；桌面制品则另记版本源、制品摘要和安装后启动证据。用这些列能指出发布前还缺哪次演练。

## 0. 前置与目录结构

**前置**：保留第二工程 `my-agent-flow/backend` 在 10.2 结束时的所有文件与测试。在同一目录按本页步骤累加。

**本章要观察的结果**　核对原件、替换件、缺失文件分别退出 0、1、2。再把五个受理任务的三份新归档与七次尝试分别计数，解释遗漏一个未开跑任务会怎样改变完成率。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- 沿用 `packages/harness/myagentflow/observability/trace.py`、`packages/harness/myagentflow/observability/demo.py`（09.6），负责阶段记录、排他创建归档及 JSONL 回读。
- 按下文保存 `tests/chapters/test_ch13_01_e2e.py`、`tests/chapters/test_demos.py`；制品练习新建 `scripts/check_release_artifact.py` 和 `tests/chapters/test_release_artifact.py`。
- 批次练习仅新增 `tests/chapters/test_run_cohort.py`。受理清单、诊断与业务文件由测试在各自临时目录生成。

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

### 从受理清单核对一批任务 {#run-cohort}

发布校验之后，运营同学问：“这一批交出了几份结果？慢在哪里？”先读 EvoFlow 的总览入口。路由将 `days` 交给 `get_dashboard_summary`，后者分别读取任务完成数和质量评估中的耗时。再看历史任务表的耗时查询，它取更新与创建时刻之差作为近似值。解读报表前，先找每一列的取数对象、单位和窗口。以下练习使用受理名单明确定义一批任务，用固定毫秒时刻模拟其起止。源码于 2026-12-29 按链接所示提交核对。[总览路由](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/eval.py#L46) · [总览组装](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/dashboard.py#L146) · [历史耗时取数](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/data_sources.py#L281)

**先画四列。** 任务列以受理清单里每个 ID 为一项，运行前写下受理时刻，结算点是本次七次尝试全部退出。尝试列以外部 `(run, number)` 为身份，一次重试另占一行。阶段列记录每次尝试进入的 model、tool、archive。归档列记录每次调用前后文件的实际字节；本次完成的证据是从缺件到首次读到完整的 `5\n`。这四列能分别回答“受理几项”“试了几次”“在哪里退出”和“真正交出了什么”。

沿 09.6 的 `Trace → demo.run_local → archive.open("x") → JSONL → find_runs` 追一次。成功、业务错误和取消只要诊断写出，都可能留下 JSONL；同一任务的每次尝试各占一行。原导出顶层只有 `run_id`、`tokens` 和 `spans`，单个阶段可带的属性也不能充当整次尝试的身份。本地练习在调用边界另外登记尝试号、起止时刻和文件的前后状态。旧笔记《test_trace》“设计思想”说明按一个 run 回看多个阶段；《可观测性》“支柱三：监控指标”把请求延迟、请求错误和工具调用分开记。这里保留那些观察粒度，再引入独立的受理分母。[旧笔记的单 run 回读](../../../agent-flow/doc-code/tests/test_trace.md) · [支柱三的窗口与计数](../../../agent-learning/chapter_20_evaluation/05_observability.md)

**动手前先填预测表。** a 首次归档后再次运行会遇到同名文件，b 在模型报错后重试，c 在模型处取消，d 归档时最后一次读取阶段时钟失败且外层结束时刻也缺测，e 在模型处报错。两处 d 的缺测分别注入。把列中的归档事件、尝试耗时和归档后的证据保留下来，再按以下顺序核对。

| 任务及受理时刻（ms） | 尝试及外层起止（ms） | 本批完成证据 |
|---|---|---|
| a，0 | 0→100 成功；200→260 归档碰撞 | 首次生成，次轮仍读到原件 |
| b，1100 | 1100→1130 错误；1200→1350 成功 | 第二次才生成，完成耗时 250 ms 含重试间隔 |
| c，2000 | 2000→2000 取消 | 缺件；同一时刻相减的零值有效 |
| d，3000 | 3000→缺测，成功 | 文件内容正确，完成耗时缺测 |
| e，4000 | 4000→4050 错误 | 缺件 |

1. 从受理清单数任务，完成数由各次新归档回读确定。五项中完成 a、b、d，得到 3/5。另做一次实验，先把 f 也写入清单，再执行相同七次尝试；f 到结算时没有 Trace 和归档，完成率变成 3/6，f 的执行情况未知。尝试状态仍为成功 3、错误 3、取消 1。分母取所有尝试时成功率为 3/7，约定剔除取消时才写 3/6。两个 3/6 的计数对象各是什么？
2. 给七次观测追加一行原样重放，八行按尝试身份还原为七次；同身份内容不同须停下来核对。倒过来读八行，任务完成以新归档为准，起点从受理清单读取，终点取最早有时刻的新归档观测。只看 a 的最后一次退出会漏算它的交付。
3. 按毫秒从小到大排有效值，另记缺测数。最近秩取第 `ceil(p × n)` 个（位置从 1 起，p 为 0.50 或 0.95）。尝试的有效样本为 0、30、50、60、100、150，缺 1，p50/p95 为 50/150 ms。完成任务只看已交付的三项，其中有效 100、250，缺 1，p50/p95 为 100/250 ms；其余受理项没有完成时长。空集没有分位数，单样本的两个秩均落在该值。解释尾延迟还需足够且有代表性的样本，比较前先核对分母和窗口。
4. 对 a/1，三个阶段合计 25 ms，外层从 0 到 100 ms，阶段之间和外层边界内还有时间。四次成功通过模型的尝试各贡献 7 个 fixture token，其中一次在归档处失败。合计 28 只代表固定用量。生产耗时要采实际边界，供应商费用要核对账务来源。

现在新建下方完整文件。先读 `observe` 的两个回读点，再读 `distinct` 的身份比较、`summarize` 的两个分母和 `distribution` 的缺测处理。到学习卡运行用例，可以逐项对照手算值。

新建 `my-agent-flow/backend/tests/chapters/test_run_cohort.py`

```python
"""一、文件说明
    10.3 从一份预先写入的受理清单，核对本地归档、尝试结果与耗时。

二、目录（相对 backend）
    packages/harness/myagentflow/observability/{trace.py,demo.py}  沿用 09.6
    tests/chapters/test_run_cohort.py                              本章新增

三、调用顺序与覆盖
    observe 写入清单后运行并回读；distinct 核验尝试身份；summarize 用 distribution 分别整理两种时长。
    真实回读 JSONL 和归档；缺席任务、重试、重放与冲突；乱序、零与缺测。
四、运行条件与边界
    单写者，离线，无需配置账号或模型。所有身份、故障和时刻均为合成夹具。每项测试用独立临时目录。
运行：uv run pytest tests/chapters/test_run_cohort.py -v
"""
import asyncio
import json
from collections import Counter
from dataclasses import dataclass, replace
from math import ceil
from unittest.mock import patch

import pytest
from myagentflow.observability import demo
from myagentflow.observability.trace import Trace

# 受理时间、外层尝试起止均用同一条合成毫秒时间轴。阶段时钟另从 ticks 取值。
ADMITTED = {"a": 0, "b": 1100, "c": 2000, "d": 3000, "e": 4000}
# run、尝试号、模型行为、开始、结束、各次阶段读钟相对开始的偏移
CASES = [
    ("a", 1, "normal", 0, 100, [10, 20, 35, 40, 65, 75]),
    ("a", 2, "normal", 200, 260, [5, 9, 13, 14, 20, 22]),
    ("b", 1, "error", 1100, 1130, [2, 9]),
    ("b", 2, "normal", 1200, 1350, [3, 15, 22, 25, 40, 50]),
    ("c", 1, "cancel", 2000, 2000, [0, 0]),
    ("d", 1, "normal", 3000, None, [5, 8, 10, 20, 25]),
    ("e", 1, "error", 4000, 4050, [5, 20]),
]


@dataclass(frozen=True)
class Attempt:
    """将外部尝试身份、起止时刻和归档证据附在原 Trace 旁。"""
    run: str
    number: int
    start: int
    end: int | None
    status: str
    before: bytes | None
    after: bytes | None
    trace: dict

    @property
    def new_archive(self):
        """先看本次调用前是否缺件，再核对调用后的完整字节，返回新归档判定。"""
        return self.before is None and self.after == b"5\n"


def observe(directory, admissions):
    """先落盘受理清单，再逐次调用 demo，返回回读的清单和带身份的观测行。"""
    manifest = directory / "admitted.json"
    manifest.write_text(json.dumps(admissions), encoding="utf-8")
    rows = []
    for run, number, fault, start, end, ticks in CASES:
        archive = directory / f"{run}.txt"
        before = archive.read_bytes() if archive.exists() else None
        clock = iter((start + offset) / 1000 for offset in ticks)
        trace = Trace(run, clock=clock.__next__)
        try:
            if fault == "normal":
                demo.run_local(directory, trace)
            else:
                error = ValueError("fixture") if fault == "error" else asyncio.CancelledError()
                with patch.object(demo, "fixed_model", side_effect=error):
                    demo.run_local(directory, trace)
        except asyncio.CancelledError:
            status = "cancelled"
        except (FileExistsError, ValueError):
            status = "error"
        else:
            status = "ok"
        after = archive.read_bytes() if archive.exists() else None
        # 此处为单写者即时回读；随后汇总可能以任意次序收到这些观测。
        matches = demo.find_runs(directory, run)
        assert len(matches) == number and matches[-1] == json.loads(trace.dump())
        rows.append(Attempt(run, number, start, end, status, before, after, matches[-1]))
    return json.loads(manifest.read_text(encoding="utf-8")), rows


def distinct(rows):
    """输入含外部尝试号的观测；逐对比较整行，合并相同重放，内容冲突报错。"""
    by_key = {}
    for row in rows:
        key = row.run, row.number
        if key in by_key and by_key[key] != row:
            raise ValueError(f"同一尝试的记录冲突 {key}")
        by_key[key] = row
    return list(by_key.values())


def distribution(values):
    """输入毫秒或 None，排序有效值，返回样本、缺测数及最近秩 p50、p95。"""
    measured = sorted(value for value in values if value is not None)
    missing = len(values) - len(measured)
    if not measured:
        return measured, missing, None, None
    n = len(measured)
    return measured, missing, measured[ceil(n * 0.50) - 1], measured[ceil(n * 0.95) - 1]


def summarize(admissions, observations):
    """从受理清单取分母；按尝试去重、核对新归档，返回计数、未知 ID 和两种分布。"""
    rows = distinct(observations)
    seen = {row.run for row in rows}
    assert seen <= admissions.keys()
    done = {row.run for row in rows if row.new_archive}
    attempt_ms = [None if r.end is None else r.end - r.start for r in rows]
    complete_ms = []
    for run in done:
        ends = [r.end for r in rows if r.run == run and r.new_archive and r.end is not None]
        complete_ms.append(min(ends) - admissions[run] if ends else None)
    return {
        "tasks": (len(done), len(admissions)),
        "done": done,
        "unknown": admissions.keys() - seen,
        "attempts": len(rows),
        "states": Counter(r.status for r in rows),
        "attempt_ms": distribution(attempt_ms),
        "complete_ms": distribution(complete_ms),
    }


def test_archives_and_spans(tmp_path):
    """执行七次尝试；先看各次归档前后，再核对最终三份文件和原始七行的阶段。"""
    admissions, rows = observe(tmp_path, ADMITTED)
    raw = [json.loads(line) for line in (tmp_path / "runs.jsonl").read_text().splitlines()]
    assert len(raw) == 7 and raw == [r.trace for r in rows]
    assert all(set(row) == {"run_id", "tokens", "spans"} for row in raw)
    assert sum(len(row["spans"]) for row in raw) == 15
    assert {p.name: p.read_bytes() for p in tmp_path.glob("*.txt")} == {
        "a.txt": b"5\n", "b.txt": b"5\n", "d.txt": b"5\n",
    }
    assert [(r.before, r.after) for r in rows[:4]] == [
        (None, b"5\n"), (b"5\n", b"5\n"), (None, None), (None, b"5\n"),
    ]
    assert [r.new_archive for r in rows] == [True, False, False, True, False, True, False]
    assert [(r.run, r.status, r.trace["spans"][-1]["name"]) for r in rows if r.status != "ok"] == [
        ("a", "error", "archive"), ("b", "error", "model"),
        ("c", "cancelled", "model"), ("e", "error", "model"),
    ]
    assert all(r.trace["spans"][-1]["status"] == r.status for r in rows)
    last = rows[5].trace["spans"][-1]
    assert rows[5].new_archive and last["clock_error"] and last["ms"] is None
    assert sum(s["ms"] for s in raw[0]["spans"]) == 25
    assert rows[0].end - admissions["a"] == 100
    assert all(row["spans"][0]["attributes"]["usage_source"] == "fixture" for row in raw)
    assert sum(row["tokens"] for row in raw) == 28


def test_completion_and_attempts(tmp_path):
    """回读五项清单，按归档数任务、按退出数尝试，再分别核对排序值、缺测和分位数。"""
    admissions, rows = observe(tmp_path, ADMITTED)
    report = summarize(admissions, rows)
    assert report["tasks"] == (3, 5) and report["done"] == {"a", "b", "d"}
    assert report["unknown"] == set()
    assert report["attempts"] == 7 and report["states"] == {"ok": 3, "error": 3, "cancelled": 1}
    assert report["attempts"] - report["states"]["cancelled"] == 6
    assert report["attempt_ms"] == ([0, 30, 50, 60, 100, 150], 1, 50, 150)
    assert report["complete_ms"] == ([100, 250], 1, 100, 250)


def test_missing_run(tmp_path):
    """运行前多受理 f；核对它没有记录和文件，进入任务分母并保留为未知。"""
    admissions, rows = observe(tmp_path, {**ADMITTED, "f": 5000})
    assert demo.find_runs(tmp_path, "f") == [] and not (tmp_path / "f.txt").exists()
    report = summarize(admissions, rows)
    assert report["tasks"] == (3, 6) and report["unknown"] == {"f"}
    assert report["attempts"] == 7 and report["states"]["error"] == 3


def test_replay_and_order(tmp_path):
    """向七行添加一次原样重放，再逆序导入；保留两次真实重试，拒绝同身份改写。"""
    admissions, rows = observe(tmp_path, ADMITTED)
    replayed = [*rows, rows[0]]
    assert len(replayed) == 8 and len(distinct(replayed)) == 7
    assert Counter(r.run for r in distinct(replayed)) == {"a": 2, "b": 2, "c": 1, "d": 1, "e": 1}
    report = summarize(admissions, list(reversed(replayed)))
    assert report == summarize(admissions, rows)
    assert report["tasks"] == (3, 5) and report["complete_ms"] == ([100, 250], 1, 100, 250)
    # 把受理提前 50 ms，尝试时刻与业务行为完全相同，只有任务耗时随之改变。
    earlier = tmp_path / "earlier"
    earlier.mkdir()
    manifest, again = observe(earlier, {**ADMITTED, "b": 1050})
    delayed = summarize(manifest, again)
    assert delayed["complete_ms"] == ([100, 300], 1, 100, 300)
    assert delayed["attempt_ms"] == report["attempt_ms"]
    with pytest.raises(ValueError, match="记录冲突"):
        distinct([rows[0], replace(rows[0], end=101)])


def test_empty_and_single_sample():
    """用空集、全缺测和单个有效零分别查询最近秩，核对样本数与缺测含义。"""
    assert distribution([]) == ([], 0, None, None)
    assert distribution([None]) == ([], 1, None, None)
    assert distribution([0]) == ([0], 0, 0, 0)
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch13_01_e2e.py tests/chapters/test_demos.py tests/chapters/test_release_artifact.py tests/chapters/test_run_cohort.py -q
```

用 [学习卡 10.3](./学习卡-10.3.md) 的单章实验对照实际回执，再运行累计测试。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch13_01_e2e.py tests/chapters/test_demos.py tests/chapters/test_release_artifact.py tests/chapters/test_run_cohort.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

本课程只复验文中代码与演示脚本；安装包、桌面自动更新和容器发布需另行实现并验收。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
