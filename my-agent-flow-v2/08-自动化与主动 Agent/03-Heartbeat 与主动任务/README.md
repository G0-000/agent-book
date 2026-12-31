# 第 08.3 章　Heartbeat 与主动任务

[学习卡 08.3](%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.3.md)

[章节目录](../README.md#章节) · [agent_learning · 工作记忆与状态背景](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/04_working_memory.md)

**知识点**　心跳是给系统一次检查当前状况的机会。当前任务、状态和节流策略决定这次检查是否产生动作。

**动手观察**　用固定时间运行心跳测试，记录失败、预算耗尽和恢复后的结果，再到原仓引擎查每次 tick 的判断顺序。

[本篇导航](../README.md)

## 把小时预算与完成指纹分开

**谁决定何时检查？** 外部调用者按间隔取状态，串行调用同一个 `Heartbeat` 实例的 `run_if_changed(state, action, now)`。本章用测试逐次传入同一单调时钟上的秒数，组件不会自行定时唤醒。换新实例会丢失内存中的预算和成功指纹。

**谁决定这次要不要执行？** 先比较状态指纹和过去一小时的尝试次数。获准就先记一次尝试，再调用同步的 `action`。异常向外传播，只有正常返回才更新成功指纹。旧入口 `should_run` 传入空动作，适合只判断一次准入，无法跟踪后续业务是否成功。 [Python 3.12 单调时钟](https://docs.python.org/3.12/library/time.html#time.monotonic)

## 0. 前置与目录结构

**前置**：沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)和此后已完成的章节，在同一 my-agent-flow/backend 中按下方顺序创建或修改文件。

**本章要观察的结果**　失败传播且消耗额度；一小时边界允许重试；成功后相同状态被抑制。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/automation/` 中的 `heartbeat.py`。
- `tests/chapters/` 中的 `test_ch08_03_heartbeat.py`。

文件头的目录是示意。手写到本章应已有 `store.py` 和 `scheduler.py`，只需新建上列两个文件。`notify.py` 留到 08.4。第二工程仓库里的 `automation/__init__.py` 是包标记，已有就保留，按正文从空目录累建时无需补建。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

沿值班时间、停用状态和条件变化追踪主动任务。

- Heartbeat 是主动检查机会，去重指纹反映条件有没有变化。
- 智能体员工还带有岗位、值班、职责、指派和交工审核。

### 原理与调用逻辑：变化指纹只是唤醒条件

fingerprint把关注字段变成稳定摘要，Heartbeat据此决定是否需要进一步工作。加入无关更新时间可能每轮都变化，遗漏关键字段又可能不唤醒；字段选择必须对应用户真正关心的状态。

**先预测**　交换字段顺序会改变指纹吗？即使状态变化，预算耗尽时仍须等待。若上次动作失败，下一次检查同一输入时，哪两个条件决定能否重试？

跨章节原理见[《时间调度投递与背压》](../../知识进阶/08-时间调度投递与背压.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

从 EvoFlow 的[员工定时入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/proactive/runner.py#L1750)跟到 [调用 think 的位置](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/proactive/runner.py#L2053)。[think](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/proactive/engine.py#L227) 按角色配置选择处理方式，[execute_initiative](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/proactive/engine.py#L272) 执行已获批准的提议。页首工作记忆资料帮助理解状态选择。下面用本地回调练习节流，不启动员工进程。

### 2.1 本章实现步骤

先将下面的完整模块保存到已有的 `automation/`，再新建 §3.1 的测试文件，最后回到 §3 运行命令。

my-agent-flow/backend/packages/harness/myagentflow/automation/heartbeat.py

```python
# my-agent-flow/backend/packages/harness/myagentflow/automation/heartbeat.py
"""一、文件说明
    心跳：状态没变就别叫模型。
    为什么用指纹而不是时间：
    按时间触发的话，一切正常时也在烧 token；
    按指纹触发，只有「真的有变化」才动作。

二、目录结构
    packages/harness/myagentflow/automation/
    ├── __init__.py
    ├── heartbeat.py  ← 本文件
    ├── notify.py  通知投递：多渠道 + 去重 + 失败隔离。
    ├── scheduler.py  调度器：最小 cron + 重启补偿。
    └── store.py  自动化：规则 + 执行历史。

三、关键方法
    fingerprint()  把状态字典排序后哈希成 16 位指纹，用于判断状态有没有变。
    Heartbeat      心跳节流：状态没变不重复跑，每小时最多 max_per_hour 次。
"""
from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field


def fingerprint(values: dict[str, str]) -> str:
    """把状态字典排序后哈希成 16 位指纹，用于判断状态有没有变。"""
    raw = json.dumps(values, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


@dataclass
class Heartbeat:
    """心跳节流：状态没变不重复跑，每小时最多 max_per_hour 次。"""
    max_per_hour: int = 6
    _last_fp: str | None = None
    _events: list[float] = field(default_factory=list)

    def should_run(self, state: dict[str, str], now: float | None = None) -> bool:
        """兼容一次性领取。调用者要追踪业务成功时，使用 run_if_changed。"""
        return self.run_if_changed(state, lambda: None, now)

    def run_if_changed(self, state: dict[str, str], action: Callable[[], None],
                       now: float | None = None) -> bool:
        """供串行心跳循环使用。获准尝试即消耗额度，业务成功才确认指纹。"""
        instant = time.monotonic() if now is None else now
        fp = fingerprint(state)
        self._events = [t for t in self._events if instant - t < 3600]
        if fp == self._last_fp or len(self._events) >= self.max_per_hour:
            return False
        # 持续报错的业务也受小时预算限制。错误向调用者传播，保留上次成功指纹。
        self._events.append(instant)
        action()
        self._last_fp = fp
        return True
```

用仿写 Heartbeat 对同一数据运行两次，再改变一个字段比较指纹。对照原仓列出员工离线、超预算或需要审批时停止在哪一层。

**旧版资料**　`ed842e66` 只有一次性准入入口，缺少 `run_if_changed` 和失败后重试的实验。复建请用本页的完整模块与测试。历史仿写对照见 [`h:automation/heartbeat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/automation/heartbeat.py)、[`t:test_ch08_03_heartbeat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch08_03_heartbeat.py)。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch08_03_heartbeat.py -q
```

固定输入重复检查不触发重复结果；改变输入应能观察到变化路径。产品验收另外检查未到岗、禁用和交工审核。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch08_03_heartbeat.py`

```python
# my-agent-flow/backend/tests/chapters/test_ch08_03_heartbeat.py
"""一、文件说明
    08/03 心跳：状态去重与每小时上限。

二、覆盖
    test_heartbeat()  状态没变不重复跑，总次数不超过每小时上限。

三、运行
    uv run pytest tests/chapters/test_ch08_03_heartbeat.py -q
"""

from __future__ import annotations


def test_heartbeat():
    """状态没变不重复跑，总次数不超过每小时上限。"""
    from myagentflow.automation.heartbeat import Heartbeat

    h = Heartbeat(max_per_hour=6)
    assert h.should_run({"a": "1"}) is True
    assert h.should_run({"a": "1"}) is False
    for i in range(10):
        h.should_run({"a": str(i)})       # 前 5 次通过，之后被节流
    assert len(h._events) <= 6


def test_failure_consumes_budget_but_can_retry():
    import pytest
    from myagentflow.automation.heartbeat import Heartbeat

    h = Heartbeat(max_per_hour=1)
    done = []

    def fail():
        raise OSError("接收方离线")

    with pytest.raises(OSError):
        h.run_if_changed({"todo": "A"}, fail, now=0)
    assert not h.run_if_changed({"todo": "A"}, lambda: done.append("早"), now=3599)
    assert h.run_if_changed({"todo": "A"}, lambda: done.append("好"), now=3600)
    assert not h.run_if_changed({"todo": "A"}, lambda: done.append("重复"), now=7200)
    assert done == ["好"]


def test_fingerprint_preserves_field_boundaries():
    from myagentflow.automation.heartbeat import fingerprint

    assert fingerprint({"a": "1|b=2"}) != fingerprint({"a": "1", "b": "2"})
    assert fingerprint({"a": "1", "b": "2"}) == fingerprint({"b": "2", "a": "1"})
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch08_03_heartbeat.py -q
```

用 [学习卡 08.3](./学习卡-08.3.md) 的单章实验对照实际回执，再运行累计测试。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch08_03_heartbeat.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

仿写覆盖主动检查和指纹演练。岗位配置、组织派发和真实工作交付由原仓员工能力说明。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。

## 跨章关联：部门工作会话代际 {#audit-sticky-generation-related}

部门群消息可能唤醒员工任务；会话代际的阈值和忙闲条件见[07.5 部门工作会话代际](../../07-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A%20Agent/05-%E5%A4%9A%20Agent%20%E9%80%9A%E4%BF%A1%E4%B8%8E%20A2A/README.md#audit-sticky-generation)。本节只建立概念关联，不表示本章实现了部门会话轮转。
