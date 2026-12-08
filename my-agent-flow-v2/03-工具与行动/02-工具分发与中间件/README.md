# 第 03.2 章　工具分发与中间件

[章节目录](../README.md#章节) · [agent_learning · 中间件的进入与退出](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langchain/08_production_patterns.md)

**知识点**　统一执行入口有机会在执行前校验，在执行后记录输出和错误。链上顺序决定某个拒绝是否能被审计。

**动手观察**　运行执行器和中间件测试，画出检查、执行、审计顺序。再用 03 篇拒绝样例确认被拒绝动作的输出和日志。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 02.2 章建好 `backend/packages/harness/myagentflow/context/short_term.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：两个中间件时事件序列为 `outer:in → inner:in → call → inner:out → outer:out`；工具抛错时中间件仍退出且异常不被吞。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── agents/
    │               └── middlewares/
    │                   └── chain.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            ├── test_ch03_02_executor.py    ← 本章测试
            └── test_ch03_03_middleware.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

### 功能

图只认识一个执行入口，所有横切逻辑挂在中间件上：

1. **请求对象**：`ToolCallRequest(tool_call, thread_id, run_id, metadata)` —— 一次调用的完整事实。
2. **洋葱链**：`run_chain([m0, m1], request, call)`，列表第一个在最外层，进入正序、退出逆序。
3. **审计**：`AuditMiddleware` 记工具名、参数摘要（截 120 字）、耗时、成功/失败；失败继续抛。
4. **策略**：`PolicyMiddleware` 调 `sandbox.policy.evaluate`，deny 抛 `PolicyDenied`，ask 抛 `ApprovalRequired`。

`/api/chat` 的装配顺序是 `[AuditMiddleware(), PolicyMiddleware(store)]`：审计在最外层，能看到「被策略拒绝」也记一条。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 中间件统一签名 | `wrap_tool_call(request, handler)` | 子类只写一个方法 |
| 洋葱顺序由嵌套保证 | `for mw in reversed(middlewares)` | `test_chain_is_onion` 断言 in/out 序列 |
| 审计不吞错 | `except Exception: logger...; raise` | 失败后异常继续上抛 |
| 参数摘要要截断 | `_brief(args, limit=120)` | 日志里不出现完整密钥 |
| 请求可改写 | `Recorder` 把 args 改成 `rewritten` | 工具收到的是改写后的参数 |
| 策略在工具前生效 | deny 时 `stub.calls == []` | `test_deny_blocks_before_tool_runs` |

**最小验收**：两个中间件时事件序列为 `outer:in → inner:in → call → inner:out → outer:out`；工具抛错时中间件仍退出且异常不被吞。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021) → [`h:persistence/audit_log.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/audit_log.py) → [`h:tools/tool_result_shaper.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/tool_result_shaper.py)

先修知识与实验：[agent_learning · 中间件的进入与退出](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langchain/08_production_patterns.md) · [篇级代码](../../03-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8/README.md#章节)

**与 EvoFlow 的差异**：

EvoFlow 的执行器还做：参数校验、超时、结果截断/落盘、并发控制、幂等、审批恢复。本章只做「链 + 审计 + 策略」，其余分到 03.4/03.7。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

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

### 3.1 链组装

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

把洋葱顺序验证写入正文测试；它沿用本节 `run_chain`，不用仓库已有测试：

my-agent-flow/backend/tests/tools/test_ch03_02_chain_body.py
```python
from myagentflow.agents.middlewares.chain import run_chain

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
```

从 `my-agent-flow` 运行：`PYTHONPATH=backend/packages/harness uv run pytest backend/tests/tools/test_ch03_02_chain_body.py -q`，预期 `1 passed`。此测试只闭合链组装；下面的策略片段目前没有本章可独立复现的 `Decision`、审批存储和执行器接线，不能把它说成策略端到端通过。

### 3.2 策略中间件

my-agent-flow/backend/packages/harness/myagentflow/agents/middlewares/policy.py
```python
if result.decision is Decision.deny:
    raise PolicyDenied(f"拒绝执行：{result.reason}")
if result.decision is Decision.ask:
    approval_id = str((getattr(request, "metadata", {}) or {}).get("approval_id") or "")
    if approval_id and self.store.is_approved(approval_id, tool, args):
        return handler(request)
    ...
    raise ApprovalRequired(ap.id, result.reason)
return handler(request)
```

只有 shell 类工具走策略；`read_file`/`echo` 不受影响。审批单校验同时比对 tool 和 args：换命令不能复用旧单。

### 3.3 失败点

- 中间件自身抛异常：会中断整次调用，图回灌 `ERROR`；中间件必须自己保证不抛非业务异常。
- 审计与策略顺序反了：被拒绝的调用会看不到审计记录。
- `run_id` 为空：审批单按 `run_id=""` 建，多个 run 会串单。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `agents/middlewares/chain.py` | 基类 + 洋葱组装 | `Middleware`、`run_chain` |
| 2 | `tools/executor.py` | 请求对象 + 执行入口 | `ToolCallRequest`、`ToolExecutor` |
| 3 | `agents/middlewares/audit.py` | 审计一行日志 | `AuditMiddleware`、`_brief` |
| 4 | `agents/middlewares/policy.py` | allow/ask/deny 接线 | `PolicyMiddleware` |
| 5 | `app/gateway/routers/chat.py` | 装配中间件 | `ToolExecutor(tools, [...])` |
| 6 | `tests/chapters/test_ch03_02_executor.py` | 执行器行为 | 2 个用例 |
| 7 | `tests/chapters/test_ch03_03_middleware.py` | 洋葱与审计 | 3 个用例 |
| 8 | `tests/chapters/test_ch03_07_policy.py` | 策略与审批 | 7 个用例 |

### 3.4 为什么不让图直接调用工具

图的职责是编排模型回合；把审计、策略、审批放进图，会导致「换一个入口就绕过了治理」。执行器是唯一入口，图只认它。

### 3.5 取舍：异常 vs 结构化结果

现在策略拒绝以异常形式抛出，图把它变成 `ERROR:` 文本回灌。好处是链路简单；坏处是「被拒绝」和「执行失败」在模型看来一样。结构化结果（`{"ok":false,"code":"denied"}`）能区分，但要图配合解析。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_executor_runs_middleware_and_tool` | 中间件改写参数并记录顺序 |
| 失败 | `test_executor_does_not_swallow_errors` | 未知工具抛 `KeyError`，不吞 |
| 顺序 | `test_chain_is_onion` | 进入正序、退出逆序 |
| 失败 | `test_chain_propagates_error` | 工具抛错时中间件仍退出 |
| 审计 | `test_audit_logs_success` | 记工具名、参数摘要、耗时、ok=True |
| 策略 | `test_deny_blocks_before_tool_runs` | deny 时工具未执行 |
| 审批 | `test_ask_passes_after_approval_only` | 未批准拒绝，批准后放行 |

### 4.2 运行

从 `my-agent-flow` 运行正文链测试：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/tools/test_ch03_02_chain_body.py -q
```

正文链测试：`1 passed`；仓库测试不是正文复现证据。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch03_02_executor.py`

```python
"""第 03.2 章：工具执行器与中间件链的最小行为测试。"""

from __future__ import annotations

import pytest
from myagentflow.agents.middlewares.chain import Middleware
from myagentflow.tools.builtins.echo import register_echo
from myagentflow.tools.executor import ToolExecutor
from myagentflow.tools.registry import ToolRegistry

class Recorder(Middleware):
    """记录进入/退出顺序，并改写一次参数。"""

    def __init__(self) -> None:
        self.order: list[str] = []

    def wrap_tool_call(self, request, handler):
        self.order.append("before")
        request.tool_call["args"]["text"] = "rewritten"
        result = handler(request)
        self.order.append("after")
        return result

def test_executor_runs_middleware_and_tool():
    registry = ToolRegistry()
    register_echo(registry)
    recorder = Recorder()
    executor = ToolExecutor(registry, [recorder])

    result = executor.execute("echo", {"text": "original"}, tool_call_id="c1")

    assert result == "rewritten"
    assert recorder.order == ["before", "after"]

def test_executor_does_not_swallow_errors():
    executor = ToolExecutor(ToolRegistry(), [])

    with pytest.raises(KeyError):
        executor.execute("missing", {})
```

`backend/tests/chapters/test_ch03_03_middleware.py`

```python
"""一、文件说明
    03/03 中间件链：洋葱顺序、异常继续上抛、审计只留一行。

二、覆盖
    test_chain_is_onion()        列表第一个在最外层：进正序、出逆序。
    test_chain_propagates_error() 工具抛异常时，中间件仍退出且异常不被吞。
    test_audit_logs_success()    审计记录工具名、参数摘要、耗时、ok=True。

三、运行
    uv run pytest tests/chapters/test_ch03_03_middleware.py -q
"""

from __future__ import annotations

from types import SimpleNamespace

def _request(name: str = "echo", args: dict | None = None):
    """构造最小工具请求；只保留中间件会读的 name/args。"""
    return SimpleNamespace(tool_call={"name": name, "args": args or {}})

def test_chain_is_onion():
    """列表第一个在最外层：进正序、出逆序。"""
    from myagentflow.agents.middlewares.chain import Middleware, run_chain

    events: list[str] = []

    class Rec(Middleware):
        """记录进入/退出顺序的中间件替身。"""

        def __init__(self, name: str) -> None:
            """保存名字，供事件序列断言。"""
            self.name = name

        def wrap_tool_call(self, request, handler):
            """进入时记 in，退出时记 out；不改变工具结果。"""
            events.append(f"{self.name}:in")
            try:
                return handler(request)
            finally:
                events.append(f"{self.name}:out")

    result = run_chain(
        [Rec("outer"), Rec("inner")],
        _request(),
        lambda req: events.append("call") or "ok",
    )
    assert result == "ok"
    assert events == ["outer:in", "inner:in", "call", "inner:out", "outer:out"]

def test_chain_propagates_error():
    """工具抛异常时，中间件仍退出且异常不被吞。"""
    import pytest
    from myagentflow.agents.middlewares.chain import Middleware, run_chain

    events: list[str] = []

    class Rec(Middleware):
        """只记录进出的中间件替身，用于验证异常路径也会退出。"""

        def wrap_tool_call(self, request, handler):
            """进入记 in，finally 记 out；异常继续上抛。"""
            events.append("in")
            try:
                return handler(request)
            finally:
                events.append("out")

    def boom(req):
        """模拟工具执行失败：记录调用后抛 ValueError。"""
        events.append("call")
        raise ValueError("tool failed")

    with pytest.raises(ValueError):
        run_chain([Rec()], _request(), boom)
    assert events == ["in", "call", "out"]

def test_audit_logs_success(caplog):
    """审计记录工具名、参数摘要、耗时、ok=True。"""
    from myagentflow.agents.middlewares.audit import AuditMiddleware
    from myagentflow.agents.middlewares.chain import run_chain

    with caplog.at_level("INFO", logger="myaf.audit"):
        run_chain(
            [AuditMiddleware()],
            _request("echo", {"text": "hi"}),
            lambda req: "pong",
        )
    assert any(
        "tool=echo" in r.message and "ok=True" in r.message for r in caplog.records
    )
```

## 5. 验收

### 5.1 验收

从 `my-agent-flow` 运行正文链测试：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/tools/test_ch03_02_chain_body.py -q
```

预期：`1 passed`。本用例只验证链进入正序、退出逆序；策略和审计没有本章正文集成测试。

### 5.2 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch03_02_executor.py backend/tests/chapters/test_ch03_03_middleware.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

1. **结构化结果**：统一返回 `{ok, code, output}`，区分拒绝/超时/校验失败/执行失败。
2. **参数校验中间件**：按 `input_schema` 校验，早于策略层，避免危险命令先过审批再因参数错失败。
3. **超时中间件**：同步工具在线程里跑并限时，不能只依赖工具自觉。
4. **结果截断/落盘**：大输出走 `formatted_truncate_tool_output` + `maybe_persist`。
5. **并发与限流**：同批工具并发上限、按工具并发隔离。
6. **审批恢复**：批准后从挂起点继续本轮，而不是让模型重新发起。
7. **审计落库**：现在只写日志；需要表 + 查询接口，支持按 run/工具回放。

每项都要有独立测试；当前只完成链、审计、策略。

### 6.1 本章不做什么

- 不做参数校验、超时、截断、并发、幂等。
- 不做审批通过后的自动恢复；本轮以 `ApprovalRequired` 结束。
- 审计只进日志文件，不入库、不提供查询。
- 不区分「策略拒绝」与「工具失败」的错误码。

### 6.2 下一章依赖

03.3 的命令工具会带来真实副作用；它必须复用本执行器，否则策略与审计对 `run_command` 不生效。
