# 第 00.1 章　Agent 能力栈与 EvoFlow 功能地图



[00 篇入口](../README.md#篇级最小闭环) · [全书覆盖矩阵](../../重编排框架与覆盖矩阵.md) · [agent_learning：Harness](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_harness/01_what_is_harness.md)

**知识点**　模型负责根据输入生成文本或工具请求；应用/Harness 负责准备输入、选择模型、执行工具、更新状态并把结果交还用户。EvoFlow 是一个带 Gateway、Harness、Web/桌面、渠道、存储、知识、自动化和治理能力的完整应用，不能把任意一个 Agent 函数等同于整个产品。

## 本节目标与前置

- 目标：在隔离空目录创建消息数据类型，理解 `role` 和 `text` 是两项独立数据；确认类型注解本身不做运行时校验。
- 前置：终端、文本编辑器、Python 3.12；无需 Git、依赖安装、模型密钥或仿写仓。
- 工作目录：`/tmp/evo-study-00/`。它是本篇一次性练习根，与用户现有 `/Users/main/my-agent-flow/` 分开。
- 本节只新建实验文件；不会改 EvoFlow 或用户仿写项目。

## 源码依据与产品调用关系

在当前 EvoFlow 源码 `ad05f276b3f6682366c944776e609924ff4ac47c` 中，`ThreadState` 扩展 LangGraph AgentState，包含 `messages`、`ui_messages`、上传文件、制品等运行字段；它是有运行用途的状态结构，不是本练习的 `Message` 类，也不负责模型生成。

- [`backend/packages/harness/evoflow/agents/thread_state.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/thread_state.py)：`ThreadState` 类型定义。它用于定义一轮图执行的状态形状。
- [`backend/app/gateway/app.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/app.py)：`create_app` 装配 Gateway 与路由。
- [`backend/app/gateway/router_registry.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/router_registry.py)：集中注册产品路由。
- [`backend/langgraph.json`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/langgraph.json)：LangGraph 图名到图工厂的映射。
- [`backend/packages/harness/evoflow/agents/lead_agent/agent.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py)：`make_lead_agent` 组装 Agent。

概念调用顺序为：启动应用 → 注册 API 路由 → 路由发起图执行 → Agent/Harness 准备状态和消息 → 模型返回回答或工具请求 → 工具（若有）执行并回传 → 图结束 → API 将流或结果交回客户端。每个产品路径的具体参数、持久化与失败出口要在对应章节继续追；本节的简单 `Message` 并未实现上述产品调用链。

## 动手复刻

本节的实作步骤已独立成文：[打开独立实作文章](./动手实现.md)。旧的 `#动手复刻` 锚点保留，旧链接仍可到达本入口。
## 知识小结与源码差异

- Agent 产品至少能分清模型、Harness、状态和外部入口；把这些边界混成一个“大模型函数”会让调用、失败与存储位置不清楚。
- 本练习中的角色只有 `system/user/assistant` 三种提示；真实 EvoFlow 消息还可能包括工具调用、工具结果、多模态内容和元数据。
- 本练习没有配置、网络请求或持久化。不要把它描述成真实模型调用。

[下一节：00.2 读源码与调用链接取证](../02-读源码与调用链接取证/动手实现.md) · [00 篇导航](../README.md)
