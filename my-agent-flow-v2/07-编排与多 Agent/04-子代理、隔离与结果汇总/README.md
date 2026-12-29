# 第 07.4 章　子代理、隔离与结果汇总

[学习卡 07.4](%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.4.md)

[章节目录](../README.md#章节) · [agent_learning · 子代理输入与隔离](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/04_supervisor_vs_decentralized.md)

**知识点**　委派者可以只把子任务需要的输入和工具交给子代理，汇总者把结果映射回原任务。

**动手观察**　以 07 篇 research、draft 两步模拟职责边界，记录 draft 收到的依赖结果；再在原仓核对子代理工具范围与运行预算。

[本篇导航](../README.md)

## 从父任务到子协程

原仓 SubagentExecutor._aexecute 通过 _build_initial_state 组装任务消息，并在已配置时转交 sandbox 和 thread_data。旧笔记《Supervisor 模式》的中心协调者负责分配和汇总；在本地先让协调者显式挑选字段和工具，再直接 await 子工作。本章先看工作函数在等待点收到取消并向上传播，再观察它返回值或清理抛错时调用者会收到什么。绑定到 tools 的函数本身也必须是可信实现。 [Supervisor 的职责](../../../agent-learning/chapter_18_multi_agent/04_supervisor_vs_decentralized.md) [Python 3.12 任务取消](https://docs.python.org/3.12/library/asyncio-task.html#task-cancellation) · [EvoFlow 子任务初始状态](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/subagents/executor.py#L507)

## 0. 前置与目录结构

**前置**：沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)和此后已完成的章节，在同一 my-agent-flow/backend 中按下方顺序创建或修改文件。

**本章要观察的结果**　字段和工具各有独立白名单；缺字段时工作未开始；分别从取消请求、任务终态和本地文件判断已开始的子工作走到了哪一步。

**从 07.3 接续的文件**　以下以第二工程为根。先建立角色选择、摘要和受限委派，再沿用这些文件做取消练习。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/subagents/
│   ├── registry.py                 本章前段新建，按标签选角色
│   ├── summarize.py                本章前段新建，汇总结果与证据
│   └── delegation.py               本章前段新建，清理练习沿用其直接 await 入口
└── tests/chapters/
    ├── test_ch07_4_entry.py        本章前段新建，保留选择与摘要断言
    ├── test_scoped_delegation.py   本章前段新建，保留输入裁剪和同步清理对照
    └── test_delegation_cleanup.py  本次练习新增，比较三种异步清理出口
```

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

### 一次取消，分三次观察 {#delegation-cleanup}

先读上一个测试的 `test_parent_cancel_waits_for_cleanup`。那里的 `finally` 只设置一个标志，调用者读到它时，任务已经结束。假如关闭资源本身需要等待，该在哪个时刻宣布清理完成？

1. **确定谁在运行。** `create_task(delegate(...))` 只为外层协程创建一个 Task。`delegate` 裁剪参数后直接 `return await worker(...)`，工作函数在同一个 Task 中执行。测试用 `asyncio.current_task()` 核对对象身份。`started` 表示 worker 已运行到第一个等待点，此时由观察者请求一次取消。
2. **停在清理中途。** `cancel()` 返回 `True` 表示请求已受理。事件循环让挂起的工作在等待处收到 `CancelledError`，控制流进入 `finally`。先向文件追加 `entered` 并关闭，再发出同名事件，等观察者设置 `release`。此时观察者重开文件只能读到一行，`done()` 和 `cancelled()` 都是 `False`。事件确定先后顺序，三秒上限只用于发现卡住的测试。
3. **放行后分别读取。** 观察者等待同一 Task，记录返回值或抛出的异常，再重开文件。正常清理会写 `finished`。若工作函数在 `except` 中准备返回，仍需先跑完 `finally`。若清理本身抛错，本次写入停在 `entered`，调用者能沿新异常的 `__context__` 找到最初的取消对象。

| 工作函数如何处理 | 调用者 `await task` | 结束时 `cancelled()` | 文件中的行 |
|---|---|---|---|
| 清理完成后继续传播 | 抛出 `CancelledError` | `True` | entered、finished |
| 捕获取消，准备返回 | 返回 `local-result` | `False` | entered、finished |
| 传播途中清理抛错 | 抛出 `CleanupError` | `False` | entered |

三行的 `done()` 最终都为真。第二行专用于说明吞掉取消的可见代价。常规清理应让原取消继续传播。`cancelled()` 回答任务怎样结束，不能用来判断请求计数归零。此练习无需调用 `uncancel()`。[Python 3.12 的 Task.cancel](https://docs.python.org/3.12/library/asyncio-task.html#asyncio.Task.cancel)

**和原仓的对应关系。** EvoFlow 按父会话找到后台子任务并登记取消，子执行器在流事件的检查点读取停止标志。课堂用一个进程内 Task 暂停在清理步骤，本地文件只记录这段工作实际走到哪一行。旧笔记的 Supervisor 分工解释由谁收结果；这里由 Python 的等待和异常规则决定收到什么。[父会话取消登记](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/subagents/executor.py#L152) · [流事件的停止检查](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/subagents/executor.py#L658)

**保存练习。** 在原有三个委派用例之后，另建下面的测试文件。每个参数使用自己的事件循环和临时文件。先读 worker 如何写入并等待，再读观察者何时开文件，最后核对表中的结果。

新建 `my-agent-flow/backend/tests/chapters/test_delegation_cleanup.py`

```python
"""一、文件说明
07.4 通过真实 delegate 调用本地 worker。分别观察取消请求、Task 终态和文件里的清理效果。

二、覆盖
test_delegation_cleanup：清理暂停时回读 entered，放行后对照传播取消、返回局部结果、清理抛错。

三、运行
在 my-agent-flow/backend 执行 uv run pytest tests/chapters/test_delegation_cleanup.py -v
"""
import asyncio

import pytest

from myagentflow.subagents.delegation import delegate


class CleanupError(Exception):
    """本地清理在放行后、写入 finished 前失败，供调用者检查异常上下文。"""


async def _exercise(mode, record):
    """按 mode 委派一次工作；在清理放行前后重开 record，对照 Task 状态和 await 的结果。"""
    started, entered, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    stop_work = asyncio.Event()
    owner = original_cancel = None
    before = asyncio.all_tasks()

    def mark(line):
        """向本例文件追加一行并关闭，让观察者可以另开文件确认写入进度。"""
        with record.open("a", encoding="utf-8") as stream:
            print(line, file=stream)

    async def worker(fields, tools):
        """接收空字段和工具，记下所属 Task；收到取消后按 mode 清理、返回或抛错。"""
        nonlocal owner, original_cancel
        owner = asyncio.current_task()
        started.set()
        try:
            await stop_work.wait()
            raise AssertionError("工作应在等待时收到取消")
        except asyncio.CancelledError as exc:
            original_cancel = exc
            if mode == "suppress":
                return "local-result"  # 反例：finally 成功后，调用者会看到正常返回。
            raise
        finally:
            mark("entered")
            entered.set()
            await release.wait()
            if mode == "raise":
                raise CleanupError("清理写入失败")
            mark("finished")

    task = asyncio.create_task(delegate(worker, {}, {}, fields=(), tools=()))
    try:
        async with asyncio.timeout(3):
            await started.wait()
            assert owner is task  # 直接 await 的 worker 运行在包装 delegate 的同一个 Task。
            assert task.cancel()  # 只请求一次。
            await entered.wait()
            assert not task.done()
            assert not task.cancelled()
            assert record.read_text(encoding="utf-8").splitlines() == ["entered"]
            release.set()

            if mode == "propagate":
                with pytest.raises(asyncio.CancelledError):
                    await task
            elif mode == "suppress":
                assert await task == "local-result"
            else:
                with pytest.raises(CleanupError) as raised:
                    await task
                assert isinstance(original_cancel, asyncio.CancelledError)
                assert raised.value.__context__ is original_cancel

            assert task.done()
            assert task.cancelled() == (mode == "propagate")
            expected = ["entered"] if mode == "raise" else ["entered", "finished"]
            assert record.read_text(encoding="utf-8").splitlines() == expected
    finally:
        # 中途断言失败也唤醒两个等待点，有界回收本例任务并取走异常。
        stop_work.set()
        release.set()
        done, _ = await asyncio.wait({task}, timeout=3)
        assert task in done
        if not task.cancelled():
            task.exception()
        assert asyncio.all_tasks() == before


@pytest.mark.parametrize("mode", ["propagate", "suppress", "raise"])
def test_delegation_cleanup(mode, tmp_path):
    """每个模式使用独立文件和事件循环，先核对清理中途，再核对调用结果及落盘行。"""
    asyncio.run(_exercise(mode, tmp_path / "cleanup.txt"))
```

**失败时定位。** 若看不到 `entered`，先查取消前是否等到了 `started`。若放行前已出现 `finished`，查清理代码是否确实等待 `release`。若预期传播却读到返回值，查 `except` 的出口。清理抛错时要比对原异常对象，并独立读回文件；单看 `done()` 无法判断是否写到了最后一行。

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
uv run pytest tests/chapters/test_ch07_4_entry.py tests/chapters/test_scoped_delegation.py tests/chapters/test_delegation_cleanup.py -q
```

预期 7 项通过，包含原 4 项和清理的三个出口。用 [学习卡 07.4](./学习卡-07.4.md) 的单章实验对照实际回执，再运行累计测试。

## 5. 完整化与边界

仿写仓有独立的注册、适配与摘要函数。本章 delegate 为受信任协程裁剪输入和工具，父取消时等待子工作收尾。它与父任务共用解释器和操作系统身份；对文件、CPU 和内存的限制仍取决于宿主。

接着读 [09.5 给策略判断设置等待预算](../../09-产品化与治理/05-JWT／OIDC%20与%20Guardrails/03-给策略判断设置等待预算.md)，观察带期限的策略判断怎样等待清理、何时允许后续工具执行。本章的本地效果文件只能证明当前协程执行过的写入。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
