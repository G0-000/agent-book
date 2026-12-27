# 第 09.6 章　Trace、Eval 与成本

[章节目录](../README.md#章节) · [agent_learning · 链路追踪、评估与成本](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/05_observability.md)

**知识点**　结构化事件回答一次请求经过哪里，Eval 衡量结果或轨迹是否符合目标，成本记录模型及工具开销。

**动手观察**　为一次仿写运行写下 run_id、一个质量断言和可取得的开销字段，再比较原仓录制器与计费用量表的职责。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线与已完成的前序章节，在 `my-agent-flow/backend` 同一工程中按本页目录树新建/修改文件。01–02 的 `AgentFlowBot` 代码不是本工程依赖；尚未学习的后续章节不作前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/eval/` 中的 `runner.py`。
- `packages/harness/myagentflow/observability/` 中的 `trace.py`。
- `tests/chapters/` 中的 `test_ch11_05_eval.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

把一次运行的 trace、用量与质量评估关联到可复查的记录。

- Trace 串起一次运行，span 表示阶段。
- 用量按模型与时间口径归集。
- Eval 用固定输入和期望行为检查回归，成本与答案质量分别观察。

### 把评估做成可比较的实验

固定数据集版本、模型与参数、提示版本、工具集和评分规则。每次同时记录任务成功率、失败类型、首字与总耗时、输入输出用量；p95必须附样本数。检索、答案与工具轨迹分别评分，规则断言可离线运行，LLM裁判才需要调用模型并校准偏差。[LangSmith评估文档](https://docs.langchain.com/langsmith/evaluation)于2026-12-28复核。没有真实费率与用量数据时只报告计数，不估造账单。

### 原理与调用逻辑：轨迹质量不能由答案关键词代替

Case与score提供低成本回归起点，Trace与Span提供阶段观测。关键词命中可能发生在错误答案中，任务评价还要检查工具选择、参数、来源支持与最终业务状态。

**带着问题实现：** 同一任务固定输入比较不同版本，记录成功率、工具次数、延迟和费用。只记录可观察行为与结果，不依赖模型私有推理；评估模型的评分也需抽样人工校准。

跨章节原理见[《接口权限与可观测评估》](../../知识进阶/09-接口权限与可观测评估.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

读 recorder 到 Gateway 的 observability 入口和 usage_ledger，再到 eval_engine 查看评测执行和判分。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/eval/runner.py` 依次定义 `Case`、`score` 与 `run`；`run` 捕获单条用例异常并继续汇总。运行 `uv run pytest tests/chapters/test_ch11_05_eval.py -q`，检查必需片段全有才通过、缺一个就失败。

answer_fn 是外部回调。单个用例抛错时记录该用例的名称、失败与 error，然后评下一条；失败用例仍计入 total，分母不会因异常变小。

my-agent-flow/backend/packages/harness/myagentflow/eval/runner.py

```python
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    name: str
    prompt: str
    must_contain: tuple[str, ...] = ()

def score(case: Case, answer: str) -> bool:
    """回答是否包含用例要求的全部片段。"""
    return all(k in answer for k in case.must_contain)

def run(cases: list[Case], answer_fn: Callable[[str], str]) -> dict:
    results = []
    for case in cases:
        try:
            ok = score(case, answer_fn(case.prompt))
        except Exception as exc:
            results.append({"name": case.name, "ok": False, "error": str(exc)})
            continue
        results.append({"name": case.name, "ok": ok})
    passed = sum(1 for result in results if result["ok"])
    return {"total": len(results), "passed": passed,
            "rate": round(passed / max(1, len(results)), 3), "results": results}
```

用仿写 trace 记录一个示例阶段，再运行评测组件。编三条固定问题覆盖成功、边界和失败，每条保存期望及实际得分。

仿写代码对照见 [`h:observability/trace.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/observability/trace.py)、[`h:eval/runner.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/eval/runner.py)、[`t:test_ch11_05_eval.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch11_05_eval.py)。

### 按顺序保存本章文件

评估用例记录质量；同一运行的 span 记录持续时间和属性。这两个结果使用不同的分母。

`my-agent-flow/backend/packages/harness/myagentflow/observability/trace.py`

```python
"""Trace：一次运行的耗时与成本。"""
from __future__ import annotations

import json
import time
from contextlib import contextmanager
from dataclasses import dataclass, field


@dataclass
class Span:
    """一段耗时：名称、起止时间、附加字段。"""
    name: str
    start: float = field(default_factory=time.time)
    end: float | None = None
    meta: dict = field(default_factory=dict)

    @property
    def ms(self) -> float:
        return ((self.end or time.time()) - self.start) * 1000


@dataclass
class Trace:
    """一次运行的 span 集合与 token 计数，提供计时的上下文管理器。"""
    run_id: str
    spans: list[Span] = field(default_factory=list)
    tokens: int = 0

    @contextmanager
    def span(self, name: str, **meta):
        s = Span(name=name, meta=meta)
        try:
            yield s
        finally:
            s.end = time.time()
            self.spans.append(s)

    def add_tokens(self, n: int) -> None:
        self.tokens += n

    def dump(self) -> str:
        return json.dumps({
            "run_id": self.run_id,
            "tokens": self.tokens,
            "spans": [{"name": s.name, "ms": round(s.ms, 1), **s.meta} for s in self.spans],
        }, ensure_ascii=False)
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch11_05_eval.py -q
```

可从一次运行找回相关观测，评测结果含可解释的通过条件，为成本声明保留用量单位和记录来源。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch11_05_eval.py`

```python
"""一、文件说明
    11/05 评测：通过率与异常隔离。

二、覆盖
    test_eval()  通过率按用例算；模型异常记 error 而不是整体崩。

三、运行
    uv run pytest tests/chapters/test_ch11_05_eval.py -q
"""

from __future__ import annotations


def test_eval():
    """通过率按用例算；模型异常记 error 而不是整体崩。"""
    from myagentflow.eval.runner import Case, run

    cases = [Case("a", "x", ("你好",)), Case("b", "y", ("再见",))]
    report = run(cases, lambda p: "你好")
    assert report["passed"] == 1 and report["rate"] == 0.5

    def boom(_p):
        raise RuntimeError("model down")

    report = run(cases, boom)
    assert report["passed"] == 0 and all("error" in r for r in report["results"])
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch11_05_eval.py -q
```

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch11_05_eval.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

仿写有轻量 trace 与 eval 组件。真实用量费率、模型账单、多阶段观测与产品 dashboard 各需自己的证据。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。

### 5.1 业界观测与评估工具对照（扩展阅读，非本章实现）

本章的最小 trace/eval 是教学契约。生产中常见三类现成工具，它们不改变本章概念，提供采集或评估设施，仍需设计指标与用例：

| 工具 | 定位 | 官方资料（2026-12-28 查阅） | 与本章的对应 |
|---|---|---|---|
| OpenTelemetry | 供应商中立的 traces/metrics/logs 标准，SDK + OTLP 导出 | <https://opentelemetry.io/docs/what-is-opentelemetry/> | 为 `Trace`/`Span` 提供标准模型；跨服务串联仍需埋点、传播上下文和配置导出 |
| LangSmith | LangChain 官方观测与评估平台，含数据集与回归评测 | <https://docs.langchain.com/langsmith/evaluation> | `eval/runner.py` 的平台版：用例→数据集→回归报告 |
| Langfuse | 开源 LLM 观测与评估，可自托管 | <https://langfuse.com/docs/> | 同上，按开源/自托管与 SaaS 取舍 |

评估方法上，本章用「必须包含片段」的确定性判分；业界还常用 LLM 当裁判（LLM-as-judge）与轨迹评估（检查工具调用序列是否合理），规则式轨迹评估可以离线执行，LLM裁判才需要模型；本章没有实现这两类扩展。EvoFlow 侧的对应观测实现在 `backend/packages/harness/evoflow/observability/cache_metrics.py`（前缀缓存诊断），已在 02.1 与下方跨章关联引用。

## 跨章关联：前缀缓存诊断 {#audit-cache-diagnostics-related}

供应商前缀缓存的命中诊断与风险分类见[02.1 前缀缓存命中诊断](../../02-%E4%B8%8A%E4%B8%8B%E6%96%87%E4%B8%8E%E7%9F%AD%E6%9C%9F%E8%AE%B0%E5%BF%86/01-Context%20Window%20%E4%B8%8E%E9%A2%84%E7%AE%97/README.md#audit-cache-diagnostics)。本节的成本/观测概念可供阅读该指标；此处不宣称仿写已有相同诊断。
