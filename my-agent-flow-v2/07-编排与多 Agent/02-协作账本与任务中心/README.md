# 第 07.2 章　协作账本与任务中心

[学习卡 07.2](%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.2.md)

[章节目录](../README.md#章节) · [agent_learning · 责任人与协作账本](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/03_role_assignment.md)

**知识点**　多角色协作需要记录任务、负责人、当前状态与交付物。账本让重启或换执行者后仍能查进度。

**动手观察**　运行账本用例，整理派发和状态迁移的字段；沿原仓任务路由查身份在哪里参与授权。

[本篇导航](../README.md)

## 什么时候能把工作交给第二个人

甲领取任务时同时写入负责人和新版本。超时是允许回收的条件；回收还需清空负责人并推进版本。两个相隔很久的请求可能都来自甲，因此只比较名字无法识别旧认领。本节内存账本演练串行状态转移；进程级认领在 08.2 用独立连接检查。

## 0. 前置与目录结构

**前置**：沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)和此后已完成的章节，在同一 my-agent-flow/backend 中按下方顺序创建或修改文件。

**本章要观察的结果**　甲领取后版本为 1，重复领取失败；过期后任务重新开放，版本为 2。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/collab/` 中的 `ledger.py`。
- `tests/chapters/` 中的 `test_ch07_02_ledger.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

给任务认领、上报、回收与可见性定义状态转换。

- 账本保存可恢复状态，工作者用版本或租约守护认领，任务投影供页面读取。
- 授权执行发生在状态推进之前。

### 认领和完成是两次判断

认领只授予当前执行权；完成上报还要核验持有者与版本。工作者超时后可能只是网络断开，不能凭超时假定旧进程已经停止。先读本章重复认领断言，再对照05.4中旧令牌写回失败的测试；两处状态机相似，但存储与接线各自验收。

### 原理与调用逻辑：账本记录责任与证据

Ledger保存任务的责任人、状态和结果，使父任务可以检查谁完成了什么。一个结果字符串未必包含可复核产物，状态变更应关联本次尝试与证据。

**带着问题实现：** 任务失败后重试时，检查旧失败仍可解释、新结果不会串到另一任务。教学内存账本不能证明重启、多工作者或跨机器一致性。

跨章节原理见[《规划协作与副作用控制》](../../知识进阶/07-规划协作与副作用控制.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

从 tasks 路由查任务入口，再读 ProjectStorage、authorize_execution 和 task_reclaim，记录谁能改状态以及过期记录何时回收。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/collab/ledger.py` 创建或修改 `claim`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch07_02_ledger.py -q`，确认旧版本号二次认领被拒；超时后回收成 open 且版本递增。

my-agent-flow/backend/packages/harness/myagentflow/collab/ledger.py

```python
# my-agent-flow/backend/packages/harness/myagentflow/collab/ledger.py
"""一、文件说明
    协作账本：任务认领与心跳。
    为什么要版本号：两个人同时点「认领」，后写的那次必须失败，
    否则同一个任务会被执行两遍。

二、目录结构
    packages/harness/myagentflow/collab/
    ├── __init__.py
    ├── ledger.py  ← 本文件
    └── shares.py  分享链接：创建、解析、撤销。

三、关键方法
    Task    协作任务：状态、认领人、版本号（版本号用于防重复认领）。
    Ledger  内存任务账本：添加、认领、完成，认领时校验版本号。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class Task:
    """协作任务：状态、认领人、版本号（版本号用于防重复认领）。"""
    id: str
    title: str
    status: str = "open"          # open | claimed | done | failed
    owner: str | None = None
    version: int = 0
    last_seen: float = field(default_factory=time.time)


class Ledger:
    """内存任务账本：添加、认领、完成，认领时校验版本号。"""
    def __init__(self) -> None:
        self._tasks: dict[str, Task] = {}

    def add(self, task: Task) -> None:
        self._tasks[task.id] = task

    def claim(self, task_id: str, owner: str, expected_version: int) -> Task:
        t = self._tasks[task_id]
        # 版本号属于认领者读到的那一版任务；若另一人已领取，就不能用旧版本覆盖现有负责人。
        if t.status != "open" or t.version != expected_version:
            raise RuntimeError(f"认领失败：status={t.status} version={t.version}")
        t.owner = owner
        t.status = "claimed"
        t.version += 1                 # 版本一变，别人的条件更新就会失败
        t.last_seen = time.time()
        return t

    def heartbeat(self, task_id: str, owner: str) -> None:
        t = self._tasks[task_id]
        if t.owner != owner:
            raise RuntimeError("不是你的任务")
        t.last_seen = time.time()

    def reclaim_stale(self, timeout: float = 120, now: float | None = None) -> list[str]:
        # 显式的 0 是合法测试时间，只有缺省值才读取系统时钟。
        now = time.time() if now is None else now
        freed = []
        for t in self._tasks.values():
            if t.status == "claimed" and now - t.last_seen > timeout:
                t.status, t.owner = "open", None
                t.version += 1
                freed.append(t.id)
        return freed
```

让两名本地工作者尝试认领同一任务，按仿写的 ledger 测试推进版本和时间。读 items 作用域获取逻辑，列出任务账本和用户事项各自持有的数据。

仿写代码对照见 [`h:collab/ledger.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/collab/ledger.py)、[`h:items/service.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/items/service.py)、[`t:test_ch07_02_ledger.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch07_02_ledger.py)。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch07_02_ledger.py -q
```

双领失败，过期后能重领。检查旧工作者继续上报时应得到的结果，并为权限不足的入口列独立验收。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch07_02_ledger.py`

```python
# my-agent-flow/backend/tests/chapters/test_ch07_02_ledger.py
"""一、文件说明
    07/02 协作账本：防双领与超时回收。

二、覆盖
    test_double_claim_and_reclaim()  旧版本号二次认领被拒；超时后回收成 open 且版本递增。

三、运行
    uv run pytest tests/chapters/test_ch07_02_ledger.py -q
"""

from __future__ import annotations

import pytest


def test_double_claim_and_reclaim():
    """旧版本号二次认领被拒；超时后回收成 open 且版本递增。"""
    from myagentflow.collab.ledger import Ledger, Task

    l = Ledger()
    l.add(Task("t1", "写"))
    l.claim("t1", "alice", 0)

    # 第二次认领带的是旧版本号 0：必须被拒（这就是防双领）
    with pytest.raises(RuntimeError):
        l.claim("t1", "bob", 0)

    # 时间不能靠 sleep 凑：把 now 显式推到「最后心跳 + 11 秒」，
    # 超过 timeout=10 才算过期，测试才是确定的
    last_seen = l._tasks["t1"].last_seen
    assert l.reclaim_stale(timeout=10, now=last_seen + 11) == ["t1"]
    assert l._tasks["t1"].status == "open"
    assert l._tasks["t1"].version == 2


def test_zero_clock_keeps_fresh_claim():
    from myagentflow.collab.ledger import Ledger, Task

    ledger = Ledger()
    ledger.add(Task("zero", "校时", status="claimed", owner="worker", last_seen=0))
    assert ledger.reclaim_stale(timeout=10, now=0) == []
    assert ledger.reclaim_stale(timeout=10, now=11) == ["zero"]
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch07_02_ledger.py -q
```

用 [学习卡 07.2](./学习卡-07.2.md) 的单章实验对照实际回执，再运行累计测试。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch07_02_ledger.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

本章测试覆盖重复认领和超时回收。组织授权、人工验收、任务看板与端到端推进未在本章实现。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
