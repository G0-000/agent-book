# 第 07.4 章　子代理、隔离与结果汇总



[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · 子代理输入与隔离](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/04_supervisor_vs_decentralized.md)

**知识点**　委派者可以只把子任务需要的输入和工具交给子代理，汇总者把结果映射回原任务。

**动手观察**　以 07 篇 research、draft 两步模拟职责边界，记录 draft 收到的依赖结果；再在原仓核对子代理工具范围与运行预算。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

追踪父任务如何选择子代理、约束其上下文并接收结果。

- 注册表描述能力。
- 委派输入要约束职责、文件范围和时间；汇总保留成功或失败和证据。
- 运行隔离取决于实际执行器与权限装配。

## 2. 最小调用链

从 get_subagent_config 读类型解析，再看 executor 的执行分支、runtime_guard 与 detached_poll_scheduler 的后台处理。

**EvoFlow 阅读顺序**

1. [`get_subagent_config`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/subagents/registry.py#L106)
2. [`h:subagents/executor.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/subagents/executor.py)
3. [`h:subagents/runtime_guard.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/subagents/runtime_guard.py)
4. [`h:subagents/detached_poll_scheduler.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/subagents/detached_poll_scheduler.py)

## 动手复刻

1. 打开 `my-agent-flow/backend/packages/harness/myagentflow/subagents/registry.py`，找到 `pick`；保留文件其余内容，按本章对应代码小节实现函数。
2. 依照「3. 代码创建」中的文件顺序完成其余相关改动。
3. 在 `my-agent-flow/backend` 目录执行「4. 测试」中的命令，核对：标签 read 命中 reader；unknown 没有匹配，不应默认挑第一个。
## 3. 仿写与练习

用仿写的 SubagentRegistry 取一个规格，再用 summarize 把成功结果和失败结果各整理一次。对照原仓的实际执行入口，列出父任务到子任务的参数以及终态回传数据。

仿写代码对照见 [`h:subagents/registry.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/subagents/registry.py)、[`h:subagents/adapter.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/subagents/adapter.py)、[`h:subagents/summarize.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/subagents/summarize.py)。

## 4. 测试

工作目录：现有仿写项目 `my-agent-flow/backend`。

执行目录：`my-agent-flow/backend`

```bash
uv --directory "my-agent-flow/backend" run python - <<'PYTHON'
from myagentflow.subagents.registry import SubagentRegistry, SubagentSpec
from myagentflow.subagents.summarize import summarize

registry = SubagentRegistry()
registry.register(SubagentSpec("reader", "读资料", ("read",), lambda: "已核对"))
agent = registry.pick(["read"])
assert agent is not None
assert "已核对" in summarize(agent.name, agent.run(), evidence=["notes.md"])
assert registry.pick(["unknown"]) is None
PYTHON
```

断言通过后，分别确认标签命中、无匹配与带证据摘要三个行为。此处调用本地函数，进程隔离在原仓执行器验收。

## 5. 完整化

仿写仓有独立的注册、适配与摘要函数。这里没有独立的子代理调度集成用例，运行与隔离的验收以原仓入口为准。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
