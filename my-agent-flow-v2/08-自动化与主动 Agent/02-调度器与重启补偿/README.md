# 第 08.2 章　调度器与重启补偿

[学习卡 08.2](%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.2.md)

[章节目录](../README.md#章节) · [agent_learning · 时段认领与补偿](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md)

**知识点**　时区转换决定两次输入是否同一时刻，唯一键负责认领。重启漏跑后的补偿还需要保留未完成或过期状态。

**动手观察**　运行 08 篇，再用日本时间和 UTC 表示同一分钟验证只认领一次；比较原仓 slot claim 与补偿策略走的入口。

[本篇导航](../README.md)

## 同一时隙的两种表述

旧调度笔记把 due 的选时和执行器分开。用两个工作者重放同一分钟时，还要在选时和执行之间增加持久认领。先把时间对齐到同一绝对分钟，再让数据库决定谁取得时隙；若认领后崩溃，是否补做要看业务完成记录。 [选时与执行](../../../my-agent-flow/08-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8Agent/02-%E5%AE%9A%E6%97%B6%E8%A7%84%E5%88%99%E8%B0%83%E5%BA%A6%E5%99%A8%E4%B8%8E%E9%87%8D%E5%90%AF%E8%A1%A5%E5%81%BF.md)

## 0. 前置与目录结构

**前置**：沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)和此后已完成的章节，在同一 my-agent-flow/backend 中按下方顺序创建或修改文件。

**本章要观察的结果**　竞争者共享唯一认领；重启以后同一时隙仍不能再次获得。认领本身不能证明业务已经结束。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/automation/` 中的 `scheduler.py`。
- `tests/` 中的 `test_automation_scheduler_slot_claim.py`。
- `tests/chapters/` 中的 `test_ch08_02_scheduler.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

用明确的时区计算计划时段，并理解重复认领与重启补偿策略。

- Cron 产生候选时刻，时区影响夏令时和跨日。
- 时段认领负责防止两个工作者同跑。
- 错过时段能否补跑属于独立的策略。

### 日历时刻、耗时与错过时段

日历计划用带时区的时刻；执行超时用单调时钟。为错过时段明确选择跳过、合并一次或逐次补跑，并限制补跑数量。夏令时重复和不存在的本地时刻需要单列样例。本章轻量调度组件没有覆盖完整日历语义；不要把同一进程内去重解释为多进程持久认领已完成。

### 原理与调用逻辑：认领时段与失败续跑

matches判断日历规则，Scheduler找出到期任务，claim_slot协调同一时段的认领。跨时区的同一瞬间需要标准化后比较；认领之后退出，还需明确是否以及如何续跑。

**带着问题实现：** 使用固定时间测试重复认领与重启，不靠真实睡眠。补跑上限、夏令时和超时租约分别列验收，不能仅以认领唯一便宣称整条执行exactly-once。

跨章节原理见[《时间调度投递与背压》](../../知识进阶/08-时间调度投递与背压.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

读 Gateway 的 schedule preview，沿 automation_runner 到存储与时段认领用例，分别记录计算、认领和执行在哪发生。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/automation/scheduler.py` 创建或修改 `catch_up`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch08_02_scheduler.py -q`，确认通配 cron 命中；*/5 补跑次数不超过 limit。

my-agent-flow/backend/packages/harness/myagentflow/automation/scheduler.py

```python
"""调度器：最小 cron + 重启补偿。"""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def _match(field: str, value: int) -> bool:
    """判断 cron 单个字段是否命中某值，支持 *、*/n 与逗号枚举。"""
    if field == "*":
        return True
    for part in field.split(","):
        if part.startswith("*/"):
            step = int(part[2:])
            if step and value % step == 0:
                return True
        elif "-" in part:
            lo, hi = part.split("-")
            if int(lo) <= value <= int(hi):
                return True
        elif value == int(part):
            return True
    return False


def matches(cron: str, ts: float, zone: str = "UTC") -> bool:
    """判断五段 cron 是否命中给定时间戳。"""
    minute, hour, day, month, weekday = cron.split()
    t = datetime.fromtimestamp(ts, ZoneInfo(zone)).timetuple()
    return (
        _match(minute, t.tm_min) and _match(hour, t.tm_hour) and _match(day, t.tm_mday)
        and _match(month, t.tm_mon) and _match(weekday, (t.tm_wday + 1) % 7)
    )


@dataclass
class Scheduler:
    """记录每个自动化的上次运行时间，避免同一时间窗重复触发。"""
    last_run: dict[str, float]

    def due(self, automation_id: str, cron: str, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        if not matches(cron, now):
            return False
        # 同一分钟内只触发一次
        last = self.last_run.get(automation_id)
        # 首次运行没有历史记录。0 是合法的时间戳，不能用作缺省哨兵。
        return last is None or int(now // 60) != int(last // 60)

    def catch_up(self, automation_id: str, cron: str, now: float | None = None,
                 limit: int = 3) -> int:
        """重启后补跑：从 last_run 到 now 之间命中的分钟数（最多 limit 次）。"""
        now = time.time() if now is None else now
        last = self.last_run.get(automation_id, now - 3600)
        count = 0
        ts = last - (last % 60) + 60
        while ts <= now and count < limit:
            if matches(cron, ts):
                count += 1
            ts += 60
        return count

def claim_slot(database: Path, automation_id: str, when: datetime, cron: str,
               zone: str = "UTC") -> bool:
    """只认领命中的分钟；同一规则在同一分钟至多一名工作者取得执行权。"""
    if when.utcoffset() is None:
        raise ValueError("时段必须带时区")
    ts = when.timestamp()
    if not matches(cron, ts, zone):
        return False
    connection = sqlite3.connect(database, timeout=5)
    try:
        with connection:
            connection.execute("CREATE TABLE IF NOT EXISTS slots (rule TEXT, minute INTEGER,"
                               " PRIMARY KEY(rule, minute))")
            # 唯一键裁决跨进程竞争。拿到时段后仍需单独处理业务失败或崩溃。
            cur = connection.execute("INSERT OR IGNORE INTO slots VALUES (?, ?)",
                                     (automation_id, int(ts // 60)))
            return cur.rowcount == 1
    finally:
        connection.close()
```

先用固定时间跑仿写 cron 测试，再设计两名工作者认同一时段与进程停机跨过时段的用例。画出何时保留原执行键、何时允许重新执行。

仿写代码对照见 [`h:automation/scheduler.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/automation/scheduler.py)、[`t:test_ch08_02_scheduler.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch08_02_scheduler.py)。

### 按顺序保存本章文件

工作者把候选时刻送入 claim_slot，只有返回 True 才执行。同步启动两名工作者，再重新打开数据库，检查同一时段的所有权。以下命令和用例均在 backend 下运行。

`my-agent-flow/backend/tests/test_automation_scheduler_slot_claim.py`

```python
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from zoneinfo import ZoneInfo

from myagentflow.automation.scheduler import claim_slot


def test_slot_survives_restart_and_concurrent_workers(tmp_path):
    db = tmp_path / "slots.sqlite"
    utc = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
    tokyo = utc.astimezone(ZoneInfo("Asia/Tokyo"))
    barrier = Barrier(2)

    def claim(moment):
        barrier.wait(timeout=5)
        return claim_slot(db, "daily", moment, "0 9 * * *", "Asia/Tokyo")

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(claim, [utc, tokyo])) == [False, True]
    assert not claim_slot(db, "daily", utc, "0 9 * * *", "Asia/Tokyo")
    assert not claim_slot(db, "daily", utc.replace(minute=1), "0 9 * * *", "Asia/Tokyo")
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch08_02_scheduler.py -q
```

仿写的基础 cron 匹配可通过组件测试。补偿验收需要固定时钟、跨日或夏令时例子和单时段单次执行证据。

### 3.1 完整测试文件（可直接保存后运行）

`backend/tests/test_automation_scheduler_slot_claim.py` 是本章新建的正文测试文件；它与旧仓的组件测试分开运行，不能用旧仓通过替代正文验收。

`my-agent-flow/backend/tests/chapters/test_ch08_02_scheduler.py`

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


def test_first_minute_is_distinct_from_missing_history():
    """0 是有效的时间戳。首次运行、已在同一分钟运行、进入下一分钟分别判断。"""
    from myagentflow.automation.scheduler import Scheduler

    scheduler = Scheduler({})
    assert scheduler.due("daily", "* * * * *", now=1)
    scheduler.last_run["daily"] = 0
    assert not scheduler.due("daily", "* * * * *", now=0)
    assert scheduler.due("daily", "* * * * *", now=60)
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/test_automation_scheduler_slot_claim.py tests/chapters/test_ch08_02_scheduler.py -q
```

用 [学习卡 08.2](./学习卡-08.2.md) 的单章实验对照实际回执，再运行累计测试。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/test_automation_scheduler_slot_claim.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

仿写当前有轻量匹配和调度组件。原仓时段认领、进程重启与跨时区政策应沿真实调度入口分别验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
