# 第 07.4 章　子代理、隔离与结果汇总

[学习卡 07.4](%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.4.md)

[章节目录](../README.md#章节) · [agent_learning · 子代理输入与隔离](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/04_supervisor_vs_decentralized.md)

**知识点**　委派者可以只把子任务需要的输入和工具交给子代理，汇总者把结果映射回原任务。

**动手观察**　以 07 篇 research、draft 两步模拟职责边界，记录 draft 收到的依赖结果；再在原仓核对子代理工具范围与运行预算。

[本篇导航](../README.md)

## 从父任务到子协程

原仓 SubagentExecutor._aexecute 通过 _build_initial_state 组装任务消息，并在已配置时转交 sandbox 和 thread_data。旧笔记《Supervisor 模式》的中心协调者负责分配和汇总；在本地先让协调者显式挑选字段和工具，再直接 await 子工作。取消在等待点进入子协程，finally 收尾后向上传播。绑定到 tools 的函数本身也必须是可信实现。 [Supervisor 的职责](../../../agent-learning/chapter_18_multi_agent/04_supervisor_vs_decentralized.md) [Python 3.12 任务取消](https://docs.python.org/3.12/library/asyncio-task.html#task-cancellation) · [EvoFlow 子任务初始状态](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/subagents/executor.py#L507)

## 0. 前置与目录结构

**前置**：沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)和此后已完成的章节，在同一 my-agent-flow/backend 中按下方顺序创建或修改文件。

**本章要观察的结果**　字段和工具各有独立白名单；缺字段时工作未开始；已开始的子工作先清理，再向父任务传播取消。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/subagents/` 中的 `registry.py`、`summarize.py`、`delegation.py`。
- `tests/chapters/` 中的 `test_ch07_4_entry.py`、`test_scoped_delegation.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

追踪父任务如何选择子代理、约束其上下文并接收结果。

- 注册表描述能力。
- 委派输入要约束职责、文件范围和时间；汇总保留成功或失败和证据。
- 运行隔离取决于实际执行器与权限装配。

### 原理与调用逻辑：隔离包括数据、工具和资源

SubagentSpec 描述名字、标签和执行函数，SubagentRegistry管理角色，summarize只归纳实际返回结果。角色名本身不形成系统边界，需要控制可见上下文、工具以及输出文件范围。

**带着问题实现：** 给子任务一个仅父任务可读的资源，确认不会因委派自动获得权限。父任务取消后检查子任务收尾，汇总时标出失败及缺证据，不把所有回复拼接成成功。

跨章节原理见[《规划协作与副作用控制》](../../知识进阶/07-规划协作与副作用控制.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

从 get_subagent_config 读类型解析，再看 executor 的执行分支、runtime_guard 与 detached_poll_scheduler 的后台处理。

### 2.1 本章实现步骤

在 `my-agent-flow/backend/packages/harness/myagentflow/subagents/registry.py` 创建或修改 `pick`，按紧接着的代码块完成实现；运行下方“验收”中的离线断言，确认标签 read 命中 reader；unknown 没有匹配，不应默认挑第一个。

my-agent-flow/backend/packages/harness/myagentflow/subagents/registry.py

```python
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class SubagentSpec:
    name: str
    description: str
    tags: tuple[str, ...]
    run: Callable[[], str]

class SubagentRegistry:
    def __init__(self) -> None:
        self._agents: dict[str, SubagentSpec] = {}

    def register(self, spec: SubagentSpec) -> None:
        if spec.name in self._agents:
            raise ValueError(f"子代理重名：{spec.name}")
        self._agents[spec.name] = spec

    def pick(self, wanted_tags: list[str]) -> SubagentSpec | None:
        """标签命中越多越优先；同分取注册更早的（稳定）。"""
        scored = [
            (len(set(wanted_tags) & set(s.tags)), i, s)
            for i, s in enumerate(self._agents.values())
        ]
        best = max(scored, key=lambda x: (x[0], -x[1]), default=None)
        if best is None or best[0] == 0:
            return None
        return best[2]
```

用仿写的 SubagentRegistry 取一个规格，再用 summarize 把成功结果和失败结果各整理一次。对照原仓的实际执行入口，列出父任务到子任务的参数以及终态回传数据。

仿写代码对照见 [`h:subagents/registry.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/subagents/registry.py)、[`h:subagents/adapter.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/subagents/adapter.py)、[`h:subagents/summarize.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/subagents/summarize.py)。

### 按顺序保存本章文件

摘要保留子任务名、结果和证据。将其与本章 registry 放在同一子包；外部消息适配器在下一章创建。

`my-agent-flow/backend/packages/harness/myagentflow/subagents/summarize.py`

```python
"""子代理结果汇总：只回填「结论 + 证据 + 失败原因」。"""
from __future__ import annotations

LIMIT = 600


def summarize(name: str, result: str, ok: bool = True, evidence: list[str] | None = None) -> str:
    """生成统一的子代理结果摘要，超长截断。"""
    head = f"[子代理 {name}] {'完成' if ok else '失败'}"
    body = result.strip()
    if len(body) > LIMIT:
        body = body[:LIMIT] + "…（已截断）"
    lines = [head, body]
    if evidence:
        lines.append("证据：" + "；".join(evidence[:5]))
    return "\n".join(lines)
```

### 按顺序保存本章文件

把下面的断言保存在测试目录，后续章节运行累计测试时也会复验本章入口。§3 保留可直接执行的交互示范。

`my-agent-flow/backend/tests/chapters/test_ch07_4_entry.py`

```python
def test_chapter_entry_point():
    from myagentflow.subagents.registry import SubagentRegistry, SubagentSpec
    from myagentflow.subagents.summarize import summarize

    registry = SubagentRegistry()
    registry.register(SubagentSpec("reader", "读资料", ("read",), lambda: "已核对"))
    agent = registry.pick(["read"])
    assert agent is not None
    assert "已核对" in summarize(agent.name, agent.run(), evidence=["notes.md"])
    assert registry.pick(["unknown"]) is None
```

### 验证字段裁剪与父任务取消

用下面的协程入口接收一个受信任的工作函数。先在调用前构造两张新字典，再用等待点观察父任务取消。先保存实现，再保存其测试。

新建 `my-agent-flow/backend/packages/harness/myagentflow/subagents/delegation.py`

```python
"""为受信任的本地协程装配一次调用所需的字段和工具。"""
from collections.abc import Awaitable, Callable, Mapping, Sequence

Tool = Callable[[str], str]
Worker = Callable[[Mapping[str, str], Mapping[str, Tool]], Awaitable[str]]


async def delegate(worker: Worker, context: Mapping[str, str], available: Mapping[str, Tool],
                   *, fields: Sequence[str], tools: Sequence[str]) -> str:
    """父任务选择输入；缺少任一必需项时，在工作开始前报出其名称。"""
    # 新字典只包含显式选中的项。值是字符串，子工作修改字典不会污染父上下文。
    child_context = {key: context[key] for key in fields}
    child_tools = {name: available[name] for name in tools}
    # 直接等待使子工作与父协程共享取消路径，子工作的 finally 可在异常上抛前收尾。
    return await worker(child_context, child_tools)
```

新建 `my-agent-flow/backend/tests/chapters/test_scoped_delegation.py`

```python
"""通过父协程真实等待和取消子工作，观察收尾发生在返回之前。"""
import asyncio

import pytest


def test_selected_inputs_and_tool_result():
    from myagentflow.subagents.delegation import delegate

    async def reader(fields, tools):
        assert dict(fields) == {"title": "周报"}
        assert "publish" not in tools
        return tools["read"](fields["title"])

    result = asyncio.run(delegate(reader, {"title": "周报", "private": "备注"},
                                  {"read": str.upper, "publish": str}, fields=("title",),
                                  tools=("read",)))
    assert result == "周报"


def test_parent_cancel_waits_for_cleanup():
    from myagentflow.subagents.delegation import delegate

    async def exercise():
        started, cleaned = asyncio.Event(), asyncio.Event()

        async def worker(fields, tools):
            try:
                started.set()
                await asyncio.Future()
            finally:
                cleaned.set()

        parent = asyncio.create_task(delegate(worker, {}, {}, fields=(), tools=()))
        await asyncio.wait_for(started.wait(), 2)
        parent.cancel()
        with pytest.raises(asyncio.CancelledError):
            await parent
        assert cleaned.is_set()

    asyncio.run(exercise())


def test_unknown_field_stops_before_dispatch():
    from myagentflow.subagents.delegation import delegate

    async def unexpected(*args):
        pytest.fail("缺少必需字段时不应调用子工作")

    with pytest.raises(KeyError, match="title"):
        asyncio.run(delegate(unexpected, {}, {}, fields=("title",), tools=()))
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 本节命令：3. 内嵌测试。
uv run python - <<'PYTHON'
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

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch07_4_entry.py tests/chapters/test_scoped_delegation.py -q
```

用 [学习卡 07.4](./学习卡-07.4.md) 的单章实验对照实际回执，再运行累计测试。

## 5. 完整化与边界

仿写仓有独立的注册、适配与摘要函数。本章 delegate 为受信任协程裁剪输入和工具，父取消时等待子工作收尾。它与父任务共用解释器和操作系统身份；对文件、CPU 和内存的限制仍取决于宿主。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
