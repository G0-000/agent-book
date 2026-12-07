# 第 00.2 章　读源码与调用链接取证



[00 篇入口](../README.md#篇级最小闭环) · [覆盖矩阵](../../重编排框架与覆盖矩阵.md) · [agent_learning：架构与调用链](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_intro/03_architecture.md)

**知识点**　找到实际入口后，顺着装配、调用、状态读写和返回逐步追踪。函数存在只证明代码存在；入口可达性要看注册和调用点，行为要看分支及对应测试。逐条记录输入、输出和失败出口，调用关系才可复查。

## 本节目标与前置

- 目标：写出 `reply(messages)`，从消息列表末尾向前找到最近一条 user 消息并返回 assistant 消息。
- 前置：00.1 的 `Message` 类已写入并通过导入断言；Python 3.12。
- 项目根与工作目录：`/tmp/evo-study-00/`。
- 变更方式：在 `public/my-agent-flow-v2/labs/lab00.py` **文件末尾追加**函数；保留 00.1 的 import、类型别名与类。

## 源码依据与调用关系

源码路径：`/Users/main/EvoFlow/backend/packages/harness/evoflow/agents/lead_agent/agent.py`。模块级父 helper `_extract_user_question_from_configurable(cfg)`（L192）内部定义 `_extract_from_any`（L195）和嵌套函数 `_extract_latest_human_from_messages(messages)`（L225）；后者不是模块级符号，不能从模块单独导入。父函数在 `make_lead_agent(config, runtime)` 中 L1247 调用它读取 configurable，所得 `user_question` 在 L1540 传给 `apply_prompt_template`，其函数 docstring 将用途描述为从 configurable 提取当前用户输入供 prompt logging；本源码调用点把值传给 `apply_prompt_template`，不是图运行时对话消息的通用选择器。

`cfg` 是配置字典，父 helper 按固定优先级读取 `evf_user_question`、`user_message`、`user_input`、`input`、`query`、`question`、`prompt`、`latest_user_message`、`messages`、`input_messages`。递归提取支持非空字符串、字典中 `text/content/query/question/prompt` 字段，以及 `messages/input_messages` 列表。嵌套 `_extract_latest_human_from_messages` 从尾部扫描：字典仅当 `role` 或 `type` 为 `human/user` 时才显式提取字段或 content；但列表里的非空字符串分支不检查角色，会直接返回该字符串。列表无匹配 human 文本时，`_extract_from_any` 还有逐项提取并拼接的 fallback。最终返回首个非空提取字符串，找不到则返回空字符串。它是 configurable 的 best-effort 输入抽取 helper。

源码行锚：[父 helper `_extract_user_question_from_configurable` L192](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L192)、[递归 helper `_extract_from_any` L195](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L195)、[嵌套 `_extract_latest_human_from_messages` L225](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L225)、[make_lead_agent 调用 L1247](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1247)、[传入提示模板 L1540](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1540)。

本练习的 `reply(messages: list[Message])` 是刻意严格的教学实现：只接受自定义 `Message`，只取最近 `role == "user"`，无 user 时抛 `ValueError`，成功正文固定为 `Received: ...`。这些行为不同于上游 configurable helper，不能当作上游复刻。

本练习把这一取消息思想缩成确定性函数：调用方给 `messages` → `reply` 逆序检查 `role` → 找到最近的 `user` 后读 `text` → 构造 assistant `Message` 并返回。若没有 user 消息，抛出 `ValueError`。本练习不处理多模态内容，不抽取复杂消息块，也不调用模型。

产品级调用链已分别列出首次 POST、ASGI 挂载、图配置分发与 GET 续接；不能把 GET 续接写成首次执行入口。

## 动手复刻

本节的实作步骤已独立成文：[打开独立实作文章](./动手实现.md)。旧的 `#动手复刻` 锚点保留，旧链接仍可到达本入口。
## 从产品入口读调用链

1. 从 `backend/app/gateway/app.py:create_app` 看应用装配。
2. 到 [`backend/app/gateway/router_registry.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/router_registry.py) 看路由挂载。
3. 从目标 Router 追输入解析与图调用。
4. 到 Agent 工厂、图节点、模型或工具实现追状态变化。
5. 再找响应编码、持久化与异常映射；相应测试只对它实际断言的行为提供证据。

记录时用表格写每条边的“调用方 → 被调函数、传入字段、返回/副作用、失败出口、验证它的测试”。`rg` 查到符号不等于调用链已经证明；要读到注册和真实调用点。

[下一节：00.3 学习契约与验收方法](../03-学习契约与验收方法/动手实现.md) · [00 篇导航](../README.md)

## 请求入口与 Agent 调用链（源码与仿写分列）

路径简写：**H** = `/Users/main/EvoFlow/backend/packages/harness/evoflow/`；**G** = `/Users/main/EvoFlow/backend/app/gateway/`；**M** = `/Users/main/my-agent-flow/backend/packages/harness/myagentflow/`；**MG** = `/Users/main/my-agent-flow/backend/app/gateway/`；**T** = `/Users/main/my-agent-flow/backend/tests/chapters/`。以下是两个仓库各自的真实路径，不代表它们互相调用。

### EvoFlow：首次请求、图分发与续接

| 顺序 | 入口/函数与完整相对路径 | 输入→输出 | 失败或边界 |
|---|---|---|---|
| 1 新请求 | `evopanel/src/lib/ws-client.js::chatSend` → `POST /api/langgraph/threads/{thread_id}/runs/stream` | 请求包含 assistant ID、messages、context 和流选项；返回首次 run 的 SSE。 | 页面发起 POST；请求载荷不等于 GET 恢复。 |
| 2 挂载 | `backend/app/gateway/app.py::create_app/lifespan` → `backend/app/gateway/router_registry.py::register_core_routers` → `app.mount("/api/langgraph", LazyLangGraphMount(app))`；`backend/app/gateway/lazy_langgraph.py::LazyLangGraphMount.__call__` | ASGI `scope/receive/send` 转给当前 `_lg_app`。 | 应用尚未就绪时 HTTP 返回 503 和 `Retry-After: 2`；外部 LangGraph 模式走代理。Gateway 挂载是 ASGI 委托，不是直接调用图工厂。 |
| 3 图配置分发 | `backend/langgraph.json` 的 `graphs.lead_agent` → `backend/packages/harness/evoflow/agents/lead_agent/agent.py::make_lead_agent(config, runtime)` | LangGraph 服务根据 assistant/graph ID 分发配置；工厂接配置及可选 runtime，返回可执行图。 | Gateway 路由不直接调用 `make_lead_agent`。缺少模型配置时普通构造路径可抛 `ValueError`；bootstrap 分支不同。 |
| 4 图构造与执行 | 同 `agent.py` 的缓存构造分支 → `H/models/factory.py::create_chat_model`、`H/tools/tools.py::get_available_tools` → LangChain `create_agent` | 构造参数包含模型、all_tools、中间件和 ThreadState；返回图。首次模型应答发生在图被执行时，不在模型工厂创建时。 | 缓存命中复用图；未命中才构造。模型/工具选择错误在装配路径暴露。 |
| 5 延迟工具/执行 | `H/agents/middlewares/deferred_tool_filter_middleware.py::wrap_model_call/_filter_tools`；`H/agents/middlewares/tool_error_handling_middleware.py::wrap_tool_call` | 本轮模型请求和可见工具 schema → AIMessage（可含 `tool_calls[{name,args,id}]`）；工具 handler 收 ToolCallRequest 并返回 ToolMessage 或 Command。 | 工具可见集小于注册全集；普通工具异常转错误回执，`GraphBubbleUp` 重抛以保留中断语义。 |
| 6 下一次模型步 | LangChain `create_agent` 的图调度；回执仍在图状态中，图边触发下一次模型节点。 | `ToolMessage.tool_call_id` 与原调用 ID 对齐；下一次模型输入包含调用和回执。 | 不能把框架管理的图边写成 `call_model()` 直接调用 `call_tools()`。 |
| 7 独立续接入口 | `backend/app/gateway/routers/langgraph_proxy.py::attach_run_stream`，路由 `GET /api/langgraph/threads/{thread_id}/runs/{run_id}/stream`，参数含 `poll_interval_ms`、`max_wait_seconds` | 输入已存在的 thread_id/run_id；输出恢复观察该既有 run 的 SSE（values 快照及终态 end）。 | 这是刷新后续接已有 run；不创建首次 run，不等同第 1 步 POST。需要 thread 可见性校验。 |

**动态框架调度与直接调用的区别：** 普通产品链是 Gateway 挂载把 ASGI 请求交给 LangGraph 服务；服务依图配置解析工厂，工厂装配图，运行时由 LangChain 图节点和边调用模型/工具。它不是 Gateway 直接 Python 调 `make_lead_agent`，也不是图节点彼此直接互调。独立嵌入式入口 `H/client.py::EvoFlowClient.stream` 会 `_ensure_agent` 后直接执行 `self._agent.stream(state, config, context, stream_mode="values")`，是另外一条调用路径。

### my-agent-flow：仿写的真实调用路径

| 顺序 | 完整路径与函数 | 输入→输出 | 失败或边界 |
|---|---|---|---|
| 1 HTTP | `MG/routers/chat.py::chat(body: ChatIn)`，`POST /api/chat` | 收 thread_id/text，登记 run，读取历史、写本轮 user，再组装模型、registry、policy/audit 和可选 MCP。 | 同线程冲突可返回 409。 |
| 2 建图 | `MG/routers/chat.py::_initial_state` → `M/agents/lead_agent/graph.py::build_graph` → `M/runtime/streaming.py::stream_graph` | 检查点存在时输入仅含新 HumanMessage；否则组合消息表 user/assistant 和当轮输入。`stream_graph` 调 `graph.astream_events(payload, config)`。 | 消息表回读不带 ToolMessage；别把消息表和 checkpoint 当同一状态。 |
| 3 模型节点 | `M/agents/lead_agent/graph.py::call_model` → `model.bind_tools(tools.schemas()).invoke(messages)` | 输入上下文/消息及静态 schema；输出 `{"messages":[reply]}`。 | 没有 registry 时走单节点结束；有 tool_calls 才由图的条件边路由到工具节点。 |
| 4 工具节点 | `graph.py::call_tools` → 若 HTTP 装配 executor 则 `M/tools/executor.py::ToolExecutor.execute` → `M/agents/middlewares/chain.py::run_chain` → `M/tools/registry.py::ToolRegistry.call`；否则组件用例可直接 `registry.call` | 按 name 找 ToolSpec，执行 `spec.fn(**args)`；回原 call ID 的 ToolMessage。 | 未知工具或工具异常转 ERROR 回执；直接 registry 调用绕过 HTTP 执行器中间件。 |
| 5 再调用/输出 | 图边 `tools → call_model`；`M/runtime/streaming.py::stream_graph` → `MG/routers/chat.py` SSE callbacks | 模型读取 ToolMessage 后回复；文本事件转 SSE token，收尾归档。 | 只有出现 `on_tool_end` 才有 tool SSE 帧；取消、异常分别有终态回调。 |

**教学脚本边界：** 00 练习 `/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab00.py` 的 `Received:` 是确定性教学约定，不属于上游或 my-agent-flow 调用链。真正仿写映射使用上表的 `MG/routers/chat.py`、`M/agents/lead_agent/graph.py`、`M/tools/executor.py`、`M/tools/registry.py`；测试入口为 `T/test_ch01_05_tool_loop.py` 和 `T/test_ch01_02_r0_e2e.py`。本轮不增加用户项目功能。

历史基线差异：本轮本地 Git 核实 EvoFlow `85d2892814b004cae47e50a02326e5b0a517f814`（报告记录 v1.3.54）到当前 `ad05f276b3f6682366c944776e609924ff4ac47c`（v1.3.69）是 23 个后续提交、311 个变化文件；`make_lead_agent` 从第 1025 行移到第 1021 行。仿写首页曾记录历史哈希 `f22af53910a470ddba633be35e25878214c2984ec`；源码审计报告称其对应 1.3.22、与当前上游相差 201 个提交/1345 个文件，但该对象不在本轮两个本地代码仓可读对象中，以上版本/差异数字沿用报告、未独立复核。逐章行为没有逐版本核验的部分继续标为待验证；不以全局换哈希代替行为核对。


### 本节源码行锚核对

- EvoFlow 首次发送：[chatSend](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/evopanel/src/lib/ws-client.js#L6582)；路由挂载：[register_core_routers](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/router_registry.py#L66)、[LazyLangGraphMount](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/lazy_langgraph.py#L300)；图工厂：[make_lead_agent](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021)。
- EvoFlow GET 续接：[attach_run_stream](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/langgraph_proxy.py#L531)，HTTP 方法是 GET，接收既有 thread_id/run_id。
- 仿写入口：[chat](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/chat.py#L120)；[build_graph/call_model/call_tools/route_after_model](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/agents/lead_agent/graph.py#L34)。
