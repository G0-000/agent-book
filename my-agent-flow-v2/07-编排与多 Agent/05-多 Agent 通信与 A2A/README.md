# 第 07.5 章　多 Agent 通信与 A2A



[章节目录](../README.md#章节) · [agent_learning · A2A 消息与任务交换](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/02_a2a_protocol.md)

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

1. [`g:routers/a2a.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/a2a.py)
2. [`h:a2a/agent_card.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/a2a/agent_card.py)
3. [`h:a2a/orchestrator.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/a2a/orchestrator.py)
4. [`h:collab/peer/service.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/peer/service.py)
5. [`h:external_agents/registry.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/external_agents/registry.py)

### 本章实现：05-多 Agent 通信与 A2A {#implementation}

在 `my-agent-flow/backend/packages/harness/myagentflow/subagents/adapter.py` 创建或修改 `to_summary`，按紧接着的代码块完成实现；运行本章“4. 测试”中的离线断言，确认成功正文含「完成」，错误分支含「失败」，不会把错误当作回答。


my-agent-flow/backend/packages/harness/myagentflow/subagents/adapter.py

```python
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

@dataclass
class ExternalAgent:
    name: str
    endpoint: str

def to_request(task: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"task": task, "context": context or {}}

def summarize(name: str, text: str, *, ok: bool, evidence: list[str] | None = None) -> str:
    state = "完成" if ok else "失败"
    suffix = f"；证据：{', '.join(evidence)}" if evidence else ""
    return f"{name}{state}：{text}{suffix}"

def to_summary(agent: ExternalAgent, raw: dict[str, Any]) -> str:
    """把外部代理的原始响应收敛成统一摘要。"""
    if "error" in raw:
        return summarize(agent.name, str(raw["error"]), ok=False)
    text = raw.get("result") or raw.get("content") or json.dumps(raw, ensure_ascii=False)
    return summarize(agent.name, str(text), ok=True)
```

## 3. 仿写与练习

用仿写 adapter.to_request 构造一个虚构任务，再用 to_summary 格式化已知结果。画出隔两个进程后需要添加的发现、鉴权、状态查询和取消契约。

仿写代码对照见 [`h:subagents/adapter.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/subagents/adapter.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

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


## 审计补充：部门工作会话代际 {#audit-sticky-generation}

上游 `app/gateway/routers/dept_groups.py::ensure_dept_sticky` 调用 `persistence/dept_group_sticky_repositories.py::ensure_active_sticky`。仓储按部门/员工逻辑键找到当前 sticky 会话，达到消息阈值且旧会话空闲时由 `maybe_rollover_sticky` 创建新代际；忙碌时保留当前键。仿写 A2A `to_request` 是消息协议转换，不是会话代际指针。对照同一逻辑键和实际代际键，再观察忙碌分支。本轮未运行并发/阈值测试。详见[覆盖矩阵 07.5/08.3](../../重编排框架与覆盖矩阵.md)。

源码锚点：[Gateway 调用点](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/dept_groups.py#L75)、[ensure_active_sticky](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/dept_group_sticky_repositories.py#L351)、[maybe_rollover_sticky](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/dept_group_sticky_repositories.py#L270)。
