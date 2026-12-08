# 第 07.3 章　Workflow 与 App Center



[章节目录](../README.md#章节) · [agent_learning · 工作流 DAG 与发布](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/06_practice_workflow_agent.md)

**知识点**　定义负责描述节点与依赖，运行负责解析输入、调度节点和保存结果。发布时可以先拒绝无效图。

**动手观察**　将 07 篇中两个节点连成回路，验证无节点执行；用仿写 Workflow 测试追运行结果如何关联定义。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

把多节点流程定义为可验证、可恢复、可重跑的工作流。

- 定义保存节点和依赖，发布校验环与参数引用，运行持有本次输入和节点状态。
- 结果成为下游输入前必须完成或显式允许降级。

## 2. 最小调用链

从 apps 路由看定义入口，读 validate_app_definition；运行从 start 进入 advance_dag，终态经 continue_after_step 推进新一波可执行节点。

**EvoFlow 阅读顺序**

1. [`g:routers/apps.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/apps.py)
2. [`validate_app_definition`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_validator.py#L70)
3. [`start`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_runtime.py#L25)
4. [`continue_after_step`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_runtime.py#L40)

### 本章实现：03-Workflow 与 App Center {#implementation}

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/plans/workflow.py` 创建或修改 `run`，将紧接着的代码写入该模块；从仓库根目录运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_ch07_03_workflow.py -q`，确认中间步骤抛错即停；替换该步后可从失败处续跑到结束。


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

## 3. 仿写与练习

给仿写 Workflow 放两个步骤，让第一步第一次失败。按测试检查失败时的中间态，然后恢复。对照原仓发布定义时的节点校验、运行时的波次推进和表单参数引用。

仿写代码对照见 [`h:plans/workflow.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/plans/workflow.py)、[`t:test_ch07_03_workflow.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch07_03_workflow.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch07_03_workflow.py -q
```

失败后下游不执行，恢复后完成剩余步骤。再用原仓测试区分发布环拒绝、上游失败和下游接收参数。

## 5. 完整化

仿写仓覆盖串行步骤的停止与恢复。画布发布、DAG 并行、审批、节点级状态和出参聚合在 EvoFlow 有各自入口。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
