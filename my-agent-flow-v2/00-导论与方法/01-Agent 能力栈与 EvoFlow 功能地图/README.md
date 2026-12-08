# 第 00.1 章　Agent 能力栈与 EvoFlow 功能地图

[00 篇入口](../README.md#学习顺序) · [全书覆盖矩阵](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)

**知识点**　模型根据输入生成文本或工具请求；应用 Harness 负责准备输入、选择模型、执行工具、更新状态并返回结果。把它们分清，才能说明一次请求在哪里进入、怎样执行、状态存在哪里。

## 本节目标与前置

- 目标：从仿写项目辨认 Gateway、Agent 状态、模型和工具执行的职责。
- 前置：能浏览 Python 项目目录；本节只读现有项目，不新建练习文件。

## 实际项目结构

1. 从 `my-agent-flow/backend/app/gateway/routers/chat.py` 找聊天入口，观察请求如何创建运行并准备输入。
2. 打开 `my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/state.py`，查看图状态包含什么。
3. 沿 `my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/graph.py` 追到模型节点；工具由 `my-agent-flow/backend/packages/harness/myagentflow/tools/executor.py` 和 `registry.py` 执行。

一次请求经过入口、状态准备、模型或工具执行，再由 Gateway 返回结果。模型不负责写消息表、路由 HTTP 或选择用户权限；这些属于应用代码。

## 阅读步骤

1. 按上面的顺序打开三个项目文件。
2. 为每一层记下输入、输出和一个失败出口。
3. 继续读 [00.2 读源码与调用链接取证](../02-读源码与调用链接取证/README.md#阅读步骤)，沿同一请求确认调用关系。

## 知识小结

区分模型、Harness、状态和外部入口；状态是运行数据结构，不是模型本身。工具请求由应用执行后再交给模型继续处理。

[下一节：00.2 读源码与调用链接取证](../02-读源码与调用链接取证/README.md#阅读步骤) · [00 篇导航](../README.md)
