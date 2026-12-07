# 第 08 篇　自动化与主动 Agent

[上一篇](../07-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A%20Agent/README.md) · [学习路线](../README.md#学习路线) · [源码索引](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据) · [下一篇](../09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86/README.md)

学习阶段为「多功能协作」。使用固定时间和 SQLite 唯一键，让两次认领同一任务和时段只成功一次。

**本篇从哪里开始：** 打开 [08.1 Automation 定义与执行](01-Automation%20%E5%AE%9A%E4%B9%89%E4%B8%8E%E6%89%A7%E8%A1%8C/README.md)，先读知识和源码，再进入「动手复刻」。按章写完后，用下面的完整实验作对照。

## 篇级最小闭环

### 让工作流按时段执行一次

计划规则产生候选时刻。认领把时刻标准化后与任务组合成唯一键。执行结果和通知送达是两个后续状态。

**可选对照，不代替本篇验收。** 写完本篇后，把下面的代码保存到自己的 `/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab08.py`（也可从课程包同名路径复制）。保留同目录的手写 `lab00.py` 和之前各篇脚本，不覆盖它们。工作目录是 01.1 准备好的 `/Users/main/my-agent-flow/backend/`；命令按绝对路径运行你的实验文件，不需要模型密钥。

执行目录：`/tmp/evo-study-00`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run --no-project --python 3.12 python -B "/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab08.py"
```

<<< ../../public/my-agent-flow-v2/labs/lab08.py

看到 `OK 08:` 即通过文件中的断言。保持 task 和时刻不变但切换时区显示，预期第二次认领为 False。把时间推迟一分钟应允许新的认领。

## 读 EvoFlow 源码

- **Automation 定义与执行**。[`automation_task_create`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/automation_scheduler.py#L357) → [`h:persistence/automation_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/automation_repositories.py) → [`g:automation_runner.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/automation_runner.py)
- **调度器与重启补偿**。[`automation_schedule_preview`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/automation_scheduler.py#L196) → [`g:automation_runner.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/automation_runner.py) → [`h:persistence/automation_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/automation_repositories.py)
- **Heartbeat 与主动任务**。[`ProactiveEngine`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/engine.py#L141) → [`h:proactive/schedule.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/schedule.py) → [`h:proactive/runner.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/runner.py)
- **通知投递与任务管理**。[`h:proactive/push_policy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/push_policy.py) → [`h:proactive/feishu_notify.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/feishu_notify.py) → [`g:channel_result_push.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/channel_result_push.py)

按入口、数据结构、执行和回执的顺序记录关键符号。逐章的仿写文件和测试可以从[对照表](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)打开。

## 运行与验收

1. 工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`/Users/main/my-agent-flow/backend`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch08_01_automation.py tests/chapters/test_ch08_02_scheduler.py tests/chapters/test_ch08_03_heartbeat.py tests/chapters/test_ch08_04_notify.py -q
```

这个实验验证跨时区同一分钟、重复认领和重开数据库。Cron、重启补偿、心跳与通知由对应章节深入。

## 章节

| 章节 | 对应知识 |
|---|---|
| [08.1 Automation 定义与执行](./01-Automation%20%E5%AE%9A%E4%B9%89%E4%B8%8E%E6%89%A7%E8%A1%8C/README.md) | [agent_learning · 任务定义与独立执行](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/01_deployment_architecture.md) |
| [08.2 调度器与重启补偿](./02-%E8%B0%83%E5%BA%A6%E5%99%A8%E4%B8%8E%E9%87%8D%E5%90%AF%E8%A1%A5%E5%81%BF/README.md) | [agent_learning · 时段认领与补偿](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md) |
| [08.3 Heartbeat 与主动任务](./03-Heartbeat%20%E4%B8%8E%E4%B8%BB%E5%8A%A8%E4%BB%BB%E5%8A%A1/README.md) | [agent_learning · Heartbeat 与主动决策](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/04_working_memory.md) |
| [08.4 通知投递与任务管理](./04-%E9%80%9A%E7%9F%A5%E6%8A%95%E9%80%92%E4%B8%8E%E4%BB%BB%E5%8A%A1%E7%AE%A1%E7%90%86/README.md) | [agent_learning · 通知投递和收件范围](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/04_message_passing.md) |

## v1 参考

- [08-自动化与主动Agent](../../my-agent-flow/08-自动化与主动Agent/README.md)
- 用法：v1 第 08 部分：自动化、调度、heartbeat、通知。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
