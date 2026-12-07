# 第 07 篇　编排与多 Agent

[上一篇](../06-%E7%9F%A5%E8%AF%86%E5%BA%93%E4%B8%8E%E4%BB%A3%E7%A0%81%E7%90%86%E8%A7%A3/README.md) · [学习路线](../README.md#学习路线) · [源码索引](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据) · [下一篇](../08-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8%20Agent/README.md)

学习阶段为「多功能协作」。拆成 research 与 draft 两个节点，草稿只能收到显式依赖的结果。

**本篇从哪里开始：** 打开 [07.1 Plan 解析与目标图](01-Plan%20%E8%A7%A3%E6%9E%90%E4%B8%8E%E7%9B%AE%E6%A0%87%E5%9B%BE/README.md)，先读知识和源码，再进入「动手复刻」。按章写完后，用下面的完整实验作对照。

## 篇级最小闭环

### 把检索和写作编进一个工作流

DAG 的边同时表达顺序和数据依赖。先验图再执行，可以在发生副作用前发现循环或不存在的父节点。

**可选对照，不代替本篇验收。** 写完本篇后，把下面的代码保存到自己的 `/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab07.py`（也可从课程包同名路径复制）。保留同目录的手写 `lab00.py` 和之前各篇脚本，不覆盖它们。工作目录是 01.1 准备好的 `/Users/main/my-agent-flow/backend/`；命令按绝对路径运行你的实验文件，不需要模型密钥。

执行目录：`/tmp/evo-study-00`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run --no-project --python 3.12 python -B "/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab07.py"
```

<<< ../../public/my-agent-flow-v2/labs/lab07.py

看到 `OK 07:` 即通过文件中的断言。调换字典里的节点声明顺序，结果应一致。把 research 改成依赖 draft，预期 CycleError。用缺失节点名检验依赖校验。

## 读 EvoFlow 源码

- **Plan 解析与目标图**。[`g:routers/plans.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/plans.py) → [`load_bound_main_task_plan`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/plan_on_task.py#L15) → [`make_goal_graph`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/goal/goal_graph.py#L205)
- **Workflow 与 App Center**。[`g:routers/apps.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/apps.py) → [`validate_app_definition`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_validator.py#L70) → [`start`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_runtime.py#L25)
- **子代理、隔离与结果汇总**。[`get_subagent_config`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/subagents/registry.py#L106) → [`h:subagents/executor.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/subagents/executor.py) → [`h:subagents/runtime_guard.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/subagents/runtime_guard.py)
- **失败恢复与幂等**。[`h:collab/runner_epoch.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/runner_epoch.py) → [`h:collab/workflow_reconciler.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_reconciler.py) → [`retry_wave`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_runtime.py#L54)

按入口、数据结构、执行和回执的顺序记录关键符号。逐章的仿写文件和测试可以从[对照表](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)打开。

## 运行与验收

1. 工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`/Users/main/my-agent-flow/backend`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch07_01_plan.py tests/chapters/test_ch07_02_ledger.py tests/chapters/test_ch07_03_workflow.py tests/chapters/test_ch07_05_idempotency.py -q
```

这个实验验证两个本地节点的次序、数据传递和非法图处理。子代理隔离、跨服务 A2A、失败补偿需要各自的入口证据。

## 章节

| 章节 | 对应知识 |
|---|---|
| [07.1 Plan 解析与目标图](./01-Plan%20%E8%A7%A3%E6%9E%90%E4%B8%8E%E7%9B%AE%E6%A0%87%E5%9B%BE/README.md) | [agent_learning · 计划与执行状态](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_planning/07_plan_and_execute.md) |
| [07.2 协作账本与任务中心](./02-%E5%8D%8F%E4%BD%9C%E8%B4%A6%E6%9C%AC%E4%B8%8E%E4%BB%BB%E5%8A%A1%E4%B8%AD%E5%BF%83/README.md) | [agent_learning · 责任人与协作账本](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/03_role_assignment.md) |
| [07.3 Workflow 与 App Center](./03-Workflow%20%E4%B8%8E%20App%20Center/README.md) | [agent_learning · 工作流 DAG 与发布](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/06_practice_workflow_agent.md) |
| [07.4 子代理、隔离与结果汇总](./04-%E5%AD%90%E4%BB%A3%E7%90%86%E3%80%81%E9%9A%94%E7%A6%BB%E4%B8%8E%E7%BB%93%E6%9E%9C%E6%B1%87%E6%80%BB/README.md) | [agent_learning · 子代理输入与隔离](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/04_supervisor_vs_decentralized.md) |
| [07.5 多 Agent 通信与 A2A](./05-%E5%A4%9A%20Agent%20%E9%80%9A%E4%BF%A1%E4%B8%8E%20A2A/README.md) | [agent_learning · A2A 消息与任务交换](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/02_a2a_protocol.md) |
| [07.6 失败恢复与幂等](./06-%E5%A4%B1%E8%B4%A5%E6%81%A2%E5%A4%8D%E4%B8%8E%E5%B9%82%E7%AD%89/README.md) | [agent_learning · 幂等键与失败恢复](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md) |

## v1 参考

- [06-委派隔离与危险操作治理](../../my-agent-flow/06-委派隔离与危险操作治理/README.md)
- 用法：v1 第 06/07 部分：委派、权限、计划、ledger、workflow。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
