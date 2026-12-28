# 第 07.5 章　多 Agent 通信与 A2A

[学习卡 07.5](%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.5.md)

[章节目录](../README.md#章节) · [agent_learning · A2A 消息与任务交换](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/02_a2a_protocol.md)

**知识点**　Agent Card 描述对端能力，任务请求和回执需要可关联的 ID。分布式实现还要考虑重试和对端状态。

**动手观察**　从原仓 A2A 路由追到编排者，画出发现、发起、回传三步，逐步记录使用的标识；用 07 篇结果映射作本地对照。

[本篇导航](../README.md)

## 发现对端与核对回复

原仓 role_to_agent_card 描述角色能力，send_task 向会议执行器交付消息，get_task 接受角色和任务 ID 查询进度。教学接口 read_receipt 使用简短的本地字段约定。两份报告都来自 reader 时，角色名无法区分报告；调用者用自己发起请求时保存的 ID 验收回执，再生成摘要。

## 0. 前置与目录结构

**前置**：沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)和此后已完成的章节，在同一 my-agent-flow/backend 中按下方顺序创建或修改文件。

**本章要观察的结果**　同 ID 的成功与错误生成不同摘要；错 ID、空结果、缺正文抛出 ValueError。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/subagents/` 中的 `adapter.py`。
- `tests/chapters/` 中的 `test_ch07_5_entry.py`、`test_peer_receipt.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

比较跨进程 A2A、同系统伙伴协作和本地外部 Agent 适配。

- A2A 的 Agent Card 告知对端能力，任务 ID 用于跟踪状态，流式订阅传递进展。
- 适配器翻译输入与结果，权限由实际边界判定。

### 原理与调用逻辑：协议适配不替代执行保证

to_request将任务映射成外部消息，to_summary把响应转回本地摘要。外部服务身份、任务状态和版本协商属于更完整的协议层，当前数据形状转换不等于实现整个A2A规范。

**带着问题实现：** 输入错误类型、缺字段、超时和重复响应时分别观察适配器行为。把远端产物当不可信输入，仅传给有权读取的下游。真实互通证据需来自实际服务回执。

跨章节原理见[《规划协作与副作用控制》](../../知识进阶/07-规划协作与副作用控制.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

先从 a2a 路由看 Agent Card、任务流入口，再看 orchestrator。对比 collab/peer 与 external_agents 注册表分别维护的数据和调用边界。

### 2.1 本章实现步骤

在 `my-agent-flow/backend/packages/harness/myagentflow/subagents/adapter.py` 创建或修改 `to_summary`，按紧接着的代码块完成实现；运行下方“验收”中的离线断言，确认成功正文含「完成」，错误分支含「失败」，不会把错误当作回答。

my-agent-flow/backend/packages/harness/myagentflow/subagents/adapter.py

```python
from __future__ import annotations

import json
from dataclasses import dataclass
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


def read_receipt(agent: ExternalAgent, expected_id: str, raw: dict[str, Any]) -> str:
    """本地消息契约：先关联原请求，再将明确的成功或失败终态送回父任务。"""
    if not expected_id or raw.get("id") != expected_id:
        raise ValueError("回执不属于本次委派")
    # 进度消息可以携带元数据，不能把它序列化后当作成功正文。
    if "error" in raw:
        return to_summary(agent, {"error": raw["error"]})
    for key in ("result", "content"):
        text = raw.get(key)
        if isinstance(text, str) and text.strip():
            return to_summary(agent, {"result": text})
    raise ValueError("回执缺少结果")
```

用仿写 adapter.to_request 构造一个虚构任务，再用 to_summary 格式化已知结果。画出隔两个进程后需要添加的发现、鉴权、状态查询和取消契约。

仿写代码对照见 [`h:subagents/adapter.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/subagents/adapter.py)。

### 按顺序保存本章文件

把下面的断言保存在测试目录，后续章节运行累计测试时也会复验本章入口。§3 保留可直接执行的交互示范。

`my-agent-flow/backend/tests/chapters/test_ch07_5_entry.py`

```python
def test_chapter_entry_point():
    from myagentflow.subagents.adapter import ExternalAgent, to_request, to_summary

    agent = ExternalAgent("reader", "http://localhost.invalid")
    assert to_request("读取资料") == {"task": "读取资料", "context": {}}
    assert "完成" in to_summary(agent, {"result": "资料已读"})
    assert "失败" in to_summary(agent, {"error": "示例失败"})
```

### 核对本次委派的回执

把错序回执交给 read_receipt，验证它先匹配 ID，再读取正文。保留上面的兼容摘要函数供已验证过的本地结果使用。

新建 `my-agent-flow/backend/tests/chapters/test_peer_receipt.py`

```python
"""用本地回执重现两个委派交错完成，防止另一任务的输出进入本任务。"""
import pytest
from myagentflow.subagents.adapter import ExternalAgent


def test_receipt_is_for_this_request():
    from myagentflow.subagents.adapter import read_receipt

    agent = ExternalAgent("reader", "local")
    assert "完成" in read_receipt(agent, "a", {"id": "a", "result": "已读"})
    assert "失败" in read_receipt(agent, "a", {"id": "a", "error": "离线"})
    for raw in ({"id": "b", "result": "其他任务"}, {"id": "a"}, {"id": "a", "result": None}):
        with pytest.raises(ValueError):
            read_receipt(agent, "a", raw)
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 本节命令：3. 内嵌测试。
uv run python - <<'PYTHON'
from myagentflow.subagents.adapter import ExternalAgent, to_request, to_summary

agent = ExternalAgent("reader", "http://localhost.invalid")
assert to_request("读取资料") == {"task": "读取资料", "context": {}}
assert "完成" in to_summary(agent, {"result": "资料已读"})
assert "失败" in to_summary(agent, {"error": "示例失败"})
PYTHON
```

练习使用合成响应。三个断言分别验证请求、成功摘要和失败摘要。协议练习另用本地替身对端观察任务 ID、终态与错误。

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch07_5_entry.py tests/chapters/test_peer_receipt.py -q
```

用 [学习卡 07.5](./学习卡-07.5.md) 的单章实验对照实际回执，再运行累计测试。

## 5. 完整化与边界

仿写仓当前的适配函数可用于练习结构翻译。A2A 传输、Agent Card 端点和跨进程通信有待实现与验收。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。

## 审计补充：部门工作会话代际 {#audit-sticky-generation}

上游 `app/gateway/routers/dept_groups.py::ensure_dept_sticky` 调用 `persistence/dept_group_sticky_repositories.py::ensure_active_sticky`。仓储按部门/员工逻辑键找到当前 sticky 会话，达到消息阈值且旧会话空闲时由 `maybe_rollover_sticky` 创建新代际；忙碌时保留当前键。仿写 A2A `to_request` 是消息协议转换，不是会话代际指针。对照同一逻辑键和实际代际键，再观察忙碌分支。本轮未运行并发/阈值测试。详见[覆盖矩阵 07.5/08.3](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。
