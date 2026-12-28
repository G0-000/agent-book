# 第 07.6 章　失败恢复与幂等

[学习卡 07.6](%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.6.md)

[章节目录](../README.md#章节) · [agent_learning · 幂等键与失败恢复](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md)

**知识点**　幂等键识别同一个业务意图，运行次数和事件序号可以各有编号。恢复时先识别已完成步骤，再决定是否重跑失败步骤。

**动手观察**　运行仿写幂等测试，列出第一次与重试请求的业务键；给 07 篇研究步骤加一次可控错误，观察下游没有执行。

[本篇导航](../README.md)

## 业务键的寿命

想象网络抖动后重复点击“生成周报”。若操作仍在进行，返回 running，让调用者稍后查询；若已经完成，返回原有交付物。键的作用域应涵盖这份周报的所有者和业务周期。此处只演练同一实例中的状态变化，重启后的存续由下一章接手。

## 0. 前置与目录结构

**前置**：沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)和此后已完成的章节，在同一 my-agent-flow/backend 中按下方顺序创建或修改文件。

**本章要观察的结果**　同键依次得到 fresh、running、cached，最后一次带回之前完成的结果。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/session_execution/` 中的 `idempotency.py`。
- `tests/chapters/` 中的 `test_ch07_05_idempotency.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

本章验证同一进程内的重复请求与失败重试。换进程后的恢复在下一章实现。

- 幂等键标识同一逻辑动作，租约处理执行权，epoch 区分新旧运行。
- 恢复应按已持久化结果推进，外部副作用要有独立的去重证据。

07.3 把最近失败位置和成功产物保存在当前 Workflow 对象。resume_from 能跳过已成功的前置写入；失败节点在返回前若已经对外写入，仍需本章的业务键和接收方去重。

### 重试不是回滚

重试可能重做已经发生的外部动作；幂等键必须标识同一业务动作，并带接收方作用域。失败补偿是另一次可能失败的动作，需要独立记录。07.6验证本章组件，05.4与09.3提供持久批次及渠道重投实例；它们都不承诺跨系统 exactly-once。

### 原理与调用逻辑：幂等键选择业务操作

Idempotency以键存Entry，键应该对应同一业务意图而不是某次网络尝试。相同键不同参数要识别冲突；写入成功而保存结果前退出，是任何只在本地记结果的实现都要解释的窗口。

**带着问题实现：** 同一键重复执行核对函数次数；换进程再做一次，区分内存去重和持久化去重。需要远端幂等或结果查询时，明确本实现还未覆盖。

跨章节原理见[《规划协作与副作用控制》](../../知识进阶/07-规划协作与副作用控制.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

从 workflow_reconcile_runner 找恢复驱动，经 workflow_reconciler、runner_epoch 查看状态判定，再由 retry_wave 重新推进可运行节点。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/session_execution/idempotency.py` 创建或修改 `begin`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch07_05_idempotency.py -q`，确认同 key 首次 fresh、执行中 running、完成后 cached 带结果。

my-agent-flow/backend/packages/harness/myagentflow/session_execution/idempotency.py

```python
"""幂等：同一个请求只执行一次。"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass


@dataclass
class Entry:
    """幂等键的状态与结果。"""
    status: str          # running | done
    result: object = None
    at: float = 0.0


class Idempotency:
    """同一 key 只执行一次；重复请求直接返回上次结果。"""
    def __init__(self) -> None:
        self._items: dict[str, Entry] = {}
        self._lock = threading.Lock()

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

    def finish(self, key: str, result: object) -> None:
        with self._lock:
            e = self._items.get(key)
            if e is None:
                return
            e.status, e.result, e.at = "done", result, time.time()
```

运行仿写的幂等和 Workflow 恢复用例，画出相同请求与显式重试各走哪条分支。设计一个失败点，发生于外部动作返回后、账本提交前。

仿写代码对照见 [`h:session_execution/idempotency.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/session_execution/idempotency.py)、[`h:plans/workflow.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/plans/workflow.py)、[`t:test_ch07_05_idempotency.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch07_05_idempotency.py)。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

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

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch07_05_idempotency.py -q
```

用 [学习卡 07.6](./学习卡-07.6.md) 的单章实验对照实际回执，再运行累计测试。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch07_05_idempotency.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

本章的键存于内存。接着完成[07.7 跨进程恢复与副作用对账](../07-跨进程恢复与副作用对账/README.md)，用新进程回读成功产物和未确认的尝试。外部服务去重和业务补偿取决于接收方协议。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
