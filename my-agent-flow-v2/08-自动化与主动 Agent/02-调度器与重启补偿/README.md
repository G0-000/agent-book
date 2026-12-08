# 第 08.2 章　调度器与重启补偿

[章节目录](../README.md#章节) · [agent_learning · 时段认领与补偿](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md)

**知识点**　时区转换决定两次输入是否同一时刻，唯一键负责认领。重启漏跑后的补偿还需要保留未完成或过期状态。

**动手观察**　运行 08 篇，再用日本时间和 UTC 表示同一分钟验证只认领一次；比较原仓 slot claim 与补偿策略走的入口。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 02.2 章建好 `backend/packages/harness/myagentflow/collab/ledger.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── automation/
    │               └── scheduler.py    ← 本章新建/修改
    └── tests/
        ├── chapters/
        │   └── test_ch08_02_scheduler.py    ← 本章测试
        └── test_automation_scheduler_slot_claim.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

用明确的时区计算计划时段，并理解重复认领与重启补偿策略。

- Cron 产生候选时刻，时区影响夏令时和跨日。
- 时段认领负责防止两个工作者同跑。
- 错过时段能否补跑属于独立的策略。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`automation_schedule_preview`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/automation_scheduler.py#L196) → [`g:automation_runner.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/automation_runner.py) → [`h:persistence/automation_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/automation_repositories.py) → [`t:test_automation_scheduler_slot_claim.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/tests/test_automation_scheduler_slot_claim.py)

先修知识与实验：[agent_learning · 时段认领与补偿](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md) · [篇级代码](../../08-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8%20Agent/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

读 Gateway 的 schedule preview，沿 automation_runner 到存储与时段认领用例，分别记录计算、认领和执行在哪发生。

**EvoFlow 阅读顺序**

1. [`automation_schedule_preview`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/automation_scheduler.py#L196)
2. [`g:automation_runner.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/automation_runner.py)
3. [`h:persistence/automation_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/automation_repositories.py)
4. [`t:test_automation_scheduler_slot_claim.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/tests/test_automation_scheduler_slot_claim.py)

### 3.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/automation/scheduler.py` 创建或修改 `catch_up`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch08_02_scheduler.py -q`，确认通配 cron 命中；*/5 补跑次数不超过 limit。

my-agent-flow/backend/packages/harness/myagentflow/automation/scheduler.py

```python
    def catch_up(self, automation_id: str, cron: str, now: float | None = None,
                 limit: int = 3) -> int:
        """重启后补跑：从 last_run 到 now 之间命中的分钟数（最多 limit 次）。"""
        now = now or time.time()
        last = self.last_run.get(automation_id, now - 3600)
        count = 0
        ts = last - (last % 60) + 60
        while ts <= now and count < limit:
            if matches(cron, ts):
                count += 1
            ts += 60
        return count
```

先用固定时间跑仿写 cron 测试，再设计两名工作者认同一时段与进程停机跨过时段的用例。画出何时保留原执行键、何时允许重新执行。

仿写代码对照见 [`h:automation/scheduler.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/automation/scheduler.py)、[`t:test_ch08_02_scheduler.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch08_02_scheduler.py)。

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch08_02_scheduler.py -q
```

仿写的基础 cron 匹配可通过组件测试。补偿验收需要固定时钟、跨日或夏令时例子和单时段单次执行证据。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/test_automation_scheduler_slot_claim.py` 不在 my-agent-flow 仓库中（审计登记的是练习目录里的最小测试，正文 §4 已给出代码）。

`backend/tests/chapters/test_ch08_02_scheduler.py`

```python
"""一、文件说明
    08/02 调度：cron 命中与补跑上限。

二、覆盖
    test_cron_basics()  通配 cron 命中；*/5 补跑次数不超过 limit。

三、运行
    uv run pytest tests/chapters/test_ch08_02_scheduler.py -q
"""

from __future__ import annotations

def test_cron_basics():
    """通配 cron 命中；*/5 补跑次数不超过 limit。"""
    from myagentflow.automation.scheduler import Scheduler, matches

    now = 1_700_000_000.0          # 固定时间，避免测试随「今天星期几」飘
    assert matches("* * * * *", now)
    s = Scheduler(last_run={})
    assert 0 < s.catch_up("a", "*/5 * * * *", now=now, limit=3) <= 3
```

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch08_02_scheduler.py backend/tests/test_automation_scheduler_slot_claim.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

仿写当前有轻量匹配和调度组件。原仓时段认领、进程重启与跨时区政策应沿真实调度入口分别验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
