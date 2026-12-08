# 第 07.1 章　Plan 解析与目标图

[章节目录](../README.md#章节) · [agent_learning · 计划与执行状态](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_planning/07_plan_and_execute.md)

**知识点**　计划表达任务步骤和依赖，执行层决定何时领取、重试或结束。结构化计划可以先校验再进入图。

**动手观察**　在 07 篇给一个 step 引用未声明依赖，观察它在任何工作开始前失败；再追原仓计划如何进入目标图。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 01.1 章建好 `backend/packages/harness/myagentflow/knowledge/chunker.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── plans/
    │               └── parser.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch07_01_plan.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

把可读计划转成依赖图，理解目标 Agent 的停止条件。

- Plan 表达承诺的步骤与依赖。
- DAG 用边描述前置关系，必须拒绝环。
- Goal 在运行时评估完成、阻塞或额度边界。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`g:routers/plans.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/plans.py) → [`load_bound_main_task_plan`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/plan_on_task.py#L15) → [`make_goal_graph`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/goal/goal_graph.py#L205) → [`evaluate_goal`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/goal/goal_controller.py#L36)

先修知识与实验：[agent_learning · 计划与执行状态](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_planning/07_plan_and_execute.md) · [篇级代码](../../07-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A%20Agent/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

原仓从 plans 路由与绑定任务计划读到执行前的数据，再沿 make_goal_graph 和 evaluate_goal 看 Goal 的循环和停止判定。两条链路分别标入口。

**EvoFlow 阅读顺序**

1. [`g:routers/plans.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/plans.py)
2. [`load_bound_main_task_plan`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/plan_on_task.py#L15)
3. [`make_goal_graph`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/goal/goal_graph.py#L205)
4. [`evaluate_goal`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/goal/goal_controller.py#L36)

### 3.1 本章实现步骤

在 `my-agent-flow/backend/packages/harness/myagentflow/plans/parser.py` 新建模块，粘贴下方完整实现：先定义步骤数据类型与 Markdown 解析规则，再把标题依赖转换成步骤 ID 并检查环。之后从仓库根目录运行章节测试，确认依赖解析与环拒绝。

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

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch07_01_plan.py -q
```

第二步依赖第一步，环被拒绝。能在 Goal 图里解释执行节点和控制器分别承担什么职责。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch07_01_plan.py`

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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch07_01_plan.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

仿写覆盖步骤解析和短路由判断。原仓的目标运行、可见状态和预算停止需要连到 Goal 入口验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
