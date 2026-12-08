# 第 08.4 章　通知投递与任务管理

[章节目录](../README.md#章节) · [agent_learning · 通知投递和收件范围](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/04_message_passing.md)

**知识点**　运行完成与消息投递是两次状态变化。投递记录应让失败可追踪，并给重投时使用的关联键。

**动手观察**　把本篇的已认领、已完成和已通知分别画成事件，用通知测试找出抑制重复或跳过投递的断言。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 04.4 章建好 `backend/packages/harness/myagentflow/subagents/registry.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── automation/
    │               └── notify.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch08_04_notify.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

让通知带回原始任务结果，并验证目标隔离和重复投递控制。

- 任务状态与投递状态独立。
- 投递键需要带接收方作用域，渠道回执用于确认发送结果，重试要关注同一通知落到哪里。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:proactive/push_policy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/push_policy.py) → [`h:proactive/feishu_notify.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/feishu_notify.py) → [`g:channel_result_push.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/channel_result_push.py) → [`h:persistence/session_notification_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/session_notification_repositories.py)

先修知识与实验：[agent_learning · 通知投递和收件范围](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/04_message_passing.md) · [篇级代码](../../08-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8%20Agent/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

沿 push_policy 检查通知决策，再对照飞书通知、Gateway 通道投递和会话通知仓储，分别画出入参、投递和回执。

**EvoFlow 阅读顺序**

1. [`h:proactive/push_policy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/push_policy.py)
2. [`h:proactive/feishu_notify.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/feishu_notify.py)
3. [`g:channel_result_push.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/channel_result_push.py)
4. [`h:persistence/session_notification_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/session_notification_repositories.py)

### 3.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/automation/notify.py` 创建或修改 `send`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch08_04_notify.py -q`，确认单渠道异常不影响其他渠道；同 dedup_key 第二次跳过。

my-agent-flow/backend/packages/harness/myagentflow/automation/notify.py

```python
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
            except Exception:
                results[name] = "failed"      # 单渠道异常不影响别的渠道
        return results
```

在仿写 Notifier 用两个接收方提交相同通知，比较同一接收方重发与不同接收方发送。再沿 items 服务区分用户事项与任务通知。

仿写代码对照见 [`h:automation/notify.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/automation/notify.py)、[`h:items/service.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/items/service.py)、[`t:test_ch08_04_notify.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch08_04_notify.py)。

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch08_04_notify.py -q
```

同一目标同一通知去重，不同主体仍可接收自己的通知；失败投递与任务成功独立记录是扩展测试。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch08_04_notify.py`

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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch08_04_notify.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

仿写已有去重和隔离组件用例。真实渠道回执、重投与多账号路由仍需 09.3 的入口验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
