# 第 00.3 章　学习契约与验收方法

[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · 把现象写成断言](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/01_evaluation_methods.md)

**知识点**　验收可以从稳定输入、预期状态和断言开始。只看最终文本，会漏掉工具次数、错误回执与会话隔离。

**动手观察**　给 00 篇实验补一条只有 system 消息的用例，断言明确报错；随后比较仿写仓的 HTTP 断言和图断言检查了什么。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

从一条验收语句反推最小测试、边界测试和入口回归。

- 组件测试适合检查分支和数据结构，入口测试检查装配和协议。
- 替身模型让工具选择和失败路径可重复。
- 一个测试通过只证明它断言的行为。

## 2. 最小调用链

替身产生一次工具调用 → 图执行工具 → 工具结果回灌 → 模型结束；最后用演示脚本验证平时运行的入口。

**EvoFlow 阅读顺序**

1. [`ThreadState`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/packages/harness/evoflow/agents/thread_state.py#L77)
2. [`t:test_gateway_http.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/tests/test_gateway_http.py)

## 3. 仿写与练习

在练习分支做一个最小红绿实验。先把工具循环用例的一项预期改成错误值，观察失败位置，再还原。然后在同一用例标出模型请求和工具结果的边界。

仿写代码对照见 [`t:test_ch01_05_tool_loop.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch01_05_tool_loop.py)、[`t:test_ch01_02_r0_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch01_02_r0_e2e.py)、[`t:test_demos.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_demos.py)。

## 4. 测试

在仿写仓的 `backend/` 运行。

```bash
uv run pytest tests/chapters/test_ch01_05_tool_loop.py tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_demos.py -q
```

工具循环及演示脚本测试通过。用一句话说明它们各自观测了什么输出，记录命令和实际结果。

## 5. 完整化

替身覆盖确定性逻辑，真实模型和供应商协议在 01.1 与 09.2 验证。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
