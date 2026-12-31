# 第 07 篇　编排与多 Agent

[上一篇](../06-%E7%9F%A5%E8%AF%86%E5%BA%93%E4%B8%8E%E4%BB%A3%E7%A0%81%E7%90%86%E8%A7%A3/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../08-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8%20Agent/README.md)

## 本篇对应的代码

[分支 篇07-编排与多-Agent](https://github.com/G0-000/AgentFlowBot/tree/%E7%AF%8707-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A-Agent) 保存 07.1–07.8 全部 8 章完成后的累计代码。[固定正文](https://github.com/G0-000/agent-book/tree/b288eb2c05de61b8f05e8b69d647acf33194da90/my-agent-flow-v2/07-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A%20Agent) · [固定代码 676d13fc](https://github.com/G0-000/AgentFlowBot/tree/676d13fcce09ff051ee4d6d0fbaea974bf5e7754) · [各篇版本总表](../按篇检出代码.md)。

1. 在 AgentFlowBot 仓库切到本篇。

```sh
git switch 篇07-编排与多-Agent
```

2. 进入该分支的 `backend` 目录，运行全部离线回归。固定版历史记录为 336 项通过。

```sh
uv run --locked pytest -q
```

**当前正文与固定版**　[07.4 摘要与原件](04-子代理、隔离与结果汇总/README.md#summary-evidence)新增 `tests/chapters/test_subagent_summary.py` 中的 3 项。[07.7 第二次尝试对账](07-跨进程恢复与副作用对账/README.md#second-attempt)再增加 4 项。固定版保留原来的本篇 75 项、整合累计 336 项，请配套使用固定正文。按当前正文从第二工程基线手写时，07.4 章末 46 项，07.7 定向 21 项、累计 70 项，07.8 篇末 86 项（修订前 82 项），均不计第一工程。

正文从空目录手写时沿用 `my-agent-flow/backend` 作为目录名。使用篇分支时，后文所有该目录下的命令都在 `AgentFlowBot/backend` 执行。两个包在同一 Python 环境中，累计数包含前六篇及跨篇检索工作流。

学习阶段为「多功能协作」。先把任务拆成有依赖的节点，校验后串行执行；动作默认按零参数调用；在 input_steps 中标记的节点接收按直接前置 ID 分组的产物副本，07.3 的局部恢复复用对象内成功值。07.7 给运行分配稳定 ID，跨进程读取已提交产物，遇到结果未知的外部动作先对账。

**本篇从哪里开始：** 打开 [07.1 Plan 解析与目标图](01-Plan%20%E8%A7%A3%E6%9E%90%E4%B8%8E%E7%9B%AE%E6%A0%87%E5%9B%BE/README.md)，先读知识和源码，再按章内顺序完成实现步骤并运行对应测试。

先走 [06.6 → 07.1 第二工程起点](01-Plan%20解析与目标图/README.md#second-project)。两边分别回归；完成基线后，在 my-agent-flow/backend 逐章累建到 08.7。09.1 接续检查点、聊天归档与恢复。

## 先学原理，再写代码

先读[《规划协作与副作用控制》](../知识进阶/07-规划协作与副作用控制.md)，建立本篇输入输出、调用链、设计取舍与故障定位方法；再按下方章节累积实现。专题中的进阶方案会明确标出，不能将其当作已实现能力。

## 运行与验收

以下为篇末分组练习。逐章累建时，请查[本篇各章的定向全集、卡片选例与累计回归](../00-总览/过程记录/逐章验证入口.md#stage-07-1)。

1. 工作目录：现有仿写项目 `my-agent-flow/backend`。运行本篇后端测试，覆盖未知和歧义引用、工作流实际入参、执行状态与原件核实、子任务作用域、异步清理的三种出口和对端回执（使用替身与测试数据）：

执行目录：`my-agent-flow/backend`

```bash
uv run pytest tests/chapters/test_ch07_01_plan.py tests/chapters/test_plan_references.py tests/chapters/test_workflow_plan_entry.py tests/chapters/test_ch07_02_ledger.py tests/chapters/test_ch07_03_workflow.py tests/chapters/test_ch07_4_entry.py tests/chapters/test_subagent_summary.py tests/chapters/test_scoped_delegation.py tests/chapters/test_delegation_cleanup.py tests/chapters/test_ch07_5_entry.py tests/chapters/test_peer_receipt.py tests/chapters/test_ch07_05_idempotency.py -q
```

07.3 通过 `input_steps` 显式选择接收直接依赖产物的节点；未选中的动作按零参数调用。自动推断哪些函数应接收哪些产物仍属扩展。

2. 在 `my-agent-flow/backend` 验证持久路线。观察终态重复、参数冲突和未确认写入后的处理。再按[手动实验](07-跨进程恢复与副作用对账/README.md#replay)比较两份完全相同的收据，解释第 2 次中断后为什么要重新取证。

```bash
uv run pytest tests/chapters/test_ch07_07_durable.py tests/chapters/test_durable_plan_entry.py -q
```

3. 在 `my-agent-flow/backend` 核对到期边界、进程退出与同名接管。

```bash
uv run pytest tests/chapters/test_durable_task_ledger.py -q
```

## 章节

| 章节 | 对应知识 |
|---|---|
| [07.1 Plan 解析与目标图](./01-Plan%20%E8%A7%A3%E6%9E%90%E4%B8%8E%E7%9B%AE%E6%A0%87%E5%9B%BE/README.md) | [agent_learning · 计划与执行状态](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_planning/07_plan_and_execute.md) |
| [07.2 协作账本与任务中心](./02-%E5%8D%8F%E4%BD%9C%E8%B4%A6%E6%9C%AC%E4%B8%8E%E4%BB%BB%E5%8A%A1%E4%B8%AD%E5%BF%83/README.md) | [agent_learning · 责任人与协作账本](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/03_role_assignment.md) |
| [07.3 Workflow 与 App Center](./03-Workflow%20%E4%B8%8E%20App%20Center/README.md) | [agent_learning · 工作流 DAG 与发布](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/06_practice_workflow_agent.md) |
| [07.4 子代理、隔离与结果汇总](./04-%E5%AD%90%E4%BB%A3%E7%90%86%E3%80%81%E9%9A%94%E7%A6%BB%E4%B8%8E%E7%BB%93%E6%9E%9C%E6%B1%87%E6%80%BB/README.md) | [agent_learning · 子代理输入与隔离](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/04_supervisor_vs_decentralized.md) |
| [07.5 多 Agent 通信与 A2A](./05-%E5%A4%9A%20Agent%20%E9%80%9A%E4%BF%A1%E4%B8%8E%20A2A/README.md) | [agent_learning · A2A 消息与任务交换](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/02_a2a_protocol.md) |
| [07.6 失败恢复与幂等](./06-%E5%A4%B1%E8%B4%A5%E6%81%A2%E5%A4%8D%E4%B8%8E%E5%B9%82%E7%AD%89/README.md) | [agent_learning · 幂等键与失败恢复](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md) |
| [07.7 跨进程恢复与副作用对账](./07-跨进程恢复与副作用对账/README.md) | 调用意图、产物提交、稳定业务键与接收方对账 |
| [07.8 持久任务账本与认领代次](08-持久任务账本与认领代次/README.md) | 工作进程竞争、认领代次与同库结果 |

## v1 参考

- [06-委派隔离与危险操作治理](../../my-agent-flow/06-委派隔离与危险操作治理/README.md)
- 用法：v1 第 06/07 部分：委派、权限、计划、ledger、workflow。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。

## 逐章学习卡

- [07.1　Plan 解析与目标图](01-Plan%20%E8%A7%A3%E6%9E%90%E4%B8%8E%E7%9B%AE%E6%A0%87%E5%9B%BE/%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.1.md)
- [07.2　协作账本与任务中心](02-%E5%8D%8F%E4%BD%9C%E8%B4%A6%E6%9C%AC%E4%B8%8E%E4%BB%BB%E5%8A%A1%E4%B8%AD%E5%BF%83/%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.2.md)
- [07.3　Workflow 与 App Center](03-Workflow%20%E4%B8%8E%20App%20Center/%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.3.md)
- [07.4　子代理、隔离与结果汇总](04-%E5%AD%90%E4%BB%A3%E7%90%86%E3%80%81%E9%9A%94%E7%A6%BB%E4%B8%8E%E7%BB%93%E6%9E%9C%E6%B1%87%E6%80%BB/%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.4.md)
- [07.5　多 Agent 通信与 A2A](05-%E5%A4%9A%20Agent%20%E9%80%9A%E4%BF%A1%E4%B8%8E%20A2A/%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.5.md)
- [07.6　失败恢复与幂等](06-%E5%A4%B1%E8%B4%A5%E6%81%A2%E5%A4%8D%E4%B8%8E%E5%B9%82%E7%AD%89/%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.6.md)
- [07.7　跨进程恢复与副作用对账](07-%E8%B7%A8%E8%BF%9B%E7%A8%8B%E6%81%A2%E5%A4%8D%E4%B8%8E%E5%89%AF%E4%BD%9C%E7%94%A8%E5%AF%B9%E8%B4%A6/%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.7.md)
- [07.8　持久任务账本与认领代次](08-持久任务账本与认领代次/学习卡-07.8.md)
