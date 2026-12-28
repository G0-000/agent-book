# 第 07.1 章　Plan 解析与目标图

[学习卡 07.1](%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.1.md)

[章节目录](../README.md#章节) · [agent_learning · 计划与执行状态](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_planning/07_plan_and_execute.md)

**知识点**　计划表达任务步骤和依赖，执行层决定何时领取、重试或结束。结构化计划可以先校验再进入图。

**动手观察**　两个人都把步骤命名为“审阅”。发布步骤写了 `depends: 审阅`，执行器该用哪一份审阅结果？先让解析器给出两个候选 ID，然后把依赖改成一个明确的 ID，再交给工作流。

[本篇导航](../README.md)

## 先算一次前向引用

把清单的声明顺序和执行顺序画成两行。依赖等到整份清单读完才解析，因此显示名称互相相同不妨碍展示，却会让按名称连边变得不确定。此时报告候选 ID，让作者改成明确引用，执行器才有唯一输入。

## 0. 前置与目录结构

完成第一工程 06.6，再进入第二工程。学完本章，你能把任务列表编译为保留声明顺序的 `list[Step]`，说明每条边由哪个节点提供，并定位一个无法发布的引用。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/plans/
│   ├── parser.py                 读取文本、解析引用、检查图
│   └── router.py                 独立的预算策略
└── tests/chapters/
    ├── test_ch07_01_plan.py       基础依赖和环
    └── test_plan_references.py   文本语法、同名候选、共享前置与失败原子性
```

### 两个工程各从哪里开始 {#second-project}

1. 在你从 01.1 累建的 AgentFlowBot/backend 运行末章实验。它只检查多路检索的排序；这一套测试留在当前目录。

```bash
uv run pytest tests/knowledge/test_ch06_06_fusion.py -q
```

2. 另建空目录 my-agent-flow/backend。按[第二工程基线](../../03-工具与行动/03-stage-baseline.md)的路径和顺序创建配置、包、HTTP 工厂、状态图及测试，然后执行基线的安装和配置步骤。两个包可以包含同名文件，导入时仍以包名和安装位置区分。在新 backend 核对 Python 真正载入的文件，其路径应位于当前目录内。

```bash
uv run python -c "from pathlib import Path; import myagentflow; p = Path(myagentflow.__file__).resolve(); print(p); assert p.is_relative_to(Path.cwd())"
```

3. 在第二工程的 backend 运行基线自检，应有 4 项通过。随后依次保存 §2 的实现和 §3 的两个测试文件。

```bash
uv run pytest tests/test_stage_baseline.py tests/test_stage_admission.py -q
```

## 1. 先读发布入口，再画依赖图

EvoFlow 接收结构化的应用定义。`publish_app_endpoint` 读取草稿，调用 `validate_app_definition`。它先收集 `ref`，报告重复 `ref`，把重名展示为警告，再逐条检查 `depends_on` 是否存在并查环。含阻断错误时入口返回 HTTP 422，只有通过后才写入发布状态。2026-12-28 按提交 `c09c3b8cc` 核对。[发布入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/apps.py#L663) · [结构化校验](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/collab/workflow_validator.py#L70)

这里把“执行前识别坏图”这个行为缩成一个本地 Python 接口。文本层负责找出任务、标题和引用词；图校验层负责把每条边接到唯一的已声明节点。Markdown 写法、按标题接线、候选冲突时抛 `ValueError` 都是 my-agent-flow 的教学扩展。读《Plan-and-Execute》的“三个关键设计”，把“规划与执行解耦”应用到这个例子。清单里写了“发布”时，校验器能确定它要读谁的结果；只有后续绑定的动作会产生发布收据。[架构笔记](../../../agent-learning/chapter_planning/07_plan_and_execute.md)

| 阅读的 EvoFlow 文件和职责 | 第二工程中的落点 | 本章验证的行为与范围 |
|---|---|---|
| `backend/app/gateway/routers/apps.py` 的 `publish_app_endpoint` 在发布前调用校验 | 本地入口 `my-agent-flow/backend/packages/harness/myagentflow/plans/parser.py` 的 `parse` | 解析失败立即返回调用者。产品 HTTP 422 和发布权限留在 EvoFlow 源码阅读范围 |
| `backend/packages/harness/evoflow/collab/workflow_validator.py` 的 `validate_app_definition` 检查唯一 ref、缺失前置和环 | 同一教学模块的 `Step.id`、`Step.depends` 与 `check_cycles` | 用集合解析标题或 ID，返回闭合图。上游的参数、输出模式与其他发布检查另有契约 |
| `backend/app/gateway/routers/plans.py` 的 `resolve_route` 按能力查找供应商绑定 | 练习的 `my-agent-flow/backend/packages/harness/myagentflow/plans/router.py` 提供 `choose(Budget)` | 练习只根据剩余步数和时间选择策略。供应商路由可从 [EvoFlow 的解析入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/plans.py#L94) 单独追踪 |

### 手算一次前向引用

第一行写“合并 depends: 左, s3”，接着声明“左 depends: 根”“右 depends: 根”“根”。按出现顺序编号后，合并的直接前置是 `[s2, s3]`，两条支路的直接前置都是 `s4`。所以先收齐全部名字再连边。同一个根可供多个步骤读取。若把“根”改成“根 depends: 合并”，沿一条支路就能回到出发点，整份计划须退回修改。

| 输入或冲突 | 本章规则与可观察结果 |
|---|---|
| 普通段落、空文档 | 跳过非任务行；没有勾选项就返回 `[]`。勾选项本身必须有标题 |
| `- [ ]`、`- [x]` 或 `- [X]` 加标题 | 都生成步骤。按声明顺序编号 `s1`、`s2`……。编号在本次定义中稳定，重排文本可能改变编号 |
| 无声明，或带一个 `depends:` | 无声明表示零前置。小写 `depends:` 是保留分隔符，可紧跟标题。其后按英文逗号切分并去掉首尾空白，元素按全称精确匹配。声明重复、空列表或空元素都报行号 |
| 名字解析 | 文本引用可用 ID 或完整标题，含空格和斜线的标题也按全称匹配。找不到就报告所属步骤和未知词；指向多个节点就列出候选 ID。ID 与另一节点的标题同形也会冲突 |
| 同名标题、共享依赖 | 展示名允许重复。可以用唯一 ID 分别引用。若冲突来自某标题占用了另一节点的 ID，可改名消歧。指向同一节点的 ID 和标题同形时仍只有一个候选 |
| 直接调用 `check_cycles(steps)` | 已构造的 Step 默认为 ID 引用，重复 ID、悬空边与环抛异常。显式传 `by_title=True` 才解析展示名；整图通过后写回，失败保留调用者的原始引用 |

### 图校验和执行各负责什么

`parse` 返回所有步骤，保持声明顺序，依赖已经换成 ID。`Workflow.from_plan` 在 07.3 绑定动作并安排拓扑执行顺序；`DurableWorkflow` 在 07.7 验证版本和动作，再由 `advance` 取得账本并推进。直接传 Step 的调用者也要经过执行器的定义校验。`plans/router.py` 的 `choose` 只读预算，既不接收计划文本也不调度步骤。Goal 的停止判定可另读 [EvoFlow Goal 控制器](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/agents/goal/goal_controller.py#L36)。

## 2. 按顺序创建计划模块 {#implementation}

### 2.1 先写步骤对象

在 backend 下创建上图中的 plans 目录。`Step.id` 是接线用的键，`title` 保留给人看。引用尚未校验时，`depends` 中暂存读到的词。每个 Step 都用独立列表，修改一个节点的依赖不会改动另一个节点。

新建 `my-agent-flow/backend/packages/harness/myagentflow/plans/parser.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/plans/parser.py
"""一、文件说明
    把任务清单转换为闭合的依赖图。引用不唯一时，在任何动作绑定之前退回定义。

二、目录结构
    myagentflow/plans/
    ├── parser.py            ← 本文件：分配 ID、解析引用并查环
    ├── router.py            按剩余时间与步数选择预算策略
    ├── workflow.py          拓扑排序并绑定内存动作
    ├── durable_workflow.py  为持久运行冻结动作与依赖
    └── run_journal.py       记录执行意图与已提交结果

三、关键方法
    Step            分开保存标识、展示标题与直接前置。
    check_cycles()  检查唯一 ID、引用目标及环，通过后写回解析结果。
    parse()         接受 Markdown 文本，返回声明顺序的步骤列表。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter

_STEP = re.compile(r"^\s*-\s*\[[ xX]\]\s*(.*)$")


@dataclass
class Step:
    """id 用于接线，title 用于展示；depends 保留直接前置的声明顺序。"""
    id: str
    title: str
    depends: list[str] = field(default_factory=list)


```

### 2.2 在同一文件末尾追加图校验

先检查 ID 是否重复，避免字典覆盖旧节点。把每个可引用名字映射到一组 ID，再把每一项引用解析到临时图。标准库拓扑排序允许自动添加前置节点，因此必须先拒绝悬空边；`prepare()` 能在进入执行器前检出环。最后一次性把解析好的列表写回。试想若一边查一边改，第三步报错时第二步会留下一半处理过的数据。

追加 `my-agent-flow/backend/packages/harness/myagentflow/plans/parser.py`

```python
def check_cycles(steps: list[Step], by_title: bool = False) -> None:
    """验证 ID 唯一、每条边唯一指向已声明节点且无环；成功后才写回标题解析结果。"""
    ids: set[str] = set()
    candidates: dict[str, set[str]] = {}
    for step in steps:
        if step.id in ids:
            raise ValueError(f"重复步骤 ID：{step.id}")
        ids.add(step.id)
        candidates.setdefault(step.id, set()).add(step.id)
        if by_title:
            # 同名步骤允许展示；只有拿这个名字接线时才可能产生歧义。
            candidates.setdefault(step.title, set()).add(step.id)

    graph: dict[str, list[str]] = {}
    for step in steps:
        parents = []
        for ref in step.depends:
            choices = candidates.get(ref)
            if not choices:
                raise ValueError(f"{step.id} 的未知依赖：{ref}")
            if len(choices) != 1:
                raise ValueError(f"{step.id} 的依赖 {ref!r} 有歧义：{sorted(choices)}")
            parents.append(next(iter(choices)))
        graph[step.id] = parents

    # TopologicalSorter 接受未声明的前置作为隐式根，因此存在性要先检查。
    # prepare 检查整张图，不启动动作，也不改变声明或同级节点的执行顺序。
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as exc:
        raise ValueError("计划存在环：" + " → ".join(exc.args[1])) from exc

    if by_title:
        for step in steps:
            step.depends = graph[step.id]


```

### 2.3 在同一文件末尾追加文本入口

逐行提取任务，先收集所有 ID，再调用上一步。错误里的行号对应原文，图错误中的 ID 对应声明顺序。成功返回的列表可直接交给 07.3 的 Workflow.from_plan。

追加 `my-agent-flow/backend/packages/harness/myagentflow/plans/parser.py`

```python
def parse(markdown: str) -> list[Step]:
    """先按任务行分配 s1、s2……，收齐声明后才解析前向引用。"""
    steps: list[Step] = []
    for number, line in enumerate(markdown.splitlines(), 1):
        match = _STEP.match(line)
        if not match:
            continue
        # 沿用紧贴中文标题的写法；保留整个后缀，避免把「校验/v2」截成「校验」。
        parts = match[1].split("depends:")
        title = parts[0].strip()
        if not title:
            raise ValueError(f"第 {number} 行缺少步骤标题")
        refs = []
        if len(parts) > 1:
            if len(parts) > 2:
                raise ValueError(f"第 {number} 行重复声明 depends:")
            refs = [ref.strip() for ref in parts[1].split(",")]
            if not all(refs):
                raise ValueError(f"第 {number} 行有空依赖项")
        steps.append(Step(f"s{len(steps) + 1}", title, refs))

    check_cycles(steps, by_title=True)
    return steps
```

### 2.4 单独创建预算策略

在下面的模块中用步数与耗时中先到达的上限决定策略。它和计划解析器可以独立调用。

`my-agent-flow/backend/packages/harness/myagentflow/plans/router.py`

```python
"""探索预算：给「再试一次」一个硬上限。"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Strategy(str, Enum):
    """预算策略：充足时枚举、一般时启发、耗尽时停止。"""
    exhaustive = "exhaustive"    # 预算充足：可以枚举
    heuristic = "heuristic"      # 预算一般：只走最可能的路径
    stop = "stop"                # 预算耗尽：停手并汇报


@dataclass(frozen=True)
class Budget:
    """单次计划的预算：最大步数、最大秒数与已用量。"""
    max_steps: int = 20
    max_seconds: int = 600
    steps_used: int = 0
    seconds_used: int = 0


def choose(b: Budget) -> Strategy:
    """按剩余步数与剩余时间的较小比例选择策略。"""
    step_ratio = 1 - b.steps_used / max(1, b.max_steps)
    time_ratio = 1 - b.seconds_used / max(1, b.max_seconds)
    remaining = min(step_ratio, time_ratio)
    if remaining <= 0:
        return Strategy.stop
    if remaining < 0.3:
        return Strategy.heuristic
    return Strategy.exhaustive


def spend(b: Budget, steps: int = 1, seconds: int = 0) -> Budget:
    """扣减预算并返回新的 Budget，不改原对象。"""
    return Budget(b.max_steps, b.max_seconds, b.steps_used + steps, b.seconds_used + seconds)
```

## 3. 保存回归测试

先保存原有的正常标题引用与两节点环用例，再在另一个文件中写入边界用例。在本章的测试里无需提前引入后续执行器。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch07_01_plan.py`

```python
"""一、文件说明
    07/01 计划解析：依赖解析与环检测。

二、覆盖
    test_parse_dep()       `depends:` 被解析成前置步骤 id。
    test_cycle_detected()  依赖成环抛 ValueError。

三、运行
    uv run pytest tests/chapters/test_ch07_01_plan.py -q
"""

from __future__ import annotations

import pytest


def test_parse_dep():
    """`depends:` 被解析成前置步骤 id。"""
    from myagentflow.plans.parser import parse

    steps = parse("- [ ] 读代码\n- [ ] 写实现 depends: 读代码")
    assert steps[1].depends == [steps[0].id]

def test_cycle_detected():
    """依赖成环抛 ValueError。"""
    from myagentflow.plans.parser import parse

    with pytest.raises(ValueError):
        parse("- [ ] A depends: B\n- [ ] B depends: A")
```

### 3.2 用能区分错误接线的输入验收

令“校验/v2”和“原始 数据”参与菱形依赖，逐个核对输出 ID。再验证错误提示、同名步骤和失败后仍能读回的原始引用。

新建 `my-agent-flow/backend/tests/chapters/test_plan_references.py`

```python
# my-agent-flow/backend/tests/chapters/test_plan_references.py
"""一、文件说明
    07.1 解析与图校验的公开契约。

二、覆盖
    test_reject_invalid_markdown()  验证无目标、多目标、语法缺项与环都在解析入口给出可定位的错误。
    test_forward_refs_in_shared_diamond()  按原文声明顺序核对四条边，根节点可同时供两个消费者读取。
    test_same_label_remains_addressable_by_id()  验证重名展示可用 ID 分别引用，保留旧文本写法与同节点别名。
    test_no_task_is_an_empty_plan()  验证没有任务声明的输入可以作为零步骤计划返回。
    test_structured_ids_and_atomic_resolution()  手写 Step 时验证重复 ID、引用模式和失败后输入的完整性。

三、运行
    uv run pytest tests/chapters/test_plan_references.py -q
"""
import pytest
from myagentflow.plans.parser import Step, check_cycles, parse


@pytest.mark.parametrize(("text", "message"), [
    ("- [ ] 发布 depends: Missing", "Missing"),
    ("- [ ] 审阅\n- [ ] 审阅\n- [ ] 发布 depends: 审阅", "歧义"),
    ("- [ ] 准备\n- [ ] s1\n- [ ] 发布 depends: s1", "歧义"),
    ("- [ ] 发布 depends:", "空依赖"),
    ("- [ ] 发布 depends: A,", "空依赖"),
    ("- [ ] 发布 depends: A,,B", "空依赖"),
    ("- [ ] 发布 depends: ,A", "空依赖"),
    ("- [ ] 发布 depends: A depends: B", "重复声明"),
    ("- [ ] depends: s1", "标题"),
    ("- [ ] ", "标题"),
    ("- [ ] 循环 depends: s1", "环"),
    ("- [ ] A depends: B\n- [ ] B depends: C\n- [ ] C depends: A", "环"),
])
def test_reject_invalid_markdown(text, message):
    """验证无目标、多目标、语法缺项与环都在解析入口给出可定位的错误。"""
    with pytest.raises(ValueError, match=message):
        parse(text)


def test_forward_refs_in_shared_diamond():
    """按原文声明顺序核对四条边，根节点可同时供两个消费者读取。"""
    # 终点先声明；同时覆盖带标点的中文标题和稳定 ID。解析保留声明顺序。
    steps = parse("- [ ] 汇总 depends: 校验/v2, s3\n- [x] 校验/v2 depends: s4\n"
                  "- [ ] 归档 depends: 原始 数据\n- [ ] 原始 数据")
    assert [s.id for s in steps] == ["s1", "s2", "s3", "s4"]
    assert [s.depends for s in steps] == [["s2", "s3"], ["s4"], ["s4"], []]


def test_same_label_remains_addressable_by_id():
    """验证重名展示可用 ID 分别引用，保留旧文本写法与同节点别名。"""
    steps = parse("- [ ] 读\n- [ ] 读\n- [ ] 合并 depends: s1, s2")
    assert steps[2].depends == ["s1", "s2"]
    assert parse("- [ ] 查\n- [ ] 写depends: 查")[1].depends == ["s1"]
    # 同一个节点的两个同形名字只算一个候选。
    assert parse("- [ ] s1\n- [ ] 写 depends: s1")[1].depends == ["s1"]


def test_no_task_is_an_empty_plan():
    """验证没有任务声明的输入可以作为零步骤计划返回。"""
    assert parse("") == parse("# 今日备注\n普通段落") == []


def test_structured_ids_and_atomic_resolution():
    """手写 Step 时验证重复 ID、引用模式和失败后输入的完整性。"""
    with pytest.raises(ValueError, match="重复.*ID"):
        check_cycles([Step("x", "甲"), Step("x", "乙")])
    steps = [Step("x", "开始"), Step("y", "继续", ["开始"]), Step("z", "结束", ["缺失"])]
    with pytest.raises(ValueError, match="缺失"):
        check_cycles(steps, by_title=True)
    assert steps[1].depends == ["开始"]  # 失败不能留下已改一半的调用方对象。
    steps[2].depends = ["y"]
    with pytest.raises(ValueError, match="开始"):
        check_cycles(steps)  # 默认只接受 ID。
    assert check_cycles(steps, by_title=True) is None
    assert [s.depends for s in steps] == [[], ["x"], ["y"]]
```

## 4. 运行与验收

1. 在 `my-agent-flow/backend` 运行两个测试文件，预期 18 项通过。

```bash
uv run pytest tests/chapters/test_ch07_01_plan.py tests/chapters/test_plan_references.py -q
```

2. 用真实解析入口试一次未知引用，再把它改成前向引用。输出应先显示 `s1 的未知依赖：Missing`，然后显示 `['s2']`。

```bash
uv run python - <<'PY'
from myagentflow.plans.parser import parse

try:
    parse("- [ ] 发布 depends: Missing")
except ValueError as exc:
    assert "Missing" in str(exc)
    print(exc)
else:
    raise AssertionError("含未知依赖的计划通过了校验")
steps = parse("- [ ] 发布 depends: 审阅\n- [ ] 审阅")
assert steps[0].depends == ["s2"]
print(steps[0].depends)
PY
```

3. 同目录回归，基线 4 项加本章 18 项，共 22 项。若运行时找不到包，回到 §0 检查导入实际路径。

```bash
uv run pytest -q
```

## 5. 后续运行与边界

到 [07.3 内存工作流](../03-Workflow%20与%20App%20Center/README.md)观察动作收据和每个消费者实际收到的产物，再到 [07.7 持久工作流](../07-跨进程恢复与副作用对账/README.md)观察首次创建账本的时机。若文本含重名引用，先看错误中列出的 ID 并修正定义。若业务函数已经执行后报错，改走相应章节的恢复流程。本章覆盖本地任务行语法；完整 Markdown 语法、产品发布授权和外部动作幂等各有独立入口。仿写项目本地对照提交 `72aa94d`，从 `backend/packages/harness/myagentflow/plans/parser.py` 的 `check_cycles` 与 `parse` 读起。

早期仿写版本保留了最初的步骤类型、预算路由和两项基础断言，可与本章新增的引用校验对读。仿写代码对照见 [`h:plans/parser.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/plans/parser.py)、[`h:plans/router.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/plans/router.py)、[`t:test_ch07_01_plan.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch07_01_plan.py)。
