# 第 03.2 章　工具分发与中间件

[章节目录](../README.md#章节) · [agent_learning · 中间件的进入与退出](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langchain/08_production_patterns.md)

**知识点**　统一执行入口有机会在执行前校验，在执行后记录输出和错误。链上顺序决定某个拒绝是否能被审计。

**动手观察**　运行正文图集成用例，沿tool_call记录registry、执行器、审计和ToolMessage的先后；策略拒绝留到03.7。

## 0. 前置与目录结构

**前置**：沿用01.1的项目环境和01.5的工具图；03.1提供 `ToolRegistry`。本章新增执行器与审计链，不要求先有后续章节代码。

**本章结束后你能**：按洋葱顺序包调用；让01.5图把echo工具请求交给ToolExecutor，记录成功审计并回灌ToolMessage。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/harness/myagentflow/
    │   ├── agents/middlewares/
    │   │   ├── chain.py    ← 本章新建/修改
    │   │   └── audit.py    ← 本章新建/修改
    │   └── tools/
    │       └── executor.py    ← 本章新建/修改
    └── tests/tools/
        └── test_ch03_02_chain_body.py    ← 本章测试
```

> **复现状态**：本页正文测试验证链顺序及01.5图→ToolExecutor→Audit→echo→ToolMessage集成；策略与审批尚未闭合。

## 1. 功能与知识点

### 功能

图只认识一个执行入口，所有横切逻辑挂在中间件上：

1. **请求对象**：`ToolCallRequest(tool_call, thread_id, run_id, metadata)` —— 一次调用的完整事实。
2. **洋葱链**：`run_chain([m0, m1], request, call)`，列表第一个在最外层，进入正序、退出逆序。
3. **审计**：`AuditMiddleware` 记工具名、参数摘要（截 120 字）、耗时、成功/失败；失败继续抛。
4. **策略接点**：拒绝和审批依赖Decision、审批存储及API上下文，留到03.7实现；本页不装配策略。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 中间件统一签名 | `wrap_tool_call(request, handler)` | 子类只写一个方法 |
| 洋葱顺序由嵌套保证 | `for mw in reversed(middlewares)` | `test_chain_enters_forward_and_exits_reverse` 断言 in/out 序列 |
| 审计不吞错 | `except Exception: logger...; raise` | 失败后异常继续上抛 |
| 参数摘要要截断 | JSON参数摘要截到120字 | 日志里不出现完整密钥 |
| 请求可改写 | `Recorder` 把 args 改成 `rewritten` | 工具收到的是改写后的参数 |

**最小验收**：正文测试检查洋葱顺序及01.5图的echo工具调用经过执行器和审计后返回最终答复。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021) → [`h:persistence/audit_log.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/audit_log.py) → [`h:tools/tool_result_shaper.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/tool_result_shaper.py)

先修知识与实验：[agent_learning · 中间件的进入与退出](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langchain/08_production_patterns.md) · [篇级代码](../../03-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8/README.md#章节)

**与 EvoFlow 的差异**：

EvoFlow 的执行器还做：参数校验、超时、结果截断/落盘、并发控制、幂等、审批恢复。本章正文闭合「链 + 执行器 + 成功/失败审计」；策略与审批需03.7定义后再接入。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

下图是工具执行与策略审计的目标链；本页实际代码接入链、执行器和Audit，不含Policy/审批。

```mermaid
flowchart TD
    A[graph.call_tools] --> B[ToolExecutor.execute]
    B --> C[构造 ToolCallRequest]
    C --> D[Audit 进入]
    D --> E[Policy 进入]
    E --> F{decision}
    F -- deny --> G[PolicyDenied 抛出]
    F -- ask --> H[ApprovalRequired 抛出]
    F -- allow --> I[registry.call]
    I --> J[Policy 退出]
    J --> K[Audit 记录 ok/cost 退出]
```

### 3.1 链组装与执行器

my-agent-flow/backend/packages/harness/myagentflow/agents/middlewares/chain.py
```python
from typing import Any, Callable, Iterable, Protocol

class Middleware(Protocol):
    def wrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any: ...

def _wrap_one(middleware: Middleware, next_handler: Callable[[Any], Any]) -> Callable[[Any], Any]:
    def wrapped(request: Any) -> Any:
        return middleware.wrap_tool_call(request, next_handler)
    return wrapped

def run_chain(
    middlewares: Iterable[Middleware], request: Any, call: Callable[[Any], Any]
) -> Any:
    handler = call
    for mw in reversed(list(middlewares)):
        handler = _wrap_one(mw, handler)
    return handler(request)
```

从后往前包：最后被包的（列表第一个）在最外层。这里用 `_wrap_one` 单独函数，避免闭包共享最后一个 `handler`。

在同一模块追加请求对象和执行器。图通过这个单一入口运行registry工具：

my-agent-flow/backend/packages/harness/myagentflow/tools/executor.py
```python
"""一、文件说明
    工具执行器：把「注册表调用」包进中间件链。
    为什么不让图直接 registry.call：审计、参数改写、审批都要在同一个入口上做；
    图只认识 executor，不关心中间件有几层。

二、目录结构
    packages/harness/myagentflow/tools/
    ├── registry.py  工具声明与注册
    ├── executor.py  ← 本文件：请求对象 + 中间件链执行
    └── builtins/    内置工具

三、关键方法
    ToolCallRequest  一次工具调用的事实：tool_call、thread_id、run_id。
    ToolExecutor     执行入口：按中间件顺序包住 registry.call。
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from myagentflow.agents.middlewares.chain import Middleware, run_chain
from myagentflow.tools.registry import ToolRegistry


@dataclass
class ToolCallRequest:
    """一次工具调用的事实；字段名对齐中间件读取的 tool_call 结构。"""
    tool_call: dict[str, Any]
    thread_id: str = ""
    run_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return str(self.tool_call.get("name") or "")

    @property
    def args(self) -> dict[str, Any]:
        raw = self.tool_call.get("args") or {}
        return raw if isinstance(raw, dict) else {}


class ToolExecutor:
    """工具执行入口：注册表 + 中间件链。"""

    def __init__(
        self,
        registry: ToolRegistry,
        middlewares: Iterable[Middleware] | None = None,
    ) -> None:
        self.registry = registry
        self.middlewares = list(middlewares or [])

    def schemas(self) -> list[dict[str, Any]]:
        """给模型看的工具 schema；与 registry 保持同一份事实。"""
        return self.registry.schemas()

    def execute(
        self,
        name: str,
        args: dict[str, Any] | None = None,
        *,
        thread_id: str = "",
        run_id: str = "",
        tool_call_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> Any:
        """执行一次工具调用；异常交给调用方处理，执行器不吞错。"""
        request = ToolCallRequest(
            tool_call={
                "name": str(name or ""),
                "args": dict(args or {}),
                "id": tool_call_id,
            },
            thread_id=thread_id,
            run_id=run_id,
            metadata=dict(metadata or {}),
        )

        def call(req: ToolCallRequest) -> Any:
            return self.registry.call(req.name, req.args)

        return run_chain(self.middlewares, request, call)
```

新建审计中间件。参数只记截断摘要；异常记一行后继续抛出：

my-agent-flow/backend/packages/harness/myagentflow/agents/middlewares/audit.py
```python
import json
import logging
import time

logger = logging.getLogger("myaf.audit")

class AuditMiddleware:
    def wrap_tool_call(self, request, handler):
        call = request.tool_call
        args = json.dumps(call.get("args", {}), ensure_ascii=False, default=str)[:120]
        start = time.perf_counter()
        try:
            result = handler(request)
        except Exception as exc:
            logger.info("tool=%s args=%s cost=%.3fs ok=False error=%s",
                        call.get("name", "unknown_tool"), args,
                        time.perf_counter() - start, type(exc).__name__)
            raise
        logger.info("tool=%s args=%s cost=%.3fs ok=True",
                    call.get("name", "unknown_tool"), args,
                    time.perf_counter() - start)
        return result
```

编辑 `my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/graph.py`：在 `build_graph` 增加 `tool_executor=None` 参数；`call_tools` 中将 `tools.call(name, args)` 替换为 `tool_executor.execute(name, args, tool_call_id=call_id) if tool_executor else tools.call(name, args)`。建图时传入 `ToolExecutor(registry, [AuditMiddleware()])`。schema仍来自registry，执行则经过审计链。

把洋葱顺序和图→执行器→审计验证写入正文测试，不运行仓库已有测试：

my-agent-flow/backend/tests/tools/test_ch03_02_chain_body.py
```python
import logging
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from myagentflow.agents.lead_agent.graph import build_graph
from myagentflow.agents.middlewares.audit import AuditMiddleware
from myagentflow.agents.middlewares.chain import run_chain
from myagentflow.tools.builtins.echo import register_echo
from myagentflow.tools.executor import ToolExecutor
from myagentflow.tools.registry import ToolRegistry

def test_chain_enters_forward_and_exits_reverse():
    events = []
    class Recorder:
        def __init__(self, name): self.name = name
        def wrap_tool_call(self, request, handler):
            events.append(self.name + ":in")
            result = handler(request)
            events.append(self.name + ":out")
            return result

    result = run_chain([Recorder("outer"), Recorder("inner")], {},
                       lambda _: events.append("call") or "ok")
    assert result == "ok"
    assert events == ["outer:in", "inner:in", "call", "inner:out", "outer:out"]

class ScriptedModel:
    def __init__(self):
        self.responses = [
            AIMessage(content="", tool_calls=[{
                "name": "echo", "args": {"text": "hello"}, "id": "call-1", "type": "tool_call",
            }]),
            AIMessage(content="hello"),
        ]
    def bind_tools(self, schemas): return self
    def invoke(self, messages): return self.responses.pop(0)

def test_graph_tool_call_runs_through_executor_and_audit(caplog):
    registry = ToolRegistry()
    register_echo(registry)
    executor = ToolExecutor(registry, [AuditMiddleware()])
    graph = build_graph(ScriptedModel(), tools=registry, tool_executor=executor)
    with caplog.at_level(logging.INFO, logger="myaf.audit"):
        result = graph.invoke({"messages": [HumanMessage(content="复述 hello")]})
    assert any(isinstance(m, ToolMessage) and m.content == "hello" for m in result["messages"])
    assert result["messages"][-1].content == "hello"
    assert any("tool=echo" in record.message and "ok=True" in record.message
               for record in caplog.records)
```

从 `my-agent-flow` 运行：`PYTHONPATH=backend/packages/harness uv run pytest backend/tests/tools/test_ch03_02_chain_body.py -q`，预期 `2 passed`。第二项从01.5图发起echo调用，经执行器和审计后收到ToolMessage及最终答复。

### 3.2 策略与审批的接点

策略还依赖 `Decision`、审批存储和图/API传入的 `approval_id`，不是一段 `if` 就能接好。03.7实现判定与审批校验前，不要把策略中间件加入本章执行器，也不要把它称为已通过的闭环。

### 3.3 失败点

- 中间件自身抛异常：会中断整次调用，图回灌 `ERROR`；中间件必须自己保证不抛非业务异常。
- 审计与策略顺序反了：被拒绝的调用会看不到审计记录。
- `run_id` 为空：审批单按 `run_id=""` 建，多个 run 会串单。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `agents/middlewares/chain.py` | 基类 + 洋葱组装 | `Middleware`、`run_chain` |
| 2 | `tools/executor.py` | 请求对象 + 执行入口 | `ToolCallRequest`、`ToolExecutor` |
| 3 | `agents/middlewares/audit.py` | 审计一行日志 | `AuditMiddleware`、`_brief` |
| 4 | `agents/lead_agent/graph.py` | 接收可选执行器并传递tool_call_id | `build_graph(..., tool_executor=...)` |
| 5 | `backend/tests/tools/test_ch03_02_chain_body.py` | 链顺序与图接入执行器/审计 | 正文提供的2个用例 |

### 3.4 为什么不让图直接调用工具

图的职责是编排模型回合；把治理逻辑直接写进各个图节点会造成入口不一致，因此由图调用唯一的 `ToolExecutor`。

### 3.5 取舍：异常 vs 结构化结果

接入策略后，拒绝异常才会由图转为 `ERROR:` 文本。本章实测的是执行器和审计，未实测策略；不能据此声称已区分拒绝与执行失败。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 顺序 | `test_chain_enters_forward_and_exits_reverse` | 进入正序、退出逆序 |
| 集成 | `test_graph_tool_call_runs_through_executor_and_audit` | 01.5图调用注册工具，审计成功并回灌 |

### 4.2 运行

从 `my-agent-flow` 运行正文链测试：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/tools/test_ch03_02_chain_body.py -q
```

正文测试：`2 passed`；仓库测试不是正文复现证据。

### 4.3 测试范围

本章只运行§3.1给出的正文测试文件。仓库中的 `tests/chapters/test_ch03_02_executor.py`、`test_ch03_03_middleware.py`、`test_ch03_07_policy.py` 依赖此页未完整实现的策略与审批模块，不能复制后当成本章教程的通过证据。

## 5. 验收

### 5.1 验收

从 `my-agent-flow` 运行正文链测试：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/tools/test_ch03_02_chain_body.py -q
```

预期：`2 passed`。策略拒绝、审批恢复、审计落库没有本章实现与正文测试。

### 5.2 空目录验收

从01.1创建的统一练习根目录运行§4.2命令；本章没有独立 `tests/chapters` 测试文件。

## 6. 完整化与边界

1. **结构化结果**：统一返回 `{ok, code, output}`，区分拒绝/超时/校验失败/执行失败。
2. **参数校验中间件**：按 `input_schema` 校验，早于策略层，避免危险命令先过审批再因参数错失败。
3. **超时中间件**：同步工具在线程里跑并限时，不能只依赖工具自觉。
4. **结果截断/落盘**：大输出走 `formatted_truncate_tool_output` + `maybe_persist`。
5. **并发与限流**：同批工具并发上限、按工具并发隔离。
6. **审批恢复**：批准后从挂起点继续本轮，而不是让模型重新发起。
7. **审计落库**：现在只写日志；需要表 + 查询接口，支持按 run/工具回放。

每项都要有独立测试；本章正文完成链、ToolExecutor与成功/失败审计的最小实现；策略执行、审批、超时、并发与审计持久化仍未完成。

### 6.1 本章不做什么

- 不做参数校验、超时、截断、并发、幂等。
- 不接策略与审批；待03.7实现后再补图集成测试。
- 审计只进日志文件，不入库、不提供查询。
- 不区分「策略拒绝」与「工具失败」的错误码。

### 6.2 下一章依赖

03.3 的命令工具会带来真实副作用；它必须复用本执行器，否则策略与审计对 `run_command` 不生效。
