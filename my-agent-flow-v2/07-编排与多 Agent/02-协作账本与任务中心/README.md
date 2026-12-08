# 第 07.2 章　协作账本与任务中心

[章节目录](../README.md#章节) · [agent_learning · 责任人与协作账本](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/03_role_assignment.md)

**知识点**　多角色协作需要记录任务、负责人、当前状态与交付物。账本让重启或换执行者后仍能查进度。

**动手观察**　运行账本用例，整理派发和状态迁移的字段；沿原仓任务路由查身份在哪里参与授权。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 02.2 章建好 `backend/packages/harness/myagentflow/knowledge/embedding/local_provider.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── collab/
    │               └── ledger.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch07_02_ledger.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

给任务认领、上报、回收与可见性定义状态转换。

- 账本保存可恢复状态，工作者用版本或租约守护认领，任务投影供页面读取。
- 授权执行发生在状态推进之前。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`g:routers/tasks.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/tasks.py) → [`ProjectStorage`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/storage.py#L132) → [`h:collab/authorize_execution.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/authorize_execution.py) → [`h:collab/task_reclaim.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/task_reclaim.py)

先修知识与实验：[agent_learning · 责任人与协作账本](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/03_role_assignment.md) · [篇级代码](../../07-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A%20Agent/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

从 tasks 路由查任务入口，再读 ProjectStorage、authorize_execution 和 task_reclaim，记录谁能改状态以及过期记录何时回收。

**EvoFlow 阅读顺序**

1. [`g:routers/tasks.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/tasks.py)
2. [`ProjectStorage`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/storage.py#L132)
3. [`h:collab/authorize_execution.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/authorize_execution.py)
4. [`h:collab/task_reclaim.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/collab/task_reclaim.py)

### 3.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/collab/ledger.py` 创建或修改 `claim`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch07_02_ledger.py -q`，确认旧版本号二次认领被拒；超时后回收成 open 且版本递增。

my-agent-flow/backend/packages/harness/myagentflow/collab/ledger.py

```python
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

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch07_02_ledger.py -q
```

双领失败，过期后能重领。检查旧工作者继续上报时应得到的结果，并为权限不足的入口列独立验收。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch07_02_ledger.py`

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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch07_02_ledger.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

既有测试覆盖双领和回收。组织授权、员工验收、任务看板和回收后的端到端推进在 EvoFlow 分别沿任务入口学习。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
