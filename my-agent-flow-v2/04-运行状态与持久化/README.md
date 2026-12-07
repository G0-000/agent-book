# 第 04 篇　运行状态与持久化

[上一篇](../03-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8/README.md) · [学习路线](../README.md#学习路线) · [源码索引](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据) · [下一篇](../05-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E4%B8%8E%E8%B5%84%E4%BA%A7/README.md)

学习阶段为「逐个加功能」。将一轮 answer、done 放进 SQLite，用新对象从指定游标读出剩余事件。

**本篇从哪里开始：** 打开 [04.1 消息与会话持久化](01-%E6%B6%88%E6%81%AF%E4%B8%8E%E4%BC%9A%E8%AF%9D%E6%8C%81%E4%B9%85%E5%8C%96/README.md)，先读知识和源码，再进入「动手复刻」。按章写完后，用下面的完整实验作对照。

## 篇级最小闭环

### 让输出在重启后可回读

run_id 定位运行，sequence 定位事件。事务提交一组终止事件，游标查询只取更大的序号。会话历史和图检查点有不同的查询目标。

**可选对照，不代替本篇验收。** 写完本篇后，把下面的代码保存到自己的 `/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab04.py`（也可从课程包同名路径复制）。保留同目录的手写 `lab00.py` 和之前各篇脚本，不覆盖它们。工作目录是 01.1 准备好的 `/Users/main/my-agent-flow/backend/`；命令按绝对路径运行你的实验文件，不需要模型密钥。

执行目录：`/tmp/evo-study-00`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run --no-project --python 3.12 python -B "/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab04.py"
```

<<< ../../public/my-agent-flow-v2/labs/lab04.py

看到 `OK 04:` 即通过文件中的断言。依次把 after 改成 0、1、2，分别断言读到两条、一条和零条。再换一个 run_id 核对隔离。

## 读 EvoFlow 源码

- **消息与会话持久化**。[`g:routers/chat_sessions.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/chat_sessions.py) → [`h:persistence/chat_session_service.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/chat_session_service.py) → [`h:persistence/session_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/session_repositories.py)
- **Checkpoint 与恢复**。[`h:agents/checkpointer/provider.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/checkpointer/provider.py) → [`h:agents/checkpointer/omit_transcript.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/checkpointer/omit_transcript.py) → [`h:agents/checkpointer/thread_state_reader.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/checkpointer/thread_state_reader.py)
- **运行生命周期与事件**。[`h:session_execution/lifecycle.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/session_execution/lifecycle.py) → [`g:routers/runs.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/runs.py) → [`g:v4/durable_replay.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/v4/durable_replay.py)

按入口、数据结构、执行和回执的顺序记录关键符号。逐章的仿写文件和测试可以从[对照表](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)打开。

## 运行与验收

1. 工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`/Users/main/my-agent-flow/backend`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch04_01_readback.py tests/chapters/test_ch02_01_checkpointer.py tests/chapters/test_ch02_02_lifecycle.py tests/chapters/test_ch04_04_shares_api.py -q
```

这个实验验证已提交事件的重开与回放。实时写入、取消和图节点恢复由相应的原仓或仿写测试覆盖。

## 章节

| 章节 | 对应知识 |
|---|---|
| [04.1 消息与会话持久化](./01-%E6%B6%88%E6%81%AF%E4%B8%8E%E4%BC%9A%E8%AF%9D%E6%8C%81%E4%B9%85%E5%8C%96/README.md) | [agent_learning · 会话读写契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/02_api_service.md) |
| [04.2 Checkpoint 与恢复](./02-Checkpoint%20%E4%B8%8E%E6%81%A2%E5%A4%8D/README.md) | [agent_learning · Checkpoint 与继续执行](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/05_human_in_the_loop.md) |
| [04.3 运行生命周期与事件](./03-%E8%BF%90%E8%A1%8C%E7%94%9F%E5%91%BD%E5%91%A8%E6%9C%9F%E4%B8%8E%E4%BA%8B%E4%BB%B6/README.md) | [agent_learning · 状态机和事件序号](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/05_observability.md) |
| [04.4 分享、导出与一致性](./04-%E5%88%86%E4%BA%AB%E3%80%81%E5%AF%BC%E5%87%BA%E4%B8%8E%E4%B8%80%E8%87%B4%E6%80%A7/README.md) | [agent_learning · 分享读模型与撤销](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/04_data_protection.md) |

## v1 参考

- [02-持久化与运行生命周期](../../my-agent-flow/02-持久化与运行生命周期/README.md)
- 用法：v1 第 02 部分：checkpointer、生命周期、CLI、share。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
