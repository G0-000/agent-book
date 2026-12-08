# 第 07.6 章　失败恢复与幂等

[章节目录](../README.md#章节) · [agent_learning · 幂等键与失败恢复](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md)

**知识点**　幂等键识别同一个业务意图，运行次数和事件序号可以各有编号。恢复时先识别已完成步骤，再决定是否重跑失败步骤。

**动手观察**　运行仿写幂等测试，列出第一次与重试请求的业务键；给 07 篇研究步骤加一次可控错误，观察下游没有执行。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**：沿用01.1建立的同一练习工程与环境；本章需要的新模块按本页§2顺序创建。尚未学习的后续章节不作为前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章目录结构**（相对练习根目录；“本章新建/修改”为本页步骤，“本章正文测试”为可保存测试，其余为前文依赖）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           ├── plans/
    │           │   └── workflow.py ← 本章新建/修改
    │           └── session_execution/
    │               └── idempotency.py ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch07_05_idempotency.py ← 本章正文测试
```

> **复现状态**：本章尚未完成逐章空目录复现；具体缺口见逐章审计。

## 1. 功能与知识点

让同一任务的重复请求、失败重试与进程恢复可验证。

- 幂等键标识同一逻辑动作，租约处理执行权，epoch 区分新旧运行。
- 恢复应按已持久化结果推进，外部副作用要有独立的去重证据。

## 2. 最小实现 {#implementation}

从 workflow_reconcile_runner 找恢复驱动，经 workflow_reconciler、runner_epoch 查看状态判定，再由 retry_wave 重新推进可运行节点。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/session_execution/idempotency.py` 创建或修改 `begin`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch07_05_idempotency.py -q`，确认同 key 首次 fresh、执行中 running、完成后 cached 带结果。

my-agent-flow/backend/packages/harness/myagentflow/session_execution/idempotency.py

```python
    def begin(self, key: str) -> tuple[str, object]:
        """返回 (状态, 结果)：fresh 可执行；running 请等待；cached 直接用。"""
        with self._lock:
            cur = self._items.get(key)
            if cur is None:
                self._items[key] = Entry("running", at=time.time())
                return "fresh", None
            if cur.status == "running":
                return "running", None
            return "cached", cur.result
```

运行仿写的幂等和 Workflow 恢复用例，画出相同请求与显式重试各走哪条分支。设计一个失败点，发生于外部动作返回后、账本提交前。

仿写代码对照见 [`h:session_execution/idempotency.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/session_execution/idempotency.py)、[`h:plans/workflow.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/plans/workflow.py)、[`t:test_ch07_05_idempotency.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch07_05_idempotency.py)。

## 3. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch07_05_idempotency.py -q
```

重复键复用结果，失败步骤可继续；额外的产品验收应能证明旧执行者不能覆盖新状态，并能检查外部动作是否重复。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch07_05_idempotency.py`

```python
"""一、文件说明
    07/05 幂等：fresh / running / cached 三态。

二、覆盖
    test_idempotent()  同 key 首次 fresh、执行中 running、完成后 cached 带结果。

三、运行
    uv run pytest tests/chapters/test_ch07_05_idempotency.py -q
"""

from __future__ import annotations

def test_idempotent():
    """同 key 首次 fresh、执行中 running、完成后 cached 带结果。"""
    from myagentflow.session_execution.idempotency import Idempotency

    i = Idempotency()
    assert i.begin("k")[0] == "fresh"
    assert i.begin("k")[0] == "running"
    i.finish("k", {"ok": True})
    status, result = i.begin("k")
    assert status == "cached" and result == {"ok": True}
```

## 4. 验收

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch07_05_idempotency.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

仿写已有幂等与工作流组件用例。多进程、崩溃后补偿和真实外部动作的去重仍需集成验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
