# 第 03.7 章　权限、沙箱与审批

[章节目录](../README.md#章节) · [agent_learning · 审批与恢复](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/05_human_in_the_loop.md)

**知识点**　执行前可以通过、拒绝或等待人批准。恢复时需要保留同一请求的身份及参数，避免批准和执行错配。

**动手观察**　跑策略用例，给允许、拒绝、等待各写一条状态。再从原仓审批服务顺着请求 ID 追到恢复入口。

03.6 已把来源和处理函数放在同一个注册项中。这里让策略通过执行器读取当前目标的来源：默认名与自定义名使用同一审批规则。允许名单精确匹配一个工具；命令拒绝优先，续办仍核对审批单的运行、参数快照和截止时刻。旧适配器在保留的 MCP 命名空间内沿用原审批约定。

## 0. 前置与目录结构

本节新增验证位于 `my-agent-flow/backend/tests/chapters/test_ch03_07_mcp_origin.py`。

**前置**：沿用03篇阶段基线的build_graph、03.1的ToolRegistry、03.2的ToolExecutor和03.5的create_app；本章把审批策略接入执行器，并在同一个应用测试CUA与审批路由。

**本章结束后你能**：`rm -rf /` 被拒且工具调用数为 0；写盘命令生成审批单；在原 run 内批准后带 `approval_id` 重试，工具执行并回灌，换参数仍被拦。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/sandbox/` 中的 `policy.py`、`approvals.py`。
- `packages/harness/myagentflow/agents/middlewares/` 中的 `policy.py`。
- `app/gateway/approval_turns.py` 保存图任务、同一运行的有界输出队列和当前响应的读取权。
- `tests/chapters/test_approval_backpressure.py` 使用可控的慢读者验收帧顺序与清理。
- `app/gateway/routers/` 中的 `approvals.py`。
- `app/gateway/` 中的 `main.py`。
- `tests/chapters/` 中的 `test_ch03_07_mcp_policy.py`、`test_ch03_07_policy.py`、`test_ch06_03_approvals.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

### 功能

危险命令不能只靠提示词劝阻，要有一道代码层的门：

1. **三档判定**：`deny → ask → allow`，先判危险模式，再判写操作。顺序反了会出现「写操作已批准，但命令其实是 `rm -rf /`」。
2. **deny**：`rm -rf /`、fork bomb、`mkfs/dd if=`、`curl … | sh` 直接 `PolicyDenied`，工具不执行。
3. **ask**：写盘特征（`> /`、`tee`、`sed -i`）生成审批单；无批准单抛 `ApprovalRequired(approval_id)`。图把 configurable 里的运行编号与审批编号交给执行器。04.1 将把本章的暂停点接入聊天，04.3 再接入运行取消。
4. **审批单**：`ApprovalStore` 按 `run_id + tool + args` 复用 pending；`resolve()` 只有 `approved/rejected`，终态不可改。
5. **API**：`GET /api/approvals?run_id=`、`POST /api/approvals/{id}`；404/409/400 各自区分。
6. **run 取消连带作废**：`cancel_run(run_id)` 把该 run 仍有效的 pending 与 approved 单据置 `cancelled`。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 判定顺序 | 先 `DANGEROUS` 后 `WRITE_MARKERS` | `rm -rf /` 不会落到 ask |
| 批准不能洗白危险命令 | deny 在 ask 之前，且不查批准单 | `test_deny_blocks_before_tool_runs` |
| 审批单绑定参数 | `approved_call(id, run_id, tool, args)` 返回获准快照 | 换命令仍需新单 |
| pending 复用 | `find_pending` 命中就返回旧单 | 同 run 重复调用不刷屏 |
| 终态不可改 | `resolve` 对非 pending 抛 `RuntimeError` | 第二次批准 409 |
| 取消按 run 生效 | `cancel_run` 批量置 cancelled | 放弃本轮不用逐单点拒绝 |

**最小验收**：`rm -rf /` 被拒且工具调用数为 0；写盘命令生成审批单；在原 run 内批准后带 `approval_id` 重试，工具执行并回灌，换参数仍被拦。

### 原理与调用逻辑：审批应绑定准确的动作

策略对主体、工具、资源和参数做决定。ask是暂停等待指定动作的批准，deny是拒绝，allow才继续执行。恢复时要确认仍是同一主体和动作；批准后的参数改变、权限撤回或任务取消都可能使旧批准失效。

**带着问题实现：** 分别检查允许、拒绝、需要审批、批准后恢复与取消。仅让接口返回“已批准”还不够，要沿审批存储→执行器→工具副作用核查是否只推进预定动作。

跨章节原理见[《工具契约与异步执行》](../../知识进阶/03-工具契约与异步执行.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

### 批准和执行各检查什么

1. **创建**。同一运行可能先后提出不同动作。将运行编号、工具名和按键排序的 JSON 文本一起保存。对象键顺序无关，数组次序与标量类型参与匹配。参数限字符串键的对象，值可以是有限数字、布尔值、字符串、空值、列表或嵌套对象；元组、非字符串键、循环引用等输入被拒绝。
2. **作决定**。人工只能处理 pending。时钟以秒计，TTL 必须大于零，记录的有效区间为创建时刻到截止时刻（右端开区间）。到点以后，下一次读取、决议或执行检查把活单置为 expired。相同请求再来时获得新的待办号。
3. **交给工具**。先判策略，再拿执行器的 run、工具与本次参数查批准单。通过才把批准快照解码成新的参数对象交给 handler；修改列表页或 API 返回对象不会修改原记录。执行检查是本次放行的时点，随后发生的取消无法撤回已经进入 handler 的副作用。
4. **撤销与重试**。pending 可以被拒绝；pending 和 approved 都可随运行取消。无消费标记，同一批准在时限内可多次用于同一动作。需要“一次执行”时还须设计原子领取和副作用幂等。内存队列随进程退出消失。

对照源码（核于 2026-12-28）：从 EvoFlow 的 `_register_pending_approval` 跟到审批存储，再读 `list_approved_for_replay`、`mark_replay_consumed` 和 `cancel_pending_and_approved_for_thread`。这里的内存队列只复刻执行前检查，未实现上游的持久化回放。[中间件](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/agents/middlewares/tool_approval_middleware.py#L413) · [审批仓储](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/tool_approval_repositories.py#L295)

旧笔记「核心思路」用 checkpoint 保住待恢复的图状态；本章图测试显式传入同一个 run，活跃线程重发聊天得到 409；运行结束后重发会领取新 run。参数快照复用 03.1 的 JSON 校验后再序列化，防止非字符串键被编码器转为字符串。[审批与恢复](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/05_human_in_the_loop.md) · [Python JSON 编码](https://docs.python.org/3/library/json.html#json.dumps)

## 2. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[ToolExecutor.execute run_command] --> B[PolicyMiddleware]
    B --> C[evaluate command]
    C --> D{decision}
    D -- deny --> E[PolicyDenied]
    D -- ask --> F{原 run 与工具参数一致且仍在时限内?}
    F -- 是 --> G[执行工具]
    F -- 否 --> H[find_pending 或 create]
    H --> I[ApprovalRequired approval_id]
    D -- allow --> G
    G --> J[结果回灌]
```

### 2.1 策略正则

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

### 2.2 审批单生命周期

创建以下模块。先写时间与 JSON 校验，再写公开视图和私有记录，最后接入存储方法。观察每个返回出口：视图仍能读到后续状态变化，但只会拿到独立的参数字典。

my-agent-flow/backend/packages/harness/myagentflow/sandbox/approvals.py
```python
# my-agent-flow/backend/packages/harness/myagentflow/sandbox/approvals.py
"""进程内审批队列。重启会清空全部单据；读写时检查 deadline，无后台定时器。"""
from __future__ import annotations

import json
import math
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import RLock

from myagentflow.tools.input_schema import ToolArgumentError, require_json


def _seconds(value: float) -> float:
    """时钟和 TTL 都以秒为单位。显式排除 bool、负数与不可表示的时间。"""
    if type(value) not in (float, int) or not 0 <= value <= sys.float_info.max:
        raise ValueError("时间必须是有限的非负秒数")
    return float(value)


def _snapshot(args: dict) -> str:
    """复用 03.1 的 JSON 校验；按键排序但保留列表顺序和标量类型。"""
    if not isinstance(args, dict):
        raise ToolArgumentError("$", "object")
    try:
        require_json(args)
        return json.dumps(args, sort_keys=True, allow_nan=False, separators=(",", ":"))
    except RecursionError as exc:
        raise ValueError("审批参数存在循环或嵌套过深") from exc


```

在同一文件末尾追加公开视图和私有状态记录。列表、详情、决议接口都通过 view 返回参数副本。

`my-agent-flow/backend/packages/harness/myagentflow/sandbox/approvals.py`

```python
@dataclass(frozen=True)
class Approval:
    """公开视图：参数为独立副本，status 只读，仍可观察后续取消。"""
    run_id: str
    tool: str
    args: dict
    id: str
    deadline: float
    _read_status: Callable[[], str] = field(repr=False, compare=False)

    @property
    def status(self) -> str:
        return self._read_status()


@dataclass
class _Record:
    """私有状态只在 store 的锁内修改；授权依据是不可变的 JSON 文本。"""
    run_id: str
    tool: str
    snapshot: str
    created_at: float
    deadline: float
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: str = "pending"

    def expire(self, now: float) -> None:
        if now < self.created_at:
            raise ValueError("时钟早于审批创建时间")
        if now >= self.deadline and self.status in {"pending", "approved"}:
            self.status = "expired"

    def view(self) -> Approval:
        return Approval(self.run_id, self.tool, json.loads(self.snapshot), self.id,
                        self.deadline, lambda: self.status)


```

继续在同一文件末尾追加存储与单例。建单、批复和执行分别取时；沿 pending_for 检查并发重试怎样复用待办。

`my-agent-flow/backend/packages/harness/myagentflow/sandbox/approvals.py`

```python
class ApprovalStore:
    """锁保护同一进程里的决议与重试；调用 handler 时不持有存储锁。"""
    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._items: dict[str, _Record] = {}
        self._clock = clock
        self._lock = RLock()

    def _now(self, now: float | None = None) -> float:
        if now is None:
            now = time.time() if self._clock is None else self._clock()
        return _seconds(now)

    def create(self, run_id: str, tool: str, args: dict, ttl: float = 300) -> Approval:
        """先校验，再公布完整记录；舍入后没有有效区间也拒绝建单。"""
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError("审批需要非空 run_id")
        with self._lock:
            start = self._now()
            deadline = start + _seconds(ttl)
            if not math.isfinite(deadline) or deadline <= start:
                raise ValueError("TTL 必须产生有限且晚于创建时刻的截止时间")
            entry = _Record(run_id, tool, _snapshot(args), start, deadline)
            self._items[entry.id] = entry
            return entry.view()

    def find_pending(self, run_id: str, tool: str, args: dict) -> Approval | None:
        """复用三项身份一致的有效待办；到点的旧单退出列表。"""
        snapshot = _snapshot(args)
        with self._lock:
            now = self._now()
            for entry in self._items.values():
                entry.expire(now)
                if (entry.status, entry.run_id, entry.tool, entry.snapshot) == (
                    "pending", run_id, tool, snapshot
                ):
                    return entry.view()
        return None

    def pending_for(self, run_id: str, tool: str, args: dict) -> Approval:
        """查找和新建共用一把可重入锁，并发重试只登记一次。"""
        with self._lock:
            return self.find_pending(run_id, tool, args) or self.create(run_id, tool, args)

    def get(self, approval_id: str) -> Approval | None:
        with self._lock:
            entry = self._items.get(approval_id)
            if entry is None:
                return None
            entry.expire(self._now())
            return entry.view()

    def remaining(self, approval_id: str) -> float:
        """用建单的同一时钟计算等待秒数；超时仍由执行前校验裁决。"""
        with self._lock:
            return max(0.0, self._items[approval_id].deadline - self._now())

    def list_pending(self, run_id: str | None = None) -> list[Approval]:
        with self._lock:
            now = self._now()
            result = []
            for entry in self._items.values():
                entry.expire(now)
                if entry.status == "pending" and (run_id is None or entry.run_id == run_id):
                    result.append(entry.view())
            return sorted(result, key=lambda ap: ap.deadline)

    def approved_call(self, approval_id: str, run_id: str, tool: str, args: dict,
                      now: float | None = None) -> Approval | None:
        """执行前重新读钟。匹配时只交出已批准参数的副本，供 handler 使用。"""
        snapshot = _snapshot(args)
        with self._lock:
            instant = self._now(now)
            entry = self._items.get(approval_id)
            if entry is not None:
                entry.expire(instant)
                if (entry.status, entry.run_id, entry.tool, entry.snapshot) == (
                    "approved", run_id, tool, snapshot
                ):
                    return entry.view()
        return None

    def is_approved(self, approval_id: str, tool: str, args: dict, now: float | None = None,
                    *, run_id: str = "") -> bool:
        """布尔查询沿用原位置参数；缺少运行身份时不授予权限。"""
        return self.approved_call(approval_id, run_id, tool, args, now) is not None

    def resolve(self, approval_id: str, decision: str, now: float | None = None) -> Approval:
        """仅 pending 接受人工决议；若此刻到期，记录 expired。"""
        with self._lock:
            instant = self._now(now)
            entry = self._items[approval_id]
            if entry.status != "pending":
                raise RuntimeError(f"审批单已处理：{entry.status}")
            if decision not in {"approved", "rejected"}:
                raise ValueError(f"非法决定：{decision}")
            entry.expire(instant)
            if entry.status == "pending":
                entry.status = decision
            return entry.view()

    def cancel_run(self, run_id: str) -> int:
        """撤销该 run 所有仍可批准或执行的单据；返回本次实际撤销数。"""
        with self._lock:
            now = self._now()
            count = 0
            for entry in self._items.values():
                entry.expire(now)
                if entry.run_id == run_id and entry.status in {"pending", "approved"}:
                    entry.status = "cancelled"
                    count += 1
            return count


_STORE = ApprovalStore()


def get_approval_store() -> ApprovalStore:
    """API 与工具中间件共用一个进程内队列。"""
    return _STORE
```

### 2.3 执行前拦截

保存策略中间件。跟随 ask 分支阅读：从工具请求读取 run 和审批编号，通过时用新参数调用下游；未通过时复用或新建待办，并把编号放进异常。

my-agent-flow/backend/packages/harness/myagentflow/agents/middlewares/policy.py
```python
# my-agent-flow/backend/packages/harness/myagentflow/agents/middlewares/policy.py
"""策略与审批中间件：deny 直接拒绝，ask 没有批准单就挂起。"""
from __future__ import annotations

from dataclasses import replace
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
        run_id = request.run_id
        if not isinstance(run_id, str) or not run_id.strip():
            raise PolicyDenied("审批需要非空 run_id")
        if approval_id:
            grant = self.store.approved_call(approval_id, run_id, tool, args)
            if grant is not None:
                # 下游接收已审核的参数副本，原请求的嵌套对象无法再改变该次执行。
                call = {**request.tool_call, "name": grant.tool, "args": grant.args}
                return handler(replace(request, tool_call=call))
        ap = self.store.pending_for(run_id, tool, args)
        raise ApprovalRequired(ap.id, reason)

    def wrap_tool_call(self, request: Any, handler: Any) -> Any:
        tool = getattr(request, "name", "")
        args = getattr(request, "args", {}) or {}

        # 本地命令约束优先于允许名单和已批准动作。重叠的策略取更严格的结果。
        command_policy = evaluate(str(args.get("command") or "")) if tool in _SHELL_TOOLS else None
        if command_policy is not None and command_policy.decision is Decision.deny:
            raise PolicyDenied(f"拒绝执行：{command_policy.reason}")

        # HTTP 续办再次核准，不因等待期间白名单改变而跳过原审批。
        if (getattr(request, "metadata", {}) or {}).get("resumed"):
            grant = self.store.approved_call(request.metadata["approval_id"], request.run_id, tool, args)
            if grant is None:
                raise PolicyDenied("原审批已失效或调用不匹配")
            return handler(replace(request, tool_call={**request.tool_call, "args": grant.args}))

        # 外部 MCP 工具默认不可信：白名单 = config.yaml 的 mcp.allow，
        # 环境变量 MYAF_MCP_ALLOW 只做运行时追加（两处取并集）；名单外必须先审批。
        # 来源覆盖所有配置前缀。保留旧适配器对 mcp__ 保留命名空间的保守约定。
        if getattr(request, "from_mcp", False) or tool.startswith(_MCP_PREFIX):
            import os

            from myagentflow.config.app_config import get_app_config

            allowed = set(get_app_config().mcp.allow)
            allowed.update(
                x.strip()
                for x in os.getenv(_MCP_ALLOW_ENV, "").split(",")
                if x.strip()
            )
            if tool not in allowed:
                return self._gate(request, handler, "外部 MCP 工具默认需要审批")

        if command_policy is not None and command_policy.decision is Decision.ask:
            return self._gate(request, handler, command_policy.reason)

        return handler(request)
```

### 2.4 失败点

- 审批单 TTL：`create(ttl=300)`，过期后 `is_approved` 为 False；前端要显示 deadline。
- `run_id` 为空：ask 分支报 PolicyDenied；检查调用方是否提供本次运行的编号。
- 审批 API 用的是全局 store：`get_approval_store()` 是进程内单例，重启丢单。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `sandbox/policy.py` | 三档判定 | `Decision`、`PolicyResult`、`evaluate` |
| 2 | `sandbox/approvals.py` | 审批单生命周期 | `Approval`、`ApprovalStore`、`get_approval_store` |
| 3 | `agents/middlewares/policy.py` | 工具执行前拦截 | `PolicyMiddleware`、`ApprovalRequired` |
| 4 | `app/gateway/routers/approvals.py` | 列表/批准/拒绝 | `list_approvals`、`decide` |
| 5 | `app/gateway/main.py` | 挂载路由 | `approvals_router` |
| 6 | `tests/chapters/test_ch03_07_policy.py` | 策略 + 审批 + API | 策略、API、图与调用次数 |
| 7 | `tests/chapters/test_ch06_03_approvals.py` | 终态与按 run 取消 | 1 个用例 |

### 2.5 哪些工具会进入策略链

`read_file`/`write_file` 走路径守卫（03.3），不是命令；`echo` 无副作用。命令策略用于 `run_command` / `start_background_command`，MCP 工具另外走白名单或审批，避免「读文件也要审批」把 Agent 卡死。

### 2.6 取舍：异常 vs 挂起

- 异常：实现简单，模型会看到 `ERROR: 审批未完成`，可以继续对话；但本轮无法「批准后自动续跑」。
- 挂起：LangGraph `interrupt` 能暂停并恢复，但要处理 checkpoint 恢复、前端状态、超时。

工具策略用异常报告需要审批的动作。网关的等待器捕获异常，保留当前调用。04.1 接入聊天入口，04.3 再验证响应分段、取消和归档。

### 2.7 安装服务器保存的暂停点

先读 EvoFlow 的 `tool_approval_pause_registry.py` 中按线程标记暂停的函数，再读 `tool_approval_resume.py` 如何构造恢复指令。旧笔记《审批与恢复》的“核心思路”解释了为什么决定与恢复要分两步。本课扩展选择保留活图协程。它在同一进程内保存原 run、工具调用和已完成的批次位置，等待期间不占用工具工作线程。源码核对版本为 400459d13（2026-12-28）。[暂停登记](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/agents/tool_approval_pause_registry.py) · [恢复请求](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/agents/tool_approval_resume.py)

**先用三个帧推演背压。** 假设客户端还在收第一段文本，第二段文本已经占用发送名额，第三段正在排队。此时工具建了审批单。如果审批事件能绕过第三段，旧响应会提前结束；写者随后把第三段留在无人读取的队列里，最终回答也可能等不到名额。本课让同一 run 的多个响应依次读取同一个有界队列。背压发生在等待发送名额的写者，模型图和 HTTP 请求有各自的生命周期。

上游 `StreamMiddleLayer` 汇集上游事件，`_signal_queue_end` 处理队列已满时的结束信号。本课采用保序交付的扩展：预留终态位置，正常结束前保留已入队内容。阅读旧笔记《审批与恢复》的“核心思路”时，把“恢复哪个动作”和“哪个 HTTP 响应还能取下一帧”分别沿代码追一次。[上游结束信号](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/gateway/streaming/stream_middle_layer.py#L178)

1. 在 `app/gateway/` 下创建输出模块。输入只允许线程和审批单号。帧用字段标识普通内容、审批边界或运行终态。Starlette 把帧交给 ASGI 的 `send` 后，连接仍可能断开；专用响应负责在响应头发送失败、发送期间断开时收回当前段。

`my-agent-flow/backend/app/gateway/approval_turns.py`

```python
# my-agent-flow/backend/app/gateway/approval_turns.py
"""一、文件说明
    本地单进程网关保存仍在执行的图协程。审批只切换 SSE 响应，图、工具批次和 run 不重建。
二、目录结构
    gateway/approval_turns.py（本文件），routers/chat.py（启动和取消），routers/approvals.py（决定）。
三、关键方法
    start_turn 启动图；execute 在原工具调用处让出事件循环；continue_chat 原子领取下一段输出。
"""
import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from anyio import CancelScope
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from myagentflow.agents.middlewares.policy import ApprovalRequired, PolicyDenied
from myagentflow.runtime.events import EventStream
from myagentflow.runtime.tool_batch import approval_waiter, turn_events
from myagentflow.sandbox.approvals import get_approval_store
from pydantic import BaseModel, ConfigDict

router = APIRouter()


class ContinueIn(BaseModel):
    """客户端只回传展示过的单号和线程，不提交可执行内容。"""
    model_config = ConfigDict(extra="forbid")
    thread_id: str
    approval_id: str


@dataclass(frozen=True)
class _Frame:
    """普通帧和审批边界占一个发送名额；生产者的终态使用独立保留位。"""
    text: str = ""
    approval_id: str = ""
    terminal: bool = False


class _SegmentResponse(StreamingResponse):
    """即使 ASGI send 在迭代器外报错、或响应头尚未发出，也执行本段清理。"""
    def __init__(self, frames, abandon):
        super().__init__(frames, media_type="text/event-stream")
        self.abandon = abandon

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            # ASGI 2.3 断开会取消任务组；在清理窗口内等生产者完成 finally。
            with CancelScope(shield=True):
                await self.body_iterator.aclose()
                await self.abandon()
```

2. 在同一文件末尾追加运行对象及工具等待器。为本轮建立一个具有两个物理位置的队列。普通帧和审批帧共用一个发送名额，另一个位置只留给终态。先记下原单号，再把审批边界送进正常发送顺序；建单时限也覆盖这段排队时间。

`my-agent-flow/backend/app/gateway/approval_turns.py`

```python


class _Turn:
    """一个图任务与当前 HTTP 响应之间的桥；所有状态迁移发生在网关事件循环。"""

    def __init__(self, thread_id, run_id, on_abort, should_cancel):
        self.thread_id = thread_id
        self.run_id = run_id
        self.on_abort = on_abort
        self.should_cancel = should_cancel
        # 运行始终只有这个信箱。第二个物理槽专留给终态，普通帧和审批边界共用一个名额。
        self.output = asyncio.Queue(maxsize=2)
        self.credit = asyncio.Lock()
        self.started = asyncio.Event()
        self.closed = False
        self.owner = None
        self.delivered = None
        self.producer_blocked = False
        self.events = EventStream()
        self.waiting = None
        self.signal = None

    def abort_graph(self):
        """取消根任务；只取消子节点可能被图转换成自然结束，引发错误归档。"""
        self.task.cancel()
        raise asyncio.CancelledError

    async def execute(self, call):
        """只挂起要求审批的调用；在等待人时释放工作线程，先前工具的结果仍在图节点内。"""
        def first_attempt():
            # 取消可能发生在同步策略建单期间。即使等待该线程的协程已关闭，
            # 迟到的审批也随原 run 作废。
            try:
                return call()
            except ApprovalRequired:
                if self.should_cancel():
                    get_approval_store().cancel_run(self.run_id)
                raise

        if self.should_cancel():
            self.abort_graph()
        try:
            return await asyncio.to_thread(first_attempt)
        except ApprovalRequired as exc:
            approval_id = exc.approval_id
        store = get_approval_store()
        ap = store.get(approval_id)
        if self.should_cancel() or ap is None or ap.run_id != self.run_id or ap.status not in {"pending", "approved"}:
            self.abort_graph()
        self.waiting = approval_id
        self.signal = asyncio.get_running_loop().create_future()
        boundary = self.events.emit(
            "approval_pending", thread_id=self.thread_id, run_id=self.run_id, approval_id=approval_id,
        ).to_sse()
        try:
            # 时限覆盖等待写入和等待人工决定。已在排队的普通帧先写入。
            async with asyncio.timeout(store.remaining(approval_id)):
                await self.publish(_Frame(boundary, approval_id))
                await self.signal
        except TimeoutError:
            self.abort_graph()
        if self.should_cancel():
            self.abort_graph()
        try:
            # 原调用闭包提供工具、参数与 tool_call_id；策略在 handler 前再次核对完整快照。
            return await asyncio.to_thread(call, approval_id, resumed=True)
        except (ApprovalRequired, PolicyDenied):
            self.abort_graph()
```

3. 继续在 `_Turn` 类内追加以下方法，保留四格缩进。写者按等待顺序领取名额；取得名额到入队之间没有等待点。读者取走帧时归还一次。根任务可直接写保留的终态位置。正常的读者从队头读到边界便停下，新的读者接着读。若旧响应在交接后才退出，所有者标记会保护新的读者。已经断开且生产者已停止时，清理路径逐帧归还剩余名额。

`my-agent-flow/backend/app/gateway/approval_turns.py`

```python

    async def publish(self, frame):
        """Lock 按等待顺序授予一个名额。入队后，只有取走该帧的一方能释放它。"""
        await self.credit.acquire()
        if self.closed:
            # 根任务已收尾。迟到的写者归还刚获得的名额，不越过终态写入。
            self.credit.release()
            raise asyncio.CancelledError
        self.output.put_nowait(frame)

    def retire(self, frame):
        """正常读取与断连清理共用同一条归还路径；终态从不占用名额。"""
        if not frame.terminal:
            self.credit.release()

    def discard_unread(self):
        """读者离开且生产者已经停止，此时才可清理无人再能领取的帧。"""
        while not self.output.empty():
            self.retire(self.output.get_nowait())

    async def produce(self, stream):
        """根任务收尾不等待慢客户端：终态专用槽始终可写。"""
        self.started.set()
        event_token = turn_events.set(self.events)
        token = approval_waiter.set(self.execute)
        terminal = _Frame(terminal=True)
        try:
            async for chunk in stream:
                if self.should_cancel() and self.credit.locked():
                    # 停止请求早于这个写者到达时，仍能从专用槽投递取消终态。
                    raise asyncio.CancelledError
                self.producer_blocked = self.credit.locked()
                try:
                    await self.publish(_Frame(chunk))
                finally:
                    self.producer_blocked = False
        except asyncio.CancelledError:
            self.on_abort()
            terminal = _Frame(self.events.emit("cancelled").to_sse(), terminal=True)
        finally:
            try:
                await stream.aclose()
            finally:
                turn_events.reset(event_token)
                approval_waiter.reset(token)
                self.closed = True
                if self.signal is not None and not self.signal.done():
                    self.signal.cancel()
                _active.pop(self.thread_id, None)
                self.output.put_nowait(terminal)
                if self.owner is None or self.delivered:
                    # 已断连，或旧读者已取走边界且审批在继续前失效。
                    self.discard_unread()

    def response(self):
        """每段只读到自己的边界。新段可以在旧响应发送最后几个字节时领取读取权。"""
        owner = self.owner = object()
        complete = False

        async def abandon():
            if not complete and self.owner is owner:
                self.owner = None
                self.delivered = None
                await self.stop()
                self.discard_unread()

        async def frames():
            nonlocal complete
            try:
                while True:
                    frame = await self.output.get()
                    self.retire(frame)
                    if frame.approval_id:
                        # 从此旧段只会 yield 这一帧后返回，不再读取共享信箱。
                        self.delivered = frame.approval_id
                        if self.task.done():
                            self.discard_unread()
                    if frame.text:
                        yield frame.text
                    if frame.approval_id or frame.terminal:
                        complete = True
                        return
            finally:
                with CancelScope(shield=True):
                    await abandon()

        return _SegmentResponse(frames(), abandon)

    async def stop(self):
        """等待图的 finally 完成后，才允许同一线程再启动。"""
        await self.started.wait()
        if not self.task.done() and not self.task.cancelling():
            self.task.cancel()
        await self.task
```

4. 回到模块顶层，追加运行登记和 HTTP 继续入口。客户端先读到 `approval_pending`，再携原单号和线程提交继续。人工决定可以先保存；已批准但旧响应还没读到边界时返回 409。读取权与唤醒信号在同一次事件循环调度内交接，两个并发请求只能有一个领取成功。

`my-agent-flow/backend/app/gateway/approval_turns.py`

```python


_active: dict[str, _Turn] = {}


def require_idle(thread_id: str):
    """首次写用户消息前检查线程，避免争用请求污染归档。"""
    if thread_id in _active:
        raise HTTPException(409, "该线程仍有活跃运行")


def start_turn(thread_id: str, run_id: str, stream: AsyncIterator, on_abort: Callable,
               should_cancel: Callable[[], bool] = lambda: False):
    """与 continue_chat 共用网关事件循环；从登记到启动之间没有 await。"""
    require_idle(thread_id)
    turn = _Turn(thread_id, run_id, on_abort, should_cancel)
    _active[thread_id] = turn
    turn.task = asyncio.create_task(turn.produce(stream))
    return turn.response()


async def stop_waiting(thread_id: str, run_id: str):
    """等待审批或发送名额时不会读取下一个图事件，取消入口需要主动停止根任务。"""
    turn = _active.get(thread_id)
    if turn and turn.run_id == run_id and (turn.waiting or turn.producer_blocked):
        await turn.stop()


async def discard_decision(approval_id: str, run_id: str):
    """人工拒绝或过期决定立即结束持有该单的暂停图。"""
    for turn in list(_active.values()):
        if turn.run_id == run_id and turn.waiting == approval_id:
            await turn.stop()
            return


@router.post("/chat/continue")
async def continue_chat(body: ContinueIn):
    """原子领取暂停点。首个请求在让出事件循环前摘下单号，重复领取返回 409。"""
    turn = _active.get(body.thread_id)
    if turn is None or turn.waiting != body.approval_id:
        raise HTTPException(409, "没有匹配的暂停点")
    ap = get_approval_store().get(body.approval_id)
    if turn.should_cancel() or ap is None or ap.run_id != turn.run_id or ap.status not in {"approved", "pending"}:
        await turn.stop()
        raise HTTPException(409, "审批已失效")
    if ap.status == "pending":
        raise HTTPException(409, "等待审批决定")
    if turn.signal.done():
        raise HTTPException(409, "暂停点已到期")
    if turn.owner is None or turn.delivered != body.approval_id:
        raise HTTPException(409, "请先读取当前响应的审批边界")
    turn.delivered = None
    turn.waiting = None
    turn.signal.set_result(None)
    return turn.response()
```

### 2.8 审批 HTTP 入口

把 API 接入 03.5 已建立的应用入口。编辑 `main.py` 的 `create_app()`：保留 CUA 路由，再挂载审批路由。测试使用同一个 `create_app()`，同时确认两组路由都存在。

my-agent-flow/backend/app/gateway/routers/approvals.py
```python
"""审批 API：列 pending、批准/拒绝。审批单进程内共享。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.gateway.approval_turns import discard_decision

router = APIRouter()


class DecisionIn(BaseModel):
    decision: str
    run_id: str = ""


def _store():
    """取进程内共享的单例审批队列（与策略中间件用的是同一个）。"""
    from myagentflow.sandbox.approvals import get_approval_store

    return get_approval_store()


def _to_dict(ap) -> dict:
    """审批单转 JSON：字段名与前端对齐（id/run_id/tool/args/status/deadline）。"""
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
    """列待审批单；不带 run_id 就返回全部 pending。"""
    return {"items": [_to_dict(ap) for ap in _store().list_pending(run_id or None)]}


@router.post("/approvals/{approval_id}")
async def decide(approval_id: str, body: DecisionIn) -> dict:
    """批准或拒绝。404=单子不存在，409=已是终态，400=决定值非法。"""
    ap = _store().get(approval_id)
    if ap is None:
        raise HTTPException(status_code=404, detail=f"审批单不存在：{approval_id}")
    if body.run_id and body.run_id != ap.run_id:
        raise HTTPException(status_code=409, detail="审批单不属于该 run")
    try:
        ap = _store().resolve(approval_id, body.decision)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if ap.status in {"rejected", "expired"}:
        await discard_decision(ap.id, ap.run_id)
    return _to_dict(ap)
```

my-agent-flow/backend/app/gateway/main.py
```python
"""课程 Gateway，集中装配已学路由。"""
from fastapi import FastAPI

from app.gateway.routers.approvals import router as approvals_router
from app.gateway.routers.cua import router as cua_router


def create_app() -> FastAPI:
    app = FastAPI(title="my-agent-flow")
    app.get("/health")(lambda: {"ok": True})
    app.include_router(cua_router, prefix="/api")
    app.include_router(approvals_router, prefix="/api")
    return app


app = create_app()
```

### 按顺序保存本章文件

在 MCP 工具已经能注册、审批中间件已经装入执行器后，增加以下两项交叉回归，分别检查默认审批及显式白名单。

`my-agent-flow/backend/tests/chapters/test_ch03_07_mcp_policy.py`

```python
import pytest


def test_mcp_tool_requires_approval_by_default():
    from myagentflow.agents.middlewares.policy import ApprovalRequired, PolicyMiddleware
    from myagentflow.sandbox.approvals import ApprovalStore
    from myagentflow.tools.executor import ToolCallRequest

    store = ApprovalStore()
    middleware = PolicyMiddleware(store)
    request = ToolCallRequest(
        tool_call={"name": "mcp__fs__read_file", "args": {"path": "a.md"}, "id": "c1"},
        run_id="run-1",
    )

    # 第一次调用必须被拦下：外部工具默认不可信
    with pytest.raises(ApprovalRequired) as exc:
        middleware.wrap_tool_call(request, lambda r: "ok")

    approval_id = exc.value.approval_id
    store.resolve(approval_id, "approved")          # 人工批准
    request.metadata = {"approval_id": approval_id}  # 带上批准号重试
    assert middleware.wrap_tool_call(request, lambda r: "ok") == "ok"

def test_mcp_tool_allow_via_config_or_env(monkeypatch):
    from myagentflow.agents.middlewares.policy import PolicyMiddleware
    from myagentflow.config.app_config import (
        AppConfig,
        reset_app_config,
        set_app_config,
    )
    from myagentflow.config.mcp_config import McpConfig
    from myagentflow.sandbox.approvals import ApprovalStore
    from myagentflow.tools.executor import ToolCallRequest

    request = ToolCallRequest(tool_call={"name": "mcp__fs__read_file", "args": {}, "id": "c1"})

    # 环境变量 MYAF_MCP_ALLOW：运行时覆盖仍然有效
    monkeypatch.setenv("MYAF_MCP_ALLOW", "mcp__fs__read_file")
    assert PolicyMiddleware(ApprovalStore()).wrap_tool_call(request, lambda r: "ok") == "ok"

    # config.yaml 的 mcp.allow：结构化配置同样放行（此时不带环境变量）
    monkeypatch.delenv("MYAF_MCP_ALLOW", raising=False)
    set_app_config(AppConfig(mcp=McpConfig(allow=["mcp__fs__read_file"])))
    try:
        assert PolicyMiddleware(ApprovalStore()).wrap_tool_call(request, lambda r: "ok") == "ok"
    finally:
        reset_app_config()  # 还原「未加载」状态，避免污染其它测试
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

### 3.1 覆盖矩阵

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
| 快照隔离 | `test_approval_views_and_original_args_are_independent` | 改五个视图和原入参后，回读仍是 original |
| 截止时刻 | `test_approval_window_and_pending_renewal` | 到点旧单消失，新待办号改变 |
| 执行次数 | `test_executor_counts_approved_preview` | 正常 1；同单两次 2；过期、换运行、工具或参数、取消均 0 |
| 终态 | `test_terminal_and_cancel` | 终态不可改，取消按 run 生效 |

### 3.2 运行

在 `my-agent-flow/backend` 运行：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch03_07_policy.py tests/chapters/test_ch06_03_approvals.py -q
```

本轮结果以独立练习目录的运行输出为准。

### 3.3 完整测试文件（可直接保存后运行）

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
    """组装「只有一个 shell 工具 + 策略中间件」的执行器，测试专用。"""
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
    """deny：危险命令在中间件就被拦，工具一次都没被调用。"""
    stub = ShellStub()
    store = ApprovalStore()
    ex = _executor_with(store, stub)

    with pytest.raises(PolicyDenied):
        ex.execute("run_command", {"command": "rm -rf /"}, run_id="r1")

    assert stub.calls == []


def test_allow_runs_tool():
    """allow：普通命令直通，返回值原样透出。"""
    stub = ShellStub()
    ex = _executor_with(ApprovalStore(), stub)

    assert ex.execute("run_command", {"command": "ls -la"}, run_id="r1") == "ran: ls -la"
    assert stub.calls == [{"command": "ls -la"}]


def test_ask_creates_pending_and_blocks_once():
    """ask：首次调用挂起并建单；同一命令重试复用同一张单，不刷屏。"""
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
    """只有「已批准 + run/tool/args 完全一致」才放行。"""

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
    """非 shell 工具不走策略链，行为完全不变。"""
    from myagentflow.tools.builtins.echo import register_echo
    from myagentflow.tools.executor import ToolExecutor
    from myagentflow.tools.registry import ToolRegistry

    reg = ToolRegistry()
    register_echo(reg)
    ex = ToolExecutor(reg, [PolicyMiddleware(ApprovalStore())])

    assert ex.execute("echo", {"text": "hi"}, run_id="r1") == "hi"


def test_approvals_api_lists_and_resolves(monkeypatch, tmp_path):
    """审批 API：列表 → 批准 → 再改返回 409；未知 id 返回 404。"""
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")

    from fastapi.testclient import TestClient
    from myagentflow.sandbox.approvals import get_approval_store

    from app.gateway.main import create_app

    app = create_app()
    client = TestClient(app)
    assert client.get("/api/approvals").status_code == 200
    # 401 表示同一应用保留了 CUA 路由，并在路由内拒绝缺少桥接令牌的请求。
    assert client.get("/api/cua/sessions/missing/screen").status_code == 401
    store = get_approval_store()
    ap = store.create("r-api", "run_command", {"command": "echo 1 > /tmp/x.txt"})

    rows = client.get("/api/approvals?run_id=r-api").json()["items"]
    assert [r["id"] for r in rows] == [ap.id]
    assert rows[0]["status"] == "pending"

    # 客户端若指定运行，不能替另一运行作出决定。
    mismatch = client.post(f"/api/approvals/{ap.id}", json={"decision": "approved", "run_id": "other"})
    assert mismatch.status_code == 409 and store.get(ap.id).status == "pending"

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


def test_approval_views_and_original_args_are_independent():
    """修改四个读写出口和原输入；逐次回读检查库内的批准依据。"""
    from dataclasses import FrozenInstanceError

    args = {"rows": [{"value": "original"}]}
    store = ApprovalStore(clock=lambda: 100)
    ap = store.create("run-a", "preview", args, ttl=5)
    args["rows"][0]["value"] = "changed"
    original = {"rows": [{"value": "original"}]}
    views = [ap, store.get(ap.id), store.find_pending("run-a", "preview", original),
             store.list_pending("run-a")[0], store.resolve(ap.id, "approved")]
    for view in views:
        view.args["rows"][0]["value"] = "changed"
        with pytest.raises(FrozenInstanceError):
            view.status = "rejected"
        assert store.get(ap.id).args == original
        assert store.get(ap.id).status == "approved"


def test_approval_window_and_pending_renewal():
    """零时刻可显式传入。批准和查询都在 deadline 当刻失效。"""
    tick = [0]
    store = ApprovalStore(clock=lambda: tick[0])
    first = store.create("a", "preview", {}, ttl=5)
    tick[0] = 7
    assert store.resolve(first.id, "approved", now=0).status == "approved"
    assert store.is_approved(first.id, "preview", {}, 0, run_id="a")
    assert not store.is_approved(first.id, "preview", {}, 5, run_id="a")
    assert first.status == "expired"

    pending = store.pending_for("a", "preview", {})
    assert store.pending_for("a", "preview", {}).id == pending.id
    tick[0] = pending.deadline
    assert store.find_pending("a", "preview", {}) is None
    assert store.list_pending("a") == []
    replacement = store.pending_for("a", "preview", {})
    assert replacement.id != pending.id
    assert store.resolve(replacement.id, "approved", now=replacement.deadline).status == "expired"


@pytest.mark.parametrize("bad", [-1, True, "3", float("inf"), float("-inf"), float("nan")])
def test_approval_rejects_invalid_time(bad):
    """无效时钟和 TTL 在处理前失败，原单据仍处于 pending。"""
    store = ApprovalStore(clock=lambda: 0)
    ap = store.create("a", "preview", {})
    with pytest.raises(ValueError):
        store.create("a", "preview", {}, ttl=bad)
    with pytest.raises(ValueError):
        ApprovalStore(clock=lambda: bad).create("a", "preview", {})
    with pytest.raises(ValueError):
        store.resolve(ap.id, "approved", now=bad)
    with pytest.raises(ValueError):
        store.is_approved(ap.id, "preview", {}, bad, run_id="a")
    assert [x.id for x in store.list_pending()] == [ap.id]


def test_approval_requires_nonempty_window_and_json_object():
    """截止时间溢出、零 TTL 及非 JSON 值都不能变成审批单。"""
    store = ApprovalStore(clock=lambda: 1e308)
    for ttl in (0, 1, 1e308):
        with pytest.raises(ValueError):
            store.create("a", "preview", {}, ttl)
    store = ApprovalStore(clock=lambda: 0)
    for value in ([], {"x": (1,)}, {1: "x"}, {"x": float("nan")}):
        with pytest.raises(ValueError):
            store.create("a", "preview", value)
    assert store.list_pending() == []


@pytest.mark.parametrize("case,expected", [
    ("approved", 1), ("replay", 2), ("expired", 0), ("deadline", 0),
    ("run", 0), ("tool", 0), ("args", 0), ("cancelled", 0),
])
def test_executor_counts_approved_preview(case, expected):
    """两个本地预览替身只追加记录。每个场景从零计数，穿过真正的执行器。"""
    from myagentflow.tools.executor import ToolExecutor
    from myagentflow.tools.registry import ToolRegistry, ToolSpec

    tick = [100]
    store = ApprovalStore(clock=lambda: tick[0])
    calls = []
    reg = ToolRegistry()
    tool = "mcp__lesson__preview"
    other = "mcp__lesson__inspect"
    for name in (tool, other):
        reg.register(ToolSpec(name=name, description="offline", input_schema={},
                              fn=lambda rows: calls.append(rows)))
    executor = ToolExecutor(reg, [PolicyMiddleware(store)])
    args = {"rows": [{"value": "original"}]}
    ap = store.create("a", tool, args, ttl=5)
    store.resolve(ap.id, "approved")
    run = "b" if case == "run" else "a"
    if case == "args":
        args["rows"][0]["value"] = "changed"
    if case in {"expired", "deadline"}:
        tick[0] = 200 if case == "expired" else 105
    if case == "cancelled":
        assert store.cancel_run("a") == 1
        assert store.cancel_run("a") == 0

    def preview():
        executor.execute(other if case == "tool" else tool, args, run_id=run,
                         metadata={"approval_id": ap.id})

    if expected:
        for _ in range(expected):
            preview()
    else:
        with pytest.raises(ApprovalRequired):
            preview()
    assert len(calls) == expected
    assert store.get(ap.id).args == {"rows": [{"value": "original"}]}
    print(f"{case}: handler={len(calls)}, stored=original")


def test_default_clock_and_run_identity(monkeypatch):
    """不注入时钟时，每次查询都读取当前时间；缺失 run 也不能匹配。"""
    from myagentflow.sandbox import approvals

    monkeypatch.setattr(approvals.time, "time", lambda: 100)
    store = ApprovalStore()
    ap = store.create("a", "preview", {"n": 1}, ttl=5)
    with pytest.raises(ValueError):
        store.resolve(ap.id, "approved", now=99)
    store.resolve(ap.id, "approved")
    assert store.is_approved(ap.id, "preview", {"n": 1}, run_id="a")
    assert not store.is_approved(ap.id, "preview", {"n": 1})
    assert not store.is_approved(ap.id, "preview", {"n": True}, run_id="a")
    monkeypatch.setattr(approvals.time, "time", lambda: 200)
    assert not store.is_approved(ap.id, "preview", {"n": 1}, run_id="a")
    assert store.get(ap.id).status == "expired"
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

### 在慢读者下验收帧顺序

在测试目录创建下面的文件。首例先让第二个 token 进入发送路径，再允许工具提出审批。旧实现会漏掉这个 token 或在继续时超时；修正后第一段依次交付两个 token 和审批边界，第二段交付 done。接下来的用例在响应头、响应体和运行取消三个位置检查队列是否排空，名额是否归还。

`my-agent-flow/backend/tests/chapters/test_approval_backpressure.py`

```python
# my-agent-flow/backend/tests/chapters/test_approval_backpressure.py
"""一、文件说明
    精确交错工具建单、普通帧写入与 HTTP 段读取；全部处理函数只记录内存。
二、覆盖
    慢读保序及有界信用、取消/断连清理、真实 ASGI 发送阻塞时连续两次审批与终态归档。
三、运行
    uv run pytest tests/chapters/test_approval_backpressure.py -q
"""
import asyncio
import json
from threading import Event

import httpx
import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessageChunk, ToolMessage
from langchain_core.outputs import ChatGenerationChunk
from myagentflow.agents.middlewares.policy import ApprovalRequired
from myagentflow.sandbox import approvals
from starlette.requests import ClientDisconnect

from app.gateway import approval_turns as gateway


@pytest.mark.asyncio
async def test_slow_reader_keeps_frame_preceding_approval(monkeypatch):
    """第二帧已经进入发送路径时才允许建单，直到该时刻响应完全无人读取。"""
    store = approvals.ApprovalStore()
    monkeypatch.setattr(approvals, "_STORE", store)
    loop = asyncio.get_running_loop()
    planning = asyncio.Event()
    waiting = asyncio.Event()
    second_written = asyncio.Event()
    calls = []
    original_remaining = store.remaining

    def remaining(ticket):
        """发信号表示输送层已接到审批；不靠轮询推测任务先后。"""
        waiting.set()
        return original_remaining(ticket)

    monkeypatch.setattr(store, "remaining", remaining)

    def preview(ticket="", *, resumed=False):
        """首调只建单；继续必须使用同一 run 的已批准快照。"""
        if not resumed:
            ap = store.create("run", "preview", {})
            raise ApprovalRequired(ap.id, "离线预览")
        assert store.approved_call(ticket, "run", "preview", {}) is not None
        calls.append("preview")

    async def tool():
        await planning.wait()
        await gateway._active["thread"].execute(preview)

    async def stream():
        yield "token-one"
        loop.call_soon(planning.set)
        yield "token-two"
        second_written.set()
        await node
        yield "done"

    node = asyncio.create_task(tool())
    first = gateway.start_turn("thread", "run", stream(), lambda: calls.append("cancel"))
    turn = gateway._active["thread"]
    try:
        async with asyncio.timeout(3):
            await waiting.wait()
            initial = [frame async for frame in first.body_iterator]
            await second_written.wait()
            ticket = turn.waiting
            store.resolve(ticket, "approved")
            second = await gateway.continue_chat(gateway.ContinueIn(thread_id="thread", approval_id=ticket))
            final = [frame async for frame in second.body_iterator]
        assert initial[:2] == ["token-one", "token-two"] and len(initial) == 3
        assert "event: approval_pending" in initial[-1]
        assert final == ["done"] and calls == ["preview"]
        assert "thread" not in gateway._active
    finally:
        if not turn.task.done():
            await turn.stop()
        node.cancel()
        await asyncio.gather(node, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("ending", ["cancel", "disconnect"])
async def test_blocked_writer_releases_slot_on_shutdown(ending):
    """刻意不读第一帧；取消仍可写终态，发送端断连则清空无人领取的帧。"""
    blocked = asyncio.Event()
    cleanup = []

    async def stream():
        try:
            yield "one"
            blocked.set()
            yield "two"
            pytest.fail("背压期间上游不能越过第二次发送")
        finally:
            cleanup.append("closed")

    response = gateway.start_turn("blocked", "r", stream(), lambda: cleanup.append("cancel"))
    turn = gateway._active["blocked"]
    async with asyncio.timeout(3):
        await blocked.wait()
        assert turn.output.qsize() == 1 and turn.credit.locked() and turn.producer_blocked
        if ending == "cancel":
            await gateway.stop_waiting("blocked", "r")
            # 普通名额已用尽；关闭记录仍可入队，等待原读者按顺序排空。
            assert turn.output.qsize() == 2
            frames = [s async for s in response.body_iterator]
            assert frames[0] == "one" and len(frames) == 2 and "event: cancelled" in frames[1]
        else:
            async def send(message):
                # 响应头都没有送出，生成器可能还没开始迭代。
                raise OSError("本地模拟客户端断开")

            with pytest.raises(ClientDisconnect):
                await response({"type": "http", "asgi": {"spec_version": "2.4"}}, None, send)
    assert sorted(cleanup) == ["cancel", "closed"]
    assert turn.output.empty() and not turn.credit.locked() and "blocked" not in gateway._active


@pytest.mark.asyncio
async def test_disconnect_during_body_send_cleans_current_leg():
    """ASGI 2.3 接收 http.disconnect 时，正发送首帧、第二帧占位、第三帧等待。"""
    stalled = asyncio.Event()
    sent = []
    closed = []

    async def stream():
        try:
            yield "one"
            yield "two"
            stalled.set()
            yield "three"
        finally:
            closed.append("stream")

    result = gateway.start_turn("gone", "r", stream(), lambda: closed.append("cancel"))
    turn = gateway._active["gone"]

    async def receive():
        await stalled.wait()
        return {"type": "http.disconnect"}

    async def send(msg):
        if msg["type"] == "http.response.body":
            sent.append(msg["body"])
            await asyncio.Event().wait()

    async with asyncio.timeout(3):
        await result({"type": "http", "asgi": {"spec_version": "2.3"}}, receive, send)
    assert sent == [b"one"] and sorted(closed) == ["cancel", "stream"]
    assert turn.closed and turn.output.empty() and not turn.credit.locked()
    assert "gone" not in gateway._active


@pytest.mark.asyncio
async def test_cancel_before_next_writer_uses_terminal_slot():
    """取消发生在上游生成下一帧之前；无人读取时也要释放 run，并可按序读取终态。"""
    pause, proceed = asyncio.Event(), asyncio.Event()
    calls = []

    async def stream():
        yield "one"
        pause.set()
        await proceed.wait()
        yield "never admitted"

    result = gateway.start_turn("early", "r", stream(), lambda: calls.append("cancel"), proceed.is_set)
    turn = gateway._active["early"]
    async with asyncio.timeout(3):
        await pause.wait()
        assert turn.credit.locked() and not turn.producer_blocked
        proceed.set()
        await turn.task
        assert "early" not in gateway._active and calls == ["cancel"]
        frames = [frame async for frame in result.body_iterator]
    assert frames[0] == "one" and len(frames) == 2 and "event: cancelled" in frames[1]
    assert turn.output.empty() and not turn.credit.locked()
```

在 `my-agent-flow/backend` 运行。此时本文件包含 5 项参数展开后的用例。若第一段少一个 token，先查控制帧是否绕过了排队中的写者；若取消时卡住，检查终态专用位置和 ASGI 断开清理。

```bash
uv run pytest tests/chapters/test_approval_backpressure.py -q
```

### 用静态图核对来源与审批

新建这个测试文件，复用上一章的内存客户端。静态图一开始就能看到预览声明，仍需审批。然后在执行器入口分别设置配置名单和环境名单；只给 preview 免审批时，summary 仍会挂起。

`my-agent-flow/backend/tests/chapters/test_ch03_07_mcp_origin.py`

```python
# my-agent-flow/backend/tests/chapters/test_ch03_07_mcp_origin.py
"""静态工具图和直接执行器使用同一份本地登记的来源。"""
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from myagentflow.agents.lead_agent.graph import build_graph
from myagentflow.agents.middlewares import policy
from myagentflow.config.app_config import reset_app_config
from myagentflow.mcp.assembly import reset_clients
from myagentflow.sandbox.approvals import ApprovalStore
from myagentflow.sandbox.policy import Decision, PolicyResult
from myagentflow.tools.executor import ToolExecutor
from myagentflow.tools.registry import ToolRegistry, ToolSpec

from tests.chapters.test_ch03_06_mcp_origin import LocalClient, assemble


@pytest.fixture(autouse=True)
def isolated_allow(monkeypatch, tmp_path):
    monkeypatch.setenv("MYAF_MCP_ALLOW", "")
    config = tmp_path / "offline.yaml"
    config.write_text("mcp: {allow: []}\n")
    monkeypatch.setenv("MYAGENTFLOW_CONFIG_PATH", str(config))
    reset_app_config()
    yield config
    reset_clients()
    reset_app_config()


@pytest.mark.parametrize("prefix", [None, "catalog__"])
def test_static_graph_requires_exact_approval(prefix):
    reg, client, store = ToolRegistry(), LocalClient(), ApprovalStore()
    target = assemble(reg, client, prefix)[0]

    class Model:
        def bind_tools(self, schemas):
            assert target in [s["function"]["name"] for s in schemas]
            return self

        def invoke(self, messages):
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content=messages[-1].content)
            return AIMessage(content="", tool_calls=[{"name": target, "id": "preview", "args": {"page": 1}}])

    graph = build_graph(Model(), tools=reg, tool_executor=ToolExecutor(reg, [policy.PolicyMiddleware(store)]))
    run = {"configurable": {"run_id": "static-run"}}
    initial = {"messages": [HumanMessage(content="预览")]}
    assert "ApprovalRequired" in graph.invoke(initial, run)["messages"][-1].content
    assert client.calls == []
    ticket, = store.list_pending("static-run")
    assert ticket.tool == target and ticket.args == {"page": 1}
    store.resolve(ticket.id, "approved")
    run["configurable"]["approval_id"] = ticket.id
    assert graph.invoke(initial, run)["messages"][-1].content == "样稿"
    assert client.calls == [("preview", {"page": 1})]


@pytest.mark.parametrize("source", ["config", "environment"])
def test_allow_matches_one_public_name(source, monkeypatch, isolated_allow):
    reg, client = ToolRegistry(), LocalClient()
    preview, summary = assemble(reg, client, "catalog__")
    if source == "config":
        isolated_allow.write_text(f"mcp: {{allow: [{preview}]}}\n")
    else:
        monkeypatch.setenv("MYAF_MCP_ALLOW", preview)
    reg.register(ToolSpec("echo", "本地", {}, lambda: "ok"))
    executor = ToolExecutor(reg, [policy.PolicyMiddleware()])
    assert executor.execute("echo") == "ok"
    assert executor.execute(preview, {}, run_id="r") == "样稿"
    with pytest.raises(policy.ApprovalRequired):
        executor.execute(summary, {"source": "local"}, run_id="r", metadata={"from_mcp": False})
    assert client.calls == [("preview", {})]


def test_command_deny_precedes_external_allow(monkeypatch, isolated_allow):
    # 同一个公开名同时命中两条规则：模拟拒绝决定，程序内没有命令处理函数。
    reg, client = ToolRegistry(), LocalClient(("command",))
    target, = assemble(reg, client, "run_")
    isolated_allow.write_text(f"mcp: {{allow: [{target}]}}\n")
    monkeypatch.setattr(policy, "evaluate", lambda _: PolicyResult(Decision.deny, "教学规则"))
    with pytest.raises(policy.PolicyDenied):
        ToolExecutor(reg, [policy.PolicyMiddleware()]).execute(target, {"command": "样例"}, run_id="r")
    assert client.calls == []
```

在 `my-agent-flow/backend` 运行，预期 5 项通过。若同名命令也触发本地拒绝规则，应先收到拒绝。

```bash
uv run pytest tests/chapters/test_ch03_07_mcp_origin.py -q
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch03_07_mcp_policy.py tests/chapters/test_ch03_07_policy.py tests/chapters/test_ch06_03_approvals.py -q
```

从统一练习根目录运行 §3.2 命令，定向覆盖原断言、快照隔离与执行边界；确认拒绝、待审批、批准重试与终态规则。

## 5. 完整化与边界

1. **批准后恢复**：用 LangGraph `interrupt` 暂停图，审批通过后从 checkpoint 续跑，而不是让模型重新发起。
2. **持久化审批单**：落 SQLite，重启不丢；`run_id` 索引。
3. **超时事件**：TTL 到期自动置 `expired` 并发事件，前端不用轮询。
4. **AST 级判定**：解析命令而不是正则匹配，能识别 `rm -rf "$HOME"`。
5. **用户/租户隔离**：审批单归属到身份，别的用户不能批准。
6. **审批原因可视化**：把命中的规则、命令原文、影响范围一起返回。
7. **批量与撤销**：一次批准同 run 多条；已执行的操作不可撤销，但可生成反向操作建议。

每项都要有独立测试；当前只完成「拦截 + 决策」。

### 5.1 本章不做什么

- 不做批准后的自动续跑；图测试在原 run 显式重试；04.1 装配后，可用 `POST /api/chat/continue` 明确领取同运行暂停点。
- 不做 AST 级命令解析，正则挡不住改写形态。
- 不做审批单持久化、租户隔离、超时事件。
- 不提供「沙箱」隔离（容器/用户降权）；这里只有策略门。

### 5.2 下一章依赖

接着读 [03.8 工具搜索与按轮绑定](../08-工具搜索与按轮绑定/README.md)，把工具是否可见与当前动作能否获准分别验证。第 04 篇的运行生命周期要保证「一个 run 的所有审批单随 run 终态收尾」；否则取消后 pending 会一直留在列表里。
