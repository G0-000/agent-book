# 第 00 篇　导论与方法

[学习路线](../README.md#学习路线) · [源码索引](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据) · [下一篇](../01-%E6%9C%80%E5%B0%8F%E5%8F%AF%E8%BF%90%E8%A1%8C%20Agent/README.md)

学习阶段为「最小闭环」。先构造一条用户消息，用固定模型边界返回一条助手消息，再把同样的三个边界映射到 EvoFlow。

## 篇级最小闭环

### 读懂一次模型请求

模型 API 接收一组有角色的消息。角色决定消息在协议里的位置，运行框架负责请求、状态和结果。确定性替身让相同输入每次都有相同形状。

从文档仓 `agent-book/` 根目录运行，使用 Python 3.12。实验使用固定样例或临时目录，运行时无需模型密钥。

```bash
uv run --no-project --python 3.12 python -B public/my-agent-flow-v2/labs/lab00.py
```

<<< ../../public/my-agent-flow-v2/labs/lab00.py

看到 `OK 00:` 即通过文件中的断言。修改 user 的文字并更新预期，再删掉 user。前者应返回对应文本，后者应触发 ValueError。

## 读 EvoFlow 源码

- **Agent 能力栈与 EvoFlow 功能地图**。[`create_app`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/app/gateway/app.py#L343) → [`g:router_registry.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/app/gateway/router_registry.py) → [`backend/langgraph.json`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/langgraph.json)
- **读源码与调用链接取证**。[`g:router_registry.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/app/gateway/router_registry.py) → [`g:routers/langgraph_proxy.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/app/gateway/routers/langgraph_proxy.py) → [`g:v4/durable_replay.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/app/gateway/v4/durable_replay.py)

按入口、数据结构、执行和回执的顺序记录关键符号。逐章的仿写文件和测试可以从[对照表](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)打开。

## 运行与验收

在仿写仓 `my-agent-flow/backend/` 运行。测试使用各自的替身与数据。

```bash
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py -q
```

这个实验验证消息进出模型边界的形状与错误行为。桌面请求和真实 Provider 由相应入口验证。

## 章节

| 章节 | 对应知识 |
|---|---|
| [00.1 Agent 能力栈与 EvoFlow 功能地图](./01-Agent%20%E8%83%BD%E5%8A%9B%E6%A0%88%E4%B8%8E%20EvoFlow%20%E5%8A%9F%E8%83%BD%E5%9C%B0%E5%9B%BE/README.md) | [agent_learning · 模型与 Harness](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_harness/01_what_is_harness.md) |
| [00.2 读源码与调用链接取证](./02-%E8%AF%BB%E6%BA%90%E7%A0%81%E4%B8%8E%E8%B0%83%E7%94%A8%E9%93%BE%E6%8E%A5%E5%8F%96%E8%AF%81/README.md) | [agent_learning · 沿请求追调用链](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_intro/03_architecture.md) |
| [00.3 学习契约与验收方法](./03-%E5%AD%A6%E4%B9%A0%E5%A5%91%E7%BA%A6%E4%B8%8E%E9%AA%8C%E6%94%B6%E6%96%B9%E6%B3%95/README.md) | [agent_learning · 把现象写成断言](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/01_evaluation_methods.md) |

## v1 参考

- [00-导论](../../my-agent-flow/00-导论/README.md)
- 用法：v1 第 00 部分：项目总览、目录、运行方式、完整度审计。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
