# 第 07.4 章　子代理、隔离与结果汇总

[学习卡 07.4](%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.4.md)

[章节目录](../README.md#章节) · [agent_learning · 子代理输入与隔离](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_18_multi_agent/04_supervisor_vs_decentralized.md)

**知识点**　委派者可以只把子任务需要的输入和工具交给子代理，汇总者把结果映射回原任务。

**动手观察**　reader 连续三次都说“已核对”，引用同一个 notes.md。父任务究竟哪一次能验收？先读执行器的返回路径，再做[摘要与原件对照](#summary-evidence)，最后实验委派与取消。

[本篇导航](../README.md)

## 从父任务到子协程

先跟一次 EvoFlow 等待子任务结束的调用。源码固定在 `c09c3b8`，本节只读这条路径。

1. [task_tool 调用 execute_async](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/tools/builtins/task_tool.py#L1425) 取得任务 ID。[子执行器的初始状态](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/subagents/executor.py#L507)包含任务消息，配置允许时还带入 sandbox 和 thread_data。
2. 看 [SubagentResult 的字段](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/subagents/executor.py#L86-L107)。[执行器的几个出口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/subagents/executor.py#L771-L789)分别写入完成、取消或失败状态。即使没有生成回复，回退文本也可能随 `COMPLETED` 一起返回。
3. 父侧[按任务 ID 取结果](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/tools/builtins/task_tool.py#L1819)，再[按 status 选择 result 或 error](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/tools/builtins/task_tool.py#L1936-L1959)。课堂把成功与失败缩成 `ok`，另传字符串列表 `evidence` 练习保留引用。这两个入参是本章的教学约定，不能直接当作 EvoFlow 的字段，也无法完整表达取消和超时。

随后在同一 Python 任务中直接等待受信任的子工作，比较取消在等待点和清理阶段的表现。[Python 3.12 任务取消](https://docs.python.org/3.12/library/asyncio-task.html#task-cancellation)

## 0. 前置与目录结构

**前置**：沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)和此后已完成的章节，在同一 my-agent-flow/backend 中按下方顺序创建或修改文件。

**目录对照**　手写练习从 `my-agent-flow/backend` 继续。完整整合工程在 `AgentFlowBot/backend` 执行相同命令，仍导入 `myagentflow`。独立工程的历史测试和注册表有差异，只需对照摘要模块和新增测试。固定篇分支对应旧正文，详见[篇入口](../README.md)。

**本章要观察的结果**　分别记录执行状态、证据引用和父任务核实结果。字段和工具各有独立白名单；缺字段时工作未开始；分别从取消请求、任务终态和本地文件判断已开始的子工作走到了哪一步。

**从 07.3 接续的文件**　以下以第二工程为根。先建立角色选择、摘要和受限委派，再沿用这些文件做取消练习。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/subagents/
│   ├── registry.py                 本章前段新建，按标签选角色
│   ├── summarize.py                本章前段新建，汇总结果与证据
│   └── delegation.py               本章前段新建，清理练习沿用其直接 await 入口
└── tests/chapters/
    ├── test_ch07_4_entry.py        本章前段新建，保留选择与摘要断言
    ├── test_subagent_summary.py   核对摘要格式，并由父任务读回临时文件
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

SubagentSpec 描述名字、标签和执行函数，SubagentRegistry 管理角色，summarize 按调用方传入的参数排版。角色名本身不形成系统边界，需要控制可见上下文、工具以及输出文件范围。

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

### 2.2 写出摘要

摘要保留子任务名、状态、正文和证据引用。将其与本章 registry 放在同一子包；外部消息适配器在下一章创建。

`my-agent-flow/backend/packages/harness/myagentflow/subagents/summarize.py`

```python
"""子代理摘要保留执行状态、正文和证据引用。父任务按约定另行核实原件。"""
from __future__ import annotations

LIMIT = 600


def summarize(name: str, result: str, ok: bool = True, evidence: list[str] | None = None) -> str:
    """标题中的状态取自 ok，正文最多保留 600 字。引用只展示前五项，不读取文件。"""
    # ok 默认为真。失败时调用方要传 False，并在 result 中写明原因。
    head = f"[子代理 {name}] {'完成' if ok else '失败'}"
    body = result.strip()
    if len(body) > LIMIT:
        body = body[:LIMIT] + "…（已截断）"
    lines = [head, body]
    if evidence:
        lines.append("证据：" + "；".join(evidence[:5]))
    return "\n".join(lines)
```

### 2.3 父任务怎样核实一份摘要 {#summary-evidence}

这次委派要求 reader 提交 `notes.md`，全文必须恰好是“核对项 A 已通过”。父任务在委派前就知道文件名、临时目录和验收文本。先预测只把文件里的 B 改成 A，下面哪一列会变。

| 调用方报告的执行状态 | 摘要中声明的引用 | 父任务的独立判断 |
|---|---|---|
| `ok=False`，失败，缺少第 2 页 | 无 | 保留失败原因，未核实 |
| `ok=True`，完成 | 无 | 待核查，缺引用。目录里碰巧有同名文件也不能补算 |
| `ok=True`，完成 | notes.md | 找不到文件，待核查 |
| `ok=True`，完成 | notes.md | 读到 B 项，内容不符 |
| `ok=True`，完成 | notes.md | 读到约定的 A 项，已核实 |

1. **先读标题和正文。** 调用方根据实际执行结果显式传 `ok`。省略它会采用默认值 `True`，哪怕正文写“读取失败”也会显示“完成”。失败时传 `ok=False` 并在正文说明原因。
2. **再读引用。** `evidence` 非空才有证据行，只展示前五项。保留原始引用列表，父任务无需反向解析截短的摘要。缺引用在本练习中记为待核查。若任务只约定口头解释，就按解释本身的要求验收。
3. **最后核对原件。** 测试里的 `_verify_notes` 先查约定文件名是否在引用列表中，再从自己的临时目录重开固定文件、读全文、比较。只处理文件缺失，其他读取异常会暴露给测试。不要把回复中的任意路径交给文件系统。核实结果另存，保留原执行状态。

先保存入口用例。它检查未知标签和正文片段。假如把摘要函数改成仅返回正文，原断言仍会通过。下一份文件会逐字检查标题、正文和证据行。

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

再新建下列文件。先读失败对照，再看缺引用，最后跟着 `observations` 比较同名文件的三次读回。`tmp_path` 由 pytest 为每个用例单独创建。

新建 `my-agent-flow/backend/tests/chapters/test_subagent_summary.py`

```python
"""一、文件说明
07.4 分别核对子代理报告的执行状态、引用行与父任务读回的原件。

二、覆盖
失败原因、完成却缺引用，以及同一份摘要对应的三种文件状态。

三、运行
在 backend 执行 uv run pytest tests/chapters/test_subagent_summary.py -v
"""
from myagentflow.subagents.summarize import summarize


def test_failure_needs_explicit_status():
    """正文不参与状态选择。换个角色，检查失败标题和原因是否都保留。"""
    reason = "读取失败：缺少第 2 页"
    assert summarize("reviewer", reason) == "[子代理 reviewer] 完成\n读取失败：缺少第 2 页"
    failed = summarize("reviewer", reason, ok=False)
    assert failed == "[子代理 reviewer] 失败\n读取失败：缺少第 2 页"


def _verify_notes(folder, references):
    """只在这次练习的临时目录核对约定文件，绝不把外来的字符串当路径。"""
    if "notes.md" not in references:
        return "待核查：缺引用"
    try:
        actual = (folder / "notes.md").read_text(encoding="utf-8")
    except FileNotFoundError:
        return "待核查：文件缺失"
    return "已核实" if actual == "核对项 A 已通过" else "不符：内容有误"


def test_completed_without_reference(tmp_path):
    """即使目录中恰好有正确文件，缺引用时也不能替子代理补报。"""
    (tmp_path / "notes.md").write_text("核对项 A 已通过", encoding="utf-8")
    refs = []
    report = summarize("reader", "已核对", ok=True, evidence=refs)
    assert report == "[子代理 reader] 完成\n已核对"
    assert _verify_notes(tmp_path, refs) == "待核查：缺引用"


def test_same_reference_different_contents(tmp_path):
    """三次都报告完成并引用同一文件。每次重新读原件，分别记录执行和核实结果。"""
    proof = tmp_path / "notes.md"
    refs = [proof.name]
    expected = "[子代理 reader] 完成\n已核对\n证据：notes.md"
    observations = []
    for content in (None, "核对项 B 已通过", "核对项 A 已通过"):
        if content is not None:
            proof.write_text(content, encoding="utf-8")
        report = summarize("reader", "已核对", ok=True, evidence=refs)
        assert report == expected
        observations.append((report.splitlines()[0], _verify_notes(tmp_path, refs)))

    assert observations == [
        ("[子代理 reader] 完成", "待核查：文件缺失"),
        ("[子代理 reader] 完成", "不符：内容有误"),
        ("[子代理 reader] 完成", "已核实"),
    ]
```

**回到设计问题。** 读 [agent-learning 18.4「Supervisor（中心化）模式」](../../../agent-learning/chapter_18_multi_agent/04_supervisor_vs_decentralized.md)。协调者负责分配和汇总，掌握原任务约定。这里让父任务保留验收条件，子代理只报告执行结果和引用。这样，即使 reader 反复提交同一段话，协调者仍能发现这次交错了材料。

### 2.4 验证字段裁剪与父任务取消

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

### 2.5 一次取消，分三次观察 {#delegation-cleanup}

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

## 3. 交互练习

在 `my-agent-flow/backend` 直接运行。整合工程的相同示例保存在 `AgentFlowBot/backend/tests/examples/07_4.py`。实验只在新建的临时目录中写入和读取合成材料，退出时自动清理。

```bash
uv run python - <<'PYTHON'
from pathlib import Path
from tempfile import TemporaryDirectory

from myagentflow.subagents.registry import SubagentRegistry, SubagentSpec
from myagentflow.subagents.summarize import summarize

registry = SubagentRegistry()
registry.register(SubagentSpec("reader", "读资料", ("read",), lambda: "已核对"))
agent = registry.pick(["read"])
assert agent is not None
assert "已核对" in summarize(agent.name, agent.run(), evidence=["notes.md"])
assert registry.pick(["unknown"]) is None
assert agent.name == "reader"

failed = summarize(agent.name, "读取失败：缺少第 2 页", ok=False)
assert failed == "[子代理 reader] 失败\n读取失败：缺少第 2 页"
print(failed, "未核实", sep=" | ")

body = agent.run()
missing = summarize(agent.name, body, ok=True, evidence=[])
assert missing == "[子代理 reader] 完成\n已核对"
print(missing, "待核查：缺引用", sep=" | ")

with TemporaryDirectory() as folder:
    proof = Path(folder) / "notes.md"  # 父任务预先约定的临时文件
    refs = [proof.name]
    for text, expected in [
        (None, "待核查：文件缺失"),
        ("核对项 B 已通过", "不符：内容有误"),
        ("核对项 A 已通过", "已核实"),
    ]:
        if text is not None:
            proof.write_text(text, encoding="utf-8")
        report = summarize(agent.name, body, ok=True, evidence=refs)
        assert report == "[子代理 reader] 完成\n已核对\n证据：notes.md"
        # 引用行核对完毕，再读原件。只接受约定的 A 项。
        try:
            actual = proof.read_text(encoding="utf-8")
        except FileNotFoundError:
            verdict = "待核查：文件缺失"
        else:
            verdict = "已核实" if actual == "核对项 A 已通过" else "不符：内容有误"
        assert verdict == expected
        print(report, verdict, sep=" | ")
PYTHON
```

前两组分别显示“失败”和“完成但缺引用”。后三组的摘要相同，竖线右侧依次为“待核查：文件缺失”“不符：内容有误”“已核实”。只把最后一组输入的 A 改成 B，保留预期值再次运行。最后一个 `assert verdict == expected` 应失败，而摘要断言仍通过。还原输入后再运行。

## 4. 验收

在 `my-agent-flow/backend` 依次执行。

1. 先核对三项新测试。标题错就检查角色名和 `ok`，证据行错就检查 `evidence`，只有核实结果错时再查临时文件的实值和比较条件。

```bash
uv run pytest tests/chapters/test_subagent_summary.py -v
```

2. 合跑 10 项。原有入口 1 项、委派 3 项、清理 3 项和新增摘要 3 项均应通过。

```bash
uv run pytest tests/chapters/test_ch07_4_entry.py tests/chapters/test_subagent_summary.py tests/chapters/test_scoped_delegation.py tests/chapters/test_delegation_cleanup.py -q
```

3. 仅从第二工程基线逐章写到这里时，累计 46 项。完整工程还会收集其他章节。用[学习卡 07.4](./学习卡-07.4.md)复述每项判断的依据。

```bash
uv run pytest -q
```

## 5. 完整化与边界

临时文件只能证明读取当时的内容，未证明提交者身份或外部系统已执行。外部适配和回执见 [07.5](../05-多%20Agent%20通信与%20A2A/README.md)，跨进程对账见 [07.7](../07-跨进程恢复与副作用对账/README.md)。本章 delegate 为受信任协程裁剪输入和工具，父取消时等待子工作收尾。它与父任务共用解释器和操作系统身份；对文件、CPU 和内存的限制仍取决于宿主。

接着读 [09.5 给策略判断设置等待预算](../../09-产品化与治理/05-JWT／OIDC%20与%20Guardrails/03-给策略判断设置等待预算.md)，观察带期限的策略判断怎样等待清理、何时允许后续工具执行。本章的本地效果文件只能证明当前协程执行过的写入。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
