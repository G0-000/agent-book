# 第 07.1 章　Plan 解析与目标图

[章节目录](../README.md#章节) · [agent_learning · 计划与执行状态](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_planning/07_plan_and_execute.md)

**知识点**　计划表达任务步骤和依赖，执行层决定何时领取、重试或结束。结构化计划可以先校验再进入图。

**动手观察**　先观察正常标题如何映射到步骤 ID，再让两步互相依赖并观察拒绝。当前解析器保留未识别的依赖字符串；缺失依赖及重复标题的严格校验仍待扩展。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**　完成 06.6 的排序实验。第一次进入第二工程时，先按下节从空目录创建骨架并核对导入位置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/plans/` 中的 `parser.py`、`router.py`。
- `tests/chapters/` 中的 `test_ch07_01_plan.py`。

> **复现起点**　第二工程 4 项基线测试通过后，分别创建本章的计划解析器、预算路由与测试。

### 两个工程各从哪里开始 {#second-project}

1. 在你从 01.1 累建的 AgentFlowBot/backend 运行末章实验。它只检查多路检索的排序；这一套测试留在当前目录。

```bash
uv run pytest tests/knowledge/test_ch06_06_fusion.py -q
```

2. 另建空目录 my-agent-flow/backend。按[第二工程基线](../../03-工具与行动/03-stage-baseline.md)的路径和顺序创建配置、包、HTTP 工厂、状态图及测试，然后执行基线的安装和配置步骤。两个包可以包含同名文件，导入时仍以包名和安装位置区分。在新 backend 核对 Python 真正载入的文件，其路径应位于当前目录内。

```bash
uv run python -c "from pathlib import Path; import myagentflow; p = Path(myagentflow.__file__).resolve(); print(p); assert p.is_relative_to(Path.cwd())"
```

3. 在同一目录回归基础契约，预期 4 项。随后按 §2、§3 填入三个新文件。定向 2 项验证依赖 ID 与环；再运行全量，预期 6 项。自己试把第二项的 depends 改成第一项标题，检查解析结果里的依赖是否为 s1。

```bash
uv run pytest tests/test_stage_baseline.py tests/test_stage_admission.py -q
```

## 1. 功能与知识点

把可读计划转成依赖图，理解目标 Agent 的停止条件。

- Plan 表达承诺的步骤与依赖。
- DAG 用边描述前置关系，必须拒绝环。
- Goal 在运行时评估完成、阻塞或额度边界。

### 原理与调用逻辑：计划是有约束的数据

parse 先生成 Step，再把可识别的标题换成 ID，用递归访问状态检查环。Budget 单独按剩余步数与时间选择策略。读旧笔记《Plan-and-Execute 架构》中的规划器与执行器，区分“得到步骤描述”和“已经产生副作用”；目标运行和停止条件可对照 EvoFlow 的 make_goal_graph 与 evaluate_goal。[架构笔记](../../../agent-learning/chapter_planning/07_plan_and_execute.md) · [EvoFlow Goal 控制器](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/agents/goal/goal_controller.py#L36)（2026-12-28 核对）

**带着问题实现**　互相依赖的两步如何被拒绝？空计划返回什么？标题缺失或重名时哪些输入还需要执行器单独校验？

跨章节原理见[《规划协作与副作用控制》](../../知识进阶/07-规划协作与副作用控制.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

原仓从 plans 路由与绑定任务计划读到执行前的数据，再沿 make_goal_graph 和 evaluate_goal 看 Goal 的循环和停止判定。两条链路分别标入口。

### 2.1 本章实现步骤

在 `my-agent-flow/backend/packages/harness/myagentflow/plans/parser.py` 新建模块，粘贴下方完整实现：先定义步骤数据类型与 Markdown 解析规则，再把标题依赖转换成步骤 ID 并检查环。之后从新工程的 backend 运行章节测试，确认依赖解析与环拒绝。

my-agent-flow/backend/packages/harness/myagentflow/plans/parser.py

```python
from __future__ import annotations

import re
from dataclasses import dataclass, field

_STEP = re.compile(r"^\s*-\s*\[[ xX]\]\s*(.+)$")
_DEP = re.compile(r"depends:\s*([\w\-, ]+)")

@dataclass
class Step:
    id: str
    title: str
    depends: list[str] = field(default_factory=list)

def parse(markdown: str) -> list[Step]:
    """把 Markdown 勾选列表解析成 Step 列表，识别 depends。"""
    steps: list[Step] = []
    for line in markdown.splitlines():
        m = _STEP.match(line)
        if not m:
            continue
        title = m.group(1).strip()
        dep = _DEP.search(title)
        deps = [d.strip() for d in dep.group(1).split(",")] if dep else []
        sid = f"s{len(steps) + 1}"
        steps.append(Step(id=sid, title=_DEP.sub("", title).strip(), depends=deps))
    check_cycles(steps, by_title=True)
    return steps

def check_cycles(steps: list[Step], by_title: bool = False) -> None:
    if by_title:
        index = {step.title: step.id for step in steps}
        for step in steps:
            step.depends = [index.get(dep, dep) for dep in step.depends]
    graph = {step.id: step.depends for step in steps}
    state: dict[str, int] = {}

    def visit(node: str) -> None:
        if state.get(node) == 1:
            raise ValueError(f"计划存在环：{node}")
        if state.get(node) == 2:
            return
        state[node] = 1
        for dep in graph.get(node, []):
            visit(dep)
        state[node] = 2

    for node in graph:
        visit(node)
```

用仿写的 parse 把两条 Markdown 待办转成 Step，把依赖写成唯一标识。构造一个环复跑测试。再读原仓的 goal_controller_node，列表记录哪些状态会结束或继续。

仿写代码对照见 [`h:plans/parser.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/plans/parser.py)、[`h:plans/router.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/plans/router.py)、[`t:test_ch07_01_plan.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch07_01_plan.py)。

### 按顺序保存本章文件

解析得到的步骤可以交给以下入口判断是否需要计划，执行顺序仍由步骤依赖约束。

`my-agent-flow/backend/packages/harness/myagentflow/plans/router.py`

```python
"""探索预算：给「再试一次」一个硬上限。"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Strategy(str, Enum):
    """预算策略：充足时枚举、一般时启发、耗尽时停止。"""
    exhaustive = "exhaustive"    # 预算充足：可以枚举
    heuristic = "heuristic"      # 预算一般：只走最可能的路径
    stop = "stop"                # 预算耗尽：停手并汇报


@dataclass(frozen=True)
class Budget:
    """单次计划的预算：最大步数、最大秒数与已用量。"""
    max_steps: int = 20
    max_seconds: int = 600
    steps_used: int = 0
    seconds_used: int = 0


def choose(b: Budget) -> Strategy:
    """按剩余步数与剩余时间的较小比例选择策略。"""
    step_ratio = 1 - b.steps_used / max(1, b.max_steps)
    time_ratio = 1 - b.seconds_used / max(1, b.max_seconds)
    remaining = min(step_ratio, time_ratio)
    if remaining <= 0:
        return Strategy.stop
    if remaining < 0.3:
        return Strategy.heuristic
    return Strategy.exhaustive


def spend(b: Budget, steps: int = 1, seconds: int = 0) -> Budget:
    """扣减预算并返回新的 Budget，不改原对象。"""
    return Budget(b.max_steps, b.max_seconds, b.steps_used + steps, b.seconds_used + seconds)
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch07_01_plan.py -q
```

第二步依赖第一步，环被拒绝。能在 Goal 图里解释执行节点和控制器分别承担什么职责。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch07_01_plan.py`

```python
"""一、文件说明
    07/01 计划解析：依赖解析与环检测。

二、覆盖
    test_parse_dep()       `depends:` 被解析成前置步骤 id。
    test_cycle_detected()  依赖成环抛 ValueError。

三、运行
    uv run pytest tests/chapters/test_ch07_01_plan.py -q
"""

from __future__ import annotations

import pytest


def test_parse_dep():
    """`depends:` 被解析成前置步骤 id。"""
    from myagentflow.plans.parser import parse

    steps = parse("- [ ] 读代码\n- [ ] 写实现 depends: 读代码")
    assert steps[1].depends == [steps[0].id]

def test_cycle_detected():
    """依赖成环抛 ValueError。"""
    from myagentflow.plans.parser import parse

    with pytest.raises(ValueError):
        parse("- [ ] A depends: B\n- [ ] B depends: A")
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch07_01_plan.py -q
```

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch07_01_plan.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

仿写覆盖步骤解析和短路由判断。原仓的目标运行、可见状态和预算停止需要连到 Goal 入口验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
