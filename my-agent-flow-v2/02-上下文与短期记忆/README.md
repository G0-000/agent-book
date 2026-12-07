# 第 02 篇　上下文与短期记忆

[上一篇](../01-%E6%9C%80%E5%B0%8F%E5%8F%AF%E8%BF%90%E8%A1%8C%20Agent/README.md) · [学习路线](../README.md#学习路线) · [源码索引](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据) · [下一篇](../03-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8/README.md)

学习阶段为「逐个加功能」。长对话里优先保留系统规则、本轮问题和最近完整一轮。

**本篇从哪里开始：** 打开 [02.1 Context Window 与预算](01-Context%20Window%20%E4%B8%8E%E9%A2%84%E7%AE%97/README.md)，先读知识和源码，再进入「动手复刻」。按章写完后，用下面的完整实验作对照。

## 篇级最小闭环

### 给对话加上下文预算

窗口上限约束实际能送给模型的内容，生产里通常按 token 估算并预留输出。练习按字符计费，便于手算，裁剪单位是一对完整历史消息。

**可选对照，不代替本篇验收。** 写完本篇后，把下面的代码保存到自己的 `/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab02.py`（也可从课程包同名路径复制）。保留同目录的手写 `lab00.py` 和之前各篇脚本，不覆盖它们。工作目录是 01.1 准备好的 `/Users/main/my-agent-flow/backend/`；命令按绝对路径运行你的实验文件，不需要模型密钥。

执行目录：`/tmp/evo-study-00`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run --no-project --python 3.12 python -B "/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab02.py"
```

<<< ../../public/my-agent-flow-v2/labs/lab02.py

看到 `OK 02:` 即通过文件中的断言。把 limit 从 18 改到 17，预期最近这对消息一起从保留列表消失。把 limit 改到 10 时应拒绝装配。

## 读 EvoFlow 源码

- **Context Window 与预算**。[`h:context/model_request_token_estimate.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/context/model_request_token_estimate.py) → [`h:context/capability_token_estimate.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/context/capability_token_estimate.py) → [`h:context/tool_tokens.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/context/tool_tokens.py)
- **短期记忆：全量、滑窗、摘要**。[`h:context/working_memory.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/context/working_memory.py) → [`ThreadState`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/thread_state.py#L77) → [`h:config/working_memory_config.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/config/working_memory_config.py)
- **压缩、自动续写与再注入**。[`h:agents/compaction_trigger.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/compaction_trigger.py) → [`h:agents/context_compaction_core.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/context_compaction_core.py) → [`h:agents/middlewares/context_compaction_middleware.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/middlewares/context_compaction_middleware.py)

按入口、数据结构、执行和回执的顺序记录关键符号。逐章的仿写文件和测试可以从[对照表](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)打开。

## 运行与验收

1. 工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`/Users/main/my-agent-flow/backend`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch03_04_budget.py tests/chapters/test_ch02_01_layered.py tests/chapters/test_ch02_02_short_term.py tests/chapters/test_ch02_03_compaction.py -q
```

这个实验验证预算边界与轮次结构。实际 tokenizer、工具消息预算、摘要质量和注入规则分别在对应章节对照。

## 章节

| 章节 | 对应知识 |
|---|---|
| [02.1 Context Window 与预算](./01-Context%20Window%20%E4%B8%8E%E9%A2%84%E7%AE%97/README.md) | [agent_learning · 输入预算与输出预留](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_context_engineering/02_context_window.md) |
| [02.2 短期记忆：全量、滑窗、摘要](./02-%E7%9F%AD%E6%9C%9F%E8%AE%B0%E5%BF%86%EF%BC%9A%E5%85%A8%E9%87%8F%E3%80%81%E6%BB%91%E7%AA%97%E3%80%81%E6%91%98%E8%A6%81/README.md) | [agent_learning · 滑窗与完整轮次](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/02_short_term_memory.md) |
| [02.3 压缩、自动续写与再注入](./03-%E5%8E%8B%E7%BC%A9%E3%80%81%E8%87%AA%E5%8A%A8%E7%BB%AD%E5%86%99%E4%B8%8E%E5%86%8D%E6%B3%A8%E5%85%A5/README.md) | [agent_learning · 压缩与再注入](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_context_engineering/03_long_horizon.md) |
| [02.4 上下文注入与提示注入防御](./04-%E4%B8%8A%E4%B8%8B%E6%96%87%E6%B3%A8%E5%85%A5%E4%B8%8E%E6%8F%90%E7%A4%BA%E6%B3%A8%E5%85%A5%E9%98%B2%E5%BE%A1/README.md) | [agent_learning · 外部内容的信任边界](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/01_prompt_injection.md) |

## v1 参考

- [03-工具深化与上下文控制](../../my-agent-flow/03-工具深化与上下文控制/README.md)
- 用法：v1 第 03 部分：工具中间件与上下文预算；第 04 部分：记忆注入。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
