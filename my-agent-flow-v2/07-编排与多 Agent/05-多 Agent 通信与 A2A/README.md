# 第 07.5 章　多 Agent 通信与 A2A

[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · A2A 消息与任务交换](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/02_a2a_protocol.md)

**知识点**　Agent Card 描述对端能力，任务请求和回执需要可关联的 ID。分布式实现还要考虑重试和对端状态。

**动手观察**　从原仓 A2A 路由追到编排者，画出发现、发起、回传三步，逐步记录使用的标识；用 07 篇结果映射作本地对照。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

比较跨进程 A2A、同系统伙伴协作和本地外部 Agent 适配。

- A2A 的 Agent Card 告知对端能力，任务 ID 用于跟踪状态，流式订阅传递进展。
- 适配器翻译输入与结果，权限由实际边界判定。

## 2. 最小调用链

先从 a2a 路由看 Agent Card、任务流入口，再看 orchestrator。对比 collab/peer 与 external_agents 注册表分别维护的数据和调用边界。

**EvoFlow 阅读顺序**

1. [`g:routers/a2a.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/app/gateway/routers/a2a.py)
2. [`h:a2a/agent_card.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/packages/harness/evoflow/a2a/agent_card.py)
3. [`h:a2a/orchestrator.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/packages/harness/evoflow/a2a/orchestrator.py)
4. [`h:collab/peer/service.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/packages/harness/evoflow/collab/peer/service.py)
5. [`h:external_agents/registry.py`](https://github.com/EvovexAI/EvoFlow/blob/85d2892814b004cae47e50a02326e5b0a517f814/backend/packages/harness/evoflow/external_agents/registry.py)

## 3. 仿写与练习

用仿写 adapter.to_request 构造一个虚构任务，再用 to_summary 格式化已知结果。画出隔两个进程后需要添加的发现、鉴权、状态查询和取消契约。

仿写代码对照见 [`h:subagents/adapter.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/subagents/adapter.py)。

## 4. 测试

在仿写仓的 `backend/` 运行。

```bash
uv run python - <<'PYTHON'
from myagentflow.subagents.adapter import ExternalAgent, to_request, to_summary

agent = ExternalAgent("reader", "http://localhost.invalid")
assert to_request("读取资料") == {"task": "读取资料", "context": {}}
assert "完成" in to_summary(agent, {"result": "资料已读"})
assert "失败" in to_summary(agent, {"error": "示例失败"})
PYTHON
```

练习使用合成响应。三个断言分别验证请求、成功摘要和失败摘要。协议练习另用本地替身对端观察任务 ID、终态与错误。

## 5. 完整化

仿写仓当前的适配函数可用于练习结构翻译。A2A 传输、Agent Card 端点和跨进程通信有待实现与验收。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
