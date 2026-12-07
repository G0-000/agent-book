# 第 07.1 章　Plan 解析与目标图

> 当前重编排状态：章内知识/代码描述与下方测试结果属于历史记录，本轮未复跑本章测试；文章拆分和导航不代表本章已验收。当前统计见[覆盖矩阵](../../重编排框架与覆盖矩阵.md#四类进度账本)；本人学习进度待本人确认。


[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · 计划与执行状态](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_planning/07_plan_and_execute.md)

**知识点**　计划表达任务步骤和依赖，执行层决定何时领取、重试或结束。结构化计划可以先校验再进入图。

**动手观察**　在 07 篇给一个 step 引用未声明依赖，观察它在任何工作开始前失败；再追原仓计划如何进入目标图。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

把可读计划转成依赖图，理解目标 Agent 的停止条件。

- Plan 表达承诺的步骤与依赖。
- DAG 用边描述前置关系，必须拒绝环。
- Goal 在运行时评估完成、阻塞或额度边界。

## 2. 最小调用链

原仓从 plans 路由与绑定任务计划读到执行前的数据，再沿 make_goal_graph 和 evaluate_goal 看 Goal 的循环和停止判定。两条链路分别标入口。

**EvoFlow 阅读顺序**

1. [`g:routers/plans.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/plans.py)
2. [`load_bound_main_task_plan`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/plan_on_task.py#L15)
3. [`make_goal_graph`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/goal/goal_graph.py#L205)
4. [`evaluate_goal`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/goal/goal_controller.py#L36)

## 动手复刻

本节的实作步骤已独立成文：[打开独立实作文章](./动手实现.md)。旧的 `#动手复刻` 锚点保留，旧链接仍可到达本入口。
## 3. 仿写与练习

用仿写的 parse 把两条 Markdown 待办转成 Step，把依赖写成唯一标识。构造一个环复跑测试。再读原仓的 goal_controller_node，列表记录哪些状态会结束或继续。

仿写代码对照见 [`h:plans/parser.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/plans/parser.py)、[`h:plans/router.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/plans/router.py)、[`t:test_ch07_01_plan.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch07_01_plan.py)。

## 4. 测试

工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。

执行目录：`/Users/main/my-agent-flow/backend`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch07_01_plan.py -q
```

第二步依赖第一步，环被拒绝。能在 Goal 图里解释执行节点和控制器分别承担什么职责。

## 5. 完整化

仿写覆盖步骤解析和短路由判断。原仓的目标运行、可见状态和预算停止需要连到 Goal 入口验证。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
