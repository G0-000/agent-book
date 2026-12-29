# 第 08.4 章　通知投递与任务管理

[学习卡 08.4](./学习卡-08.4.md) · [本篇章节目录](../README.md#章节)

日报已生成，桌面回调失败，本地收件箱却已写入。再次点击发送时，哪些回调会执行？本章沿一次广播走三轮，用回调的调用记录判断是否执行，用收件箱记录判断是否产生效果。

## 0. 前置与目录结构

沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project) 和 08.3 章末的 `my-agent-flow/backend`。任务已经算出正文，本章只处理显式调用 `send` 后发生的事。按顺序新建两个文件：

- `packages/harness/myagentflow/automation/notify.py` 选择发送函数并登记成功记录。
- `tests/chapters/test_ch08_04_notify.py` 用本地回调核对状态、调用与效果。

## 1. 先找到收件目标，再判断是否重投

原仓的 `push_automation_run_terminal` 从任务取 `automation_id`，加载自动化配置，检查推送开关，再把配置里的渠道、目标交给 `resolve_push_target`。找不到目标就返回；解析成功才把 `channel`、`target_id` 与正文传给 `push_markdown_result`。从这些实参可以追问“该发给谁”。[EvoFlow 终态入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/channel_result_push.py#L1123-L1153) · [组装与发送](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/channel_result_push.py#L1161-L1171)

第二工程把这条链缩成一个同步调用。调用者先把注册名绑定到固定目标的 sender，再调用 `send(channel, text, dedup_key=None)`。被选中的 sender 只收到正文。调用者若有两个工作区向同一收件箱发日报，须在业务键里区分工作区。键决定是否跳过，收件地址由 sender 决定。

### 一轮广播怎样留下记录

1. 从参数取业务键。省略或传空串时，使用正文。
2. 按注册顺序遍历。选 `all` 时逐个调用；选一个名字时，只检查那个渠道。
3. 在当前实例的集合中查字符串 `name:key`。已登记就返回 `skipped`，这次不会进入回调。
4. 首次尝试时，回调返回真值才登记并返回 `sent`。返回 `False` 或抛普通异常都会得到 `failed`，保留下一次尝试的机会。异常分支在日志里记录注册名和异常类型，继续处理后继渠道。

三轮都由调用者主动重投同一业务键。先盖住后两行，预测首个发送器从异常恢复后，两个发送器各被调用几次。

| 轮次 | 首渠道 | 次渠道 | 本轮实际进入的回调 |
|---|---|---|---|
| 一 | failed | sent | 首、次 |
| 二 | sent | skipped | 首 |
| 三 | skipped | skipped | 无 |

### 怎样构造收件范围

正文可能相同，业务事件却不同。先固定注册名 `desk` 对应收件人 lin，再把“工作区、收件人、事件号”作为有序字符串数组序列化为业务键。两个工作区各尝试两次，预计各有一次进入这个收件箱。删去范围、只传事件号，第二个工作区也会遇到第一条的成功记录。同一显式键下修改正文仍会跳过；换键、换注册名或换一个新建的 Notifier，各有独立的实验对照。

示例的注册名固定且不含冒号。JSON 数组保留了业务字段的边界；运行模块仍然用冒号拼接注册名和键。若注册名也允许任意冒号，拼出的字符串可能相同。接口只接收渠道、正文和可选业务键，无法从这些字段自行推导用户身份或工作区。

### 回调失败后，怎样知道是否已经生效

先让一个回调返回 `False`，只记调用；另一个回调先写入本地列表，再抛超时。两者本轮都返回 `failed`，一个写入零条，一个写入一条。后者重试时会写入第二条。这里能数清效果，因为测试持有收件箱；面对远端，仅有异常和本地集合时，结果仍然未知。[旧笔记 22.8「注意事项与最佳实践」](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md#L1184-L1201)

旧版教程在「核心概念」把事件、渠道和目标一起列为幂等范围；同页「Step 1」的实际示例使用实例集合。这里沿用后者，额外用合成记录器验证前者关心的业务区别。资料查阅于 2026-12-29。[旧版 08.4](../../../my-agent-flow/08-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8Agent/04-%E9%80%9A%E7%9F%A5%E6%8A%95%E9%80%92%E4%B8%8E%E4%BB%BB%E5%8A%A1%E7%AE%A1%E7%90%86.md)

## 2. 最小实现 {#implementation}

先保存实现，再保存完整测试。沿 `_sent` 的读取与写入检查：唯一的写入在回调返回真值之后。它记录本实例观察到的成功，不会触发后台重试。

`my-agent-flow/backend/packages/harness/myagentflow/automation/notify.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/automation/notify.py
"""一、文件说明
    通知投递：多渠道 + 去重 + 失败隔离。
    为什么失败要隔离：一个 webhook 挂了不该让桌面通知也发不出去。

二、目录结构
    packages/harness/myagentflow/automation/
    ├── __init__.py
    ├── heartbeat.py  心跳：状态没变就别叫模型。
    ├── notify.py  ← 本文件
    ├── scheduler.py  调度器：最小 cron + 重启补偿。
    └── store.py  自动化：规则 + 执行历史。

三、关键方法
    Notifier.send  按注册名选择回调，在当前实例保存已返回成功的组合键。
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class Notifier:
    """每个注册名对应一个发送函数；成功记录随本实例保存。"""
    senders: dict[str, Callable[[str], bool]] = field(default_factory=dict)
    _sent: set[str] = field(default_factory=set)

    def send(self, channel: str, text: str, dedup_key: str | None = None) -> dict[str, str]:
        """按注册名或 all 选择回调。输入正文与可选业务键，返回所选渠道的本轮状态。"""
        results: dict[str, str] = {}
        # 省略键或传空串时用正文。工作区、收件人和事件身份由调用方确定。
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
                # 这里只能观察回调的返回值；即使抛错，接收端也可能已经产生效果。
                if ok:
                    self._sent.add(f"{name}:{key}")
            except Exception as exc:
                logger.warning("notification failed: channel=%s kind=%s", name, type(exc).__name__)
                results[name] = "failed"      # 单渠道异常不影响别的渠道
        return results
```

## 3. 内嵌测试

在第二工程依次做四组对照。先运行旧例，再记录三轮调用顺序；只改一个键字段，检查调用列表；最后把写入列表放在异常之前，看同一个 `failed` 可以对应多少次效果。测试里的收件箱和异常正文都是合成数据。

`my-agent-flow/backend/tests/chapters/test_ch08_04_notify.py`

```python
# my-agent-flow/backend/tests/chapters/test_ch08_04_notify.py
"""一、文件说明
    在本地记录回调调用和模拟效果，核对 08.4 每轮状态与实际次数。
    tests/chapters/test_ch08_04_notify.py  ← 本文件

二、覆盖
    test_dedup_and_isolation()  单渠道异常不影响其他渠道；同 dedup_key 第二次跳过。
    test_retry_unconfirmed()          首个回调抛错，三轮只补未确认方。
    test_key_and_instance_scope()     正文默认键、显式键、渠道名和实例的作用范围。
    test_caller_scopes()              固定收件箱与调用方按范围生成的业务键。
    test_failure_and_local_effect()   返回 False 与产生效果后抛错的差别。

三、运行
    从 my-agent-flow/backend 执行：
    uv run pytest tests/chapters/test_ch08_04_notify.py -q
"""

from __future__ import annotations

import json
from unittest.mock import Mock, call

from myagentflow.automation.notify import Notifier


def test_dedup_and_isolation():
    """单渠道异常不影响其他渠道；同 dedup_key 第二次跳过。"""
    from myagentflow.automation.notify import Notifier

    n = Notifier({"desktop": lambda t: True, "webhook": lambda t: 1 / 0})
    first = n.send("all", "完成", dedup_key="r1")
    assert first["desktop"] == "sent" and first["webhook"] == "failed"
    second = n.send("all", "完成", dedup_key="r1")
    assert second["desktop"] == "skipped"


def test_retry_unconfirmed(caplog):
    """同键广播三轮，先抛错再恢复。核对逐轮结果、实际调用顺序和异常日志。"""
    calls = Mock()
    calls.first.side_effect = [RuntimeError("synthetic-private"), True]
    calls.second.return_value = True
    notifier = Notifier({"first": calls.first, "second": calls.second})

    assert notifier.send("all", "日报", "run-7") == {"first": "failed", "second": "sent"}
    assert calls.mock_calls == [call.first("日报"), call.second("日报")]
    assert notifier.send("all", "日报", "run-7") == {"first": "sent", "second": "skipped"}
    assert notifier.send("all", "日报", "run-7") == {"first": "skipped", "second": "skipped"}
    assert calls.mock_calls == [call.first("日报"), call.second("日报"), call.first("日报")]
    assert "channel=first kind=RuntimeError" in caplog.text
    assert "synthetic-private" not in caplog.text


def test_key_and_instance_scope():
    """固定两个本地回调，依次更换正文、键、注册名与实例，检查究竟调用了谁。"""
    inbox = Mock(return_value=True)
    other = Mock(return_value=True)
    senders = {"inbox": inbox, "other": other}
    notifier = Notifier(senders)
    assert notifier.send("inbox", "原文") == {"inbox": "sent"}
    assert notifier.send("inbox", "原文", "") == {"inbox": "skipped"}
    assert notifier.send("inbox", "改文") == {"inbox": "sent"}

    assert notifier.send("inbox", "原文", "run-7") == {"inbox": "sent"}
    assert notifier.send("inbox", "改文", "run-7") == {"inbox": "skipped"}
    assert notifier.send("inbox", "原文", "run-8") == {"inbox": "sent"}
    assert notifier.send("other", "原文", "run-7") == {"other": "sent"}
    assert Notifier(senders).send("inbox", "原文", "run-7") == {"inbox": "sent"}
    assert inbox.call_args_list == [call("原文"), call("改文"), call("原文"), call("原文"), call("原文")]
    other.assert_called_once_with("原文")


def test_caller_scopes():
    """两个工作区各发一份日报给固定收件箱。比较完整业务键与只用事件号的结果。"""
    inbox = Mock(return_value=True)  # 这个回调始终投给同一位模拟收件人 lin。
    notifier = Notifier({"desk": inbox})
    for workspace in ("north", "south"):
        key = json.dumps([workspace, "lin", "run-7"], separators=(",", ":"))
        assert notifier.send("desk", "日报", key) == {"desk": "sent"}
        assert notifier.send("desk", "日报", key) == {"desk": "skipped"}
    assert inbox.call_args_list == [call("日报"), call("日报")]

    # 同样两次业务投递只传事件号：第二个工作区的回调不会执行。
    narrow = Mock(return_value=True)
    missing_scope = Notifier({"desk": narrow})
    assert missing_scope.send("desk", "日报", "run-7") == {"desk": "sent"}
    assert missing_scope.send("desk", "日报", "run-7") == {"desk": "skipped"}
    narrow.assert_called_once_with("日报")


def test_failure_and_local_effect():
    """同一正文遇到明确拒绝和回执中断。对照调用、模拟落件和第三轮跳过。"""
    effects = []

    def deliver(text):
        """先把正文放入本地收件箱，首次在返回前抛错，第二次正常返回。"""
        effects.append(text)
        if len(effects) == 1:
            raise TimeoutError("synthetic timeout")
        return True

    declined = Mock(return_value=False)  # 固定拒绝，只记录调用，不写入收件箱。
    notifier = Notifier({"box": deliver, "declined": declined})
    assert notifier.send("declined", "日报", "r") == {"declined": "failed"}
    assert effects == []  # 此轮没有选择 box。
    assert notifier.send("box", "日报", "r") == {"box": "failed"}
    assert effects == ["日报"]
    assert notifier.send("all", "日报", "r") == {"box": "sent", "declined": "failed"}
    assert effects == ["日报", "日报"]
    assert notifier.send("box", "日报", "r") == {"box": "skipped"}
    assert effects == ["日报", "日报"]
    assert declined.call_args_list == [call("日报"), call("日报")]
```

## 4. 验收与排错

从 `my-agent-flow/backend` 运行本章完整用例：

```bash
uv run pytest tests/chapters/test_ch08_04_notify.py -q
```

预期 5 项通过。第一轮看不到次渠道时，先查异常处理是否提前返回。第二轮首渠道缺失时，查失败路径是否误写成功键。状态正确却多了一条日报时，查看写入和抛错的先后顺序。用[学习卡](./学习卡-08.4.md)的选例单独核对这个边界，再运行阶段累计回归。

## 5. 下一层需要哪些证据

- [08.5 有界投递队列](../05-%E6%9C%89%E7%95%8C%E6%8A%95%E9%80%92%E9%98%9F%E5%88%97%E4%B8%8E%E5%8F%97%E6%8E%A7%E9%80%80%E9%81%BF/README.md) 把尝试和下次到期时间写入 SQLite，能把结果不明的项目留下来。它有独立入口。
- [08.6 人工对账](../06-%E6%8A%95%E9%80%92%E9%98%9F%E5%88%97%E4%BA%BA%E5%B7%A5%E5%AF%B9%E8%B4%A6/README.md) 要求核对范围、尝试与外部证据，再写决议和审计。08.4 的异常本身无法提供这份证据。
- [09.3 渠道适配器与消息总线](../../09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86/03-%E6%B8%A0%E9%81%93%E9%80%82%E9%85%8D%E5%99%A8%E4%B8%8E%E6%B6%88%E6%81%AF%E6%80%BB%E7%BA%BF/README.md) 保存待发正文。重投原事件可复用正文；单次主动扫描也可恢复待发。远端已收、本地确认丢失时，重发仍可能产生重复效果。

本章所有结果都来自串行本地回调。真实渠道送达、跨进程恢复与接收端去重需要各自的回执和验收记录。
