# 第 08.3 章　Heartbeat 与主动任务



[章节目录](../README.md#章节) · [agent_learning · Heartbeat 与主动决策](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/04_working_memory.md)

**知识点**　心跳是给系统一次检查当前状况的机会。当前任务、状态和节流策略决定这次检查是否产生动作。

**动手观察**　用固定时间运行仿写心跳测试，记录有待办与无待办时的结果，再到原仓引擎查每次 tick 的判断顺序。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

沿值班时间、停用状态和条件变化追踪主动任务。

- Heartbeat 是主动检查机会，去重指纹反映条件有没有变化。
- 智能体员工还带有岗位、值班、职责、指派和交工审核。

## 2. 最小调用链

从 ProactiveEngine 读周期入口，再看 schedule、runner 和 employee_automation。记下普通配置执行与员工值班自动化的入口区别。

**EvoFlow 阅读顺序**

1. [`ProactiveEngine`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/engine.py#L141)
2. [`h:proactive/schedule.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/schedule.py)
3. [`h:proactive/runner.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/runner.py)
4. [`h:proactive/employee_automation.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/proactive/employee_automation.py)

### 本章实现：03-Heartbeat 与主动任务 {#implementation}

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/automation/heartbeat.py` 创建或修改 `should_run`，将紧接着的代码写入该模块；从仓库根目录运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_ch08_03_heartbeat.py -q`，确认状态没变不重复跑，总次数不超过每小时上限。


my-agent-flow/backend/packages/harness/myagentflow/automation/heartbeat.py

```python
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

## 3. 仿写与练习

用仿写 Heartbeat 对同一数据运行两次，再改变一个字段比较指纹。对照原仓列出员工离线、超预算或需要审批时停止在哪一层。

仿写代码对照见 [`h:automation/heartbeat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/automation/heartbeat.py)、[`t:test_ch08_03_heartbeat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch08_03_heartbeat.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch08_03_heartbeat.py -q
```

固定输入重复检查不触发重复结果；改变输入应能观察到变化路径。产品验收另外检查未到岗、禁用和交工审核。

## 5. 完整化

仿写覆盖主动检查和指纹演练。岗位配置、组织派发和真实工作交付由原仓员工能力说明。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。

## 跨章关联：部门工作会话代际 {#audit-sticky-generation-related}

部门群消息可能唤醒员工任务；会话代际的阈值和忙闲条件见[07.5 部门工作会话代际](../../07-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A%20Agent/05-%E5%A4%9A%20Agent%20%E9%80%9A%E4%BF%A1%E4%B8%8E%20A2A/README.md#audit-sticky-generation)。本节只建立概念关联，不表示本章实现了部门会话轮转。
