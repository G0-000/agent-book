# 第 05 篇　长期记忆与资产

[上一篇](../04-%E8%BF%90%E8%A1%8C%E7%8A%B6%E6%80%81%E4%B8%8E%E6%8C%81%E4%B9%85%E5%8C%96/README.md) · [学习路线](../README.md#学习路线) · [源码索引](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据) · [下一篇](../06-%E7%9F%A5%E8%AF%86%E5%BA%93%E4%B8%8E%E4%BB%A3%E7%A0%81%E7%90%86%E8%A7%A3/README.md)

学习阶段为「逐个加功能」。加入工作区、用户、字段名组成的记忆键，保存偏好值和出处。

**本篇从哪里开始：** 打开 [05.1 长期记忆写入：atom 与 namespace](01-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E5%86%99%E5%85%A5%EF%BC%9Aatom%20%E4%B8%8E%20namespace/README.md)，先读知识和源码，再进入「动手复刻」。按章写完后，用下面的完整实验作对照。

## 篇级最小闭环

### 让助手记住已确认的偏好

作用域决定谁能回忆，来源帮助更新与复核。短期历史组织当前请求，长期记忆面向跨会话的可复用事实。

**可选对照，不代替本篇验收。** 写完本篇后，把下面的代码保存到自己的 `/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab05.py`（也可从课程包同名路径复制）。保留同目录的手写 `lab00.py` 和之前各篇脚本，不覆盖它们。工作目录是 01.1 准备好的 `/Users/main/my-agent-flow/backend/`；命令按绝对路径运行你的实验文件，不需要模型密钥。

执行目录：`/tmp/evo-study-00`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run --no-project --python 3.12 python -B "/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab05.py"
```

<<< ../../public/my-agent-flow-v2/labs/lab05.py

看到 `OK 05:` 即通过文件中的断言。给第二个用户保存同名 style，再更新原用户的值。两人的结果须独立，原用户的来源也要一同更新。

## 读 EvoFlow 源码

- **长期记忆写入：atom 与 namespace**。[`h:memory/namespaces.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/memory/namespaces.py) → [`h:memory/store.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/memory/store.py) → [`h:memory/document_codec.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/memory/document_codec.py)
- **召回、快照与注入**。[`h:memory/facade.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/memory/facade.py) → [`h:memory/recall_snapshot.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/memory/recall_snapshot.py) → [`h:agents/middlewares/memory_middleware.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/middlewares/memory_middleware.py)
- **异步抽取与更新队列**。[`h:agents/memory/queue.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/memory/queue.py) → [`h:agents/memory/updater.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/memory/updater.py) → [`h:agents/middlewares/memory_middleware.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/middlewares/memory_middleware.py)

按入口、数据结构、执行和回执的顺序记录关键符号。逐章的仿写文件和测试可以从[对照表](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)打开。

## 运行与验收

1. 工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`/Users/main/my-agent-flow/backend`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch04_01_memory.py tests/chapters/test_ch05_02_injection.py tests/chapters/test_ch05_04_worker.py tests/chapters/test_ch05_05_artifacts.py -q
```

这个实验验证内存中的作用域、来源和覆盖行为。原仓落盘、召回快照与后台队列在对应章节定位。

## 章节

| 章节 | 对应知识 |
|---|---|
| [05.1 长期记忆写入：atom 与 namespace](./01-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E5%86%99%E5%85%A5%EF%BC%9Aatom%20%E4%B8%8E%20namespace/README.md) | [agent_learning · 长期条目与命名空间](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/03_long_term_memory.md) |
| [05.2 召回、快照与注入](./02-%E5%8F%AC%E5%9B%9E%E3%80%81%E5%BF%AB%E7%85%A7%E4%B8%8E%E6%B3%A8%E5%85%A5/README.md) | [agent_learning · 召回快照与注入](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/05_practice_memory_agent.md) |
| [05.3 巩固、冲突与治理](./03-%E5%B7%A9%E5%9B%BA%E3%80%81%E5%86%B2%E7%AA%81%E4%B8%8E%E6%B2%BB%E7%90%86/README.md) | [agent_learning · 巩固和事实冲突](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/03_long_term_memory.md) |
| [05.4 异步抽取与更新队列](./04-%E5%BC%82%E6%AD%A5%E6%8A%BD%E5%8F%96%E4%B8%8E%E6%9B%B4%E6%96%B0%E9%98%9F%E5%88%97/README.md) | [agent_learning · 异步队列和重试](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md) |
| [05.5 产物、事项与反思](./05-%E4%BA%A7%E7%89%A9%E3%80%81%E4%BA%8B%E9%A1%B9%E4%B8%8E%E5%8F%8D%E6%80%9D/README.md) | [agent_learning · 产物、待办和反思记录](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_planning/04_reflection.md) |

## v1 参考

- [04-记忆与长期资产](../../my-agent-flow/04-记忆与长期资产/README.md)
- 用法：v1 第 04 部分：短期/长期记忆、巩固、资产/事项。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
