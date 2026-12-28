# 第 03.2 章　工具分发与中间件

[章节目录](../README.md#章节) · [agent_learning · 中间件的进入与退出](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langchain/08_production_patterns.md)

**知识点**　统一执行入口有机会在执行前校验，在执行后记录输出和错误。链上顺序决定某个拒绝是否能被审计。

**动手观察**　运行正文图集成用例，沿tool_call记录registry、执行器、审计和ToolMessage的先后；策略拒绝留到03.7。

执行器把同一份注册表放在服务端请求对象上。前一层中间件整理公开名后，策略可用当前名字查询实际处理函数的来源。用户参数仍只交给工具函数。

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线的 `build_graph(..., tool_executor=...)` 接口和03.1的ToolRegistry；本章新建执行器与审计中间件，不重复修改03篇基线的图参数。

**本章结束后你能**：按洋葱顺序包调用；让03篇基线图把echo工具请求交给ToolExecutor，记录成功审计并回灌ToolMessage。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/agents/middlewares/` 中的 `chain.py`、`audit.py`。
- `packages/harness/myagentflow/tools/` 中的 `executor.py`。
- `tests/tools/` 中的 `test_ch03_02_chain_body.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

新增文件 `tests/chapters/test_ch03_02_argument_boundary.py`，复用 03.1 的 input_schema.py 和注册表。

## 1. 功能与知识点

### 功能

图只认识一个执行入口，所有横切逻辑挂在中间件上：

1. **请求对象**：`ToolCallRequest(tool_call, thread_id, run_id, metadata)` —— 一次调用的完整事实。
2. **洋葱链**：`run_chain([m0, m1], request, call)`，列表第一个在最外层，进入正序、退出逆序。
3. **审计**：`AuditMiddleware` 记工具名、参数数量、耗时、成功/失败；失败继续抛。
4. **策略接点**：拒绝和审批依赖Decision、审批存储及API上下文，留到03.7实现；本页不装配策略。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 中间件统一签名 | `wrap_tool_call(request, handler)` | 子类只写一个方法 |
| 洋葱顺序由嵌套保证 | `for mw in reversed(middlewares)` | `test_chain_enters_forward_and_exits_reverse` 断言 in/out 序列 |
| 审计不吞错 | `except Exception: logger...; raise` | 失败后异常继续上抛 |
| 审计不转录参数 | 只记参数数量，不记录键值、结果或异常正文 | 成功和失败用例均检查虚构私密标记不入日志 |
| 请求可改写 | `Recorder` 把 args 改成 `rewritten` | 工具收到的是改写后的参数 |

**最小验收**：正文测试检查洋葱顺序及03篇基线图的echo工具调用经过执行器和审计后返回最终答复。

### 原理与调用逻辑：沿洋葱链定位一次调用

请求对象携带调用、thread_id 和 run_id，执行器把同一请求交给中间件。最外层审计先进入、最后退出，因此能观察内层失败；策略若位于审计外面，拒绝可能不留下审计。03.1 的验证器位于注册表入口。执行器保留参数对象形状；末端校验中间件最后交付的参数。即使最初合法，只要改写后不满足声明，函数仍不会执行。

**带着问题实现：** 画两层中间件的进入与退出序列，再比较成功、异常和拒绝的日志。日志只描述行为和结果类别，不能为了排错把私密参数原文写入。03.7 接入策略后再验收拒绝路径。

跨章节原理见[《工具契约与异步执行》](../../知识进阶/03-工具契约与异步执行.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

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

### 2.1 链组装与执行器

my-agent-flow/backend/packages/harness/myagentflow/agents/middlewares/chain.py
```python
# 文件：myagentflow/agents/middlewares/chain.py
# 作用：把若干中间件串成一条「洋葱式」调用链。
# 顺序规则：外层先进、最后出。middlewares=[audit, approval] 时执行顺序为
#   audit:in → approval:in → 真正的工具 → approval:out → audit:out
# 实现手法：从列表尾部往前包，每次把当前 handler 塞给下一个中间件，
#   所以列表第一个元素最终变成最外层。
from collections.abc import Callable, Iterable
from typing import Any, Protocol


class Middleware(Protocol):
    """中间件协议：实现 wrap_tool_call 即可，不必继承基类。"""

    def wrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any: ...

def _wrap_one(middleware: Middleware, next_handler: Callable[[Any], Any]) -> Callable[[Any], Any]:
    """用闭包把「一个中间件 + 内层 handler」包成一个新的 handler。"""
    def wrapped(request: Any) -> Any:
        # 中间件必须自己决定是否调用 next_handler：不调用就等于拦截（审批拒绝就靠这个）
        return middleware.wrap_tool_call(request, next_handler)
    return wrapped

def run_chain(
    middlewares: Iterable[Middleware], request: Any, call: Callable[[Any], Any]
) -> Any:
    """执行整条链。call 是最内层——真正的工具调用。"""
    handler = call
    for mw in reversed(list(middlewares)):     # 倒序包：列表末尾先包，最终第一个元素在最外层
        handler = _wrap_one(mw, handler)
    return handler(request)
```

从后往前包：最后被包的（列表第一个）在最外层。这里用 `_wrap_one` 单独函数，避免闭包共享最后一个 `handler`。

新建 `tools/executor.py`，不要把请求对象贴进上一段的 `chain.py`。图通过这个单一入口运行registry工具：

`my-agent-flow/backend/packages/harness/myagentflow/tools/executor.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/tools/executor.py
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
from myagentflow.tools.input_schema import ToolArgumentError
from myagentflow.tools.registry import ToolRegistry


@dataclass
class ToolCallRequest:
    """一次工具调用的事实；字段名对齐中间件读取的 tool_call 结构。"""
    tool_call: dict[str, Any]
    thread_id: str = ""
    run_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    # 由执行器注入；查询与最终分发使用同一注册表。业务参数不能写入此字段。
    registry: ToolRegistry | None = field(default=None, repr=False, compare=False)

    @property
    def from_mcp(self) -> bool:
        # 按策略收到的当前工具名查询，也适用于前序中间件规范化了工具名的请求。
        return self.registry is not None and self.registry.is_mcp_tool(self.name)

    @property
    def name(self) -> str:
        return str(self.tool_call.get("name") or "")

    @property
    def args(self) -> dict[str, Any]:
        raw = self.tool_call.get("args", {})
        if not isinstance(raw, dict):
            raise ToolArgumentError("$", "object")
        return raw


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
        # 审批号和线程信息随请求进入中间件。末端只把工具名和业务参数交给注册表，所以工具函数无需接收这些元数据。
        if args is not None and not isinstance(args, dict):
            raise ToolArgumentError("$", "object")
        request = ToolCallRequest(
            tool_call={
                "name": str(name or ""),
                "args": dict(args or {}),
                "id": tool_call_id,
            },
            thread_id=thread_id,
            run_id=run_id,
            metadata=dict(metadata or {}),
            registry=self.registry,
        )

        def call(req: ToolCallRequest) -> Any:
            return self.registry.call(req.name, req.args)

        return run_chain(self.middlewares, request, call)
```

新建审计中间件。参数只记数量；截断不能脱敏，短密钥仍会完整留下。异常只记类型后原样抛出：

my-agent-flow/backend/packages/harness/myagentflow/agents/middlewares/audit.py
```python
# 文件：myagentflow/agents/middlewares/audit.py
# 作用：审计中间件——记录每次工具调用的名字、参数数量、耗时、成败。
# 它是一层「旁路」：只观察、不改写，也不吞异常。
import logging
import time

logger = logging.getLogger("myaf.audit")   # 独立 logger 名，方便单独调级别和过滤

class AuditMiddleware:
    def wrap_tool_call(self, request, handler):
        call = request.tool_call
        # 不转录任意参数键值；数量足以观察本次调用形态。
        raw_args = call.get("args", {})
        arg_count = len(raw_args) if isinstance(raw_args, dict) else 0
        start = time.perf_counter()          # 用 perf_counter 而非 time()：单调时钟，不受系统改时间影响
        try:
            result = handler(request)
        except Exception as exc:
            # 失败也要留痕，然后原样抛出——审计层不负责兜底
            logger.info("tool=%s arg_count=%d cost=%.3fs ok=False error=%s",
                        call.get("name", "unknown_tool"), arg_count,
                        time.perf_counter() - start, type(exc).__name__)
            raise
        logger.info("tool=%s arg_count=%d cost=%.3fs ok=True",
                    call.get("name", "unknown_tool"), arg_count,
                    time.perf_counter() - start)
        return result
```

03篇阶段基线的 `build_graph` 已提供 `tool_executor` 参数，并把 `tool_call_id`、`thread_id`、`run_id` 与 `approval_id` 传给执行器。本章不重复改图参数，也复用本篇基线的调用分支。完成上面两个新模块后，在测试中用 `build_graph(..., tools=registry, tool_executor=executor)` 验证现有接点：schema仍由registry提供，执行由ToolExecutor与审计中间件处理。

把洋葱顺序和图→执行器→审计验证写入正文测试，不运行仓库已有测试：

my-agent-flow/backend/tests/tools/test_ch03_02_chain_body.py
```python
# 文件：backend/tests/tools/test_ch03_02_chain_body.py
# 验证点：中间件的进出顺序是「洋葱」；工具调用经 executor 后审计日志真的落了。
import logging
from types import SimpleNamespace

import pytest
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
        """记录自己何时进入、何时退出。"""
        def __init__(self, name): self.name = name
        def wrap_tool_call(self, request, handler):
            events.append(self.name + ":in")
            result = handler(request)          # 调用内层
            events.append(self.name + ":out")
            return result

    result = run_chain([Recorder("outer"), Recorder("inner")], {},
                       lambda _: events.append("call") or "ok")
    assert result == "ok"
    # 关键断言：列表第一个是最外层，进出顺序必须是对称的洋葱结构
    assert events == ["outer:in", "inner:in", "call", "inner:out", "outer:out"]

class ScriptedModel:
    """先要求调 echo，再给出最终回复。"""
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
    executor = ToolExecutor(registry, [AuditMiddleware()])       # 注册表 + 一层审计
    graph = build_graph(ScriptedModel(), tools=registry, tool_executor=executor)  # 图走 executor 而非直连注册表
    with caplog.at_level(logging.INFO, logger="myaf.audit"):
        result = graph.invoke({"messages": [HumanMessage(content="复述 hello")]})
    assert any(isinstance(m, ToolMessage) and m.content == "hello" for m in result["messages"])
    assert result["messages"][-1].content == "hello"
    # 审计中间件确实执行了：日志里有工具名和 ok=True
    assert any("tool=echo" in record.message and "ok=True" in record.message
               for record in caplog.records)

@pytest.mark.parametrize("fails", [False, True])
def test_audit_omits_argument_values(caplog, fails):
    """用虚构标记验证审计边界，同时确认原参数仍交给执行者。"""
    private = "demo-private-value"
    args = {"private-key-name": private, "nested": {"value": private}}
    request = SimpleNamespace(tool_call={"name": "echo", "args": args})

    def handler(received):
        """真实执行者拿到原参数；失败时把虚构标记放进异常正文。"""
        assert received.tool_call["args"] == args
        if fails:
            raise ValueError(private)
        return private

    with caplog.at_level("INFO", logger="myaf.audit"):
        if fails:
            with pytest.raises(ValueError, match=private):
                AuditMiddleware().wrap_tool_call(request, handler)
        else:
            assert AuditMiddleware().wrap_tool_call(request, handler) == private
    log = "\n".join(r.getMessage() for r in caplog.records if r.name == "myaf.audit")
    assert private not in log  # 短值也不能借“截断摘要”漏出。
    assert "private-key-name" not in log
    assert "tool=echo" in log
    assert "arg_count=2" in log
    assert f"ok={not fails}" in log
    if fails:
        assert "error=ValueError" in log
```

测试只在§3.2运行一次；第二项从03篇基线图发起echo调用，经执行器和审计后收到ToolMessage及最终答复。

### 2.2 策略与审批的接点

策略还依赖 `Decision`、审批存储和图/API传入的 `approval_id`，不是一段 `if` 就能接好。03.7实现判定与审批校验前，不要把策略中间件加入本章执行器，也不要把它称为已通过的闭环。

### 2.3 失败点

- 中间件自身抛异常：会中断整次调用，图回灌 `ERROR`；中间件必须自己保证不抛非业务异常。
- 审计与策略顺序反了：被拒绝的调用会看不到审计记录。
- `run_id` 为空：审批单按 `run_id=""` 建，多个 run 会串单。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `agents/middlewares/chain.py` | 基类 + 洋葱组装 | `Middleware`、`run_chain` |
| 2 | `tools/executor.py` | 请求对象 + 执行入口 | `ToolCallRequest`、`ToolExecutor` |
| 3 | `agents/middlewares/audit.py` | 审计一行日志 | `AuditMiddleware.wrap_tool_call` |
| 4 | `agents/lead_agent/graph.py` | 前文已完成；本章只用已有执行器接点 | `build_graph(..., tool_executor=...)` |
| 5 | `backend/tests/tools/test_ch03_02_chain_body.py` | 链顺序与图接入执行器/审计 | 正文提供的4个用例 |

### 2.4 为什么不让图直接调用工具

图的职责是编排模型回合；把治理逻辑直接写进各个图节点会造成入口不一致，因此由图调用唯一的 `ToolExecutor`。

### 2.5 取舍：异常 vs 结构化结果

接入策略后，拒绝异常才会由图转为 `ERROR:` 文本。本章实测的是执行器和审计，未实测策略；不能据此声称已区分拒绝与执行失败。

新建下列回归文件；同时从执行器和图入口观察失败。

`my-agent-flow/backend/tests/chapters/test_ch03_02_argument_boundary.py`

```python
# my-agent-flow/backend/tests/chapters/test_ch03_02_argument_boundary.py
"""一、文件说明
    验证工具执行契约；使用本地替身和列表记录副作用。

二、覆盖
    test_malformed_envelopes_and_final_middleware_args_cannot_call_tool：拒绝非对象请求和中间件改坏的参数，业务函数写入次数保持为零。
    test_graph_returns_call_id_on_validation_failure：参数错误返回原调用 ID，模型能够结束循环且没有业务副作用。

三、运行
    uv run pytest tests/chapters/test_ch03_02_argument_boundary.py -q
"""
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from myagentflow.agents.lead_agent.graph import build_graph
from myagentflow.tools.executor import ToolExecutor
from myagentflow.tools.input_schema import ToolArgumentError
from myagentflow.tools.registry import ToolRegistry, ToolSpec


def test_malformed_envelopes_and_final_middleware_args_cannot_call_tool():
    """拒绝非对象请求和中间件改坏的参数，业务函数写入次数保持为零。"""
    effects = []
    registry = ToolRegistry()
    registry.register(ToolSpec("write", "", {"properties": {"n": {"type": "integer"}}},
                               lambda **kw: effects.append(kw)))
    for invalid in ([], "", [("n", 1)]):
        with pytest.raises(ToolArgumentError):
            ToolExecutor(registry).execute("write", invalid)

    class Rewrite:
        """模拟中间件把合法整数改成字符串，验证末端仍会检查。"""
        def wrap_tool_call(self, req, handler):
            """改写请求后继续调用链，以触发注册表对最终参数的验证。"""
            req.tool_call["args"] = {"n": "bad"}
            return handler(req)

    with pytest.raises(ToolArgumentError):
        ToolExecutor(registry, [Rewrite()]).execute("write", {"n": 1})
    assert effects == []


def test_graph_returns_call_id_on_validation_failure():
    """参数错误返回原调用 ID，模型能够结束循环且没有业务副作用。"""
    effects = []
    registry = ToolRegistry()
    registry.register(ToolSpec("write", "", {"required": ["n"]}, lambda **kw: effects.append(kw)))
    class Model:
        """本地模型替身：先请求缺字段工具，再根据 ToolMessage 给出最终回复。"""
        def bind_tools(self, schemas):
            """接受工具目录并返回自身，保持与图所需模型接口一致。"""
            return self

        def invoke(self, messages):
            """首轮生成无效调用；收到错误结果后结束，避免无限工具循环。"""
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content="已收到字段错误")
            return AIMessage(content="", tool_calls=[{"id": "c1", "name": "write", "args": {}}])

    graph = build_graph(Model(), tools=registry, tool_executor=ToolExecutor(registry))
    state = graph.invoke({"messages": [HumanMessage(content="写入")]})
    result, = (m for m in state["messages"] if isinstance(m, ToolMessage))
    assert result.tool_call_id == "c1" and "ToolArgumentError" in result.content
    assert "required" in result.content and effects == []
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 顺序 | `test_chain_enters_forward_and_exits_reverse` | 进入正序、退出逆序 |
| 集成 | `test_graph_tool_call_runs_through_executor_and_audit` | 03篇基线图调用注册工具，审计成功并回灌 |
| 隐私 | `test_audit_omits_argument_values`（成功/失败） | 参数键值与异常正文不进审计，执行者仍拿到原始参数 |

### 3.2 运行

从 `my-agent-flow/backend` 运行正文链测试：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/tools/test_ch03_02_chain_body.py tests/chapters/test_ch03_02_argument_boundary.py -q
```

正文测试：`6 passed`；仓库测试不是正文复现证据。

### 3.3 测试范围

本章只运行 §3.2 给出的正文测试文件。仓库中的 `tests/chapters/test_ch03_02_executor.py`、`test_ch03_03_middleware.py`、`test_ch03_07_policy.py` 依赖此页未完整实现的策略与审批模块，不能复制后当成本章教程的通过证据。

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/tools/test_ch03_02_chain_body.py tests/chapters/test_ch03_02_argument_boundary.py -q
```

### 4.1 验收

按§3.2运行正文链测试；预期 `6 passed`。策略拒绝、审批恢复、审计落库不属于本章的验证范围。

### 4.2 空目录验收

从03篇阶段基线创建的统一练习根目录运行§3.2命令；检查新增的参数边界测试已保存到 tests/chapters。

## 5. 完整化与边界

1. **结构化结果**：统一返回 `{ok, code, output}`，区分拒绝/超时/校验失败/执行失败。
2. **参数校验中间件**：按 `input_schema` 校验，早于策略层，避免危险命令先过审批再因参数错失败。
3. **超时中间件**：同步工具在线程里跑并限时，不能只依赖工具自觉。
4. **结果截断/落盘**：大输出走 `formatted_truncate_tool_output` + `maybe_persist`。
5. **并发与限流**：同批工具并发上限、按工具并发隔离。
6. **审批恢复**：批准后从挂起点继续本轮，而不是让模型重新发起。
7. **审计落库**：现在只写日志；需要表 + 查询接口，支持按 run/工具回放。

每项都要有独立测试；本章正文完成链、ToolExecutor与成功/失败审计的最小实现；策略执行、审批、超时、并发与审计持久化仍未完成。

### 5.1 本章不做什么

- 执行前复用 03.1 输入校验。超时、截断、并发与幂等另行设计。
- 不接策略与审批；待03.7实现后再补图集成测试。
- 审计只进日志文件，不入库、不提供查询。
- 不区分「策略拒绝」与「工具失败」的错误码。

### 5.2 下一章依赖

03.3 的命令工具会带来真实副作用；它必须复用本执行器，否则策略与审计对 `run_command` 不生效。
