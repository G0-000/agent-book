# 第 08.4 章　通知投递与任务管理

[学习卡 08.4](%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.4.md)

[章节目录](../README.md#章节) · [agent_learning · 通知投递和收件范围](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/04_message_passing.md)

**知识点**　运行完成与消息投递是两次状态变化。投递记录应让失败可追踪，并给重投时使用的关联键。

**动手观察**　把本篇的已认领、已完成和已通知分别画成事件，用通知测试找出抑制重复或跳过投递的断言。

[本篇导航](../README.md)

## 谁成功就确认谁

对同一条日报，桌面弹窗可能已经显示，远端通知却仍然失败。把两者保存在同一条“已完成”标志里会同时丢掉两种信息。逐渠道记录结果，下次只让已成功的渠道跳过；这里的去重集合在内存中，进程重启后需另有持久记录。

## 0. 前置与目录结构

**前置**：沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)和此后已完成的章节，在同一 my-agent-flow/backend 中按下方顺序创建或修改文件。

**本章要观察的结果**　成功渠道先 sent 再 skipped；另一渠道的失败独立返回，本进程内仍可再次尝试。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/automation/` 中的 `notify.py`。
- `tests/chapters/` 中的 `test_ch08_04_notify.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

让通知带回原始任务结果，并验证目标隔离和重复投递控制。

- 任务状态与投递状态独立。
- 投递键需要带接收方作用域，渠道回执用于确认发送结果，重试要关注同一通知落到哪里。

### 执行成功不等于通知送达

分别保存任务结果与投递结果，排错时先确定是哪一层失败。一次任务可以有多个接收方，每个接收方需要自己的投递状态。09.3 的渠道库保存待投递正文。原事件重投时总线按事件号复用正文；即使原事件没有再来，也可以从 backend 运行 `uv run python -m app.channels.recover` 单次扫描，或加 `--interval 15` 持续扫描。发送成功才在本地写确认。若接收方已收而确认丢失，下一次扫描仍会重发；能否避免第二次对用户生效取决于接收方去重。08.4 的内存通知记录与 09.3 的渠道库各有自己的入口。

### 原理与调用逻辑：去重键必须包含收件范围

Notifier将内容投给明确接收者，并避免同一通知重复生成。内容相同但收件人或工作区不同是两条通知；只按文本去重会让其中一人收不到。

**带着问题实现：** 测试相同内容不同收件范围、发送失败后重试，以及已送达确认丢失。内存去重不跨重启，最终投递保证还依赖09.3渠道记录和接收端能力。

跨章节原理见[《时间调度投递与背压》](../../知识进阶/08-时间调度投递与背压.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

沿 push_policy 检查通知决策，再对照飞书通知、Gateway 通道投递和会话通知仓储，分别画出入参、投递和回执。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/automation/notify.py` 创建或修改 `send`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch08_04_notify.py -q`，确认单渠道异常不影响其他渠道；同 dedup_key 第二次跳过。

每个 sender 独立调用。只有确认已发送才登记去重键；异常记录渠道及类型，本次状态为 failed，下一渠道继续，失败渠道仍可重试。

my-agent-flow/backend/packages/harness/myagentflow/automation/notify.py

```python
"""一、文件说明
    按渠道发送，保留每个渠道的独立结果及去重记录。

二、目录结构
    packages/harness/myagentflow/automation/
    └── notify.py  ← 本文件

三、关键方法
    Notifier.send 遍历启用的 sender，仅对成功投递登记去重键。
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class Notifier:
    """按渠道发通知；同一 dedup_key 只发一次。"""
    senders: dict[str, Callable[[str], bool]] = field(default_factory=dict)
    _sent: set[str] = field(default_factory=set)

    def send(self, channel: str, text: str, dedup_key: str | None = None) -> dict[str, str]:
        """返回每个渠道的结果：sent / skipped / failed。"""
        results: dict[str, str] = {}
        key = dedup_key or text
        for name, fn in self.senders.items():
            if channel not in {"all", name}:
                continue
            if f"{name}:{key}" in self._sent:
                results[name] = "skipped"
                continue
            try:
                ok = fn(text)
                results[name] = "sent" if ok else "failed"
                if ok:
                    self._sent.add(f"{name}:{key}")
            except Exception as exc:
                logger.warning("notification failed: channel=%s kind=%s", name, type(exc).__name__)
                results[name] = "failed"      # 单渠道异常不影响别的渠道
        return results
```

在仿写 Notifier 用两个接收方提交相同通知，比较同一接收方重发与不同接收方发送。再沿 items 服务区分用户事项与任务通知。

仿写代码对照见 [`h:automation/notify.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/automation/notify.py)、[`h:items/service.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/items/service.py)、[`t:test_ch08_04_notify.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch08_04_notify.py)。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch08_04_notify.py -q
```

同一目标同一通知去重，不同主体仍可接收自己的通知；失败投递与任务成功独立记录是扩展测试。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch08_04_notify.py`

```python
"""一、文件说明
    08/04 通知：渠道隔离与 dedup。

二、覆盖
    test_dedup_and_isolation()  单渠道异常不影响其他渠道；同 dedup_key 第二次跳过。

三、运行
    uv run pytest tests/chapters/test_ch08_04_notify.py -q
"""

from __future__ import annotations


def test_dedup_and_isolation():
    """单渠道异常不影响其他渠道；同 dedup_key 第二次跳过。"""
    from myagentflow.automation.notify import Notifier

    n = Notifier({"desktop": lambda t: True, "webhook": lambda t: 1 / 0})
    first = n.send("all", "完成", dedup_key="r1")
    assert first["desktop"] == "sent" and first["webhook"] == "failed"
    second = n.send("all", "完成", dedup_key="r1")
    assert second["desktop"] == "skipped"
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch08_04_notify.py -q
```

用 [学习卡 08.4](./学习卡-08.4.md) 的单章实验对照实际回执，再运行累计测试。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch08_04_notify.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

仿写已有去重和隔离组件用例。真实渠道回执、重投与多账号路由仍需 09.3 的入口验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
