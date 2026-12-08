# 第 08.1 章　Automation 定义与执行

[章节目录](../README.md#章节) · [agent_learning · 任务定义与独立执行](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/01_deployment_architecture.md)

**知识点**　任务定义保存时间规则、输入和执行目标。调度器选择时刻，执行器记录该次运行的状态和结果。

**动手观察**　从原仓任务创建追到存储和执行器；用仿写用例区分创建任务与主动运行一次各新增了什么记录。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 01.1 章建好 `backend/packages/harness/myagentflow/plans/parser.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── automation/
    │               └── store.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch08_01_automation.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

创建一条自动化并把每次运行记入历史。

- 定义包含执行内容、开关和触发规则，运行历史记录一次具体执行。
- 立即执行、计划时段和发布工作流绑定各自需要验收。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`automation_task_create`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/automation_scheduler.py#L357) → [`h:persistence/automation_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/automation_repositories.py) → [`g:automation_runner.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/automation_runner.py)

先修知识与实验：[agent_learning · 任务定义与独立执行](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/01_deployment_architecture.md) · [篇级代码](../../08-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8%20Agent/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

原仓从 automation_task_create 读定义写入，再跟 automation_repositories 和 automation_runner。对应地，从 run 路由找手动触发与历史读取入口。

**EvoFlow 阅读顺序**

1. [`automation_task_create`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/automation_scheduler.py#L357)
2. [`h:persistence/automation_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/automation_repositories.py)
3. [`g:automation_runner.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/automation_runner.py)

### 3.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/automation/store.py` 创建或修改 `begin_run`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch08_01_automation.py -q`，确认运行结果落库；停用的自动化不再出现在 enabled()。

my-agent-flow/backend/packages/harness/myagentflow/automation/store.py

```python
    def begin_run(self, automation_id: str) -> str:
        ident = uuid.uuid4().hex[:8]
        self._conn.execute("INSERT INTO runs VALUES (?, ?, ?, ?, NULL)",
                           (ident, automation_id, "running", time.time()))
        self._conn.commit()
        return ident
```

用仿写 AutomationStore 增加任务、执行一次、读取历史、禁用后重试。记录定义与运行记录各有哪些字段。

仿写代码对照见 [`h:automation/store.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/automation/store.py)、[`t:test_ch08_01_automation.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch08_01_automation.py)。

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch08_01_automation.py -q
```

首次运行留下历史、禁用后不会新增执行结果。分别记录手动运行与定时命中应产生的事件。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch08_01_automation.py`

```python
"""一、文件说明
    08/01 自动化存储：运行记录落库与停用过滤。

二、覆盖
    test_history_and_disable()  运行结果落库；停用的自动化不再出现在 enabled()。

三、运行
    uv run pytest tests/chapters/test_ch08_01_automation.py -q
"""

from __future__ import annotations

def test_history_and_disable(tmp_path):
    """运行结果落库；停用的自动化不再出现在 enabled()。"""
    from myagentflow.automation.store import AutomationStore

    s = AutomationStore(tmp_path / "a.sqlite")
    a = s.add("日报", "0 9 * * *", "总结")
    r = s.begin_run(a); s.finish_run(r, "ok")
    assert s._conn.execute("SELECT status FROM runs WHERE id=?", (r,)).fetchone()[0] == "ok"

    s._conn.execute("UPDATE automations SET enabled=0 WHERE id=?", (a,)); s._conn.commit()
    assert s.enabled() == []
```

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch08_01_automation.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

已有定义、运行历史和禁用组件测试。与 Web、持久化调度器以及已发布工作流的联动在原仓入口学习。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
