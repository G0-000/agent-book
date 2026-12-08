# 第 07.3 章　Workflow 与 App Center

[章节目录](../README.md#章节) · [agent_learning · 工作流 DAG 与发布](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/06_practice_workflow_agent.md)

**知识点**　定义负责描述节点与依赖，运行负责解析输入、调度节点和保存结果。发布时可以先拒绝无效图。

**动手观察**　将 07 篇中两个节点连成回路，验证无节点执行；用仿写 Workflow 测试追运行结果如何关联定义。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 03.3 章建好 `backend/packages/harness/myagentflow/knowledge/owned/kg.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── plans/
    │               └── workflow.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch07_03_workflow.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

把多节点流程定义为可验证、可恢复、可重跑的工作流。

- 定义保存节点和依赖，发布校验环与参数引用，运行持有本次输入和节点状态。
- 结果成为下游输入前必须完成或显式允许降级。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`g:routers/apps.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/apps.py) → [`validate_app_definition`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_validator.py#L70) → [`start`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_runtime.py#L25) → [`continue_after_step`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_runtime.py#L40)

先修知识与实验：[agent_learning · 工作流 DAG 与发布](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/06_practice_workflow_agent.md) · [篇级代码](../../07-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A%20Agent/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

从 apps 路由看定义入口，读 validate_app_definition；运行从 start 进入 advance_dag，终态经 continue_after_step 推进新一波可执行节点。

**EvoFlow 阅读顺序**

1. [`g:routers/apps.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/apps.py)
2. [`validate_app_definition`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_validator.py#L70)
3. [`start`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_runtime.py#L25)
4. [`continue_after_step`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_runtime.py#L40)

### 3.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/plans/workflow.py` 创建或修改 `run`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch07_03_workflow.py -q`，确认中间步骤抛错即停；替换该步后可从失败处续跑到结束。

my-agent-flow/backend/packages/harness/myagentflow/plans/workflow.py

```python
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

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch07_03_workflow.py -q
```

失败后下游不执行，恢复后完成剩余步骤。再用原仓测试区分发布环拒绝、上游失败和下游接收参数。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch07_03_workflow.py`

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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch07_03_workflow.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

仿写仓覆盖串行步骤的停止与恢复。画布发布、DAG 并行、审批、节点级状态和出参聚合在 EvoFlow 有各自入口。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
