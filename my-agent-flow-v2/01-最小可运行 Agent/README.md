# 第 01 篇　最小可运行 Agent

[上一篇](../00-%E5%AF%BC%E8%AE%BA%E4%B8%8E%E6%96%B9%E6%B3%95/README.md) · [学习路线](../README.md#学习路线) · [源码索引](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据) · [下一篇](../02-%E4%B8%8A%E4%B8%8B%E6%96%87%E4%B8%8E%E7%9F%AD%E6%9C%9F%E8%AE%B0%E5%BF%86/README.md)

学习阶段为「最小闭环」。让助手收到 release 后请求 read_note，应用执行工具并回传，模型拿到结果再回答。

**本篇从哪里开始：** 打开 [01.1 配置与模型调用](01-%E9%85%8D%E7%BD%AE%E4%B8%8E%E6%A8%A1%E5%9E%8B%E8%B0%83%E7%94%A8/README.md)，先读知识和源码，再进入「动手复刻」。按章写完后，用下面的完整实验作对照。

## 篇级最小闭环

### 写出第一次工具闭环

模型输出 Call，工具由程序执行。Result.call_id 关联响应与原调用，max_calls 限制执行次数。两个分支可以分别断言成功和提前结束。

**可选对照，不代替本篇验收。** 写完本篇后，把下面的代码保存到自己的 `/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab01.py`（也可从课程包同名路径复制）。保留同目录的手写 `lab00.py` 和之前各篇脚本，不覆盖它们。工作目录是 01.1 准备好的 `/Users/main/my-agent-flow/backend/`；命令按绝对路径运行你的实验文件，不需要模型密钥。

执行目录：`/tmp/evo-study-00`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run --no-project --python 3.12 python -B "/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab01.py"
```

<<< ../../public/my-agent-flow-v2/labs/lab01.py

看到 `OK 01:` 即通过文件中的断言。将 read_note 从注册表移除，再将 max_calls 设为 0。分别观察错误回灌和终止异常。

## 读 EvoFlow 源码

- **配置与模型调用**。[`h:config/app_config.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/config/app_config.py) → [`h:config/models_yaml.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/config/models_yaml.py) → [`h:models/factory.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/models/factory.py)
- **单轮 Agent 图**。[`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021) → [`h:agents/lead_agent/graph_cache.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/graph_cache.py)
- **工具调用循环**。[`h:tools/tools.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/tools.py) → [`h:tools/tool_catalog.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/tool_catalog.py) → [`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021)
- **流式输出、重试与中断**。[`g:routers/langgraph_proxy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/langgraph_proxy.py) → [`g:agui_stream_encode.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/agui_stream_encode.py) → [`h:cancellation/task_cancellation.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/cancellation/task_cancellation.py)

按入口、数据结构、执行和回执的顺序记录关键符号。逐章的仿写文件和测试可以从[对照表](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)打开。

## 运行与验收

1. 工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`/Users/main/my-agent-flow/backend`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch01_02_graph.py tests/chapters/test_ch01_05_tool_loop.py tests/chapters/test_ch01_06_e2e.py -q
```

这个实验验证工具注册、执行、结果回灌和停止。流式事件和真实模型选工具能力需要各自的用例。

## 章节

| 章节 | 对应知识 |
|---|---|
| [01.1 配置与模型调用](./01-%E9%85%8D%E7%BD%AE%E4%B8%8E%E6%A8%A1%E5%9E%8B%E8%B0%83%E7%94%A8/README.md) | [agent_learning · 模型请求和 Provider](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_llm/04_api_basics.md) |
| [01.2 消息、会话与 ThreadState](./02-%E6%B6%88%E6%81%AF%E3%80%81%E4%BC%9A%E8%AF%9D%E4%B8%8E%20ThreadState/README.md) | [agent_learning · 消息角色与状态合并](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/02_core_concepts.md) |
| [01.3 Prompt 组装与指令层级](./03-Prompt%20%E7%BB%84%E8%A3%85%E4%B8%8E%E6%8C%87%E4%BB%A4%E5%B1%82%E7%BA%A7/README.md) | [agent_learning · Prompt 与上下文来源](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_llm/02_prompt_engineering.md) |
| [01.4 单轮 Agent 图](./04-%E5%8D%95%E8%BD%AE%20Agent%20%E5%9B%BE/README.md) | [agent_learning · 图与停止条件](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/04_conditional_routing.md) |
| [01.5 工具调用循环](./05-%E5%B7%A5%E5%85%B7%E8%B0%83%E7%94%A8%E5%BE%AA%E7%8E%AF/README.md) | [agent_learning · Function Calling 与调用 ID](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_tools/02_function_calling.md) |
| [01.6 流式输出、重试与中断](./06-%E6%B5%81%E5%BC%8F%E8%BE%93%E5%87%BA%E3%80%81%E9%87%8D%E8%AF%95%E4%B8%8E%E4%B8%AD%E6%96%AD/README.md) | [agent_learning · SSE、结束、取消](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/04_streaming_concurrency.md) |

## v1 参考

- [01-最小闭环](../../my-agent-flow/01-最小闭环/README.md)
- 用法：v1 第 01 部分：最小 Agent 图、消息、工具、端到端测试。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
