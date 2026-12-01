# 从 EvoFlow 源码学 Agent 开发

亲手做出一个「团队知识助手」。从一次模型调用开始，逐项加上工具、记忆和知识检索，再让多个步骤协同工作，最终按时段生成带来源的摘要，支持权限检查和断线回读。全书 **11 篇、53 章**，沿用真实的 EvoFlow 产品入口做源码对照。

## 学习路线

| 阶段 | 按顺序读 | 阶段验收 |
|---|---|---|
| 最小闭环 | [00 导论与方法](./00-%E5%AF%BC%E8%AE%BA%E4%B8%8E%E6%96%B9%E6%B3%95/README.md) · [01 最小可运行 Agent](./01-%E6%9C%80%E5%B0%8F%E5%8F%AF%E8%BF%90%E8%A1%8C%20Agent/README.md) | 跑通模型请求和工具回灌，能指出模型与应用各执行哪一步。 |
| 逐个加功能 | [02 上下文与短期记忆](./02-%E4%B8%8A%E4%B8%8B%E6%96%87%E4%B8%8E%E7%9F%AD%E6%9C%9F%E8%AE%B0%E5%BF%86/README.md) · [03 工具与行动](./03-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8/README.md) · [04 运行状态与持久化](./04-%E8%BF%90%E8%A1%8C%E7%8A%B6%E6%80%81%E4%B8%8E%E6%8C%81%E4%B9%85%E5%8C%96/README.md) · [05 长期记忆与资产](./05-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E4%B8%8E%E8%B5%84%E4%BA%A7/README.md) · [06 知识库与代码理解](./06-%E7%9F%A5%E8%AF%86%E5%BA%93%E4%B8%8E%E4%BB%A3%E7%A0%81%E7%90%86%E8%A7%A3/README.md) | 依次验证预算、执行边界、持久化、记忆隔离和带出处检索。 |
| 多功能协作 | [07 编排与多 Agent](./07-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A%20Agent/README.md) · [08 自动化与主动 Agent](./08-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8%20Agent/README.md) | 让多个节点按依赖工作，再让同一时段只认领一次。 |
| 接成产品 | [09 产品化与治理](./09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86/README.md) · [10 综合集成与验收](./10-%E7%BB%BC%E5%90%88%E9%9B%86%E6%88%90%E4%B8%8E%E9%AA%8C%E6%94%B6/README.md) | 从权限检查走到结果回读，并对照产品入口、渠道、桌面和发布。 |

从 [00 导论与方法](./00-%E5%AF%BC%E8%AE%BA%E4%B8%8E%E6%96%B9%E6%B3%95/README.md) 开始。已经会模型 API 的读者，可以直接从 [01 的工具闭环](./01-%E6%9C%80%E5%B0%8F%E5%8F%AF%E8%BF%90%E8%A1%8C%20Agent/README.md#篇级最小闭环)开始搭建项目。

## 现在就跑

在文档仓 `agent-book/` 根目录执行。教学代码使用 Python 3.12 标准库和固定的发布说明样例。

```bash
uv run --no-project --python 3.12 python -B public/my-agent-flow-v2/labs/lab00.py
```

看到 `OK 00: user -> model -> assistant` 后，打开 00 篇，换一条消息并修改断言。第 10 篇会直接复用前面写过的模块。

## 每章怎么学

1. **跑代码**。在篇首运行实验，读完代码后亲手改一个输入，看断言或回执怎样变化。
2. **懂知识**。每章讲清功能背后的协议、数据结构或工程取舍，并链接在本地 `agent_learning` 核对过的中文章节。
3. **读原仓**。沿 EvoFlow 的功能入口追装配、执行、状态写入和返回，记下一组可复查的符号与字段。
4. **跑仿写**。用 my-agent-flow 的测试验证对应行为，记录实验、仿写组件和真实产品入口各自覆盖的范围。

[十一篇总览](./00-总览.md)提供逐篇实验与章节入口。[源码、功能与知识索引](./EvoFlow-源码与功能索引.md)支持按产品功能、章节和 Harness 目录反查。

## 源码与验证基线

| 材料 | 用途 | 基线 |
|---|---|---|
| [EvoFlow](https://github.com/EvovexAI/EvoFlow/tree/85d2892814b004cae47e50a02326e5b0a517f814) | 跟踪 Gateway、Harness、Web／桌面、渠道、自动化和发布的真实代码 | `85d289281` |
| [my-agent-flow](https://github.com/G0-000/my-agent-flow/tree/ed842e6692b63266cee435da6fb16dc6ff1b2119) | 用离线替身、组件测试和 HTTP 测试核对实现 | `ed842e6`，191 个测试通过 |
| [agent_learning](https://github.com/Haozhe-Xing/agent_learning/tree/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh) | 补足 LLM、Function Calling、LangGraph、上下文、RAG、MCP、多 Agent、评估与部署知识 | 本机 `/Users/main/agent_learning` 的 `97fdec8` |

教学项目使用固定样例，真实模型、渠道、桌面环境和生产调度等范围见各篇验收说明。原仓发布学习从固定提交的版本、构建和更新入口阅读。
