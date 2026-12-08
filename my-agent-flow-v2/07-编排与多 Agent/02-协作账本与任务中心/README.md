# 第 07.2 章　协作账本与任务中心

[章节目录](../README.md#章节) · [agent_learning · 责任人与协作账本](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/03_role_assignment.md)

**知识点**　多角色协作需要记录任务、负责人、当前状态与交付物。账本让重启或换执行者后仍能查进度。

**动手观察**　运行账本用例，整理派发和状态迁移的字段；沿原仓任务路由查身份在哪里参与授权。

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
    │           ├── collab/
    │           │   └── ledger.py ← 本章新建/修改
    │           └── items/
    │               └── service.py ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch07_02_ledger.py ← 本章正文测试
```

> **复现状态**：本章尚未完成逐章空目录复现；具体缺口见逐章审计。

## 1. 功能与知识点

给任务认领、上报、回收与可见性定义状态转换。

- 账本保存可恢复状态，工作者用版本或租约守护认领，任务投影供页面读取。
- 授权执行发生在状态推进之前。

## 2. 最小实现 {#implementation}

从 tasks 路由查任务入口，再读 ProjectStorage、authorize_execution 和 task_reclaim，记录谁能改状态以及过期记录何时回收。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/collab/ledger.py` 创建或修改 `claim`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch07_02_ledger.py -q`，确认旧版本号二次认领被拒；超时后回收成 open 且版本递增。

my-agent-flow/backend/packages/harness/myagentflow/collab/ledger.py

```python
# 文件职责：ledger.py；本段实现“2.1 本章实现步骤”涉及的输入、输出和边界处理。
    def claim(self, task_id: str, owner: str, expected_version: int) -> Task:
        t = self._tasks[task_id]
        if t.status != "open" or t.version != expected_version:
            raise RuntimeError(f"认领失败：status={t.status} version={t.version}")
        t.owner = owner
        t.status = "claimed"
        t.version += 1                 # 版本一变，别人的条件更新就会失败
        t.last_seen = time.time()
        return t
```

让两名本地工作者尝试认领同一任务，按仿写的 ledger 测试推进版本和时间。读 items 作用域获取逻辑，列出任务账本和用户事项各自持有的数据。

仿写代码对照见 [`h:collab/ledger.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/collab/ledger.py)、[`h:items/service.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/items/service.py)、[`t:test_ch07_02_ledger.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch07_02_ledger.py)。

## 3. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch07_02_ledger.py -q
```

双领失败，过期后能重领。检查旧工作者继续上报时应得到的结果，并为权限不足的入口列独立验收。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch07_02_ledger.py`

```python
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
```

## 4. 验收

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch07_02_ledger.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

本章测试覆盖重复认领和超时回收。组织授权、人工验收、任务看板与端到端推进未在本章实现。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
