# 第 00.2 章　读源码与调用链接取证

[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · 沿请求追调用链](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_intro/03_architecture.md)

**知识点**　先找到可以实际触发的入口，再追注册、执行与结果。这条顺序能把「文件里有一个函数」落实为「用户请求能走到该函数」。

**动手观察**　运行入口测试，在纸上写出客户端、Gateway、图与事件的四段关系。每段标记一个可观察字段。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

从一个真实请求追到写库或调用模型的位置，并为图中的每条边找到源码证据。

- 装配证明谁提供依赖，调用点证明参数怎么传，测试证明指定输入下的可观察行为。
- 持久化回放需要区分服务端事件序号和客户端最后收到的序号。

## 2. 最小调用链

先在 Gateway 查路由装配，再看 LangGraph 续接流和 v4 持久回放。用仿写仓的 `/api/chat` 和 HTTP 测试练习同样的方法，记录两次相同线程的请求传递了哪些历史消息。

**EvoFlow 阅读顺序**

1. [`g:router_registry.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/app/gateway/router_registry.py)
2. [`g:routers/langgraph_proxy.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/app/gateway/routers/langgraph_proxy.py)
3. [`g:v4/durable_replay.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/app/gateway/v4/durable_replay.py)

## 3. 仿写与练习

写一张五节点表，每行写入口函数、调用目标、标识符、状态写入和失败出口。用 rg -n 按符号查调用方，把重试与重连两条边分别记录。

仿写代码对照见 [`g:routers/chat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/chat.py)、[`h:runtime/events.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/runtime/events.py)、[`t:test_ch01_02_r0_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch01_02_r0_e2e.py)。

## 4. 测试

在仿写仓的 `backend/` 运行。

```bash
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py -q
```

用 SSE 测试的事件序号和结束事件复核你的表。指出一次断线会导致哪一段重放，以及单靠路由是否能证明跨进程恢复。

## 5. 完整化

仿写的事件测试提供本地可重复的结果。v4 持久回放、投影和跨进程的前提需要分别在 04.3 验证。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
