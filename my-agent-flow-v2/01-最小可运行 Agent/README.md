# 第 01 篇　最小可运行 Agent

[上一篇](../00-%E5%AF%BC%E8%AE%BA%E4%B8%8E%E6%96%B9%E6%B3%95/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../02-%E4%B8%8A%E4%B8%8B%E6%96%87%E4%B8%8E%E7%9F%AD%E6%9C%9F%E8%AE%B0%E5%BF%86/README.md)

## 本篇对应的代码

[分支 篇01-最小可运行-Agent](https://github.com/G0-000/AgentFlowBot/tree/%E7%AF%8701-%E6%9C%80%E5%B0%8F%E5%8F%AF%E8%BF%90%E8%A1%8C-Agent) 保存 01.1–01.6 全部 6 章完成后的累计代码。[固定正文](https://github.com/G0-000/agent-book/tree/b288eb2c05de61b8f05e8b69d647acf33194da90/my-agent-flow-v2/01-%E6%9C%80%E5%B0%8F%E5%8F%AF%E8%BF%90%E8%A1%8C%20Agent) · [固定代码 75f456bd](https://github.com/G0-000/AgentFlowBot/tree/75f456bde078ee3d7ceae72cfc59901d0198239c) · [各篇版本总表](../按篇检出代码.md)。

1. 在 AgentFlowBot 仓库切到本篇。

```sh
git switch 篇01-最小可运行-Agent
```

2. 进入该分支的 `backend` 目录，运行全部离线回归。本次 60 项通过。

```sh
uv run --locked pytest -q
```

学习阶段为「最小闭环」。让助手收到 release 后请求 read_note，应用执行工具并回传，模型拿到结果再回答。

**本篇从哪里开始：** 打开 [01.1 配置与模型调用](01-%E9%85%8D%E7%BD%AE%E4%B8%8E%E6%A8%A1%E5%9E%8B%E8%B0%83%E7%94%A8/README.md)，先读知识和源码，再按章内顺序完成实现步骤并运行对应测试。

## 运行与验收

本篇的验收对象是手写工程 `AgentFlowBot`，基准是 `EvoFlow`（只读）。课程校验快照为 v1.3.70；本仓当前已是 v1.4.0，个别行号小幅漂移，核对口径见 [00-总览 源码版本口径](../00-总览.md#从空目录开始)。01.1–01.6 全部落地（原门槛 48 项，新增同步 2 项、流式 10 项回归，累计 60 项）。

在 AgentFlowBot/backend 中依次验证。

1. 运行累计测试，期望 60 项通过。

```bash
make test
```

2. 检查全部 Python 文件，期望输出 All checks passed!。

```bash
make lint
```

| 章 | 验收看到什么 | 状态 |
|---|---|---|
| 01.1 | `make test` 11 passed；`make ask q="你好"` 打 `echo: 你好` | ✅ |
| 01.2 | 17 passed；`ask --thread t1` 两次后 `history t1` 出 seq 1..4 | ✅ |
| 01.3 | 25 passed；`build_system_prompt()` 484 字符、带记忆 543 字符 | ✅ |
| 01.4 | 32 passed；`make run q="你好"` 走图打 `echo: 你好`，state 只有 human/ai | ✅ |
| 01.5 | 40 passed；工具结果回灌成 `human/ai/tool/ai`，2 轮上限收手 | ✅ |
| 01.6 | 60 passed；`make stream q="你好"` 打 start/delta/end 三条 SSE | ✅ |

每章都以「能跑出上表那一行」为过关线；数字对不上就别进下一章。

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
