# 第 08.2 章　调度器与重启补偿



[章节目录](../README.md#章节) · [agent_learning · 时段认领与补偿](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md)

**知识点**　时区转换决定两次输入是否同一时刻，唯一键负责认领。重启漏跑后的补偿还需要保留未完成或过期状态。

**动手观察**　运行 08 篇，再用日本时间和 UTC 表示同一分钟验证只认领一次；比较原仓 slot claim 与补偿策略走的入口。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

用明确的时区计算计划时段，并理解重复认领与重启补偿策略。

- Cron 产生候选时刻，时区影响夏令时和跨日。
- 时段认领负责防止两个工作者同跑。
- 错过时段能否补跑属于独立的策略。

## 2. 最小调用链

读 Gateway 的 schedule preview，沿 automation_runner 到存储与时段认领用例，分别记录计算、认领和执行在哪发生。

**EvoFlow 阅读顺序**

1. [`automation_schedule_preview`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/automation_scheduler.py#L196)
2. [`g:automation_runner.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/automation_runner.py)
3. [`h:persistence/automation_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/automation_repositories.py)
4. [`t:test_automation_scheduler_slot_claim.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/tests/test_automation_scheduler_slot_claim.py)

### 本章实现：02-调度器与重启补偿 {#implementation}

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/automation/scheduler.py` 创建或修改 `catch_up`，将紧接着的代码写入该模块；从仓库根目录运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_ch08_02_scheduler.py -q`，确认通配 cron 命中；*/5 补跑次数不超过 limit。


my-agent-flow/backend/packages/harness/myagentflow/automation/scheduler.py

```python
    def catch_up(self, automation_id: str, cron: str, now: float | None = None,
                 limit: int = 3) -> int:
        """重启后补跑：从 last_run 到 now 之间命中的分钟数（最多 limit 次）。"""
        now = now or time.time()
        last = self.last_run.get(automation_id, now - 3600)
        count = 0
        ts = last - (last % 60) + 60
        while ts <= now and count < limit:
            if matches(cron, ts):
                count += 1
            ts += 60
        return count
```

## 3. 仿写与练习

先用固定时间跑仿写 cron 测试，再设计两名工作者认同一时段与进程停机跨过时段的用例。画出何时保留原执行键、何时允许重新执行。

仿写代码对照见 [`h:automation/scheduler.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/automation/scheduler.py)、[`t:test_ch08_02_scheduler.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch08_02_scheduler.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch08_02_scheduler.py -q
```

仿写的基础 cron 匹配可通过组件测试。补偿验收需要固定时钟、跨日或夏令时例子和单时段单次执行证据。

## 5. 完整化

仿写当前有轻量匹配和调度组件。原仓时段认领、进程重启与跨时区政策应沿真实调度入口分别验证。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
