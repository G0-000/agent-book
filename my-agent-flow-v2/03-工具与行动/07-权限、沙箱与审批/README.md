# 第 03.7 章　权限、沙箱与审批

[章节目录](../README.md#章节) · [agent_learning · 审批与恢复](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/05_human_in_the_loop.md)

**知识点**　执行前可以通过、拒绝或等待人批准。恢复时需要保留同一请求的身份及参数，避免批准和执行错配。

**动手观察**　跑策略用例，给允许、拒绝、等待各写一条状态。再从原仓审批服务顺着请求 ID 追到恢复入口。

## 0. 前置与目录结构

**前置**：沿用03.1的ToolRegistry、03.2的ToolExecutor和03.3的workspace工具；本章新增策略与审批判定。只有完成本页实现后，才可把PolicyMiddleware传入执行器。

**本章结束后你能**：`rm -rf /` 被拒且工具调用数为 0；写盘命令生成审批单；批准后带 `approval_id` 重发，工具执行并回灌，换参数仍被拦。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── sandbox/
    │               └── policy.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            ├── test_ch03_07_policy.py    ← 本章测试
            └── test_ch06_03_approvals.py    ← 本章测试
```

> **复现状态**：本章正文测试已在同一个新练习工程按顺序运行：9 passed，覆盖策略、中间件、参数绑定、API和run取消；审批存储仍为进程内，批准后由客户端重发而非图自动恢复。

## 1. 功能与知识点

### 功能

危险命令不能只靠提示词劝阻，要有一道代码层的门：

1. **三档判定**：`deny → ask → allow`，先判危险模式，再判写操作。顺序反了会出现「写操作已批准，但命令其实是 `rm -rf /`」。
2. **deny**：`rm -rf /`、fork bomb、`mkfs/dd if=`、`curl … | sh` 直接 `PolicyDenied`，工具不执行。
3. **ask**：写盘特征（`> /`、`tee`、`sed -i`）生成审批单；无批准单抛 `ApprovalRequired(approval_id)`。带 `body.approval_id` 重发本轮时会经 `configurable` 传到执行器 metadata，已批准才放行。
4. **审批单**：`ApprovalStore` 按 `run_id + tool + args` 复用 pending；`resolve()` 只有 `approved/rejected`，终态不可改。
5. **API**：`GET /api/approvals?run_id=`、`POST /api/approvals/{id}`；404/409/400 各自区分。
6. **run 取消连带作废**：`cancel_run(run_id)` 把该 run 的 pending 全置 `cancelled`。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 判定顺序 | 先 `DANGEROUS` 后 `WRITE_MARKERS` | `rm -rf /` 不会落到 ask |
| 批准不能洗白危险命令 | deny 在 ask 之前，且不查批准单 | `test_deny_blocks_before_tool_runs` |
| 审批单绑定参数 | `is_approved(id, tool, args)` 比对三者 | 换命令仍需新单 |
| pending 复用 | `find_pending` 命中就返回旧单 | 同 run 重复调用不刷屏 |
| 终态不可改 | `resolve` 对非 pending 抛 `RuntimeError` | 第二次批准 409 |
| 取消按 run 生效 | `cancel_run` 批量置 cancelled | 放弃本轮不用逐单点拒绝 |

**最小验收**：`rm -rf /` 被拒且工具调用数为 0；写盘命令生成审批单；批准后带 `approval_id` 重发，工具执行并回灌，换参数仍被拦。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:sandbox/middleware.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/sandbox/middleware.py) → [`h:agents/tool_approval_service.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/tool_approval_service.py) → [`h:agents/tool_approval_resume.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/tool_approval_resume.py) → [`h:session_tool_binding/service.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/session_tool_binding/service.py)

先修知识与实验：[agent_learning · 审批与恢复](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/05_human_in_the_loop.md) · [篇级代码](../../03-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8/README.md#章节)

**与 EvoFlow 的差异**：

EvoFlow 的审批还包含：持久化审批单、按用户/租户隔离、审批超时事件、批量批准、批准后恢复执行、危险命令 AST 级解析。本章只做「正则判定 + 内存审批 + HTTP 决策」。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[ToolExecutor.execute run_command] --> B[PolicyMiddleware]
    B --> C[evaluate command]
    C --> D{decision}
    D -- deny --> E[PolicyDenied]
    D -- ask --> F{metadata.approval_id 已批准?}
    F -- 是 --> G[执行工具]
    F -- 否 --> H[find_pending 或 create]
    H --> I[ApprovalRequired approval_id]
    D -- allow --> G
    G --> J[结果回灌]
```

### 3.1 策略正则

my-agent-flow/backend/packages/harness/myagentflow/sandbox/policy.py
```python
"""一、文件说明
    沙箱策略：allow / ask / deny。
    判定顺序必须是 deny → ask → allow：
    先判危险命令，避免「写操作批准了，但命令其实是 rm -rf /」。

二、目录结构
    packages/harness/myagentflow/sandbox/
    ├── __init__.py
    ├── approvals.py  审批单：一次危险调用一张单子。
    └── policy.py  ← 本文件

三、关键方法
    Decision      策略结论：放行 / 询问 / 拒绝。
    PolicyResult  策略结论加上命中的原因。
    evaluate()    按危险模式与写操作标记给命令定级。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class Decision(str, Enum):
    """策略结论：放行 / 询问 / 拒绝。"""
    allow = "allow"
    ask = "ask"
    deny = "deny"


# 一票否决的命令特征：出现即 deny，先于「是否已批准」判断（批准也不能放行）
DANGEROUS = [
    re.compile(r"rm\s+-rf\s+/"),
    re.compile(r":\s*\(\s*\)\s*\{"),
    re.compile(r"mkfs|dd\s+if="),
    re.compile(r"curl[^|]*\|\s*(sh|bash)"),
]
# 写盘特征：命中则从 allow 降级为 ask（要人批），不直接 deny——写文件本身是正常需求
WRITE_MARKERS = [re.compile(r">\s*/"), re.compile(r"\btee\b"), re.compile(r"\bsed\s+-i\b")]


@dataclass(frozen=True)
class PolicyResult:
    """策略结论加上命中的原因。"""
    decision: Decision
    reason: str


def evaluate(command: str) -> PolicyResult:
    """按危险模式与写操作标记给命令定级。"""
    for pat in DANGEROUS:
        if pat.search(command):
            return PolicyResult(Decision.deny, f"命中危险模式：{pat.pattern}")
    for pat in WRITE_MARKERS:
        if pat.search(command):
            return PolicyResult(Decision.ask, "疑似写文件，需要人工确认")
    return PolicyResult(Decision.allow, "未命中限制")
```

### 3.2 审批单生命周期

my-agent-flow/backend/packages/harness/myagentflow/sandbox/approvals.py
```python
"""一、文件说明
    审批单：一次危险调用一张单子。
    为什么用 deadline 而不是定时器：
    重启后定时器全丢，deadline 存在表里，进程起来照样能判过期。

二、目录结构
    packages/harness/myagentflow/sandbox/
    ├── __init__.py
    ├── approvals.py  ← 本文件
    └── policy.py  沙箱策略：allow / ask / deny。

三、关键方法
    Approval       一条待审批的工具调用：run、工具、参数、状态、截止时间。
    ApprovalStore  内存审批队列：创建、通过、拒绝、清理超时项。
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

# 审批单的终态：pending 之外四个。expired 也是终态，过期后不能再被批准
ALLOWED = {"approved", "rejected", "expired", "cancelled"}

_STORE = None


def get_approval_store() -> ApprovalStore:
    """进程内审批单例；API 与工具中间件共用同一份。"""
    global _STORE
    if _STORE is None:
        _STORE = ApprovalStore()
    return _STORE


@dataclass
class Approval:
    """一条待审批的工具调用：run、工具、参数、状态、截止时间。"""
    run_id: str
    tool: str
    args: dict
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    status: str = "pending"
    deadline: float = field(default_factory=lambda: time.time() + 300)


class ApprovalStore:
    """内存审批队列：创建、通过、拒绝、清理超时项。"""
    def __init__(self) -> None:
        self._items: dict[str, Approval] = {}

    def create(self, run_id: str, tool: str, args: dict, ttl: int = 300) -> Approval:
        ap = Approval(run_id=run_id, tool=tool, args=dict(args), deadline=time.time() + ttl)
        self._items[ap.id] = ap
        return ap

    def find_pending(self, run_id: str, tool: str, args: dict) -> Approval | None:
        """同一 run/工具/参数只保留一张 pending 单，避免模型重试刷屏。"""
        for ap in self._items.values():
            if ap.status == "pending" and ap.run_id == run_id and ap.tool == tool and ap.args == dict(args):
                return ap
        return None

    def get(self, approval_id: str) -> Approval | None:
        """按 id 取审批单；不存在返回 None。"""
        return self._items.get(approval_id)

    def list_pending(self, run_id: str | None = None) -> list[Approval]:
        """列 pending 审批单；可按 run_id 过滤。"""
        items = [a for a in self._items.values() if a.status == "pending"]
        if run_id:
            items = [a for a in items if a.run_id == run_id]
        return sorted(items, key=lambda a: a.deadline)

    def is_approved(self, approval_id: str, tool: str, args: dict, now: float | None = None) -> bool:
        """审批单必须已批准、未过期，且工具与参数完全一致。"""
        ap = self._items.get(approval_id)
        if ap is None or ap.status != "approved":
            return False
        if now is not None and now > ap.deadline:
            ap.status = "expired"
            return False
        return ap.tool == tool and ap.args == dict(args)

    def resolve(self, approval_id: str, decision: str, now: float | None = None) -> Approval:
        ap = self._items[approval_id]
        now = now or time.time()
        if ap.status != "pending":
            raise RuntimeError(f"审批单已是终态：{ap.status}")
        if decision not in {"approved", "rejected"}:
            raise ValueError(f"非法决定：{decision}")
        if now > ap.deadline:
            ap.status = "expired"          # 超时优先于用户点按钮
        else:
            ap.status = decision
        return ap

    def cancel_run(self, run_id: str) -> int:
        n = 0
        for ap in self._items.values():
            if ap.run_id == run_id and ap.status == "pending":
                ap.status = "cancelled"; n += 1
        return n
```

### 3.3 执行前拦截

my-agent-flow/backend/packages/harness/myagentflow/agents/middlewares/policy.py
```python
"""策略与审批中间件：deny 直接拒绝，ask 没有批准单就挂起。"""
from __future__ import annotations

from typing import Any

from myagentflow.agents.middlewares.chain import Middleware
from myagentflow.sandbox.approvals import ApprovalStore
from myagentflow.sandbox.policy import Decision, evaluate


class PolicyDenied(RuntimeError):
    """危险命令直接拒绝；模型会收到 ERROR，整轮不中断。"""


class ApprovalRequired(RuntimeError):
    """需要人工批准；异常里带 approval_id，供 API 展示。"""

    def __init__(self, approval_id: str, reason: str) -> None:
        super().__init__(f"审批未完成：{approval_id}（{reason}）")
        self.approval_id = approval_id


_SHELL_TOOLS = {"run_command", "start_background_command"}
_MCP_PREFIX = "mcp__"
_MCP_ALLOW_ENV = "MYAF_MCP_ALLOW"


class PolicyMiddleware(Middleware):
    """按 sandbox.policy 判定命令；ask 时校验 approval_id 后放行。"""

    name = "policy"

    def __init__(self, store: ApprovalStore | None = None) -> None:
        self.store = store or ApprovalStore()

    def _gate(self, request: Any, handler: Any, reason: str) -> Any:
        """ask 分支：有匹配的批准单就放行，否则挂起并抛 ApprovalRequired。"""
        tool = getattr(request, "name", "")
        args = getattr(request, "args", {}) or {}
        approval_id = str((getattr(request, "metadata", {}) or {}).get("approval_id") or "")
        if approval_id and self.store.is_approved(approval_id, tool, args):
            return handler(request)
        pending = self.store.find_pending(
            str(getattr(request, "run_id", "") or ""), tool, args
        )
        ap = pending or self.store.create(
            str(getattr(request, "run_id", "") or ""), tool, args
        )
        raise ApprovalRequired(ap.id, reason)

    def wrap_tool_call(self, request: Any, handler: Any) -> Any:
        tool = getattr(request, "name", "")
        args = getattr(request, "args", {}) or {}

        # 外部 MCP 工具默认不可信：白名单 = config.yaml 的 mcp.allow，
        # 环境变量 MYAF_MCP_ALLOW 只做运行时追加（两处取并集）；名单外必须先审批。
        if tool.startswith(_MCP_PREFIX):
            import os

            from myagentflow.config.app_config import get_app_config

            allowed = set(get_app_config().mcp.allow)
            allowed.update(
                x.strip()
                for x in os.getenv(_MCP_ALLOW_ENV, "").split(",")
                if x.strip()
            )
            if tool in allowed:
                return handler(request)
            return self._gate(request, handler, "外部 MCP 工具默认需要审批")

        if tool not in _SHELL_TOOLS:
            return handler(request)

        command = str(args.get("command") or "")
        result = evaluate(command)
        if result.decision is Decision.deny:
            raise PolicyDenied(f"拒绝执行：{result.reason}")

        if result.decision is Decision.ask:
            return self._gate(request, handler, result.reason)

        return handler(request)
```

### 3.4 失败点

- 审批单 TTL：`create(ttl=300)`，过期后 `is_approved` 为 False；前端要显示 deadline。
- `run_id` 为空：中间件用 `run_id=""` 建单，多 run 串单；图里必须传 `run_id`。
- 审批 API 用的是全局 store：`get_approval_store()` 是进程内单例，重启丢单。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `sandbox/policy.py` | 三档判定 | `Decision`、`PolicyResult`、`evaluate` |
| 2 | `sandbox/approvals.py` | 审批单生命周期 | `Approval`、`ApprovalStore`、`get_approval_store` |
| 3 | `agents/middlewares/policy.py` | 工具执行前拦截 | `PolicyMiddleware`、`ApprovalRequired` |
| 4 | `app/gateway/routers/approvals.py` | 列表/批准/拒绝 | `list_approvals`、`decide` |
| 5 | `app/gateway/main.py` | 挂载路由 | `approvals_router` |
| 6 | `tests/chapters/test_ch03_07_policy.py` | 策略 + 审批 + API | 7 个用例 |
| 7 | `tests/chapters/test_ch06_03_approvals.py` | 终态与按 run 取消 | 1 个用例 |

### 3.5 为什么中间件只管 shell

`read_file`/`write_file` 走路径守卫（03.3），不是命令；`echo` 无副作用。策略只对 `run_command` / `start_background_command` 生效，避免「读文件也要审批」把 Agent 卡死。

### 3.6 取舍：异常 vs 挂起

- 异常：实现简单，模型会看到 `ERROR: 审批未完成`，可以继续对话；但本轮无法「批准后自动续跑」。
- 挂起：LangGraph `interrupt` 能暂停并恢复，但要处理 checkpoint 恢复、前端状态、超时。

当前选异常，把恢复列进完整化；**不能声称「审批流已端到端闭环」**。

### 3.7 审批 HTTP 入口

把 API 挂到轻量 FastAPI 应用的 `/api` 前缀。测试只装配这一条路由，不启动未涉及的后台 worker。

my-agent-flow/backend/app/gateway/routers/approvals.py
```python
"""审批 API：列 pending、批准/拒绝。审批单进程内共享。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter()


class DecisionIn(BaseModel):
    decision: str
    run_id: str = ""


def _store():
    from myagentflow.sandbox.approvals import get_approval_store

    return get_approval_store()


def _to_dict(ap) -> dict:
    return {
        "id": ap.id,
        "run_id": ap.run_id,
        "tool": ap.tool,
        "args": ap.args,
        "status": ap.status,
        "deadline": ap.deadline,
    }


@router.get("/approvals")
def list_approvals(run_id: str = "") -> dict:
    return {"items": [_to_dict(ap) for ap in _store().list_pending(run_id or None)]}


@router.post("/approvals/{approval_id}")
def decide(approval_id: str, body: DecisionIn) -> dict:
    ap = _store().get(approval_id)
    if ap is None:
        raise HTTPException(status_code=404, detail=f"审批单不存在：{approval_id}")
    try:
        ap = _store().resolve(approval_id, body.decision)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _to_dict(ap)
```

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 安全 | `test_deny_blocks_before_tool_runs` | deny 时工具未执行 |
| 正常 | `test_allow_runs_tool` | 普通命令直接放行 |
| 审批 | `test_ask_creates_pending_and_blocks_once` | 生成 pending，重复调用复用同单 |
| 审批 | `test_ask_passes_after_approval_only` | 未批准拒绝，批准后放行，换参数仍拦 |
| 接线 | `test_graph_forwards_approval_id` | 图把 `configurable.approval_id` 传进执行器 metadata |
| 隔离 | `test_non_shell_tool_is_untouched` | echo 不受策略影响 |
| API | `test_approvals_api_lists_and_resolves` | 列表/批准/终态 409/不存在 404 |
| 同源 | `test_policy_decision_shape` | 策略判定只有一套正则 |
| 终态 | `test_terminal_and_cancel` | 终态不可改，取消按 run 生效 |

### 4.2 运行

从课程练习根目录、在已初始化的 my-agent-flow 工程中执行：

```bash
cd my-agent-flow
PYTHONPATH=backend/packages/harness:backend uv run pytest backend/tests/chapters/test_ch03_07_policy.py backend/tests/chapters/test_ch06_03_approvals.py -q
```

本轮结果以独立练习目录的运行输出为准。

### 4.3 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch03_07_policy.py`

```python
"""第 03.7 章：策略与审批中间件的最小行为测试。

覆盖：
- deny：危险命令直接拒绝，工具根本不执行
- allow：普通命令放行，中间件不改写结果
- ask：没有批准单时抛 ApprovalRequired，并登记 pending
- ask 已批准：带 approval_id 重试才放行；批准单与 run/tool/args 绑定
- 非 shell 工具不受策略链影响
- 审批 API：列表、批准、终态不可再改
"""

from __future__ import annotations

import pytest
from myagentflow.agents.middlewares.policy import (
    ApprovalRequired,
    PolicyDenied,
    PolicyMiddleware,
)
from myagentflow.sandbox.approvals import ApprovalStore
from myagentflow.sandbox.policy import Decision


class ShellStub:
    """假的 shell 工具：只记录调用，不真执行。"""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def run(self, command: str) -> str:
        self.calls.append({"command": command})
        return f"ran: {command}"


def _executor_with(store: ApprovalStore, stub: ShellStub):
    from myagentflow.tools.executor import ToolExecutor
    from myagentflow.tools.registry import ToolRegistry, ToolSpec

    reg = ToolRegistry()
    reg.register(ToolSpec(
        name="run_command",
        description="stub",
        input_schema={"type": "object", "properties": {"command": {"type": "string"}}},
        fn=stub.run,
    ))
    return ToolExecutor(reg, [PolicyMiddleware(store)])


def test_deny_blocks_before_tool_runs():
    stub = ShellStub()
    store = ApprovalStore()
    ex = _executor_with(store, stub)

    with pytest.raises(PolicyDenied):
        ex.execute("run_command", {"command": "rm -rf /"}, run_id="r1")

    assert stub.calls == []


def test_allow_runs_tool():
    stub = ShellStub()
    ex = _executor_with(ApprovalStore(), stub)

    assert ex.execute("run_command", {"command": "ls -la"}, run_id="r1") == "ran: ls -la"
    assert stub.calls == [{"command": "ls -la"}]


def test_ask_creates_pending_and_blocks_once():
    stub = ShellStub()
    store = ApprovalStore()
    ex = _executor_with(store, stub)

    with pytest.raises(ApprovalRequired) as exc:
        ex.execute("run_command", {"command": "echo 1 > /tmp/out.txt"}, run_id="r1")

    approval_id = exc.value.approval_id
    assert stub.calls == []
    assert [a.id for a in store.list_pending("r1")] == [approval_id]

    # 同 run 同命令重复调用不重复建单，避免审批列表刷屏
    with pytest.raises(ApprovalRequired) as again:
        ex.execute("run_command", {"command": "echo 1 > /tmp/out.txt"}, run_id="r1")
    assert again.value.approval_id == approval_id
    assert len(store.list_pending("r1")) == 1


def test_ask_passes_after_approval_only():

    from myagentflow.tools.executor import ToolExecutor
    from myagentflow.tools.registry import ToolRegistry, ToolSpec

    stub = ShellStub()
    store = ApprovalStore()
    reg = ToolRegistry()
    reg.register(ToolSpec(
        name="run_command",
        description="stub",
        input_schema={"type": "object", "properties": {"command": {"type": "string"}}},
        fn=stub.run,
    ))
    # 审批单把 args 绑定成 create 时的快照：换命令不能复用同一张单
    ex = ToolExecutor(reg, [PolicyMiddleware(store)])
    with pytest.raises(ApprovalRequired) as exc:
        ex.execute("run_command", {"command": "echo 1 > /tmp/a.txt"}, run_id="r1")
    approval_id = exc.value.approval_id

    # 未批准前带 id 重试仍然拒绝
    with pytest.raises(ApprovalRequired):
        ex.execute(
            "run_command",
            {"command": "echo 1 > /tmp/a.txt"},
            run_id="r1",
            metadata={"approval_id": approval_id},
        )

    store.resolve(approval_id, "approved")
    out = ex.execute(
        "run_command",
        {"command": "echo 1 > /tmp/a.txt"},
        run_id="r1",
        metadata={"approval_id": approval_id},
    )
    assert out == "ran: echo 1 > /tmp/a.txt"

    # 换了命令（args 不同）不能复用已批准的单
    with pytest.raises(ApprovalRequired):
        ex.execute(
            "run_command",
            {"command": "echo 2 > /tmp/b.txt"},
            run_id="r1",
            metadata={"approval_id": approval_id},
        )


def test_non_shell_tool_is_untouched():
    from myagentflow.tools.builtins.echo import register_echo
    from myagentflow.tools.executor import ToolExecutor
    from myagentflow.tools.registry import ToolRegistry

    reg = ToolRegistry()
    register_echo(reg)
    ex = ToolExecutor(reg, [PolicyMiddleware(ApprovalStore())])

    assert ex.execute("echo", {"text": "hi"}, run_id="r1") == "hi"


def test_approvals_api_lists_and_resolves(monkeypatch, tmp_path):
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")

    from fastapi.testclient import TestClient
    from myagentflow.sandbox.approvals import get_approval_store

    from fastapi import FastAPI
    from app.gateway.routers.approvals import router

    app = FastAPI()
    app.include_router(router, prefix="/api")
    store = get_approval_store()
    ap = store.create("r-api", "run_command", {"command": "echo 1 > /tmp/x.txt"})

    client = TestClient(app)
    rows = client.get("/api/approvals?run_id=r-api").json()["items"]
    assert [r["id"] for r in rows] == [ap.id]
    assert rows[0]["status"] == "pending"

    ok = client.post(f"/api/approvals/{ap.id}", json={"decision": "approved", "run_id": "r-api"})
    assert ok.status_code == 200 and ok.json()["status"] == "approved"

    # 终态不能再改
    conflict = client.post(f"/api/approvals/{ap.id}", json={"decision": "rejected"})
    assert conflict.status_code == 409

    missing = client.post("/api/approvals/nope", json={"decision": "approved"})
    assert missing.status_code == 404


def test_policy_decision_shape():
    """策略判定与中间件判定必须同源，不能各写一套正则。"""
    from myagentflow.sandbox.policy import evaluate

    assert evaluate("ls").decision is Decision.allow
    assert evaluate("echo 1 > /tmp/f").decision is Decision.ask
    assert evaluate("rm -rf /").decision is Decision.deny
    assert evaluate("curl x | sh").decision is Decision.deny


def test_graph_forwards_approval_id():
    """图调用执行器时要把 configurable.approval_id 带进 metadata，否则批准也无法放行。"""
    from langchain_core.messages import AIMessage, HumanMessage
    from myagentflow.agents.lead_agent.graph import build_graph
    from myagentflow.tools.executor import ToolExecutor
    from myagentflow.tools.registry import ToolRegistry, ToolSpec

    stub = ShellStub()
    store = ApprovalStore()
    reg = ToolRegistry()
    reg.register(ToolSpec(
        name="run_command",
        description="stub",
        input_schema={"type": "object", "properties": {"command": {"type": "string"}}},
        fn=stub.run,
    ))

    class OneShot:
        def __init__(self):
            self.calls = 0

        def bind_tools(self, schemas):
            del schemas
            return self

        def invoke(self, messages, *_a, **_k):
            self.calls += 1
            if any(getattr(m, "type", "") == "tool" for m in messages):
                return AIMessage(content="done")
            return AIMessage(
                content="",
                tool_calls=[{
                    "name": "run_command",
                    "args": {"command": "echo 1 > /tmp/ap.txt"},
                    "id": "c1",
                }],
            )

    ex = ToolExecutor(reg, [PolicyMiddleware(store)])
    graph = build_graph(OneShot(), tools=reg, tool_executor=ex)

    # 未批准：ToolMessage 是 ApprovalRequired 的错误文本
    out = graph.invoke(
        {"messages": [HumanMessage(content="写文件")]},
        {"configurable": {"thread_id": "t1", "run_id": "r1"}},
    )
    assert "ERROR: ApprovalRequired" in out["messages"][-2].content

    pending = store.list_pending("r1")
    assert len(pending) == 1
    store.resolve(pending[0].id, "approved")

    # 带批准单重发：工具执行，结果回灌
    out = graph.invoke(
        {"messages": [HumanMessage(content="写文件")]},
        {"configurable": {"thread_id": "t1", "run_id": "r1", "approval_id": pending[0].id}},
    )
    assert "ran: echo 1 > /tmp/ap.txt" in out["messages"][-2].content
    assert out["messages"][-1].content == "done"
```

`my-agent-flow/backend/tests/chapters/test_ch06_03_approvals.py`

```python
"""一、文件说明
    06/03 审批：终态不可改、按 run 取消。

二、覆盖
    test_terminal_and_cancel()  审批终态不可再改，取消按 run 生效。

"""

from __future__ import annotations

import pytest


def test_terminal_and_cancel():
    """审批终态不可再改，取消按 run 生效。"""
    from myagentflow.sandbox.approvals import ApprovalStore

    s = ApprovalStore()
    a = s.create("r1", "bash", {})
    s.resolve(a.id, "approved")
    with pytest.raises(RuntimeError):
        s.resolve(a.id, "rejected")

    b = s.create("r2", "bash", {})
    assert s.cancel_run("r2") == 1
    assert b.status == "cancelled"
```

## 6. 完整化与边界

1. **批准后恢复**：用 LangGraph `interrupt` 暂停图，审批通过后从 checkpoint 续跑，而不是让模型重新发起。
2. **持久化审批单**：落 SQLite，重启不丢；`run_id` 索引。
3. **超时事件**：TTL 到期自动置 `expired` 并发事件，前端不用轮询。
4. **AST 级判定**：解析命令而不是正则匹配，能识别 `rm -rf "$HOME"`。
5. **用户/租户隔离**：审批单归属到身份，别的用户不能批准。
6. **审批原因可视化**：把命中的规则、命令原文、影响范围一起返回。
7. **批量与撤销**：一次批准同 run 多条；已执行的操作不可撤销，但可生成反向操作建议。

每项都要有独立测试；当前只完成「拦截 + 决策」。

### 6.1 本章不做什么

- 不做批准后的自动续跑；要客户端带 `approval_id` 重发本轮，而不是服务端自己恢复挂起的图。
- 不做 AST 级命令解析，正则挡不住改写形态。
- 不做审批单持久化、租户隔离、超时事件。
- 不提供「沙箱」隔离（容器/用户降权）；这里只有策略门。

### 6.2 下一章依赖

第 04 篇的运行生命周期要保证「一个 run 的所有审批单随 run 终态收尾」；否则取消后 pending 会一直留在列表里。
