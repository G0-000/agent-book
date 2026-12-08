# 第 10.2 章　复刻对照与差异台账



[章节目录](../README.md#章节) · [agent_learning · 轨迹验收与差异记录](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/06_agent_evaluation.md)

**知识点**　按调用轨迹列出已实证的步骤和缺口，下次实现时才能针对未覆盖行为写回归用例。

**动手观察**　用相同查询为三种实现各记一行：教学练习、仿写仓、EvoFlow。标记各自证据属于组件，还是一次真实入口任务。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

把教材章节、参考源码和仿写覆盖逐项对照到可复核证据。

- 目录映射证明可定位代码，行为覆盖由用例证明。
- 应分别记录源码基线、对照入口、实现边界和验收结果。

## 2. 最小调用链

先用功能索引按能力查章节，再对照 EvoFlow repo map 和产品总览，最后沿评测 case_spec 对齐每条验证记录的输入与输出。

**EvoFlow 阅读顺序**

1. [`docs/contribute/repo-map.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/docs/contribute/repo-map.md)
2. [`docs/user/getting-started/product-overview.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/docs/user/getting-started/product-overview.md)
3. [`h:eval/case_spec.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/case_spec.py)

### 本章实现：02-复刻对照与差异台账 {#implementation}

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/eval/runner.py` 创建或修改 `run`，将紧接着的代码写入该模块；从仓库根目录运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_demos.py tests/chapters/test_ch13_01_e2e.py -q`，确认通过率按用例算；模型异常记 error 而不是整体崩。


my-agent-flow/backend/packages/harness/myagentflow/eval/runner.py

```python
def run(cases: list[Case], answer_fn: Callable[[str], str]) -> dict:
    """跑完全部用例并汇总；单条失败不影响其余用例。"""
    results = []
    for c in cases:
        try:
            ok = score(c, answer_fn(c.prompt))
        except Exception as exc:
            results.append({"name": c.name, "ok": False, "error": str(exc)})
            continue
        results.append({"name": c.name, "ok": ok})

    passed = sum(1 for r in results if r["ok"])
    return {"total": len(results), "passed": passed,
            "rate": round(passed / max(1, len(results)), 3), "results": results}
```

## 3. 仿写与练习

例如先填一行：`通知去重 | 08.4 Notifier.send | 同键第二次 skipped | 本地通过 | 真渠道送达未验证`。只有同一提交、同一入口、同一可观察结果才可标成通过，空白不是通过。再选工具、知识和通知各一项，在台账补上 EvoFlow 文件、仿写对应入口、可运行用例和剩余范围。找不到入口时保留待验收状态。

仿写代码对照见 [`t:test_demos.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_demos.py)、[`t:test_ch13_01_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch13_01_e2e.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_demos.py tests/chapters/test_ch13_01_e2e.py -q
```

三项记录都能回到固定提交和具体观察。抽一项从文件级导航读到代码，再复跑测试获得结果。

## 5. 完整化

全项目功能索引按产品面和源码目录盘点。单个能力完成度随入口、授权、持久化和失败用例分别记录。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
