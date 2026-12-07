# 第 07.2 章　协作账本与任务中心

> 当前重编排状态：章内知识/代码描述与下方测试结果属于历史记录，本轮未复跑本章测试；文章拆分和导航不代表本章已验收。当前统计见[覆盖矩阵](../../重编排框架与覆盖矩阵.md#四类进度账本)；本人学习进度待本人确认。


[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · 责任人与协作账本](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/03_role_assignment.md)

**知识点**　多角色协作需要记录任务、负责人、当前状态与交付物。账本让重启或换执行者后仍能查进度。

**动手观察**　运行账本用例，整理派发和状态迁移的字段；沿原仓任务路由查身份在哪里参与授权。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

给任务认领、上报、回收与可见性定义状态转换。

- 账本保存可恢复状态，工作者用版本或租约守护认领，任务投影供页面读取。
- 授权执行发生在状态推进之前。

## 2. 最小调用链

从 tasks 路由查任务入口，再读 ProjectStorage、authorize_execution 和 task_reclaim，记录谁能改状态以及过期记录何时回收。

**EvoFlow 阅读顺序**

1. [`g:routers/tasks.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/tasks.py)
2. [`ProjectStorage`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/storage.py#L132)
3. [`h:collab/authorize_execution.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/authorize_execution.py)
4. [`h:collab/task_reclaim.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/task_reclaim.py)

## 动手复刻

本节的实作步骤已独立成文：[打开独立实作文章](./动手实现.md)。旧的 `#动手复刻` 锚点保留，旧链接仍可到达本入口。
## 3. 仿写与练习

让两名本地工作者尝试认领同一任务，按仿写的 ledger 测试推进版本和时间。读 items 作用域获取逻辑，列出任务账本和用户事项各自持有的数据。

仿写代码对照见 [`h:collab/ledger.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/collab/ledger.py)、[`h:items/service.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/items/service.py)、[`t:test_ch07_02_ledger.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch07_02_ledger.py)。

## 4. 测试

工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。

执行目录：`/Users/main/my-agent-flow/backend`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch07_02_ledger.py -q
```

双领失败，过期后能重领。检查旧工作者继续上报时应得到的结果，并为权限不足的入口列独立验收。

## 5. 完整化

既有测试覆盖双领和回收。组织授权、员工验收、任务看板和回收后的端到端推进在 EvoFlow 分别沿任务入口学习。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
