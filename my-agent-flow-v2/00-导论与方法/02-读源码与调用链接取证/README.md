# 第 00.2 章　读源码与调用链接取证

[00 篇入口](../README.md#学习顺序) · [覆盖矩阵](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)

**知识点**　找到真实入口后，沿装配、调用、状态读写和返回逐步追踪。函数存在只证明代码存在；要证明路径可达，还要看到调用方。记录输入、输出和失败出口，调用链才可复查。

## 本节目标与前置

- 目标：沿一次聊天请求写出调用顺序，并区分新建运行与续接既有运行。
- 前置：先完成 [00.1](../01-Agent%20能力栈与%20EvoFlow%20功能地图/README.md#阅读步骤)。本节只读项目和测试。

## 从入口追到结果

1. 打开 `my-agent-flow/backend/app/gateway/routers/chat.py`，从 `chat` 找到请求校验、运行登记和初始状态。
2. 沿 `_initial_state` 进入 `my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/graph.py` 的 `build_graph`。
3. 顺着 `call_model`、条件边和 `call_tools`，记录模型输入、工具调用参数和工具结果回执。
4. 继续到 `my-agent-flow/backend/packages/harness/myagentflow/runtime/streaming.py`，再回到 Router 的 SSE 回调，确认结果怎样交给客户端。
5. 找每一步对应的测试；测试只证明它实际断言的行为。

| 顺序 | 入口或实现 | 输入 → 输出 | 重点检查 |
|---|---|---|---|
| 1 | `my-agent-flow/backend/app/gateway/routers/chat.py::chat` | HTTP 请求 → 已登记的运行 | 同线程并发冲突的响应 |
| 2 | `chat.py::_initial_state` → `agents/lead_agent/graph.py::build_graph` | 持久化消息与本轮输入 → 图状态 | 检查点和消息表不是同一状态 |
| 3 | `graph.py::call_model` | 消息和工具 schema → AIMessage | 仅有工具调用时才进入工具节点 |
| 4 | `graph.py::call_tools` → `tools/executor.py` → `tools/registry.py` | 工具名、参数 → ToolMessage | 回执保留原 tool-call ID |
| 5 | `runtime/streaming.py` → `chat.py` SSE 回调 | 图事件 → SSE | 文本、工具、取消和错误走各自事件 |

仿写项目当前由 `POST /api/chat` 创建并流式返回一次运行；本项目没有独立的运行续接 GET 路由。沿代码核对 HTTP 方法、输入和返回，不要把上游产品的路径写成本项目已有能力。

## 阅读步骤

1. 按表从 `chat` 入口向下读，每一步写一行“调用方、被调函数、输入、返回、失败出口”。
2. 在条件边处确认判断依据；在工具结果处确认 `tool_call_id` 如何配对。
3. 从本章测试部分选对应入口用例，核对用例断言，不把函数名搜索结果当成调用证据。

[下一节：00.3 学习契约与验收方法](../03-学习契约与验收方法/README.md#阅读步骤) · [00 篇导航](../README.md)
