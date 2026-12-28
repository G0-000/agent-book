# 第 07.3 章　Workflow 与 App Center

[学习卡 07.3](%E5%AD%A6%E4%B9%A0%E5%8D%A1-07.3.md)

[章节目录](../README.md#章节) · [agent_learning · 工作流 DAG 与发布](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/06_practice_workflow_agent.md)

**知识点**　定义负责描述节点与依赖，运行负责解析输入、调度节点和保存结果。发布时可以先拒绝无效图。

**动手观察**　将 07 篇中两个节点连成回路，验证无节点执行；用仿写 Workflow 测试追运行结果如何关联定义。

[本篇导航](../README.md)

## 产物从哪一条边进入下游

先将步骤 ID 绑定到动作，再从已完成依赖提取该节点的输入。若草稿步骤需要研究结论，显式声明这条边，运行器便可在研究失败时停住草稿。让节点直接访问整份运行历史容易把兄弟节点的私有修改也当成依赖。

## 0. 前置与目录结构

**前置**：沿用 [07.1 第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)和此后已完成的章节，在同一 my-agent-flow/backend 中按下方顺序创建或修改文件。

**本章结束后你能**：把前置步骤的返回值交给指定消费者，失败后接着用同一份成功产物。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/plans/` 中的 `workflow.py`。
- `tests/chapters/` 中的 `test_ch07_03_workflow.py`、`test_workflow_plan_entry.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

把多节点流程定义为可验证、可恢复、可重跑的工作流。

- 定义保存节点和依赖，发布校验环与参数引用，运行持有本次输入和节点状态。
- 结果成为下游输入前必须完成或显式允许降级。

### 原理与调用逻辑：节点只接收它声明的依赖

先读 EvoFlow：发布时 validate_app_definition 检查流程定义；运行时 resolve_bindings 能把步骤输出引用解析成输入，continue_after_step 在步骤结束后推进依赖。旧笔记《工作流 Agent》的“状态设计原则”用共享状态在节点间传值。这里做一个更小的练习：保留顺序依赖，另把哪些动作要读输入写进绑定表。

把 07.1 的解析结果送进真实动作入口。含重名引用的定义应在绑定前抛错；合法菱形图的根只产生一次结果，每条支路只收到声明的前置。直接传入 Step 时按 ID 接线，from_plan 仍独立检查重复 ID、悬空边、环、动作绑定和签名。

**先在纸上走一遍。** 取数 doc 返回一个含 rows 列表的字典，另一个取数节点 hidden 返回内部备注。草稿 draft 与审阅 review 都只依赖 doc，合并 end 只依赖 draft、review。ID 用来连线，标题允许相同。依赖关系决定谁先运行；input_steps 指明哪些函数按 fn(inputs) 调用。没有标记的旧动作仍按 fn() 调用，标记的根节点收到空字典。

| 时刻 | 保存什么 | 下一个动作能看到什么 |
|---|---|---|
| from_plan 编译 | 绑定函数、校验 ID/依赖/环和输入函数签名；冻结直接依赖列表 | 尚未调业务函数 |
| run 成功一步 | 对有输入消费者的产物保存独立深拷贝；history 记录本次尝试 | draft 只拿到以 doc 为键的字典 |
| draft 修改列表后抛错 | 保存失败位置并停止；缓存里的 doc 保持原值 | review 和 end 均未执行 |
| resume_from(失败位置) | 从已有缓存重新拷贝本次输入；失败尝试仍在历史中 | 兄弟节点收到独立副本，end 只见 draft 和 review |
| 再次 run | 清空本轮产物，从头执行，历史追加 | 生产者的副作用会再发生一次 |

这里传递普通、可深拷贝的内存数据。两次复制分别隔离生产者与缓存、缓存与消费者；大产物会付出内存和时间成本。文件内容、数据库连接和远端状态无法靠拷贝隔离。可为大对象设计不可变的产物引用和版本，见[规划协作与副作用控制](../../知识进阶/07-规划协作与副作用控制.md)。

## 2. 最小实现 {#implementation}

先用 07.1 的 parse 得到 Step 列表，按步骤 ID 绑定可调用函数，再用 Workflow.from_plan 校验并排序。任一依赖缺失、步骤重复或图中存在环时，发布阶段就会报错。run 顺序执行，resume_from 只接受上次失败的位置。这个练习的历史保存在当前对象；跨进程恢复需要持久的运行记录。

### 2.1 本章实现步骤

新建下方模块，先读 from_plan 的定义检查，再看 run 和 resume_from 如何使用同一份产物缓存。保存 §3 的测试后，在 backend 运行 §4 命令。用 flow.failed_index 找到可恢复的位置。

步骤动作由调用者注册，异常类型没有统一父类以外的约定。运行器把普通错误写入当前 StepResult，并锁定 failed_index；恢复从该步骤开始。已经成功的前置步骤不再执行。

`my-agent-flow/backend/packages/harness/myagentflow/plans/workflow.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/plans/workflow.py
"""一、文件说明
    流程（Workflow）：一组有序步骤 + 一次执行记录。
    为什么失败要保留已完成产物：用户修完失败那一步后，
    不该从第一步重跑（重跑会重复写文件、重复调外部接口）。

二、目录结构
    packages/harness/myagentflow/plans/
    ├── __init__.py
    ├── parser.py  计划解析：Markdown → 步骤 DAG。
    ├── router.py  探索预算：给「再试一次」一个硬上限。
    └── workflow.py  ← 本文件

三、关键方法
    StepResult  一步的执行结果：成功与否、输出、错误。
    Workflow    顺序执行步骤并记录历史；某步失败即停。
"""
from __future__ import annotations

from collections.abc import Callable
from collections.abc import Set as AbstractSet
from copy import deepcopy
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from inspect import signature
from typing import Any

from myagentflow.plans.parser import Step


@dataclass
class StepResult:
    """一步的执行结果：成功与否、输出、错误。"""
    name: str
    ok: bool
    output: Any = None
    error: str | None = None


@dataclass
class Workflow:
    """顺序执行步骤并记录历史；某步失败即停。"""
    name: str
    steps: list[tuple[str, Callable[..., Any]]] = field(default_factory=list)
    history: list[StepResult] = field(default_factory=list)

    _failed_index: int | None = field(default=None, init=False, repr=False)

    # 排序位置用于恢复，稳定 ID 用于传值；展示标题可重复，不能作为产物键。
    _inputs: dict[int, tuple[str, ...]] = field(default_factory=dict, init=False, repr=False)
    _publish: dict[int, str] = field(default_factory=dict, init=False, repr=False)
    _artifacts: dict[str, Any] = field(default_factory=dict, init=False, repr=False)

    @classmethod
    def from_plan(cls, name: str, plan: list[Step],
                  actions: dict[str, Callable[..., Any]], *,
                  input_steps: AbstractSet[str] = frozenset()) -> Workflow:
        """把 07.1 的步骤 ID 绑定到本地函数。全部校验通过后才生成可执行流程。"""
        nodes = {step.id: step for step in plan}
        if len(nodes) != len(plan):
            raise ValueError("计划中有重复步骤 ID")
        unknown = input_steps - nodes.keys()
        if unknown:
            raise ValueError(f"未定义的输入节点：{sorted(unknown)}")
        order = TopologicalSorter()
        for step in plan:
            missing = set(step.depends) - nodes.keys()
            if missing:
                raise ValueError(f"{step.id} 缺少前置步骤 {sorted(missing)}")
            if step.id not in actions:
                raise ValueError(f"{step.id} 尚未绑定可执行函数")
            if not callable(actions[step.id]):
                raise TypeError(f"{step.id} 绑定的对象不可调用")
            if step.id in input_steps:
                # 只检查新协议的一个位置参数能否绑定；不试跑函数，也不猜旧函数的签名。
                try:
                    signature(actions[step.id]).bind({})
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"{step.id} 的动作须能接收一个依赖字典") from exc
            order.add(step.id, *step.depends)
        try:
            # 先耗尽迭代器，使环在发布阶段暴露；此处不调用任何业务函数。
            sequence = list(order.static_order())
        except CycleError as exc:
            raise ValueError("工作流存在依赖环") from exc
        flow = cls(name, [(nodes[node].title, actions[node]) for node in sequence])
        needed = {dep for node in input_steps for dep in nodes[node].depends}
        for index, node in enumerate(sequence):
            if node in input_steps:
                flow._inputs[index] = tuple(nodes[node].depends)
            if node in needed:
                flow._publish[index] = node
        return flow

    @property
    def failed_index(self) -> int | None:
        """最近失败的拓扑位置；调用方无需从可能含多轮尝试的历史推算。"""
        return self._failed_index

    def run(self) -> list[StepResult]:
        """显式开启一轮，从第一步运行；此前的尝试留在 history 供核对。"""
        self._artifacts.clear()  # 显式新一轮；不得消费上一轮留下的成功产物。
        return self._execute_from(0)

    def resume_from(self, index: int) -> list[StepResult]:
        """仅可重试最近的失败步；拒绝跳过依赖或重复执行已经成功的副作用。"""
        if self._failed_index is None or index != self._failed_index:
            raise ValueError(f"可恢复的失败步骤为 {self._failed_index}，收到 {index}")
        return self._execute_from(index)

    def _execute_from(self, start: int) -> list[StepResult]:
        # 游标表示当前未完成的工作，history 表示每次尝试，因此不能用历史行数推算游标。
        self._failed_index = None
        for index in range(start, len(self.steps)):
            name, fn = self.steps[index]
            try:
                if index in self._inputs:
                    # 每次尝试各取一份。失败动作或兄弟节点改动内层列表时，不会污染重试。
                    inputs = {dep: deepcopy(self._artifacts[dep]) for dep in self._inputs[index]}
                    output = fn(inputs)
                else:
                    output = fn()
                if index in self._publish:
                    # 只复制会被下游读取的产物。历史和生产者持有原对象，都接触不到缓存。
                    self._artifacts[self._publish[index]] = deepcopy(output)
            except Exception as exc:
                self.history.append(StepResult(name, False, error=str(exc)))
                self._failed_index = index
                break
            self.history.append(StepResult(name, True, output))
        return self.history
```

阅读顺序是 from_plan → run → _execute_from → resume_from。练习时先从 end.depends 移除 review，重新编译，观察合并结果少了哪个键；运行中改原始 Step 不会改写已编译的接线。编译后保持节点顺序和调用约定，修复失败函数时可在原位置替换为同约定的函数。

## 3. 内嵌测试

先保存下面完整测试文件，再在 `my-agent-flow/backend` 运行 §4 命令。观察 seen、writes 和 attempts；它们分别记录兄弟节点的输入、已执行写入数和每次尝试读到的列表。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch07_03_workflow.py`

```python
"""一、文件说明
    07/03 工作流：失败即停、从失败步续跑。

二、覆盖
    test_stop_and_resume()  中间步骤抛错即停；替换该步后可从失败处续跑到结束。

三、运行
    uv run pytest tests/chapters/test_ch07_03_workflow.py -q
"""

from __future__ import annotations


def test_stop_and_resume():
    """中间步骤抛错即停；替换该步后可从失败处续跑到结束。"""
    from myagentflow.plans.workflow import Workflow

    calls = []
    w = Workflow("w", [
        ("a", lambda: calls.append("a") or 1),
        ("b", lambda: 1 / 0),
        ("c", lambda: calls.append("c") or 3),
    ])
    w.run()
    assert calls == ["a"]                 # c 没执行
    assert w.history[-1].ok is False

    w.steps[1] = ("b", lambda: calls.append("b") or 2)
    w.resume_from(1)
    assert calls == ["a", "b", "c"]


def test_resume_cannot_skip_or_repeat_side_effect():
    """只有最近失败的那一步可续跑。历史同时保留失败与后来成功的两次尝试。"""
    import pytest
    from myagentflow.plans.workflow import Workflow

    calls = []
    flow = Workflow("入库", [("审阅", lambda: calls.append("审阅")),
                            ("写入", lambda: 1 / 0), ("通知", lambda: calls.append("通知"))])
    flow.run()
    for wrong in (0, 2, -1):
        with pytest.raises(ValueError):
            flow.resume_from(wrong)
    flow.steps[1] = ("写入", lambda: calls.append("写入"))
    assert [r.ok for r in flow.resume_from(1)] == [True, False, True, True]
    with pytest.raises(ValueError):
        flow.resume_from(1)
    assert calls == ["审阅", "写入", "通知"]


def test_compile_plan_validates_before_side_effects():
    """先声明终点再声明起点，验证执行按依赖排序；依赖缺失、成环或函数缺失均不运行。"""
    import pytest
    from myagentflow.plans.parser import Step, parse
    from myagentflow.plans.workflow import Workflow

    called = []
    actions = {"s1": lambda: called.append("发布"), "s2": lambda: called.append("审阅")}
    plan = parse("- [ ] 发布 depends: 审阅\n- [ ] 审阅")
    flow = Workflow.from_plan("上线", plan, actions)
    assert called == []
    assert [item.name for item in flow.run()] == ["审阅", "发布"]
    assert called == ["审阅", "发布"]
    for invalid in ([Step("s1", "发布", ["missing"])],
                    [Step("s1", "发布", ["s2"]), Step("s2", "审阅", ["s1"])],
                    [Step("s3", "未实现")], [Step("s1", "一"), Step("s1", "二")]):
        with pytest.raises(ValueError):
            Workflow.from_plan("无效定义", invalid, actions)
    assert called == ["审阅", "发布"]


def test_plan_inputs_isolate_siblings_history_and_retries():
    """同名节点使用不同 ID；失败动作先修改输入，以便检出重试或兄弟节点串写。"""
    import pytest
    from myagentflow.plans.parser import Step
    from myagentflow.plans.workflow import Workflow

    writes, attempts, seen = [], [], []
    plan = [Step("doc", "取数"), Step("hidden", "取数"), Step("draft", "草稿", ["doc"]),
            Step("review", "审阅", ["doc"]), Step("end", "合并", ["draft", "review"])]

    def produce():
        """记录生产者副作用并返回可变数据，供恢复时核对是否重复执行。"""
        writes.append("写入")
        return {"rows": [len(writes)]}

    def draft(inputs):
        """先修改自己的输入副本再故意失败，检验重试读取独立成功快照。"""
        assert set(inputs) == {"doc"}
        rows = inputs["doc"]["rows"]
        attempts.append(tuple(rows))
        rows.append(99)
        if len(attempts) == 1:
            raise RuntimeError("模拟中断")
        return rows

    def review(inputs):
        """保存兄弟节点实际看到的数据，检验另一消费者的修改未泄漏。"""
        seen.append(inputs)  # 成功节点也可以产出 None。

    actions = {"doc": produce, "hidden": lambda: "其他数据", "draft": draft, "review": review,
               "end": lambda deps: dict(deps)}
    flow = Workflow.from_plan("成稿", plan, actions, input_steps={"draft", "review", "end"})
    plan[2].depends.clear()  # 发布后的接线不再依赖可变的原始计划。
    history = flow.run()
    assert not history[-1].ok and history[-1].error == "模拟中断"
    assert seen == [] and writes == ["写入"]
    history[0].output["rows"].clear()  # 历史向读者开放，缓存必须单独持有。
    failed_index = flow.failed_index  # 读取执行游标，历史中可以有多轮尝试。
    assert failed_index == 2
    with pytest.raises(ValueError):
        flow.resume_from(0)
    history = flow.resume_from(failed_index)
    assert history[-1].output == {"draft": [1, 99], "review": None}
    assert attempts == [(1,), (1,)] and seen == [{"doc": {"rows": [1]}}]
    assert writes == ["写入"]
    with pytest.raises(ValueError):
        flow.resume_from(failed_index)
    # run 明确重启整轮，历史追加，旧产物不能影响第二轮。
    previous_length = len(history)
    assert flow.run()[-1].output == {"draft": [2, 99], "review": None}
    assert len(flow.history) == previous_length + len(plan)
    assert writes == ["写入", "写入"]
    assert flow.failed_index is None


def test_input_protocol_is_opt_in_and_checked_before_execution():
    """显式输入节点接收字典；旧动作仍零参数调用，无效绑定在执行前拒绝。"""
    import pytest
    from myagentflow.plans.parser import Step
    from myagentflow.plans.workflow import Workflow

    called = []
    plan = [Step("x", "根")]
    assert Workflow.from_plan("根", plan, {"x": lambda deps: deps},
                              input_steps={"x"}).run()[0].output == {}
    # 可选参数的旧函数仍以零参数调用；不会靠捕获 TypeError 再执行一遍。
    assert Workflow.from_plan("旧", plan, {"x": lambda value=3: value}).run()[0].output == 3
    for selected in ({"missing"}, {"x"}):
        with pytest.raises(ValueError):
            Workflow.from_plan("坏定义", plan, {"x": lambda: called.append(1)},
                               input_steps=selected)
    assert called == []


def test_failed_parent_blocks_consumers_across_multiple_retries():
    """前置连续失败时消费者不能运行，前置成功后才传递其零值产物。"""
    from myagentflow.plans.parser import Step
    from myagentflow.plans.workflow import Workflow

    calls = []
    def flaky():
        """前两次故意失败，第三次返回零；零值同样是有效产物。"""
        calls.append("parent")
        if len(calls) < 3:
            raise ValueError("暂不可用")
        return 0

    flow = Workflow.from_plan("重试", [Step("p", "前置"), Step("c", "消费", ["p"])],
                              {"p": flaky, "c": lambda d: calls.append(d["p"])},
                              input_steps={"c"})
    assert not flow.run()[-1].ok
    assert not flow.resume_from(0)[-1].ok
    assert calls == ["parent", "parent"]
    assert flow.resume_from(0)[-1].ok
    assert calls == ["parent", "parent", "parent", 0]
```

### 同名动作的收据与菱形图的依赖产物

在原测试旁创建以下文件，保留两个入口各自的观测值。

新建 `my-agent-flow/backend/tests/chapters/test_workflow_plan_entry.py`

```python
# my-agent-flow/backend/tests/chapters/test_workflow_plan_entry.py
"""一、文件说明
    07.3 内存工作流发布的公开契约。

二、覆盖
    test_publication_never_runs_ambiguous_actions()  把有二义性的文本送入发布路径，验证动作收据为空。
    test_valid_diamond_supplies_outputs_once()  绑定可观测的动作并执行，核对共享根调用次数与消费者输入。

三、运行
    uv run pytest tests/chapters/test_workflow_plan_entry.py -q
"""
import pytest
from myagentflow.plans.parser import parse
from myagentflow.plans.workflow import Workflow


def test_publication_never_runs_ambiguous_actions():
    """把有二义性的文本送入发布路径，验证动作收据为空。"""
    receipts = []
    actions = {k: (lambda key=k: receipts.append(key)) for k in ("s1", "s2", "s3")}
    with pytest.raises(ValueError, match="歧义"):
        Workflow.from_plan("发布", parse("- [ ] 审阅\n- [ ] 审阅\n- [ ] 发布 depends: 审阅"),
                           actions).run()
    assert receipts == []


def test_valid_diamond_supplies_outputs_once():
    """绑定可观测的动作并执行，核对共享根调用次数与消费者输入。"""
    receipts = []
    def action(key):
        """为指定节点绑定收据记录函数，使每份产物都能追溯到生产者。"""
        def capture(deps):
            """保存本次实际收到的前置字典，并返回当前节点的产物。"""
            receipts.append((key, dict(deps)))
            return key
        return capture

    plan = parse("- [ ] 合并 depends: 左, s3\n- [ ] 左 depends: 根\n"
                 "- [ ] 右 depends: s4\n- [ ] 根")
    actions = {step.id: action(step.id) for step in plan}
    flow = Workflow.from_plan("合并", plan, actions, input_steps=set(actions))
    assert receipts == []
    assert all(r.ok for r in flow.run())
    assert dict(receipts) == {"s4": {}, "s2": {"s4": "s4"}, "s3": {"s4": "s4"},
                              "s1": {"s2": "s2", "s3": "s3"}}
    assert len(receipts) == 4 and receipts[0][0] == "s4" and receipts[-1][0] == "s1"
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch07_03_workflow.py tests/chapters/test_workflow_plan_entry.py -q
```

预期 8 项通过。若消费者缺一个位置参数，检查它的 ID 是否在 input_steps；若字典少键，核对 depends 里的直接前置 ID。若重试看到被改过的列表，分别检查发布产物与取入参两处深拷贝。恢复下标是本轮拓扑执行位置，多次尝试后不能用 history 行数计算。

## 5. 完整化与边界

同一对象由一个调用者串行驱动。成功记录前若外部写入已发生又抛错，重试失败步仍可能重复该写入；业务幂等键见 07.6。重新创建 Workflow、跨进程接管、并发调度、异步动作、全局恰好一次与画布发布仍需独立实现。扩展恢复时要一起持久化运行 ID、定义版本、成功节点 ID 和可还原的产物。
