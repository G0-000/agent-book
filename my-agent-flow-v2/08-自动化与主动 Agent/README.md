# 第 08 篇　自动化与主动 Agent

[上一篇](../07-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A%20Agent/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86/README.md)

## 本篇对应的代码

[分支 篇08-自动化与主动-Agent](https://github.com/G0-000/AgentFlowBot/tree/%E7%AF%8708-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8-Agent) 保存 08.1–08.7 全部 7 章完成后的累计代码。[固定正文](https://github.com/G0-000/agent-book/tree/b288eb2c05de61b8f05e8b69d647acf33194da90/my-agent-flow-v2/08-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8%20Agent) · [固定代码 df0a1f21](https://github.com/G0-000/AgentFlowBot/tree/df0a1f2152deddbf45803acfca694cbd644f5ed4) · [各篇版本总表](../按篇检出代码.md)。

1. 在 AgentFlowBot 仓库切到本篇。

```sh
git switch 篇08-自动化与主动-Agent
```

2. 进入该分支的 `backend` 目录，运行全部离线回归。固定版本的历史验收为 414 项。下文 08.2 的显式规则时区和按原分钟认领实验在此后补入，复建新实验请用当前正文。

```sh
uv run --locked pytest -q
```

正文从空目录手写时沿用 `my-agent-flow/backend` 作为目录名。使用篇分支时，后文所有该目录下的命令都在 `AgentFlowBot/backend` 执行。两个包在同一 Python 环境中，累计数包含前六篇及跨篇检索工作流。

学习阶段为「多功能协作」。在 [08.2](02-调度器与重启补偿/README.md#window) 先区分本分钟是否到期、窗口内有几个候选、谁取得原分钟的认领权，再读运行结果。

**本篇从哪里开始：** 打开 [08.1 Automation 定义与执行](01-Automation%20%E5%AE%9A%E4%B9%89%E4%B8%8E%E6%89%A7%E8%A1%8C/README.md)，先读知识和源码，再按章内顺序完成实现步骤并运行对应测试。

## 先学原理，再写代码

先读[《时间调度投递与背压》](../知识进阶/08-时间调度投递与背压.md)，建立本篇输入输出、调用链、设计取舍与故障定位方法；再按下方章节累积实现。专题中的进阶方案会明确标出，不能将其当作已实现能力。

## 运行与验收

以下为当前正文的篇末分组练习，合计 91 项。按第二工程从基线累建到 08.7，累计预期 177 项。逐章累建时，请查[本篇各章的定向全集、卡片选例与累计回归](../00-总览/过程记录/逐章验证入口.md#stage-08-1)。

1. 工作目录：现有仿写项目 `my-agent-flow/backend`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`my-agent-flow/backend`

```bash
uv run pytest tests/chapters/test_ch08_01_automation.py tests/chapters/test_ch08_02_scheduler.py tests/test_automation_scheduler_slot_claim.py tests/chapters/test_ch08_03_heartbeat.py tests/chapters/test_ch08_04_notify.py -q
```

按当前正文，这组测试验证东京与 UTC 规则、跨日与夏令时、有限漏点、重复认领和重开数据库。通知部分另核对三轮回调、业务键范围及回执中断后的重复落件。Cron、重启补偿、心跳与通知由对应章节深入。

2. 在同一后端目录运行持久投递实验，观察满载拒绝、收据丢失后阻塞以及重启后的到期时刻。

```bash
uv run pytest tests/chapters/test_ch08_05_delivery.py -q
```

3. 核实人工决议、并发、回滚及零额外发送。

```bash
uv run pytest tests/chapters/test_ch08_06_reconciliation.py -q
```

4. 核对提交窗口、到期接管和终态读回。

```bash
uv run pytest tests/chapters/test_slot_runs.py -q
```

## 章节

| 章节 | 对应知识 |
|---|---|
| [08.1 Automation 定义与执行](./01-Automation%20%E5%AE%9A%E4%B9%89%E4%B8%8E%E6%89%A7%E8%A1%8C/README.md) | [agent_learning · 任务定义与独立执行](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/01_deployment_architecture.md) |
| [08.2 调度器与重启补偿](./02-%E8%B0%83%E5%BA%A6%E5%99%A8%E4%B8%8E%E9%87%8D%E5%90%AF%E8%A1%A5%E5%81%BF/README.md) | [agent_learning · 区分受理、消费和结果落库](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md) |
| [08.3 Heartbeat 与主动任务](./03-Heartbeat%20%E4%B8%8E%E4%B8%BB%E5%8A%A8%E4%BB%BB%E5%8A%A1/README.md) | [agent_learning · 工作记忆与状态背景](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/04_working_memory.md) |
| [08.4 通知投递与任务管理](./04-%E9%80%9A%E7%9F%A5%E6%8A%95%E9%80%92%E4%B8%8E%E4%BB%BB%E5%8A%A1%E7%AE%A1%E7%90%86/README.md) | [agent_learning 22.8 · 重试与副作用](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md#L1184-L1201) |
| [08.5 有界投递队列与受控退避](./05-有界投递队列与受控退避/README.md) | 按作用域保存投递，确定未发送后才按时重试 |
| [08.6 投递队列人工对账](./06-投递队列人工对账/README.md) | 仅对回调已结束的 `uncertain` 核证，提交决议和审计后释放容量 |
| [08.7 时隙与持久运行交接](07-%E6%97%B6%E9%9A%99%E4%B8%8E%E6%8C%81%E4%B9%85%E8%BF%90%E8%A1%8C%E4%BA%A4%E6%8E%A5/README.md) | 认领和待计算输入同事务保存，旧代写回受限 |

## v1 参考

- [08-自动化与主动Agent](../../my-agent-flow/08-自动化与主动Agent/README.md)
- 用法：v1 第 08 部分：自动化、调度、heartbeat、通知。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。

## 逐章学习卡

- [08.1　Automation 定义与执行](01-Automation%20%E5%AE%9A%E4%B9%89%E4%B8%8E%E6%89%A7%E8%A1%8C/%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.1.md)
- [08.2　调度器与重启补偿](02-%E8%B0%83%E5%BA%A6%E5%99%A8%E4%B8%8E%E9%87%8D%E5%90%AF%E8%A1%A5%E5%81%BF/%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.2.md)
- [08.3　Heartbeat 与主动任务](03-Heartbeat%20%E4%B8%8E%E4%B8%BB%E5%8A%A8%E4%BB%BB%E5%8A%A1/%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.3.md)
- [08.4　通知投递与任务管理](04-%E9%80%9A%E7%9F%A5%E6%8A%95%E9%80%92%E4%B8%8E%E4%BB%BB%E5%8A%A1%E7%AE%A1%E7%90%86/%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.4.md)
- [08.5　有界投递队列与受控退避](05-%E6%9C%89%E7%95%8C%E6%8A%95%E9%80%92%E9%98%9F%E5%88%97%E4%B8%8E%E5%8F%97%E6%8E%A7%E9%80%80%E9%81%BF/%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.5.md)
- [08.6　投递队列人工对账](06-%E6%8A%95%E9%80%92%E9%98%9F%E5%88%97%E4%BA%BA%E5%B7%A5%E5%AF%B9%E8%B4%A6/%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.6.md)
- [08.7 时隙与持久运行交接](07-%E6%97%B6%E9%9A%99%E4%B8%8E%E6%8C%81%E4%B9%85%E8%BF%90%E8%A1%8C%E4%BA%A4%E6%8E%A5/%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.7.md)
