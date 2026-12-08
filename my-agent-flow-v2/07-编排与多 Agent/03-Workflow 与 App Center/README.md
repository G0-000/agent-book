# 第 07.3 章　Workflow 与 App Center

[章节目录](../README.md#章节) · [agent_learning · 工作流 DAG 与发布](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/06_practice_workflow_agent.md)

**知识点**　定义负责描述节点与依赖，运行负责解析输入、调度节点和保存结果。发布时可以先拒绝无效图。

**动手观察**　将 07 篇中两个节点连成回路，验证无节点执行；用仿写 Workflow 测试追运行结果如何关联定义。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**：沿用01.1建立的同一练习工程与环境；本章需要的新模块按本页§2顺序创建。尚未学习的后续章节不作为前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章目录结构**（相对练习根目录；“本章新建/修改”为本页步骤，“本章正文测试”为可保存测试，其余为前文依赖）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── plans/
    │               └── workflow.py ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch07_03_workflow.py ← 本章正文测试
```

> **复现状态**：本章尚未完成逐章空目录复现；具体缺口见逐章审计。

## 1. 功能与知识点

把多节点流程定义为可验证、可恢复、可重跑的工作流。

- 定义保存节点和依赖，发布校验环与参数引用，运行持有本次输入和节点状态。
- 结果成为下游输入前必须完成或显式允许降级。

## 2. 最小实现 {#implementation}

从 apps 路由看定义入口，读 validate_app_definition；运行从 start 进入 advance_dag，终态经 continue_after_step 推进新一波可执行节点。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/plans/workflow.py` 创建或修改 `run`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch07_03_workflow.py -q`，确认中间步骤抛错即停；替换该步后可从失败处续跑到结束。

my-agent-flow/backend/packages/harness/myagentflow/plans/workflow.py

```python
# 文件职责：workflow.py；本段实现“2.1 本章实现步骤”涉及的输入、输出和边界处理。
    def run(self) -> list[StepResult]:
        for name, fn in self.steps:
            try:
                out = fn()
                self.history.append(StepResult(name, True, out))
            except Exception as exc:
                self.history.append(StepResult(name, False, error=str(exc)))
                break                    # 失败即停：后面的步骤依赖前面的结果
        return self.history
```

给仿写 Workflow 放两个步骤，让第一步第一次失败。按测试检查失败时的中间态，然后恢复。对照原仓发布定义时的节点校验、运行时的波次推进和表单参数引用。

仿写代码对照见 [`h:plans/workflow.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/plans/workflow.py)、[`t:test_ch07_03_workflow.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch07_03_workflow.py)。

## 3. 内嵌测试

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
```

## 4. 验收

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch07_03_workflow.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

本章覆盖串行步骤的停止与恢复；画布发布、DAG 并行、审批、节点状态和出参聚合未在本章实现。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
