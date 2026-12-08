# 第 09.6 章　Trace、Eval 与成本

[章节目录](../README.md#章节) · [agent_learning · 链路追踪、评估与成本](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/05_observability.md)

**知识点**　结构化事件回答一次请求经过哪里，Eval 衡量结果或轨迹是否符合目标，成本记录模型及工具开销。

**动手观察**　为一次仿写运行写下 run_id、一个质量断言和可取得的开销字段，再比较原仓录制器与计费用量表的职责。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 06.6 章建好 `backend/packages/harness/myagentflow/session_execution/idempotency.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── eval/
    │               └── runner.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch11_05_eval.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

把一次运行的 trace、用量与质量评估关联到可复查的记录。

- Trace 串起一次运行，span 表示阶段。
- 用量按模型与时间口径归集。
- Eval 用固定输入和期望行为检查回归，成本与答案质量分别观察。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:observability/recorder.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/observability/recorder.py) → [`g:routers/observability.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/observability.py) → [`h:persistence/usage_ledger.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/usage_ledger.py) → [`h:eval/eval_engine.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/eval_engine.py)

先修知识与实验：[agent_learning · 链路追踪、评估与成本](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/05_observability.md) · [篇级代码](../../09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

读 recorder 到 Gateway 的 observability 入口和 usage_ledger，再到 eval_engine 查看评测执行和判分。

**EvoFlow 阅读顺序**

1. [`h:observability/recorder.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/observability/recorder.py)
2. [`g:routers/observability.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/observability.py)
3. [`h:persistence/usage_ledger.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/usage_ledger.py)
4. [`h:eval/eval_engine.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/eval_engine.py)

### 3.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/eval/runner.py` 依次定义 `Case`、`score` 与 `run`；`run` 捕获单条用例异常并继续汇总。运行 `uv run pytest tests/chapters/test_ch11_05_eval.py -q`，检查必需片段全有才通过、缺一个就失败。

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

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch11_05_eval.py -q
```

可从一次运行找回相关观测，评测结果含可解释的通过条件，为成本声明保留用量单位和记录来源。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch11_05_eval.py`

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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch11_05_eval.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

仿写有轻量 trace 与 eval 组件。真实用量费率、模型账单、多阶段观测与产品 dashboard 各需自己的证据。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。

## 跨章关联：前缀缓存诊断 {#audit-cache-diagnostics-related}

供应商前缀缓存的命中诊断与风险分类见[02.1 前缀缓存命中诊断](../../02-%E4%B8%8A%E4%B8%8B%E6%96%87%E4%B8%8E%E7%9F%AD%E6%9C%9F%E8%AE%B0%E5%BF%86/01-Context%20Window%20%E4%B8%8E%E9%A2%84%E7%AE%97/README.md#audit-cache-diagnostics)。本节的成本/观测概念可供阅读该指标；此处不宣称仿写已有相同诊断。
