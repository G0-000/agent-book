# 第 00.1 章　Agent 能力栈与 EvoFlow 功能地图

[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · 模型与 Harness](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_harness/01_what_is_harness.md)

**知识点**　模型根据输入给出结果，Harness 决定给它哪些消息、何时调用工具、何时结束，以及如何把结果交还调用方。

**动手观察**　运行 00 篇实验后换一条用户消息，把输入、模型边界、输出三处圈出来，再查原仓的 Gateway 入口和图配置分别属于哪一层。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

读完能从一次回答定位 HTTP、Agent 图、模型和流式输出的边界。

- 模型把消息变成回答或工具请求。
- 图决定下一步和停止条件。
- 线程保存跨轮次状态，运行则对应其中一次执行。
- SSE 将执行过程投影给客户端。

## 2. 最小调用链

仿写仓的 `POST /api/chat` 校验 `ChatIn`、构造本轮输入、调用 Agent 图，再封装 SSE。EvoFlow 从 Gateway 路由装配查到 LangGraph 挂载，由 `backend/langgraph.json` 将 `lead_agent` 指向 `make_lead_agent`。

**EvoFlow 阅读顺序**

1. [`create_app`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/app/gateway/app.py#L343)
2. [`g:router_registry.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/app/gateway/router_registry.py)
3. [`backend/langgraph.json`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/langgraph.json)
4. [`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1025)

## 3. 仿写与练习

读 chat 的入参和 StreamingResponse，记下 thread_id 和用户文本分别去哪。再到 graph.py 找模型节点，最后对照测试中的 HTTP 请求和事件断言。

仿写代码对照见 [`g:routers/chat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/chat.py)、[`t:test_ch01_02_r0_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch01_02_r0_e2e.py)。

## 4. 测试

在仿写仓的 `backend/` 运行。

```bash
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py -q
```

画出 HTTP → 状态 → 图 → 模型 → SSE，给每条边标数据名。运行 HTTP 用例并在输出里找到结束事件。

## 5. 完整化

仿写仓用单路由展示最小链路。EvoFlow 的运行代理、会话管理和 v4 投影在 04、09 篇继续展开。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
