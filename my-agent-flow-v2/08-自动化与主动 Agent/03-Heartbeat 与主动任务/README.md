# 第 08.3 章　Heartbeat 与主动任务

[章节目录](../README.md#章节) · [agent_learning · Heartbeat 与主动决策](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/04_working_memory.md)

**知识点**　心跳是给系统一次检查当前状况的机会。当前任务、状态和节流策略决定这次检查是否产生动作。

**动手观察**　用固定时间运行仿写心跳测试，记录有待办与无待办时的结果，再到原仓引擎查每次 tick 的判断顺序。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**：沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)和此后已完成的章节，在同一 my-agent-flow/backend 中按下方顺序创建或修改文件。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/automation/` 中的 `heartbeat.py`。
- `tests/chapters/` 中的 `test_ch08_03_heartbeat.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

沿值班时间、停用状态和条件变化追踪主动任务。

- Heartbeat 是主动检查机会，去重指纹反映条件有没有变化。
- 智能体员工还带有岗位、值班、职责、指派和交工审核。

### 原理与调用逻辑：变化指纹只是唤醒条件

fingerprint把关注字段变成稳定摘要，Heartbeat据此决定是否需要进一步工作。加入无关更新时间可能每轮都变化，遗漏关键字段又可能不唤醒；字段选择必须对应用户真正关心的状态。

**带着问题实现：** 相同内容不同键顺序不应触发额外工作，关键字段变化必须触发。唤醒后任务失败要独立记录，不能因为指纹已更新就永久漏掉未完成工作。

跨章节原理见[《时间调度投递与背压》](../../知识进阶/08-时间调度投递与背压.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

从 ProactiveEngine 读周期入口，再看 schedule、runner 和 employee_automation。记下普通配置执行与员工值班自动化的入口区别。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/automation/heartbeat.py` 创建或修改 `should_run`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch08_03_heartbeat.py -q`，确认状态没变不重复跑，总次数不超过每小时上限。

my-agent-flow/backend/packages/harness/myagentflow/automation/heartbeat.py

```python
"""心跳：状态没变就别叫模型。"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field


def fingerprint(values: dict[str, str]) -> str:
    """把状态字典排序后哈希成 16 位指纹，用于判断状态有没有变。"""
    raw = "|".join(f"{k}={values[k]}" for k in sorted(values))
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


@dataclass
class Heartbeat:
    """心跳节流：状态没变不重复跑，每小时最多 max_per_hour 次。"""
    max_per_hour: int = 6
    _last_fp: str | None = None
    _events: list[float] = field(default_factory=list)

    def should_run(self, state: dict[str, str], now: float | None = None) -> bool:
        now = now or time.time()
        fp = fingerprint(state)
        if fp == self._last_fp:
            return False                     # 没变化：省一次模型调用
        self._events = [t for t in self._events if now - t < 3600]
        if len(self._events) >= self.max_per_hour:
            return False                     # 变化太频繁：节流
        self._last_fp = fp
        self._events.append(now)
        return True
```

用仿写 Heartbeat 对同一数据运行两次，再改变一个字段比较指纹。对照原仓列出员工离线、超预算或需要审批时停止在哪一层。

仿写代码对照见 [`h:automation/heartbeat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/automation/heartbeat.py)、[`t:test_ch08_03_heartbeat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch08_03_heartbeat.py)。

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
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch08_03_heartbeat.py -q
```

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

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
