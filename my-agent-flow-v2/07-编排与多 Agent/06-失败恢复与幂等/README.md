# 第 07.6 章　失败恢复与幂等

[章节目录](../README.md#章节) · [agent_learning · 幂等键与失败恢复](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md)

**知识点**　幂等键识别同一个业务意图，运行次数和事件序号可以各有编号。恢复时先识别已完成步骤，再决定是否重跑失败步骤。

**动手观察**　运行仿写幂等测试，列出第一次与重试请求的业务键；给 07 篇研究步骤加一次可控错误，观察下游没有执行。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 06.6 章建好 `backend/packages/harness/myagentflow/mcp/client.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── session_execution/
    │               └── idempotency.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch07_05_idempotency.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

让同一任务的重复请求、失败重试与进程恢复可验证。

- 幂等键标识同一逻辑动作，租约处理执行权，epoch 区分新旧运行。
- 恢复应按已持久化结果推进，外部副作用要有独立的去重证据。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:collab/runner_epoch.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/runner_epoch.py) → [`h:collab/workflow_reconciler.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_reconciler.py) → [`retry_wave`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_runtime.py#L54) → [`g:workflow_reconcile_runner.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/workflow_reconcile_runner.py)

先修知识与实验：[agent_learning · 幂等键与失败恢复](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md) · [篇级代码](../../07-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A%20Agent/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

从 workflow_reconcile_runner 找恢复驱动，经 workflow_reconciler、runner_epoch 查看状态判定，再由 retry_wave 重新推进可运行节点。

**EvoFlow 阅读顺序**

1. [`h:collab/runner_epoch.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/runner_epoch.py)
2. [`h:collab/workflow_reconciler.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_reconciler.py)
3. [`retry_wave`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/workflow_runtime.py#L54)
4. [`g:workflow_reconcile_runner.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/workflow_reconcile_runner.py)

### 3.1 本章实现步骤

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

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch07_05_idempotency.py -q
```

重复键复用结果，失败步骤可继续；额外的产品验收应能证明旧执行者不能覆盖新状态，并能检查外部动作是否重复。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch07_05_idempotency.py`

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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch07_05_idempotency.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

仿写已有幂等与工作流组件用例。多进程、崩溃后补偿和真实外部动作的去重仍需集成验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
