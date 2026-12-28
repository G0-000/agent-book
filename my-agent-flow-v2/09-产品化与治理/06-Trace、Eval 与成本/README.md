# 第 09.6 章　Trace、Eval 与成本

[学习卡 09.6](%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.6.md)

[章节目录](../README.md#章节) · [接口权限与可观测评估](../../知识进阶/09-接口权限与可观测评估.md)

一次本地运行产生了业务文件，怎么知道时间花在模型、工具还是归档？本章为三个步骤计时，将状态和用量来源写成一条可按 `run_id` 找回的 JSONL。随后用固定 Eval 用例检查输出约束。工程沿用 07.1 指定的第二工程基线至 09.5 的同一目录，所有命令在 `my-agent-flow/backend` 执行。

## 用一条运行记录串起诊断

旧笔记 test_trace 的“设计思想”用一次 run 下的多个事件还原时序。这里按 run_id 找回本地 JSONL，先找错误终态或耗时突出的 span，再核对相应业务文件。评估另有分母和判定标准；某次运行很快仍有可能答错。 [按运行查事件](../../../agent-flow/doc-code/tests/test_trace.md)

## 1. 沿一次调用读 EvoFlow

2026-12-28 核对 EvoFlow `400459d13`。先看实际入口，再看一次事件如何成为可查的行。

| 阅读顺序 | 数据何时变化 | 教学落点与边界 |
|---|---|---|
| [lead_agent/agent.py](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L2033) → [lg_blind_span_patch.py](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/observability/lg_blind_span_patch.py#L76) | 编译图包装器在流入口、第一次 yield 和退出埋点；用 `perf_counter()` 算间隔，退出事件在 finally 中发出。 | `trace.py` 只包装显式的本地阶段。一次阶段结束与第一次可见输出是两种观测。 |
| [run_latency_trace.py](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/observability/run_latency_trace.py#L595) → [recorder.py](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/observability/recorder.py#L157) → [sqlite_store.py](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/observability/sqlite_store.py#L472) | 事件带发生时刻和 thread；可附 trace_id。队列交给持久化函数，满时可丢；后者从行里取可选 run_id，record_trace_event 经配置开关调用 insert_trace_event 并提交 SQLite。 | `Trace.dump()` 只产生 JSON，`demo.py` 负责单写者 JSONL。教学实现没有后台队列或数据库；上游的 trace_id 和可选 run_id 也不能互换。 |
| [工具中间件](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/agents/middlewares/tool_error_handling_middleware.py#L874) → [record_tool_invocation](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/observability/recorder.py#L180) → [insert_tool_invocation](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/observability/sqlite_store.py#L569) → [Gateway 工具列表](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/gateway/routers/observability.py#L390) | 中间件包住 handler，这条路径以墙钟相减；有 thread 时可记运行标识、结果状态和执行时长，读取侧按状态、时长等筛选。原仓可保存更多输入输出。 | 本章用可注入单调钟，主动缩小可写属性，`find_runs` 只按完整标识查本地文件。 |
| [eval_engine.py](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/eval/eval_engine.py#L549) · [usage_ledger.py](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/usage_ledger.py#L249) | 评估执行与用量入账有各自入口。 | `eval/runner.py` 只算固定规则通过率；`Trace.add_tokens(n)` 只累加调用方明确取得的 token 数。 |

旧版[诊断笔记](../../../my-agent-flow/11-身份组织与运维治理/04-Trace日志诊断与成本.md)把「完整时间线＋费用」作为学习目标，图中写了双参数计数与带参数导出。当前仿写入口是 `add_tokens(n)` 和 `dump()`。阅读 [agent-learning 20.5](../../../agent-learning/chapter_20_evaluation/05_observability.md) 的「支柱一：结构化日志」「支柱二：链路追踪」「支柱三：监控指标」，留意同一个工具名如何同时回答“哪一次调用失败”和“最近有多少失败”这两个不同问题。这决定了我们保留每阶段的状态，把跨样本聚合留给后续分析。

## 2. 写代码前，先定观测口径

**日志、Trace 和指标。** 一条日志回答某个时刻发生了什么。一次 Trace 用关联标识把相关工作串起来，Span 描述一段有起止的操作。指标把多个观测按明确口径归集，例如一次运行只给错误率的分子贡献 0 或 1。本例只有同一进程中的顺序阶段；标准分布式追踪还要传递上下文和父子标识。[OpenTelemetry 的 Trace 概念](https://opentelemetry.io/docs/concepts/signals/traces/)

**计时。** 墙钟适合回答“何时发生”，系统校时可能令读数倒退。单调钟没有日历意义，同一时钟两次读数的差才是持续时间。以秒取样，乘 1000 得毫秒，导出保留一位小数。结束点 `0` 合法，`None` 表示尚无结束点；读未结束快照只给 `ms: null`。若计时器倒退，把差值截成零会把采集失败混同于同刻结束。[Python 单调时钟](https://docs.python.org/3/library/time.html#time.monotonic)

**退出与异常。** 正常返回记 `ok`；异步任务收到 `asyncio.CancelledError` 记 `cancelled`；其余抛出记 `error`。记录业务结果后继续抛出原对象，调用者才能按取消或失败走各自路径。进入阶段时需要合法起点；结束时读钟错误只使 `ms` 缺测，同时置 `clock_error: true`，仍能看见业务结果。字段值属于本章约定。[Python 取消异常](https://docs.python.org/3/library/asyncio-exceptions.html#asyncio.CancelledError)

**属性与隐私。** 系统生成 `run_id/tokens` 和阶段的 `name/ms/status/clock_error`。业务属性只进入 `attributes`。仅允许 `usage_source` 是字面值 `fixture` 或 `provider`（最多 8 个字符），以及 `attempt` 是 1–100 的普通整数。最多两个字段，其他键、错误类型、嵌套对象、超长文本直接舍弃，不调用它们的字符串方法。输入、输出、异常全文、密码及访问令牌都不进入诊断。标识要由代码或 UUID 生成；格式检查不能识别伪装成合法标识的秘密，业务文本也不能拿来命名阶段。

**质量、延迟和费用。** Eval 的分母是固定用例总数，失败仍占一个样本；某个关键词命中只能证明片段存在。比较延迟要固定版本与任务，区分整次请求和单阶段，报告窗口、成功/错误/取消各多少、缺测多少、分位数算法和参与样本数。只有一次模型步骤时只能报告这一次的毫秒数。示例模型返回 7 个教学 token，没有真实服务用量拆分、价格版本、折扣或币种，无法据此对账。本章不算 p95，也不把缺测当 0。

## 3. 从 09.5 的目录继续 {#implementation}

本章新增或完整保存以下五个文件。若从空目录开始，先按 07.1 的第二工程基线和 07.1 起的各章正文依次保存到 09.5；09.7 与 10 篇不提供本章依赖。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/
│   ├── observability/trace.py
│   ├── observability/demo.py
│   └── eval/runner.py
└── tests/chapters/
    ├── test_trace_integrity.py
    └── test_ch11_05_eval.py
```

### 3.1 保存阶段、计时和字段边界

先读 `Trace.span` 的进入、抛出、finally 三处，再跟到 `Span.record`。手工构造 `Span(name, start, end, meta)` 仍接受原位置参数；起止必须是绝对值不超过 1e300 的有限普通数且同源、非倒序，否则抛出 `ValueError`。手工闭合区间缺少业务退出证据，状态为 `unknown`。按原方式调用 `span(name=...)`、`add_tokens(n)`、`dump()`，总量和原有字段仍可读。旧的任意元数据平铺方式取消：要读允许的值，改读 `attributes`。重复提供 Python 形参 `name` 会在调用处报错；手工 meta 内的同名键会被丢弃。这里的稳定性指连续读取同一状态；显式修改对象或新增阶段自然形成新的快照。

my-agent-flow/backend/packages/harness/myagentflow/observability/trace.py

```python
"""一、文件说明
    单进程 Trace 收集顺序阶段。计时、业务结果、应用属性分开编码。

二、目录结构
    observability/
    ├── trace.py  ← 本文件：记录与导出
    └── demo.py   固定模型、工具和归档示例

三、关键方法
    Span.ms       计算同一单调时钟上的毫秒差
    Trace.span    随业务退出收尾
    Trace.add_tokens / dump    累加计数 / 导出安全快照
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field


def _label(value: str) -> str:
    """只接受调用方生成的短标识；错误消息不回显输入。"""
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value):
        raise ValueError("expected a short diagnostic identifier")
    return value


def _tokens(value: int) -> int:
    """校验非负 64 位有符号整数范围，排除布尔值。"""
    if type(value) is not int or not 0 <= value <= 2**63 - 1:
        raise ValueError("invalid token count")
    return value


def _attributes(meta: object) -> dict:
    """只复制两个封闭字段，不序列化或转字符串未知对象。"""
    safe = {}
    if type(meta) is dict:
        for key, value in meta.items():
            if type(key) is not str:
                continue
            if key == "usage_source" and type(value) is str and value in ("fixture", "provider"):
                safe[key] = value
            if key == "attempt" and type(value) is int and 1 <= value <= 100:
                safe[key] = value
    return safe


def _tick(value: float) -> float:
    """校验时钟读数；极大整数和非有限浮点数均不能进入 JSON。"""
    if type(value) not in (int, float) or not -1e300 <= value <= 1e300:
        raise ValueError("invalid clock reading")
    return float(value)


def _milliseconds(start: float, end: float) -> float:
    """拒绝倒序区间，保留零结束点与零耗时。"""
    elapsed = (_tick(end) - _tick(start)) * 1000
    if elapsed < 0:
        raise ValueError("clock moved backwards")
    return elapsed


@dataclass
class Span:
    """支持手工传入起止秒数；单凭结束点无法推断业务成功。"""

    name: str
    start: float = field(default_factory=time.monotonic)
    end: float | None = None
    meta: dict = field(default_factory=dict)
    _outcome: str | None = field(default=None, init=False, repr=False)
    _clock_error: bool = field(default=False, init=False, repr=False)

    def __post_init__(self) -> None:
        """在入口清理属性，并检查手工提供的区间。"""
        _label(self.name)
        _tick(self.start)
        if self.end is not None:
            _milliseconds(self.start, self.end)
        self.meta = _attributes(self.meta)

    @property
    def ms(self) -> float | None:
        """缺少结束点时返回 None；读取本身不再采时。"""
        return None if self.end is None else _milliseconds(self.start, self.end)

    @property
    def status(self) -> str:
        """报告实际退出原因，或手工区间的未结束 / 结果未知。"""
        return self._outcome or ("open" if self.end is None else "unknown")

    def _finish(self, outcome: str, clock: Callable[[], float]) -> None:
        """收尾只采时；时钟故障留标记，避免掩盖业务退出原因。"""
        self._outcome = outcome
        with suppress(Exception):  # 计时器故障只使这一次耗时缺测。
            end = clock()
            _milliseconds(self.start, end)
            self.end = end
            return
        self.end = None
        self._clock_error = True


    def record(self) -> dict:
        """在输出边界重新过滤可变属性，仅导出系统字段及允许的值。"""
        ms = self.ms
        return {"name": _label(self.name), "ms": None if ms is None else round(ms, 1),
                "status": self.status, "clock_error": self._clock_error,
                "attributes": _attributes(self.meta)}


@dataclass
class Trace:
    """一次运行的顺序阶段与 token 总数。clock 仅接受关键字注入。"""

    run_id: str
    spans: list[Span] = field(default_factory=list)
    tokens: int = 0
    clock: Callable[[], float] = field(default=time.monotonic, kw_only=True, repr=False)

    def __post_init__(self) -> None:
        """在开始工作前验证标识与初始计数。"""
        _label(self.run_id)
        _tokens(self.tokens)

    @contextmanager
    def span(self, name: str, **meta: object) -> Iterator[Span]:
        """登记阶段；区分 asyncio 取消与其他异常，原对象继续传播。"""
        span = Span(name, start=self.clock(), meta=meta)
        self.spans.append(span)
        outcome = "ok"
        try:
            yield span
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        except BaseException:
            outcome = "error"
            raise
        finally:
            span._finish(outcome, self.clock)

    def add_tokens(self, n: int) -> None:
        """整次增量校验通过才更新总数。"""
        self.tokens = _tokens(_tokens(self.tokens) + _tokens(n))

    def dump(self) -> str:
        """导出一条 JSON；读取不会结束阶段，也不会重新采时。"""
        return json.dumps({"run_id": _label(self.run_id), "tokens": _tokens(self.tokens),
                           "spans": [span.record() for span in self.spans]},
                          ensure_ascii=False, allow_nan=False)
```

### 3.2 串起模型替身、工具和归档

入口创建一个新标识。替身返回业务值及用量，工具取值的长度，归档以独占创建写下结果。模型 span 上的 `usage_source` 解释这 7 个 token 从哪来。成功或业务异常退出都尝试追加诊断；若编码也失败，原业务异常只加一条固定附注。正常完成后的导出失败会直接报告给调用者。JSONL 面向本地单写者，无并发写入、崩溃原子性或跨主机保证。

my-agent-flow/backend/packages/harness/myagentflow/observability/demo.py

```python
"""一、文件说明
    用一个固定返回值的模型替身演示阶段归因。业务产物和诊断文件独立。

二、目录结构
    observability/
    ├── trace.py  记录阶段、属性与用量
    └── demo.py   ← 本文件：本地运行和按 run_id 查阅

三、关键方法
    run_local      调用替身、工具并写产物，退出时追加诊断
    find_runs      按完整运行标识读 JSONL
    main           新建一次运行，或查询已有记录
"""
from __future__ import annotations

import argparse
import json
from contextlib import suppress
from pathlib import Path
from uuid import uuid4

from .trace import Trace


def fixed_model() -> tuple[str, int]:
    """返回固定业务数据和随响应给出的教学用量。"""
    return "delta", 7


def _append_trace(directory: Path, trace: Trace) -> None:
    """先完成序列化，再往单写者 JSONL 追加一整行。"""
    line = trace.dump()
    with (directory / "runs.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(line + "\n")


def _export_failed_run(directory: Path, trace: Trace, original: BaseException) -> None:
    """优先传播原业务异常；诊断也失败时留下固定附注。"""
    with suppress(Exception):
        _append_trace(directory, trace)
        return
    original.add_note("trace export failed")


def run_local(directory: Path, trace: Trace) -> None:
    """执行三个实际步骤；双重失败时在原业务异常上加固定诊断。"""
    directory.mkdir(parents=True, exist_ok=True)
    try:
        with trace.span("model", usage_source="fixture"):
            value, count = fixed_model()
            trace.add_tokens(count)
        with trace.span("tool"):
            size = len(value)
        archive = directory / f"{trace.run_id}.txt"
        with trace.span("archive"), archive.open("x", encoding="utf-8") as stream:
            stream.write(f"{size}\n")
    except BaseException as original:
        _export_failed_run(directory, trace, original)
        raise
    _append_trace(directory, trace)


def find_runs(directory: Path, run_id: str) -> list[dict]:
    """逐行解码，按完整标识取本机示例的匹配记录。"""
    with (directory / "runs.jsonl").open(encoding="utf-8") as stream:
        return [row for line in stream if (row := json.loads(line))["run_id"] == run_id]


def main() -> None:
    """默认生成唯一标识并回读；--find 只查询已写入的标识。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--find")
    args = parser.parse_args()
    run_id = args.find
    if run_id is None:
        run_id = uuid4().hex
        run_local(args.directory, Trace(run_id))
    print(json.dumps(find_runs(args.directory, run_id), ensure_ascii=False))


if __name__ == "__main__":
    main()
```

运行一次，打印按新标识回读的一条记录。顺序应为 model、tool、archive，状态均为 ok。实际毫秒数随机器变化，短步骤可能显示 0.0。

```bash
uv run python -m myagentflow.observability.demo tmp/ch09-trace
```

### 3.3 单独计算固定用例的通过率

为什么先验题？原实现用 `all` 检查所有片段。给它零个片段时，循环一次也不执行，于是空约束和 `None` 竟得到 1/1。给空集指定分母 1 同样掩盖了配置错误。先构造题，再运行，最后判分。公开题号、提示和每个片段都须为非空白文本；无约束、空批、重复题号及错误元素在答题前抛出 ValueError。片段列表会复制为不可变元组。给 score 传非 Case，或给 run 传非序列／不可调用对象会抛 TypeError。

一次有效执行固定分母：非空文本缺片段记 mismatch，空白或非文本记 invalid_answer，回答回调抛普通异常记 answer_failed。score 直接返回布尔值，run 另外保留失败类别。取消和系统中断向上传播，此时没有完成的批报告。用例名是公开的合成标识，请勿写入业务数据。评测器会继续跑余下用例；发生异常的单条结果只存固定类别 `answer_failed`。评测用例的名字也使用测试人员预先给出的标签。Trace 在业务边界原样传播异常，Eval 在一批独立试题的边界隔离单条失败，两层的调用者不同。

my-agent-flow/backend/packages/harness/myagentflow/eval/runner.py

```python
# my-agent-flow/backend/packages/harness/myagentflow/eval/runner.py
"""一、文件说明
    执行前验证整批题目。执行中隔离回答函数的普通异常，保留每题的分母。

二、目录结构
    eval/runner.py ← 本文件：用例契约、单题执行、片段汇总。

三、关键方法
    Case 固定题号、输入和片段。
    evaluate_one 只向被评函数提供提示，给判定器提供回答。
    score 检查有意义的片段约束。
    run 校验题集并汇总逐题结果。
"""

from collections.abc import Callable, Sequence
from concurrent.futures import CancelledError
from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    """公开题号和非空提示对应至少一条非空片段约束。"""

    name: str
    prompt: str
    must_contain: tuple[str, ...] = ()

    def __post_init__(self):
        """构造时冻结规则；兼容以列表给出片段的调用者。"""
        if not all(type(s) is str and s.strip() for s in (self.name, self.prompt)):
            raise ValueError("invalid case metadata")
        if not isinstance(self.must_contain, (tuple, list)) or not self.must_contain:
            raise ValueError("missing constraints")
        if not all(type(s) is str and s.strip() for s in self.must_contain):
            raise ValueError("invalid constraint")
        object.__setattr__(self, "must_contain", tuple(self.must_contain))


def score(case: Case, answer: object) -> bool:
    """只有非空文本可能命中全部片段；无效题目属于配置错误。"""
    if not isinstance(case, Case):
        raise TypeError("invalid case")
    return (
        type(answer) is str
        and bool(answer.strip())
        and all(fragment in answer for fragment in case.must_contain)
    )


def evaluate_one(prompt: str, answer_fn: Callable, judge: Callable[[str], str]) -> str:
    """捕获边界只包住被评实现；判定器自身的程序错误留给调用者处理。"""
    try:
        answer = answer_fn(prompt)
    except CancelledError:
        raise
    except Exception:
        return "answer_failed"
    if type(answer) is not str or not answer.strip():
        return "invalid_answer"
    return judge(answer)


def run(cases: Sequence[Case], answer_fn: Callable[[str], object]) -> dict:
    """先快照并校验整批，再按输入顺序统计，失败也占一个样本。"""
    if not isinstance(cases, Sequence) or not callable(answer_fn):
        raise TypeError("invalid evaluation configuration")
    batch = tuple(cases)
    if not batch or not all(isinstance(case, Case) for case in batch):
        raise ValueError("invalid case batch")
    if len({case.name for case in batch}) != len(batch):
        raise ValueError("duplicate case id")

    results = []
    for case in batch:
        reason = evaluate_one(
            case.prompt,
            answer_fn,
            lambda a, c=case: "pass" if score(c, a) else "mismatch",
        )
        row = {"name": case.name, "ok": reason == "pass"}
        if reason != "pass":
            row["error"] = reason
        results.append(row)
    passed = sum(row["ok"] for row in results)
    return {
        "total": len(batch),
        "passed": passed,
        "rate": round(passed / len(batch), 3),
        "results": results,
    }
```

## 4. 用反例验收

先保存两个测试文件，再进入本节命令。先试着预判：若监测程序既看到业务失败又写不出诊断，调用方应当收到哪一个对象？

my-agent-flow/backend/tests/chapters/test_trace_integrity.py

```python
"""一、文件说明
    09.6 从时钟、业务退出、JSON 字段和本地文件四个边界检查阶段记录。

二、覆盖
    test_clock_and_snapshot        墙钟倒退、未结束与稳定快照
    test_direct_interval           手工零结束点、未知结果和倒序区间
    test_invalid_input             非法时刻、标识和没有元数据的手工记录
    test_attributes                保留字段冲突、封闭值域、可变字段复核
    test_token_contract            非法增量与溢出不会污染累计值
    test_business_exit             错误与取消均保留原对象
    test_task_cancel               真实任务在等待点取消也能收尾
    test_close_clock_failure       计时器失效独立于业务结果
    test_local_chain               两次运行的业务产物、用量来源和精确查询
    test_double_failure            归档与诊断同时失败仍抛原异常

三、运行
    uv run pytest tests/chapters/test_trace_integrity.py -q
"""
import asyncio
import json
import time

import pytest
from myagentflow.observability import demo
from myagentflow.observability.trace import Span, Trace


def ticks(*values):
    """构造只按给定次序报时的单调钟；多读一次就会失败。"""
    return iter(values).__next__


def test_clock_and_snapshot(monkeypatch):
    """墙钟回拨；开始和结束只各采单调钟一次。"""
    assert Trace("default").clock is time.monotonic
    monkeypatch.setattr(time, "time", ticks(100, 90))
    trace = Trace("r1", clock=ticks(-0.125, 0))
    with trace.span(name="work") as span:
        assert time.time() == 100
        assert span.ms is None
        first = trace.dump()
        assert first == trace.dump()
        assert json.loads(first)["spans"][0]["status"] == "open"
        assert time.time() == 90
    assert span.end == 0 and span.ms == 125
    final = trace.dump()
    assert final == trace.dump()
    assert json.loads(final)["spans"] == [
        {"name": "work", "status": "ok", "ms": 125, "attributes": {}, "clock_error": False}]


def test_direct_interval():
    """零既可作结束也可作起点；手工闭合区间没有业务结果。"""
    assert Span("work", -1, 0).ms == 1000
    assert Span("work", 0, 0).ms == 0
    assert Span("work", 0, 0).status == "unknown"
    assert Span("work", 0).status == "open"
    with pytest.raises(ValueError, match="backwards"):
        Span("work", 100, 90)


def test_invalid_input():
    """拒绝非有限时刻和越界标识；不接受自由文本属性容器。"""
    for bad in (False, "0", float("nan"), float("inf"), 10**400):
        with pytest.raises(ValueError):
            Span("work", start=bad)
        with pytest.raises(ValueError):
            Span("work", start=0, end=bad)
    for label in ("", "x" * 65, "multi\nline", "../other"):
        with pytest.raises(ValueError):
            Trace(label)
        with pytest.raises(ValueError):
            Span(label)
    assert Span("work", 0, meta=["password"]).record()["attributes"] == {}


def test_attributes():
    """未知、保留、越界和不可编码的值都在输出前丢弃。"""
    collision = {"name": "wrong", "ms": -99, "run_id": "wrong", "status": "wrong",
                 "tokens": 99, "clock_error": True, "attributes": {"secret": "wrong"}}
    raw = {**collision, "usage_source": "fixture", "attempt": 100,
           "prompt": "private prompt", "output": "private output",
           "password": "private password", "token": "private token", "bad": object()}
    span = Span("actual", 1, 2, raw)
    trace = Trace("r2", [span], 3)
    assert json.loads(trace.dump()) == {"run_id": "r2", "tokens": 3, "spans": [
        {"name": "actual", "ms": 1000, "status": "unknown", "clock_error": False,
         "attributes": {"usage_source": "fixture", "attempt": 100}}]}
    for bad in (None, object(), True, 0, 101, "x" * 500, {"password": "bad"}):
        span.meta.update(usage_source=bad, attempt=bad, prompt=object())
        assert json.loads(trace.dump())["spans"][0]["attributes"] == {}
    trace = Trace("r3", clock=ticks(1, 2))
    with trace.span("tool", ms=-99, status="wrong", attempt=1, usage_source="provider"):
        pass
    assert json.loads(trace.dump())["spans"][0] == {
        "name": "tool", "status": "ok", "ms": 1000, "clock_error": False,
        "attributes": {"attempt": 1, "usage_source": "provider"}}


def test_token_contract():
    """校验初值、零增量、普通累计和 64 位溢出。"""
    trace = Trace("count")
    for n in (0, 2, 3):
        trace.add_tokens(n)
    for bad in (True, -1, 2.5, "3", None, 2**63):
        with pytest.raises(ValueError):
            trace.add_tokens(bad)
        with pytest.raises(ValueError):
            Trace("count", tokens=bad)
        assert trace.tokens == 5
    trace.add_tokens(2**63 - 1 - 5)
    with pytest.raises(ValueError):
        trace.add_tokens(1)
    assert trace.tokens == 2**63 - 1


@pytest.mark.parametrize(("error", "status"), [
    (ValueError("private prompt"), "error"), (asyncio.CancelledError("private token"), "cancelled")])
def test_business_exit(error, status):
    """同一个异常越过阶段；结果和耗时保留，异常文本不进 JSON。"""
    trace = Trace("fail", clock=ticks(1, 1.25))
    with (
        pytest.raises(type(error)) as caught,
        trace.span("tool", output=object(), usage_source=object()),
    ):
        raise error
    assert caught.value is error
    assert "private" not in trace.dump()
    assert json.loads(trace.dump())["spans"] == [
        {"name": "tool", "ms": 250, "status": status, "attributes": {}, "clock_error": False}]


@pytest.mark.asyncio
async def test_task_cancel():
    """任务进入等待点后由调用方取消，用事件同步代替等待固定时长。"""
    trace = Trace("task", clock=ticks(0, 0))
    started = asyncio.Event()

    async def work():
        """通知调用方已进入阶段，随后保持可取消的等待。"""
        with trace.span("tool"):
            started.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(work())
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert task.cancelled()
    assert trace.spans[0].status == "cancelled" and trace.spans[0].ms == 0


def test_close_clock_failure():
    """回退与读钟异常都使耗时缺测，不会伪造零或替换业务错误。"""
    for clock in (ticks(2, 1), ticks(2)):
        trace = Trace("clock", clock=clock)
        error = RuntimeError("original")
        with pytest.raises(RuntimeError) as caught, trace.span("tool"):
            raise error
        assert caught.value is error
        assert json.loads(trace.dump())["spans"] == [
            {"name": "tool", "status": "error", "ms": None, "attributes": {}, "clock_error": True}]


def test_local_chain(tmp_path):
    """两个 run 在同一 JSONL 中精确匹配；产物属于归档文件。"""
    for run_id in ("run-a", "run-ab"):
        demo.run_local(tmp_path, Trace(run_id, clock=ticks(1, 1.25, 2, 2.5, 3, 4)))
    assert demo.find_runs(tmp_path, "run") == []
    row, = demo.find_runs(tmp_path, "run-a")
    assert row["run_id"] == "run-a" and row["tokens"] == 7
    assert [(s["name"], s["status"], s["ms"]) for s in row["spans"]] == [
        ("model", "ok", 250), ("tool", "ok", 500), ("archive", "ok", 1000)]
    assert row["spans"][0]["attributes"] == {"usage_source": "fixture"}
    assert (tmp_path / "run-a.txt").read_text() == "5\n"
    assert "delta" not in (tmp_path / "runs.jsonl").read_text()
    with pytest.raises(FileExistsError):
        demo.run_local(tmp_path, Trace("run-a"))
    assert demo.find_runs(tmp_path, "run-a")[-1]["spans"][-1]["status"] == "error"


def test_double_failure(tmp_path, monkeypatch):
    """模拟业务失败叠加 JSON 编码失败；业务异常按原对象返回。"""
    problem = KeyError("business secret")

    def broken_model():
        """抛出可按身份比对的业务异常。"""
        raise problem

    def broken_dump():
        """让诊断输出失败，验证固定附注且不会落半行。"""
        raise TypeError("private encoding detail")

    trace = Trace("double", clock=ticks(1, 2))
    monkeypatch.setattr(demo, "fixed_model", broken_model)
    monkeypatch.setattr(trace, "dump", broken_dump)
    with pytest.raises(KeyError) as caught:
        demo.run_local(tmp_path, trace)
    assert caught.value is problem and problem.__notes__ == ["trace export failed"]
    assert trace.spans[0].status == "error" and trace.spans[0].ms == 1000
    assert not (tmp_path / "runs.jsonl").exists()
```

my-agent-flow/backend/tests/chapters/test_ch11_05_eval.py

```python
# my-agent-flow/backend/tests/chapters/test_ch11_05_eval.py
"""一、文件说明
    09.6 固定用例评测：通过率与异常隔离。

二、覆盖
    test_eval()  通过率按用例算；模型异常记 error 而不是整体崩。

    test_configuration  整批预检，无效题不执行。
    test_results  区分执行、返回类型与断言错误，保护错误文本。
    test_interrupt  取消和系统中断保留原对象。

三、运行
    uv run pytest tests/chapters/test_ch11_05_eval.py -q
"""

from __future__ import annotations

import asyncio
from concurrent.futures import CancelledError

import pytest
from myagentflow.eval.runner import Case, run, score


def test_eval():
    """通过率按用例算；模型异常记 error 而不是整体崩。"""

    cases = [Case("a", "x", ("你好",)), Case("b", "y", ("再见",))]
    report = run(cases, lambda p: "你好")
    assert report["passed"] == 1 and report["rate"] == 0.5

    def boom(_p):
        """让每个用例失败，检查失败计入分母且响应独立。"""
        raise RuntimeError("model down")

    report = run(cases, boom)
    assert report["passed"] == 0 and all("error" in r for r in report["results"])
    assert report["total"] == len(report["results"]) == 2 and report["rate"] == 0
    assert all(r["error"] == "answer_failed" for r in report["results"])


def test_configuration():
    """晚出现的坏题或重复 ID 也要在调用回答函数之前报错。"""
    with pytest.raises(ValueError):
        run([Case("empty", "p")], lambda _: None)
    for args in [
        ("", "p", ("a",)),
        ("x", None, ("a",)),
        ("x", "p", "a"),
        ("x", "p", [" "]),
        ("x", "p", [1]),
    ]:
        with pytest.raises(ValueError):
            Case(*args)
    terms = ["a"]
    c = Case("a", "p", terms)
    terms.clear()
    assert c.must_contain == ("a",)
    calls = []
    for batch in ([], [c, c], [c, "x"]):
        with pytest.raises(ValueError):
            run(batch, calls.append)
    assert calls == []
    with pytest.raises(TypeError):
        run(None, calls.append)
    with pytest.raises(TypeError):
        run([c], None)
    with pytest.raises(TypeError):
        score(None, "a")


def test_results():
    """四种出口各占一行，重复执行产生相同的可公开报告。"""
    answers = {"ok": "abcd", "miss": "ab", "invalid": None}

    def answer(prompt):
        """缺少映射时生成带私有消息的业务异常。"""
        if prompt not in answers:
            raise KeyError("sensitive sample")
        return answers[prompt]

    cases = [Case(key, key, ("ab", "cd")) for key in (*answers, "down")]
    for invalid in (None, {}, b"abcd", 42, "", " "):
        assert score(cases[0], invalid) is False
    report = run(cases, answer)
    assert report == run(cases, answer)
    assert (report["total"], report["passed"], report["rate"]) == (4, 1, 0.25)
    assert [r.get("error") for r in report["results"]] == [
        None,
        "mismatch",
        "invalid_answer",
        "answer_failed",
    ]
    assert "sensitive" not in str(report)


@pytest.mark.parametrize(
    "exc",
    [CancelledError(), asyncio.CancelledError(), KeyboardInterrupt(), SystemExit()],
)
def test_interrupt(exc):
    """取消和进程级中断必须从批处理传播出去。"""

    def interrupted(_):
        """抛出调用者用来核对身份的同一对象。"""
        raise exc

    with pytest.raises(type(exc)) as caught:
        run([Case("a", "p", ("x",))], interrupted)
    assert caught.value is exc
```

1. 检查计时、属性与退出。固定单调钟让三个步骤分别得到 250、500、1000 ms；另有真实 asyncio 任务在等待点被取消。双重失败检查异常对象身份及固定附注。

```bash
uv run pytest tests/chapters/test_trace_integrity.py -q
```

2. 检查 Eval 分母与隐私。先有一个用例通过，再让两个用例同时失败，后者仍产生两个可判别的结果。

```bash
uv run pytest tests/chapters/test_ch11_05_eval.py -q
```

3. 回归到目前为止的全部章节。

```bash
uv run pytest -q
```

**动手改变一个条件。** 将测试输入中的 `attempt=1` 改为 101，先观察断言如何指出属性消失，再恢复。用首次打印的完整标识作为 `--find` 的值可重查同一记录；部分标识返回空列表。再次用同一标识归档时，独占创建失败，诊断行的末段显示 error。测试全部使用临时目录，数值来自替身或显式时钟。

## 5. 排障与边界

| 观察到的现象 | 如何定位 |
|---|---|
| ms 为 null | 先看状态 open，再看 clock_error。后者要求检查计时器的读数、单位和起止源；0.0 表示测得一个可舍入到零的时长。 |
| 字段消失或出现异常文本 | 查看 attributes 的键和值域；将异常消息或业务文本写入标识会违反调用契约。旧实现的顶层自定义字段应迁移到允许字段。 |
| 业务文件存在但没有对应诊断 | 查导出路径、写入错误和异常附注。导出与业务写入分两步；重试前先确认归档状态。 |
| Eval 通过、业务仍错 | 检查规则是否只命中关键词；把来源支持、工具参数和产物内容拆成可验证的业务断言。 |
| 想把一条慢记录当作 p95 或账单 | 查任务数、缺测数、分组与真实供应商用量。需要真实费率、分布式传递、生产负载或远端导出时，应独立接线验收。 |

### 从本地样本走向离线评估

在 [10.5 离线逐题回归](../../10-综合集成与验收/05-离线逐题回归/README.md#implementation) 中，先冻结题目与门槛，再按相同题号查找回退。把一次失败加入固定数据集，写明输入、预期工具、产物检查和判分规则。比较版本时固定模型参数、提示版本与工具集；分别计算检索、答案、工具轨迹的得分。规则断言可以离线运行，模型裁判还需检查与人工评分的一致性。先看用例数和失败原因，再决定质量是否真的变化。

需要对照现成平台的职责时，可读 LangSmith 的数据集与离线实验，以及 Langfuse 的运行记录与阶段视图。本章所有命令都在本机运行。资料核对日期为 2026-12-28。[LangSmith Evaluation](https://docs.langchain.com/langsmith/evaluation) · [Langfuse Observability](https://langfuse.com/docs/observability/overview)

### 跨章关联：前缀缓存诊断 {#audit-cache-diagnostics-related}

[02.1 前缀缓存命中诊断](../../02-上下文与短期记忆/01-Context%20Window%20与预算/README.md#audit-cache-diagnostics)介绍供应商返回字段及分母。缓存诊断依赖相应来源，本章固定替身只演示用量归属。后续 [10.3 发布与回归](../../10-综合集成与验收/03-发布、回归与运维/README.md#implementation)会沿用本地排障证据。
