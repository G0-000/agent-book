# 第 08.1 章　Automation 定义与执行



[章节目录](../README.md#章节) · [agent_learning · 任务定义与独立执行](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/01_deployment_architecture.md)

**知识点**　任务定义保存时间规则、输入和执行目标。调度器选择时刻，执行器记录该次运行的状态和结果。

**动手观察**　从原仓任务创建追到存储和执行器；用仿写用例区分创建任务与主动运行一次各新增了什么记录。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

创建一条自动化并把每次运行记入历史。

- 定义包含执行内容、开关和触发规则，运行历史记录一次具体执行。
- 立即执行、计划时段和发布工作流绑定各自需要验收。

## 2. 最小调用链

原仓从 automation_task_create 读定义写入，再跟 automation_repositories 和 automation_runner。对应地，从 run 路由找手动触发与历史读取入口。

**EvoFlow 阅读顺序**

1. [`automation_task_create`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/automation_scheduler.py#L357)
2. [`h:persistence/automation_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/automation_repositories.py)
3. [`g:automation_runner.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/automation_runner.py)

### 本章实现：01-Automation 定义与执行 {#implementation}

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/automation/store.py` 创建或修改 `begin_run`，将紧接着的代码写入该模块；从仓库根目录运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_ch08_01_automation.py -q`，确认运行结果落库；停用的自动化不再出现在 enabled()。


my-agent-flow/backend/packages/harness/myagentflow/automation/store.py

```python
    def begin_run(self, automation_id: str) -> str:
        ident = uuid.uuid4().hex[:8]
        self._conn.execute("INSERT INTO runs VALUES (?, ?, ?, ?, NULL)",
                           (ident, automation_id, "running", time.time()))
        self._conn.commit()
        return ident
```

## 3. 仿写与练习

用仿写 AutomationStore 增加任务、执行一次、读取历史、禁用后重试。记录定义与运行记录各有哪些字段。

仿写代码对照见 [`h:automation/store.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/automation/store.py)、[`t:test_ch08_01_automation.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch08_01_automation.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch08_01_automation.py -q
```

首次运行留下历史、禁用后不会新增执行结果。分别记录手动运行与定时命中应产生的事件。

## 5. 完整化

已有定义、运行历史和禁用组件测试。与 Web、持久化调度器以及已发布工作流的联动在原仓入口学习。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
