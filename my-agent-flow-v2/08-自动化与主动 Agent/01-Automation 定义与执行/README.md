# 第 08.1 章　Automation 定义与执行

[学习卡 08.1](%E5%AD%A6%E4%B9%A0%E5%8D%A1-08.1.md)

[章节目录](../README.md#章节) · [agent_learning · 任务定义与独立执行](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/01_deployment_architecture.md)

**知识点**　定义回答“何时做什么”，运行记录回答“这一次进展到哪里”。本章手动登记开始和结束，下一章再判断何时到期。

**动手观察**　从原仓任务创建追到存储和执行器；用仿写用例区分创建任务与主动运行一次各新增了什么记录。

[本篇导航](../README.md)

## 从规则到单次运行

一条“每天检查库存”的规则可以对应很多条运行记录。先存规则，再为本次执行登记开始与结束。停用规则影响今后选中的任务；复盘昨天的运行需要昨天的状态，不能用今天的 enabled 值倒推。

## 0. 前置与目录结构

**前置**：沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)和此后已完成的章节，在同一 my-agent-flow/backend 中按下方顺序创建或修改文件。

**本章要观察的结果**　运行记录写入 ok，停用后 enabled 返回空列表，执行和停用是两次操作。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/automation/` 中的 `store.py`。
- `tests/chapters/` 中的 `test_ch08_01_automation.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

创建一条自动化并把每次运行记入历史。

- 定义包含执行内容、开关和触发规则，运行历史记录一次具体执行。
- 立即执行、计划时段和发布工作流绑定各自需要验收。

### 原理与调用逻辑：定义和运行实例分离

`AutomationStore.add` 把名称、cron、提示词和开关存入 `automations`。`begin_run` 在 `runs` 另开一行，保存运行 ID、任务 ID、状态和起止时间，结束时间先留空。`finish_run` 只更新状态和结束时间。这里没有保存计划分钟、定义版本、输入快照或业务输出。

**先预测**　停用后，遍历 `enabled()` 和显式调用 `begin_run(id)` 各会多几行？如果后来改写提示词，单凭这张历史表还能还原昨天的输入吗？[08.7](../07-时隙与持久运行交接/README.md) 在独立的求和实验里保存配置版本和整数快照。

跨章节原理见[《时间调度投递与背压》](../../知识进阶/08-时间调度投递与背压.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

在 EvoFlow 中分别读[创建任务](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/automation_scheduler.py#L357)、[手动运行](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/automation_scheduler.py#L598)和[查询历史](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/automation_scheduler.py#L330)。再看[运行记录入库](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/automation_repositories.py#L445)时怎样保存输出与错误。下面只练习登记，测试中的 `ok` 由调用者传入。

### 2.1 本章实现步骤

先在已有的 `myagentflow` 下创建 `automation/` 目录，保存下方完整模块。再保存 §3.1 的测试文件，最后回到 §3 运行命令。

my-agent-flow/backend/packages/harness/myagentflow/automation/store.py

```python
"""自动化：规则 + 执行历史。"""
from __future__ import annotations

import sqlite3
import time
import uuid
from pathlib import Path

# 自动化任务与每次运行记录：automations 存「什么时候跑什么」，runs 存「跑了几次、成没成」。
# 用 CREATE TABLE IF NOT EXISTS，进程重启时直接复用已有库，不需要迁移脚本。
_SCHEMA = """
CREATE TABLE IF NOT EXISTS automations (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, cron TEXT NOT NULL,
    prompt TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, automation_id TEXT NOT NULL,
    status TEXT NOT NULL, started_at REAL NOT NULL, finished_at REAL
);
"""


class AutomationStore:
    """自动化定义与运行记录的 SQLite 存储。"""
    def __init__(self, db_path: str | Path):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.executescript(_SCHEMA)

    def add(self, name: str, cron: str, prompt: str) -> str:
        ident = uuid.uuid4().hex[:8]
        self._conn.execute("INSERT INTO automations (id, name, cron, prompt) VALUES (?, ?, ?, ?)",
                           (ident, name, cron, prompt))
        self._conn.commit()
        return ident

    def enabled(self) -> list[dict]:
        rows = self._conn.execute("SELECT id, name, cron, prompt FROM automations WHERE enabled=1").fetchall()
        return [{"id": r[0], "name": r[1], "cron": r[2], "prompt": r[3]} for r in rows]

    def begin_run(self, automation_id: str) -> str:
        ident = uuid.uuid4().hex[:8]
        self._conn.execute("INSERT INTO runs VALUES (?, ?, ?, ?, NULL)",
                           (ident, automation_id, "running", time.time()))
        self._conn.commit()
        return ident

    def finish_run(self, run_id: str, status: str) -> None:
        self._conn.execute("UPDATE runs SET status=?, finished_at=? WHERE id=?",
                           (status, time.time(), run_id))
        self._conn.commit()
```

沿测试读两次登记。第一次的 `ok` 在停用后保留，第二次显式登记得到另一个运行 ID，状态为 `running`。

**旧版资料**　`ed842e66` 的测试止于停用后的空列表。复建请用本页完整代码，保留 §3.1 的历史回读和第二次登记断言。历史仿写对照见 [`h:automation/store.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/automation/store.py)、[`t:test_ch08_01_automation.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch08_01_automation.py)。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch08_01_automation.py -q
```

首次运行留下历史、停用后遍历 enabled() 得不到候选，旧记录仍为 ok。显式 begin_run(id) 直接新增 running 记录；它只登记开始，不检查启用位或调用任务。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch08_01_automation.py`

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

    # 候选为空：按候选遍历的调度入口不会登记新运行。逐行核对旧历史。
    for candidate in s.enabled():
        s.begin_run(candidate["id"])
    query = "SELECT id, status FROM runs WHERE automation_id=?"
    assert s._conn.execute(query, (a,)).fetchall() == [(r, "ok")]

    # 显式调用以任务 ID 为输入，不读取 enabled；登记的是另一个运行实例。
    manual = s.begin_run(a)
    assert manual != r
    assert dict(s._conn.execute(query, (a,))) == {r: "ok", manual: "running"}
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch08_01_automation.py -q
```

用 [学习卡 08.1](./学习卡-08.1.md) 的单章实验对照实际回执，再运行累计测试。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch08_01_automation.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

已有定义、运行历史和禁用组件测试。与 Web、持久化调度器以及已发布工作流的联动在原仓入口学习。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
