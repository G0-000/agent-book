# 第 07.3 章　Workflow 与 App Center

[章节目录](../README.md#章节) · [agent_learning · 工作流 DAG 与发布](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/06_practice_workflow_agent.md)

**知识点**　定义负责描述节点与依赖，运行负责解析输入、调度节点和保存结果。发布时可以先拒绝无效图。

**动手观察**　将 07 篇中两个节点连成回路，验证无节点执行；用仿写 Workflow 测试追运行结果如何关联定义。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线与已完成的前序章节，在 `my-agent-flow/backend` 同一工程中按本页目录树新建/修改文件。01–02 的 `AgentFlowBot` 代码不是本工程依赖；尚未学习的后续章节不作前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/plans/` 中的 `workflow.py`。
- `tests/chapters/` 中的 `test_ch07_03_workflow.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

把多节点流程定义为可验证、可恢复、可重跑的工作流。

- 定义保存节点和依赖，发布校验环与参数引用，运行持有本次输入和节点状态。
- 结果成为下游输入前必须完成或显式允许降级。

### 原理与调用逻辑：节点只接收它声明的依赖

Workflow.from_plan先检查图，再把动作按依赖拓扑排序；当前调用fn()，没有自动向节点注入依赖产物。扩展时可增加只包含显式依赖结果的输入映射，使每个节点输入可解释、便于局部重跑；不要无条件传入全部历史。

**带着问题实现：** 让前置节点抛异常，检查下游是否错误启动；让两个分支产生同名字段，核对合并规则是否明确。异步节点还需在事件循环内正确等待，不能把协程对象当结果。

跨章节原理见[《规划协作与副作用控制》](../../知识进阶/07-规划协作与副作用控制.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

先用 07.1 的 parse 得到 Step 列表，按步骤 ID 绑定可调用函数，再用 Workflow.from_plan 校验并排序。任一依赖缺失、步骤重复或图中存在环时，发布阶段就会报错。run 顺序执行，resume_from 只接受上次失败的位置。这个练习的历史保存在当前对象；跨进程恢复需要持久的运行记录。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/plans/workflow.py` 创建或修改 `run`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch07_03_workflow.py -q`，确认中间步骤抛错即停；替换该步后可从失败处续跑到结束。

my-agent-flow/backend/packages/harness/myagentflow/plans/workflow.py

```python
"""流程（Workflow）：一组有序步骤 + 一次执行记录。"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from typing import Any

from myagentflow.plans.parser import Step


@dataclass
class StepResult:
    """一步的执行结果：成功与否、输出、错误。"""
    name: str
    ok: bool
    output: Any = None
    error: str | None = None


@dataclass
class Workflow:
    """顺序执行步骤并记录历史；某步失败即停。"""
    name: str
    steps: list[tuple[str, Callable[[], Any]]] = field(default_factory=list)
    history: list[StepResult] = field(default_factory=list)

    _failed_index: int | None = field(default=None, init=False, repr=False)

    @classmethod
    def from_plan(cls, name: str, plan: list[Step],
                  actions: dict[str, Callable[[], Any]]) -> Workflow:
        """把 07.1 的步骤 ID 绑定到本地函数。全部校验通过后才生成可执行流程。"""
        nodes = {step.id: step for step in plan}
        if len(nodes) != len(plan):
            raise ValueError("计划中有重复步骤 ID")
        order = TopologicalSorter()
        for step in plan:
            missing = set(step.depends) - nodes.keys()
            if missing:
                raise ValueError(f"{step.id} 缺少前置步骤 {sorted(missing)}")
            if step.id not in actions:
                raise ValueError(f"{step.id} 尚未绑定可执行函数")
            if not callable(actions[step.id]):
                raise TypeError(f"{step.id} 绑定的对象不可调用")
            order.add(step.id, *step.depends)
        try:
            # 先耗尽迭代器，使环在发布阶段暴露；此处不调用任何业务函数。
            sequence = list(order.static_order())
        except CycleError as exc:
            raise ValueError("工作流存在依赖环") from exc
        return cls(name, [(nodes[node].title, actions[node]) for node in sequence])

    def run(self) -> list[StepResult]:
        """显式开启一轮，从第一步运行；此前的尝试留在 history 供核对。"""
        return self._execute_from(0)

    def resume_from(self, index: int) -> list[StepResult]:
        """仅可重试最近的失败步；拒绝跳过依赖或重复执行已经成功的副作用。"""
        if self._failed_index is None or index != self._failed_index:
            raise ValueError(f"可恢复的失败步骤为 {self._failed_index}，收到 {index}")
        return self._execute_from(index)

    def _execute_from(self, start: int) -> list[StepResult]:
        # 游标表示当前未完成的工作，history 表示每次尝试，因此不能用历史行数推算游标。
        self._failed_index = None
        for index in range(start, len(self.steps)):
            name, fn = self.steps[index]
            try:
                output = fn()
            except Exception as exc:
                self.history.append(StepResult(name, False, error=str(exc)))
                self._failed_index = index
                break
            self.history.append(StepResult(name, True, output))
        return self.history
```

给仿写 Workflow 放两个步骤，让第一步第一次失败。按测试检查失败时的中间态，然后恢复。对照原仓发布定义时的节点校验、运行时的波次推进和表单参数引用。

仿写代码对照见 [`h:plans/workflow.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/plans/workflow.py)、[`t:test_ch07_03_workflow.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch07_03_workflow.py)。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch07_03_workflow.py -q
```

失败后下游不执行，恢复后完成剩余步骤。再用原仓测试区分发布环拒绝、上游失败和下游接收参数。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch07_03_workflow.py`

```python
"""一、文件说明
    07/03 工作流：失败即停、从失败步续跑。

二、覆盖
    test_stop_and_resume()  中间步骤抛错即停；替换该步后可从失败处续跑到结束。

三、运行
    uv run pytest tests/chapters/test_ch07_03_workflow.py -q
"""

from __future__ import annotations

def test_stop_and_resume():
    """中间步骤抛错即停；替换该步后可从失败处续跑到结束。"""
    from myagentflow.plans.workflow import Workflow

    calls = []
    w = Workflow("w", [
        ("a", lambda: calls.append("a") or 1),
        ("b", lambda: 1 / 0),
        ("c", lambda: calls.append("c") or 3),
    ])
    w.run()
    assert calls == ["a"]                 # c 没执行
    assert w.history[-1].ok is False

    w.steps[1] = ("b", lambda: calls.append("b") or 2)
    w.resume_from(1)
    assert calls == ["a", "b", "c"]


def test_resume_cannot_skip_or_repeat_side_effect():
    """只有最近失败的那一步可续跑。历史同时保留失败与后来成功的两次尝试。"""
    import pytest
    from myagentflow.plans.workflow import Workflow

    calls = []
    flow = Workflow("入库", [("审阅", lambda: calls.append("审阅")),
                            ("写入", lambda: 1 / 0), ("通知", lambda: calls.append("通知"))])
    flow.run()
    for wrong in (0, 2, -1):
        with pytest.raises(ValueError):
            flow.resume_from(wrong)
    flow.steps[1] = ("写入", lambda: calls.append("写入"))
    assert [r.ok for r in flow.resume_from(1)] == [True, False, True, True]
    with pytest.raises(ValueError):
        flow.resume_from(1)
    assert calls == ["审阅", "写入", "通知"]


def test_compile_plan_validates_before_side_effects():
    """先声明终点再声明起点，验证执行按依赖排序；依赖缺失、成环或函数缺失均不运行。"""
    import pytest
    from myagentflow.plans.parser import Step, parse
    from myagentflow.plans.workflow import Workflow

    called = []
    actions = {"s1": lambda: called.append("发布"), "s2": lambda: called.append("审阅")}
    plan = parse("- [ ] 发布 depends: 审阅\n- [ ] 审阅")
    flow = Workflow.from_plan("上线", plan, actions)
    assert called == []
    assert [item.name for item in flow.run()] == ["审阅", "发布"]
    assert called == ["审阅", "发布"]
    for invalid in ([Step("s1", "发布", ["missing"])],
                    [Step("s1", "发布", ["s2"]), Step("s2", "审阅", ["s1"])],
                    [Step("s3", "未实现")], [Step("s1", "一"), Step("s1", "二")]):
        with pytest.raises(ValueError):
            Workflow.from_plan("无效定义", invalid, actions)
    assert called == ["审阅", "发布"]
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch07_03_workflow.py -q
```

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch07_03_workflow.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

本章覆盖串行步骤的停止与恢复；画布发布、DAG 并行、审批、节点状态和出参聚合未在本章实现。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
