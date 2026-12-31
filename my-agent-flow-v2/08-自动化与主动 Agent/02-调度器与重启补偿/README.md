# 第 08.2 章　调度器与重启补偿

[本篇导航](../README.md#章节) · [学习卡 08.2](./学习卡-08.2.md) · [时间调度投递与背压](../../知识进阶/08-时间调度投递与背压.md)

东京的订单汇总在 08:59:41 停下，09:12:41 恢复。规则要求在 09:00、09:05、09:10 各结一次账。此刻三个问题的答案不同。现在到点了吗？没有。窗口里有几个候选？三个。已经结了几次账？得看计算结果和运行记录。

## 1. 先读一条规则怎样走到执行器

1. 打开 EvoFlow 的 [automation_schedule_preview](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/automation_scheduler.py#L196)。它把输入交给 [preview_schedule](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/admin/automation_schedule.py#L512)。五段 cron 的[逐分钟匹配](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/admin/automation_schedule.py#L114)只回答钟面是否符合条件。预览没有拿执行权，预览辅助函数缺省取本地时间。
2. 转到[后台启动](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/background_startup.py#L1183)和 [run_automation_scheduler](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L2309)。每轮 [automation_tick](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L1957) 取时隙，再经 [cron_matches_now](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L591) 判断周期规则。匹配与时隙键都用 [_scheduler_now](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L655) 的北京墙钟，各自读取时间。共享时区不能保证两次读钟一定在同一分钟。
3. 顺着[命中后的分支](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L2159)找到 [_claim_slot_for_task](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L706) 与 [SQLite 仓储](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/automation_repositories.py#L223)。认领失败就跳过，获准后才[派发](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L2207)。再看[近漏与长停的入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L2222)。长停补偿[默认关闭](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L751)，开启后还会检查上次扫描、运行历史和有效期。[_missed_cron_slots](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L826) 从当前分钟前一格倒查，排除两个端点。补做时拿[漏点原时刻](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/automation_runner.py#L946)生成键，不能拿恢复时刻替代。

[旧笔记 · 选时与执行](../../../my-agent-flow/08-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8Agent/02-%E5%AE%9A%E6%97%B6%E8%A7%84%E5%88%99%E8%B0%83%E5%BA%A6%E5%99%A8%E4%B8%8E%E9%87%8D%E5%90%AF%E8%A1%A5%E5%81%BF.md)把选时与执行分开，提醒我们限制积压。这里把“重启后不重复”拆成可验证的两个问题。重复申请同一键能否成功？上一个获准者到底做完了没有？本章只用本地唯一键解决前一个问题。旧笔记的持久 `next_fire_at`、分布式锁和完整 cron 语法均未接入。

## 2. 把规则时区与时隙身份分开

对 `0 9 * * *`，同一天的 00:00 UTC 对应东京 09:00，09:00 UTC 对应东京 18:00。规则区设为东京就只命中前者，设为 UTC 就只命中后者。旧实现中，即便认领传了东京，前面的选时却沿用默认区，合法的 09:00 会先被过滤掉。换一台默认东京的机器，错误还可能消失。

本练习把上游“匹配和认领共用时钟解释”推广到每条规则显式传入一个 IANA 区名。先固定本轮 Unix 秒，再按规则区取分、时、日、月、星期，五个字段同时命中。星期日用 0。带时区的时刻换种写法仍指向同一瞬间，除以 60 向下取整得到同一个**绝对分钟**。SQLite 用 `(rule, minute)` 去重。区名由调用者在本轮固定，08.1 的表没有保存它。规则 ID 不复用，修改规则版本时本键无法区分新旧版本。

以洛杉矶为例，2020 年 11 月 1 日 08:30 和 09:30 UTC 都显示当地 01:30，但 `fold` 分别为 0 和 1。本策略允许两个分钟分别认领。3 月 8 日当地 01:59 的下一分钟是 03:00，顺着真实分钟走就不会凭空生成 02:30。若业务要求回拨只结一次，需另定本地日期去重政策。日历选时用墙钟，测进程内耗时用单调时钟。[Python 3.12 时区转换](https://docs.python.org/3.12/library/zoneinfo.html#using-zoneinfo)

### 一次查询返回什么 {#window}

- `Scheduler(last_run)` 接受调用者提供的字典。键为规则 ID，值为上次确认已处理的**原计划 Unix 秒**。零是合法历史。时间先对齐整分钟，排除历史所在分钟，包含本分钟。没有历史才从 `now - 3600` 起算，最多看最近 60 个分钟格，更早的漏点无法从空历史找回。
- `due(id, cron, now, zone=...)` 返回布尔值，只看本分钟是否命中且与历史分钟不同。它不扫描旧分钟，也不拦截时钟倒退。不能先要求它为真才去补查。
- `catch_up_minutes(id, cron, now, limit, zone=...)` 返回从早到晚的 `list[int]`，每项为绝对分钟号。默认取前三项，非正整数上限返回空列表。保留教学旧窗口，让最后一个已确认的漏点能直接成为下一批下界。限制的是返回数，长停又稀疏的规则仍可能逐分钟扫描很久。
- `catch_up` 保留相同参数顺序，只返回列表长度。两次查询若要比较，就传入相同的 `now` 和历史。省略 `now` 时每次各自取当前秒。三个方法都不会写历史、认领或启动工作者。
- 假设上限为 2，第一批取 09:00、09:05。调用者确认这两项完成后，将历史推进到 09:05 对应的秒，再查才拿到 09:10。写成 09:12 会跳过第三项。保持历史不变会反复看到旧批。拒领或结果未知时先停下核实，不能越过它。跨进程保存进度、迟到容忍和合并策略需另行设计。[APScheduler 3.x 的延误与合并](https://apscheduler.readthedocs.io/en/3.x/userguide.html#missed-job-executions-and-coalescing)

**兼容旧代码**　本页和 AgentFlowBot 的匹配、选时、计数默认 UTC。成品 my-agent-flow 的这三处省略区名时仍用宿主本地时间，枚举也沿用各自默认。`claim_slot` 两边一直默认 UTC。旧位置参数仍可用。新业务调用从头到尾显式传同一规则区，旧断言和兼容测试特意保留省略写法。

## 3. 从 08.1 继续创建文件 {#implementation}

从 [07.1 的第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project) 逐章完成 [08.1](../01-Automation%20定义与执行/README.md)。使用 Python 3.12 和可用的 IANA 时区数据。下列三个新文件各写一次完整内容，缺目录就先建目录。保留 08.1 的定义和运行表，不用取后章文件。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/automation/
│   ├── store.py                              沿用 08.1
│   └── scheduler.py                          新建，匹配、选时、计数和认领
└── tests/
    ├── chapters/test_ch08_02_scheduler.py    新建，固定时钟检查
    └── test_automation_scheduler_slot_claim.py  新建，竞争、重开和崩溃
```

### 第一步　按计划分钟选时并认领

读到 `matches` 时检查时区转换。读到 `claim_slot` 时跟踪两个出口。规则未命中，或唯一键已存在，都返回 False。缺时区的输入抛出 ValueError。实际匹配时，未知区名通常抛出 ZoneInfoNotFoundError，字段数量不对会抛出 ValueError。这里只支持示例中的语法，不做完整合法性校验。连接失败和写锁超时等 SQLite 异常向上传递，不能按重复处理。[SQLite 冲突处理](https://sqlite.org/lang_conflict.html)

`my-agent-flow/backend/packages/harness/myagentflow/automation/scheduler.py`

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
    """判断 cron 单个字段是否命中某值，支持 *、*/n、闭区间与逗号枚举。"""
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
    # Python 周一为 0，本练习周日为 0。五个字段同时满足才命中。
    return (
        _match(minute, t.tm_min) and _match(hour, t.tm_hour) and _match(day, t.tm_mday)
        and _match(month, t.tm_mon) and _match(weekday, (t.tm_wday + 1) % 7)
    )


@dataclass
class Scheduler:
    """只读调用方提供的历史。值是上次已处理的计划时间戳（秒），0 也有效。"""

    last_run: dict[str, float]

    def due(self, automation_id: str, cron: str, now: float | None = None,
            zone: str = "UTC") -> bool:
        """判断本分钟是否命中且与历史分钟不同，不申请执行权。"""
        now = time.time() if now is None else now
        if not matches(cron, now, zone):
            return False
        last = self.last_run.get(automation_id)
        return last is None or int(now // 60) != int(last // 60)

    def catch_up_minutes(self, automation_id: str, cron: str, now: float | None = None,
                         limit: int = 3, zone: str = "UTC") -> list[int]:
        """从早到晚选出至多 limit 个绝对分钟。无历史时只回看一小时。"""
        now = time.time() if now is None else now
        last = self.last_run.get(automation_id, now - 3600)
        # 先对齐分钟，再排除下界、包含本分钟。按绝对时间走，跨日和回拨都不重置。
        first = int(last // 60) + 1
        stop = int(now // 60) + 1
        selected: list[int] = []
        for minute in range(first, stop):
            if len(selected) >= limit:
                break
            # matches 接收秒。规则区只决定钟面是否匹配，不改变认领键。
            if matches(cron, minute * 60, zone):
                selected.append(minute)
        return selected

    def catch_up(self, automation_id: str, cron: str, now: float | None = None,
                 limit: int = 3, zone: str = "UTC") -> int:
        """沿用旧位置参数和整数返回值，直接数同一批候选。"""
        return len(self.catch_up_minutes(automation_id, cron, now, limit, zone))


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

### 第二步　用固定时刻区分默认行为与显式规则

新建下列测试。先读原两个用例，通配符在东京和 UTC 都命中，单靠它们看不出偏移。看 `test_rule_clock` 如何固定一个分钟的窗口，再到长停测试观察改变历史前后的两批候选。

`my-agent-flow/backend/tests/chapters/test_ch08_02_scheduler.py`

```python
"""一、文件说明
    08/02 调度：cron 命中与补跑上限。

二、覆盖
    test_cron_basics()  通配 cron 命中；*/5 候选数不超过 limit。
    另查显式规则区、位置参数、窗口与历史、跨日、夏令时和输入错误。

三、运行
    uv run pytest tests/chapters/test_ch08_02_scheduler.py -q
"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from myagentflow.automation.scheduler import Scheduler, claim_slot, matches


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


@pytest.mark.parametrize(("zone", "hour", "hit"), [
    ("Asia/Tokyo", 0, True), ("Asia/Tokyo", 9, False),
    ("UTC", 0, False), ("UTC", 9, True),
])
def test_rule_clock(tmp_path, zone, hour, hit):
    """固定同一天的两个 UTC 时刻。窗口只有一分钟，故计数也必须与 due 一致。"""
    when = datetime(2026, 1, 5, hour, 0, 37, tzinfo=UTC)
    ts = when.timestamp()
    cron = "0 9 * * *"
    s = Scheduler({"daily": ts - 60})
    assert matches(cron, ts, zone) is hit
    assert s.due("daily", cron, ts, zone=zone) is hit
    minutes = s.catch_up_minutes("daily", cron, ts, zone=zone)
    assert minutes == ([int(ts // 60)] if hit else [])
    assert s.catch_up("daily", cron, ts, zone=zone) == len(minutes)
    assert claim_slot(tmp_path / "daily.db", "daily", when, cron, zone) is hit
    assert s.last_run == {"daily": ts - 60}


def test_old_positional_calls(tmp_path):
    """旧的第三、第四个位置参数仍是 now、limit。认领默认 UTC。"""
    when = datetime(2026, 1, 5, 0, tzinfo=UTC)
    ts = when.timestamp()
    cron = "0 0 * * *"
    s = Scheduler({"a": ts - 60})
    expected = True  # 正文与第一工程的默认时区一直是 UTC。
    assert matches(cron, ts) is expected
    assert s.due("a", cron, ts) is expected
    count = s.catch_up("a", cron, ts, 1)
    assert type(count) is int and count == int(expected)
    assert claim_slot(tmp_path / "default.db", "a", when, cron)


def test_window_and_epoch():
    """缺历史回看一小时，排除下界，纳入本分钟。历史为零时不回退。"""
    s = Scheduler({})
    cron = "* * * * *"
    assert s.catch_up_minutes("a", cron, 59, 61, zone="UTC") == list(range(-59, 1))
    assert s.catch_up("a", cron, 59, 61, zone="UTC") == 60
    assert s.last_run == {}
    s.last_run["a"] = 0
    assert s.catch_up_minutes("a", cron, 59, zone="UTC") == []
    assert s.catch_up_minutes("a", cron, 60, zone="UTC") == [1]
    for limit in (0, -1):
        assert s.catch_up_minutes("a", cron, 600, limit, zone="UTC") == []
        assert s.catch_up("a", cron, 600, limit, zone="UTC") == 0


def test_midnight_with_quarter_hour_offset():
    """UTC 周日 18:15 对应加德满都周一 00:00。日、月和星期都按当地解释。"""
    ts = datetime(2026, 1, 4, 18, 15, 42, tzinfo=UTC).timestamp()
    s = Scheduler({"a": ts - 60})
    cron = "0 0 5 1 1"
    zone = "Asia/Kathmandu"
    assert not s.due("a", cron, ts, zone="UTC")
    assert s.due("a", cron, ts, zone=zone)
    assert s.catch_up_minutes("a", cron, ts, zone=zone) == [int(ts // 60)]
    assert s.catch_up("a", cron, ts, zone=zone) == 1


def test_limit_requires_caller_progress():
    """停了四天多。第一次只拿最早两天，重复查询不会自行跳过它们。"""
    zone = "Asia/Tokyo"
    cron = "0 9 * * *"
    start = datetime(2026, 1, 5, tzinfo=UTC).timestamp()
    s = Scheduler({"a": start + 37})
    now = start + 4 * 86400 + 50
    days = [int(start // 60) + i * 1440 for i in range(1, 5)]
    for _ in range(2):
        assert s.catch_up_minutes("a", cron, now, 2, zone=zone) == days[:2]
        assert s.catch_up("a", cron, now, 2, zone=zone) == 2
    assert s.last_run == {"a": start + 37}
    # 模拟调用者已核实前两项。若直接写 now，后两天就被越过了。
    s.last_run["a"] = days[1] * 60
    assert s.catch_up_minutes("a", cron, now, 2, zone=zone) == days[2:]
    assert Scheduler({"a": now}).catch_up_minutes("a", cron, now, zone=zone) == []


def test_repeated_clock_has_two_minutes(tmp_path):
    """洛杉矶秋季有两个 01:30。两个分钟键分别可领，换钟面重开仍被拒绝。"""
    zone = "America/Los_Angeles"
    cron = "30 1 * * *"
    ts = datetime(2020, 11, 1, 8, 30, tzinfo=UTC).timestamp()
    s = Scheduler({"a": ts - 1})
    minutes = s.catch_up_minutes("a", cron, ts + 3600, zone=zone)
    assert minutes == [int(ts // 60), int(ts // 60) + 60]
    assert s.catch_up("a", cron, ts + 3600, zone=zone) == len(minutes)
    for fold, minute in enumerate(minutes):
        when = datetime.fromtimestamp(minute * 60, UTC)
        local = when.astimezone(ZoneInfo(zone))
        assert (local.hour, local.minute, local.fold) == (1, 30, fold)
        assert matches(cron, minute * 60, zone)
        assert claim_slot(tmp_path / "fall.db", "a", local, cron, zone)
        assert not claim_slot(tmp_path / "fall.db", "a", when, cron, zone)


def test_spring_gap_has_no_synthetic_minute():
    """从 01:59 直接进入 03:00，完整窗口里没有 02:30。"""
    zone = "America/Los_Angeles"
    ts = datetime(2020, 3, 8, 9, 59, tzinfo=UTC).timestamp()
    s = Scheduler({"a": ts - 1})
    assert [datetime.fromtimestamp(ts + i, ZoneInfo(zone)).hour for i in (0, 60)] == [1, 3]
    assert s.catch_up_minutes("a", "30 2 * * *", ts + 3600, zone=zone) == []
    assert s.catch_up("a", "30 2 * * *", ts + 3600, zone=zone) == 0
    assert s.catch_up_minutes("a", "0 3 * * *", ts + 60, zone=zone) == [int(ts // 60) + 1]


def test_bad_inputs_are_visible(tmp_path):
    """错误输入不伪装成已被他人认领。"""
    cron = "* * * * *"
    with pytest.raises(ZoneInfoNotFoundError):
        Scheduler({}).catch_up_minutes("a", cron, 60, zone="Unknown/NoSuchZone")
    with pytest.raises(ValueError):
        Scheduler({}).due("a", "0 9", 60, zone="UTC")
    with pytest.raises(ValueError, match="时段必须带时区"):
        claim_slot(tmp_path / "bad.db", "a", datetime(2026, 1, 5), cron, "UTC")
```

### 第三步　逐点计算并在新进程重开 {#original-minute}

仍用 08.1 的 `AutomationStore.add` 注册规则。下面每次启动子进程都重新构造相同旧历史，先用 `minute * 60` 还原带 UTC 的计划时刻，再传相同的东京规则区认领。只有获准才写 `running`，计算该分钟的合成订单之和，最后写 `done`。运行表的起止时间是处理时间。表中没存分钟或小计，实验用子进程回传的三元组把分钟、小计和运行号对应起来。

[《长任务队列与成本治理》“Agent 的长任务问题”](../../../agent-learning/chapter_22_deployment/08_task_queue_cost.md)把受理、持久排队、工作者消费和结果落库分开。先预测若在认领与登记之间退出，靠哪一行能找回输入。再保存测试，查证你的预测。

`my-agent-flow/backend/tests/test_automation_scheduler_slot_claim.py`

```python
import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier
from zoneinfo import ZoneInfo

from myagentflow.automation.scheduler import Scheduler, claim_slot, matches
from myagentflow.automation.store import AutomationStore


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


# 东京 08:59:41 停下，09:12:41 恢复。三份合成订单分别归属 09:00、09:05、09:10。
ZONE = "Asia/Tokyo"
CRON = "0,5,10 9 * * *"
START = int(datetime(2026, 1, 5, tzinfo=UTC).timestamp())
LAST = START - 19
NOW = START + 12 * 60 + 41
ORDERS = {START // 60: [2, 3], START // 60 + 5: [7], START // 60 + 10: [4, 5]}


def _worker(path, rule, stop):
    """新进程从同一份旧历史开始。拒领后停在该点，避免越过未知结果。"""
    s = Scheduler({rule: LAST})
    minutes = s.catch_up_minutes(rule, CRON, NOW, zone=ZONE)
    assert s.catch_up(rule, CRON, NOW, zone=ZONE) == len(minutes)
    results = []
    store = AutomationStore(path)
    try:
        for minute in minutes:
            when = datetime.fromtimestamp(minute * 60, UTC)
            assert matches(CRON, minute * 60, ZONE)
            if not claim_slot(path, rule, when, CRON, ZONE):
                break
            if stop:
                os._exit(23)  # 已提交时隙，尚未写 running。模拟进程被中断。
            run_id = store.begin_run(rule)
            subtotal = sum(ORDERS[minute])  # 真正计算一次，和两次登记分开看。
            store.finish_run(run_id, "done")
            results.append([minute, subtotal, run_id])
            s.last_run[rule] = minute * 60  # 仅演示调用者在本进程推进历史。
    finally:
        store._conn.close()  # 08.1 尚未提供公开的 close 方法。
    print(json.dumps([minutes, results, s.last_run[rule]]))


def _restart(path, rule, stop=False):
    """每次启动独立解释器，从同一个文件库读回。"""
    proc = subprocess.run(
        [sys.executable, __file__, str(path), rule, str(int(stop))],
        check=False, capture_output=True, text=True, timeout=15,
    )
    print("worker", proc.returncode, proc.stdout.strip())
    assert proc.returncode == (23 if stop else 0), proc.stderr
    if not stop:
        return json.loads(proc.stdout)


def _register(path):
    store = AutomationStore(path)
    try:
        return store.add("订单小计", CRON, "按计划分钟求和")
    finally:
        store._conn.close()


def test_original_minutes_and_runs(tmp_path):
    path = tmp_path / "orders.db"
    rule = _register(path)
    expected = list(ORDERS)
    # 负对照。用恢复时刻 09:12 代替漏点，三个机会一个都领不到。
    assert not claim_slot(path, rule, datetime.fromtimestamp(NOW, UTC), CRON, ZONE)
    assert not Scheduler({rule: LAST}).due(rule, CRON, NOW, zone=ZONE)
    minutes, receipts, history = _restart(path, rule)
    assert minutes == expected and history == expected[-1] * 60
    assert [row[:2] for row in receipts] == [[minute, total] for minute, total in zip(expected, [5, 7, 9], strict=True)]
    # 重放仍能算出三项，但头一项拒领后停止，历史保持原值。
    assert _restart(path, rule) == [expected, [], LAST]
    for minute in expected:
        assert not claim_slot(path, rule, datetime.fromtimestamp(minute * 60, UTC), CRON, ZONE)
    with closing(sqlite3.connect(path)) as db:
        slots = db.execute("SELECT rule, minute FROM slots ORDER BY minute").fetchall()
        runs = db.execute("SELECT id, automation_id, status, finished_at IS NOT NULL FROM runs").fetchall()
    assert slots == [(rule, minute) for minute in expected]
    assert len(runs) == len(receipts) == 3
    assert sorted(runs) == sorted((row[2], rule, "done", 1) for row in receipts)


def test_interrupted_after_claim(tmp_path):
    path = tmp_path / "crash.db"
    rule = _register(path)
    _restart(path, rule, stop=True)
    assert _restart(path, rule) == [list(ORDERS), [], LAST]
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT rule, minute FROM slots").fetchall() == [(rule, START // 60)]
        assert db.execute("SELECT COUNT(*) FROM runs").fetchone() == (0,)


if __name__ == "__main__":
    _worker(Path(sys.argv[1]), sys.argv[2], sys.argv[3] == "1")
```

## 4. 运行与验收 {#checks}

1. 在 `my-agent-flow/backend` 运行本章全部用例，预期 16 项通过。四个规则区与时刻组合分别计数。

```bash
uv run pytest tests/test_automation_scheduler_slot_claim.py tests/chapters/test_ch08_02_scheduler.py -q
```

2. 运行[学习卡](./学习卡-08.2.md)里的 7 项，观察子进程输出。恢复时刻 09:12 直接认领失败。传入原分钟 29459520、29459525、29459530 后，小计为 5、7、9，三个运行号都能查到完成登记。重开仍有三个候选，但首个拒领，新计算为零。另一条规则在认领后退出码为 23，重开读到一个键、零条运行。这是刻意设置的中断，父测试应通过。

3. 仍在同一目录运行累计测试。按当前正文从基线逐章累建到此，预期 103 项。固定篇分支保留旧测试，分开计数。

```bash
uv run pytest -q
```

**改一处再观察**　在 `test_limit_requires_caller_progress` 中只把推进历史的 `days[1] * 60` 改成 `now`。第二批将变成空列表，原先期待最后两天的断言失败。恢复原行重跑，检查 16 项全部通过。

## 5. 哪些事尚未完成

进程内字典不会跨重启保存。`slots` 只有时隙身份，认领后退出不能自动补做。运行登记也不能证明外部收件。到 [08.7](../07-时隙与持久运行交接/README.md) 再把输入与受理一起持久化，恢复范围限于已经受理的纯计算，无法自动发现所有未受理漏点。这里没有验证生产调度、跨机时钟或任意外部效果恰好一次。

**旧版资料**　仿写代码对照见 [`h:automation/scheduler.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/automation/scheduler.py)、[`t:test_ch08_02_scheduler.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch08_02_scheduler.py)。 这两个链接保留早期版本，缺少本章的显式选时和认领闭环。复建用上面的完整代码。

[进入 08.3](../03-Heartbeat%20与主动任务/README.md)
