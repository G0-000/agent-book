# 第 09.6 章　Trace、Eval 与成本



[章节目录](../README.md#章节) · [agent_learning · 链路追踪、评估与成本](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/05_observability.md)

**知识点**　结构化事件回答一次请求经过哪里，Eval 衡量结果或轨迹是否符合目标，成本记录模型及工具开销。

**动手观察**　为一次仿写运行写下 run_id、一个质量断言和可取得的开销字段，再比较原仓录制器与计费用量表的职责。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

把一次运行的 trace、用量与质量评估关联到可复查的记录。

- Trace 串起一次运行，span 表示阶段。
- 用量按模型与时间口径归集。
- Eval 用固定输入和期望行为检查回归，成本与答案质量分别观察。

## 2. 最小调用链

读 recorder 到 Gateway 的 observability 入口和 usage_ledger，再到 eval_engine 查看评测执行和判分。

**EvoFlow 阅读顺序**

1. [`h:observability/recorder.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/observability/recorder.py)
2. [`g:routers/observability.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/observability.py)
3. [`h:persistence/usage_ledger.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/usage_ledger.py)
4. [`h:eval/eval_engine.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/eval_engine.py)

### 本章实现：06-Trace、Eval 与成本 {#implementation}

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/eval/runner.py` 依次定义 `Case`、`score` 与 `run`；`run` 捕获单条用例异常并继续汇总。运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_ch11_05_eval.py -q`，检查必需片段全有才通过、缺一个就失败。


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

## 3. 仿写与练习

用仿写 trace 记录一个示例阶段，再运行评测组件。编三条固定问题覆盖成功、边界和失败，每条保存期望及实际得分。

仿写代码对照见 [`h:observability/trace.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/observability/trace.py)、[`h:eval/runner.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/eval/runner.py)、[`t:test_ch11_05_eval.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch11_05_eval.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch11_05_eval.py -q
```

可从一次运行找回相关观测，评测结果含可解释的通过条件，为成本声明保留用量单位和记录来源。

## 5. 完整化

仿写有轻量 trace 与 eval 组件。真实用量费率、模型账单、多阶段观测与产品 dashboard 各需自己的证据。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。

## 跨章关联：前缀缓存诊断 {#audit-cache-diagnostics-related}

供应商前缀缓存的命中诊断与风险分类见[02.1 前缀缓存命中诊断](../../02-%E4%B8%8A%E4%B8%8B%E6%96%87%E4%B8%8E%E7%9F%AD%E6%9C%9F%E8%AE%B0%E5%BF%86/01-Context%20Window%20%E4%B8%8E%E9%A2%84%E7%AE%97/README.md#audit-cache-diagnostics)。本节的成本/观测概念可供阅读该指标；此处不宣称仿写已有相同诊断。
