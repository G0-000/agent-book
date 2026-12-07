# 首页导学资料｜原 00 导论与方法

> 此页及 00.1–00.3 是学习版首页的附属导学材料，不属于编号正文；正文从 01 开始。原路径、章节内容、独立练习及 `#篇级最小闭环` 锚点继续保留。

[学习路线](../README.md#学习路线) · [重编排覆盖矩阵](../重编排框架与覆盖矩阵.md) · [源码、功能与知识索引](../EvoFlow-源码与功能索引.md)

本篇先建立能力地图，再学习读调用链和验收行为。练习从隔离空目录开始；脚本仅用确定性输入，不调用模型，也不触碰既有仿写项目。

## 篇级最小闭环：从空目录写消息往返 {#篇级最小闭环}

只需 Python 3.12（命令 `python3.12`）、终端和文本编辑器。练习根固定为 `/tmp/evo-study-00/`，与已有 `/Users/main/my-agent-flow/` 项目分开。

1. 在终端运行 `mkdir -p /tmp/evo-study-00`，后续始终在此练习根操作。不要在 `/Users/main/EvoFlow/` 或 `/Users/main/my-agent-flow/` 中创建实验文件。
2. [00.1 写消息类型](./01-Agent%20能力栈与%20EvoFlow%20功能地图/动手实现.md)：新建 `/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab00.py`，定义带 `role` 与 `text` 的 `Message`。
3. [00.2 写调用边界](./02-读源码与调用链接取证/动手实现.md)：在同一个文件末尾追加 `reply()`，从尾部选择最近的 user 消息。
4. [00.3 写验收入口](./03-学习契约与验收方法/动手实现.md)：继续在同一个文件末尾追加 `__main__` 入口，验证正例和缺少 user 的错误路径。

首次按顺序执行以上三个章节的独立实作文章。无需克隆代码、配置模型、Git、uv 或 pytest。每篇文章独立说明目标、前置、目录变化、文件位置与新建/追加位置、参数和返回、运行目录与预期结果。

<details><summary>对照答案：课程仓库内的 lab00.py</summary>

<<< ../../public/my-agent-flow-v2/labs/lab00.py

</details>

## 读 EvoFlow 源码

按当前只读基线 `ad05f276b3f6682366c944776e609924ff4ac47c` 阅读实际产品装配：

1. [`backend/app/gateway/app.py:create_app`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/app.py#L343) 创建应用。
2. [`backend/app/gateway/router_registry.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/router_registry.py) 注册 API 路由。
3. [`backend/langgraph.json`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/langgraph.json) 将图名映射到图工厂。
4. [`backend/packages/harness/evoflow/agents/lead_agent/agent.py:make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021) 装配 Agent。

从入口往下记录调用者、被调函数、输入字段、返回或副作用、失败出口；不以“搜索到了一个同名函数”代替可达性证据。

## 运行与验收

工作目录：`/tmp/evo-study-00/`。完成 00.3 后运行：

执行目录：`/tmp/evo-study-00`

```bash
python3.12 -B public/my-agent-flow-v2/labs/lab00.py
```

预期打印 `OK 00: user -> deterministic reply -> assistant`。断言失败会显示异常位置并返回非零状态。不要使用 `-O`，它会关闭断言。此命令只验收本地脚本，不证明真实 Provider、HTTP、渠道或生产调度通过。

## 章节

| 章节 | 知识主题 | 独立实作文章 |
|---|---|---|
| [00.1 Agent 能力栈与 EvoFlow 功能地图](./01-Agent%20能力栈与%20EvoFlow%20功能地图/README.md) | 模型、Harness、状态和产品模块边界 | [打开 00.1](./01-Agent%20能力栈与%20EvoFlow%20功能地图/动手实现.md) |
| [00.2 读源码与调用链接取证](./02-读源码与调用链接取证/README.md) | 入口、装配、调用、状态、返回与失败 | [打开 00.2](./02-读源码与调用链接取证/动手实现.md) |
| [00.3 学习契约与验收方法](./03-学习契约与验收方法/README.md) | 正例、反例、断言范围和可复查证据 | [打开 00.3](./03-学习契约与验收方法/动手实现.md) |

## 旧篇参考

[v1 的 00 导论](../../my-agent-flow/00-导论/README.md) 是历史资料。稳定编号、新旧章节映射及缺口以[重编排框架与覆盖矩阵](../重编排框架与覆盖矩阵.md)为准。
