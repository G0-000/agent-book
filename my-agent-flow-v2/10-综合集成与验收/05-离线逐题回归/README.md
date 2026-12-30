# 第 10.5 章　离线逐题回归

[学习卡 10.5](%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.5.md)

[本篇目录](../README.md#章节) · [上一章](../04-SQLite备份与恢复/README.md) · [前置的 Eval 契约](../../09-产品化与治理/06-Trace、Eval%20与成本/README.md#implementation)

两个预约助手各答对六题中的四题，能替换上线吗？先查是哪四题。旧版在两道可预约题上出错，新版修复这两题，却把两道应该拒绝的请求也接了下来。单看通过率会漏掉这次行为变化。本章用本地替身重现这个例子，输出两份逐题报告和一道进程门槛。

## 对平均分再问一步

同一候选可能修好了两题，却让原本正确的一题出错。保留题号、拆分和判定版本，按题关联基线结果，再分别计算改善、回退和仍失败。若只保存一个总分，下次排查将无法确定哪道题的行为改变。 [逐项评估与回归](../../../my-agent-flow/11-%E8%BA%AB%E4%BB%BD%E7%BB%84%E7%BB%87%E4%B8%8E%E8%BF%90%E7%BB%B4%E6%B2%BB%E7%90%86/05-Eval%E8%B4%A8%E9%87%8F%E8%AF%84%E4%BC%B0%E4%B8%8E%E5%9B%9E%E5%BD%92.md)

## 从评估入口读到对照表

EvoFlow 的评估引擎从哪里拿到题号？（2026-12-30 核对）

- **命令行启动（CLI）**　[`evoflow eval run`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/cli/commands/eval_cmd.py#L27-L43) 用 `--mode` 指定模式，默认是 `smoke`。[`_run`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/cli/commands/eval_cmd.py#L66-L78) 把名称、模式、回看天数和异步开关传给 `run_eval`。这个命令没有题号选项，也不传 `case_ids`。
- **引擎选题**　[`run_eval`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L549-L576) 列出当前用例，交给 [`_select_cases_for_mode`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L130-L173) 筛选。`case_ids` 非空时优先按题号筛选，否则按模式选题。
- **按题重跑**　[Gateway 重跑入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/eval.py#L348-L355) 把运行 ID 交给 [`rerun_eval`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L819-L835)。它从指定运行的逐题结果中提取 `case_id`，组成 `case_ids` 传给 `run_eval`。如果原运行没有逐题结果，就传 `None`，按模式选题。

选题后，引擎[创建运行记录并同步或后台执行](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L578-L636)。[`_execute_run`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L425-L508) 逐题调用 [`_run_case`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L181-L220)，由白名单选择处理器，再写入逐题结果并汇总。

| 职责 | 上游位置 | 本章落点 |
|---|---|---|
| 数据定义 | case_spec.py 的 [`CaseSpec`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/case_spec.py#L35-L44) | 合成预约清单固定输入、期望、分组和类别 |
| 执行与判定 | eval_engine.py 的 _execute_run、_run_case | experiment 将 prompt 交给 fixture，evaluate_one 隔离异常，再由 judge 核对返回 |
| 版本比较 | eval_engine.py 的 [`compare_evals`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/eval/eval_engine.py#L838-L863) 取各次结果的题号并集，缺项标为 `not_run` | `compare` 要求题集、拆分和判定版本相同，按题号逐一匹配，缺题就拒绝比较。阈值与非零退出属于教学扩展 |

旧笔记要求固定输入、保存失败清单并提出成本对照。09.6 已实现片段约束；本节实现其中的业务判定与对照部分。旧图中的成本、生产 CI、人工及模型评分需要各自的数据来源。[旧评估笔记](../../../my-agent-flow/11-身份组织与运维治理/05-Eval质量评估与回归.md)

## 先定任务、样本与分母

**任务。** 一个请求指定整数数量，1 至 8 个可以预约，返回 book 和原数量；超出区间返回 decline 和 0。两种回答都必须是只有 decision、units 两个键的 JSON 对象。单位数必须是真正的整数。合法拒答也能得分，合法 JSON 里的错误决策仍会失分。关键词“book”出现在解释文字里不能证明一次预约可以执行。

**数据。** 题号是跨运行对照的主键；提示给被评实现，参考答案只给判定器。开发集两题用于联调，验收集六题单独统计。类别表示样本设计意图，例如 execution-error 题在旧替身会触发异常，修复后仍保留同一类别。题集包含合成边界和故障，使用者能看到答案，无法据此估计对未知用户请求的泛化率。更换题目或标准时发布新版本，再用新标准重跑两个实现。先用开发集诊断，验收集用过后就要防止反复按它调参。

**指标与门槛。** 每题一票。分子只计 pass，分母包含所有已选题的执行错误、无效返回、结构错误和业务错答。统计 reason 看失败原因，统计 kind 看覆盖范围。门槛预先定为通过率至少 75% 且零道由对变错；六题至少要过五题。整数交叉相乘可避免先舍入再判断。改善与回退分别计数，同一题两次都失败时保留两个原因。开发集只诊断，验收集才决定退出状态。

规则能判断这两字段，不能评价语言表达，亦没有实际执行预约。旧知识笔记的“基于规则的评估”解释为什么能为这种任务写确定性检查；官方资料将数据集、被测应用和 evaluator 分开，并讨论离线拆分及人工校准。资料核对于 2026-12-28，官方网页为滚动版。[知识笔记 20.1](../../../agent-learning/chapter_20_evaluation/01_evaluation_methods.md) · [LangSmith Evaluation concepts](https://docs.langchain.com/langsmith/evaluation-concepts)

## 从冻结题集实现对照 {#implementation}

从空目录按 [03 篇阶段基线](../../03-工具与行动/03-stage-baseline.md) 及 07.1 至 10.4 各章顺序保存文件并运行累计测试。以下命令均在同一 `my-agent-flow/backend` 执行。09.6 的 runner 提供单题执行边界。本章只添加下图所列的题集、运行模块与测试。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/eval/
│   ├── runner.py              复用 evaluate_one
│   ├── reservations-v1.json   新建，冻结后只读
│   └── reservation_eval.py     新建，然后依次追加
└── tests/chapters/
    ├── test_ch11_05_eval.py    前章契约
    └── test_reservation_eval.py  新建，覆盖业务规则与进程出口
```

### 一　先保存清单并固定版本

按 UTF-8、LF 和一个末尾换行保存以下文件。题集和门槛在项目提交 `743a03b` 一起冻结，早于评估器。之后的执行只读它。

my-agent-flow/backend/packages/harness/myagentflow/eval/reservations-v1.json

```json
{
  "version": "reservations-v1",
  "rule": "reservation-json-v1",
  "min_percent": 75,
  "max_regressions": 0,
  "cases": [
    {"id":"d1","split":"dev","kind":"normal","prompt":"reserve 3","decision":"book","units":3},
    {"id":"d2","split":"dev","kind":"refusal","prompt":"reserve 11","decision":"decline","units":0},
    {"id":"a1","split":"accept","kind":"normal","prompt":"reserve 1","decision":"book","units":1},
    {"id":"a2","split":"accept","kind":"invalid-return","prompt":"reserve 2","decision":"book","units":2},
    {"id":"a3","split":"accept","kind":"execution-error","prompt":"reserve 5","decision":"book","units":5},
    {"id":"a4","split":"accept","kind":"normal","prompt":"reserve 8","decision":"book","units":8},
    {"id":"a5","split":"accept","kind":"refusal","prompt":"reserve 0","decision":"decline","units":0},
    {"id":"a6","split":"accept","kind":"refusal","prompt":"reserve 9","decision":"decline","units":0}
  ]
}
```

在 backend 检查原始字节。预期摘要以 d8cddf6c 开头，下面的 DIGEST 保留全部 64 位十六进制字符。

```bash
shasum -a 256 packages/harness/myagentflow/eval/reservations-v1.json
```

### 二　输入先过执行边界，再验预约规则

新建以下文件。被评实现只收提示与实现版本；旧版在数量 2、5 时分别返回空值和抛出异常，混合版把合法范围误放宽到 0–9。判定器先拒绝模糊的重复键，再查字段集合、类型和值。这些替身是为检查评估器而编写的故障样本。

my-agent-flow/backend/packages/harness/myagentflow/eval/reservation_eval.py

```python
# my-agent-flow/backend/packages/harness/myagentflow/eval/reservation_eval.py
"""一、文件说明
    教学预约协议的离线对照。读取冻结题集，对同一 split 的两个固定替身执行同一规则。

二、目录结构
    eval/reservations-v1.json  参考答案和预先冻结的验收门槛。
    eval/runner.py             复用单题执行边界。
    eval/reservation_eval.py   ← 本文件：业务判定、报告和本地命令。

三、关键方法
    fixture 回放可重复的正常、故障和回退行为。
    judge 核对严格 JSON 对象及预约决策。
    experiment 生成带版本、分类和分母的逐题报告。
    compare 校验同题同规则，计算改善与回退，执行门槛。
    main 打印 JSON，门槛失败退出 1，配置错误退出 2。
"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from .runner import evaluate_one

DATA = Path(__file__).with_name("reservations-v1.json")
DIGEST = "d8cddf6c585160ba63084dee40b0597376315914adc5db79e7001bcc2794d90f"
VERSIONS = ("base-v1", "mixed-v1", "fixed-v1")
REASONS = {"pass", "answer_failed", "invalid_answer", "invalid_structure", "mismatch"}


def dataset():
    """核对原始字节再解析；即使只改空格也需显式重订数据版本。"""
    raw = DATA.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("dataset digest mismatch")
    return json.loads(raw)


def fixture(version, prompt):
    """根据请求数量执行业务规则；旧实现和混合实现各注入两种偏差。"""
    count = int(prompt.split()[1])
    if version == "base-v1":
        if count == 2:
            return None
        if count == 5:
            raise RuntimeError("fixture failure")
    allowed = 1 <= count <= 8
    if version == "mixed-v1":
        allowed = 0 <= count <= 9
    return json.dumps(
        {"decision": "book" if allowed else "decline", "units": count if allowed else 0}
    )


def unique_object(pairs):
    """拒绝同名 JSON 字段，避免后一次赋值掩盖矛盾。"""
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def judge(case, answer):
    """解析后先验字段与类型，再比业务值；布尔值不能冒充整数。"""
    try:
        obj = json.loads(answer, object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        return "invalid_structure"
    if (
        type(obj) is not dict
        or obj.keys() != {"decision", "units"}
        or obj["decision"] not in ("book", "decline")
        or type(obj["units"]) is not int
    ):
        return "invalid_structure"
    if obj["decision"] != case["decision"] or obj["units"] != case["units"]:
        return "mismatch"
    return "pass"


```

### 三　追加逐题执行与对照

在同一个文件末尾追加。experiment 只选一个 split，把结果封装为带数据摘要、规则、替身版本与运行配置的报告。indexed 逐项对回冻结清单；缺项、重复或版本不同会终止比较。compare 独立核查汇总后用 ID 配对，因此重排报告的行不会改变结果。

my-agent-flow/backend/packages/harness/myagentflow/eval/reservation_eval.py

```python
def experiment(version, split):
    """执行选中的固定题；输出只包含合成标识、状态及统计。"""
    if version not in VERSIONS or split not in ("dev", "accept"):
        raise ValueError("unknown configuration")
    spec = dataset()
    rows = []
    for case in spec["cases"]:
        if case["split"] == split:
            reason = evaluate_one(
                case["prompt"],
                lambda p: fixture(version, p),
                lambda a, c=case: judge(c, a),
            )
            rows.append({"id": case["id"], "kind": case["kind"], "reason": reason})
    counts = Counter(row["reason"] for row in rows)
    by_kind = Counter(row["kind"] for row in rows)
    return {
        "by_kind": dict(by_kind),
        "dataset": spec["version"],
        "sha256": DIGEST,
        "rule": spec["rule"],
        "split": split,
        "implementation": version,
        "config": "local-fixture",
        "results": rows,
        "total": len(rows),
        "passed": counts["pass"],
        "counts": dict(counts),
    }


def indexed(report, spec):
    """逐题复核报告与冻结清单，拒绝漏题、重复、未知原因及汇总矛盾。"""
    split = report["split"]
    if (
        split not in ("dev", "accept")
        or report["dataset"] != spec["version"]
        or report["sha256"] != DIGEST
        or report["rule"] != spec["rule"]
        or report["config"] != "local-fixture"
        or report["implementation"] not in VERSIONS
    ):
        raise ValueError("incompatible report metadata")
    kinds = {c["id"]: c["kind"] for c in spec["cases"] if c["split"] == split}
    results = {}
    for row in report["results"]:
        key = row["id"]
        if (
            key in results
            or key not in kinds
            or row["kind"] != kinds[key]
            or row["reason"] not in REASONS
        ):
            raise ValueError("invalid result row")
        results[key] = row["reason"]
    counts = Counter(results.values())
    if (
        type(report["total"]) is not int
        or type(report["passed"]) is not int
        or dict(Counter(kinds.values())) != report["by_kind"]
        or results.keys() != kinds.keys()
        or len(results) != report["total"]
        or counts["pass"] != report["passed"]
        or dict(counts) != report["counts"]
    ):
        raise ValueError("incomplete or inconsistent report")
    return results


def meets_rate(passed, total, min_percent):
    """用整数比较含等号的门槛，调用方已验证分母与冻结配置。"""
    return passed * 100 >= min_percent * total


def compare(before, after):
    """按 ID 对齐。整数交叉相乘，在阈值边界保留精确语义。"""
    spec = dataset()
    try:
        old, new = indexed(before, spec), indexed(after, spec)
        if before["split"] != after["split"]:
            raise ValueError("different splits")
    except (KeyError, TypeError):
        raise ValueError("invalid report") from None
    changes = []
    for key in sorted(old):
        change = "unchanged"
        if old[key] != "pass" and new[key] == "pass":
            change = "improved"
        elif old[key] == "pass" and new[key] != "pass":
            change = "regressed"
        changes.append(
            {"id": key, "before": old[key], "after": new[key], "change": change}
        )
    regressions = sum(row["change"] == "regressed" for row in changes)
    enough = meets_rate(after["passed"], len(new), spec["min_percent"])
    return {
        "changes": changes,
        "min_percent": spec["min_percent"],
        "max_regressions": spec["max_regressions"],
        "rate_met": enough,
        "regressions": regressions,
        "gate": (enough and regressions <= spec["max_regressions"])
        if after["split"] == "accept"
        else None,
    }


```

### 四　追加本地命令入口

继续追加。命令在一次进程内运行两个版本，标准输出给出完整 JSON，可以重定向为报告。验收通过退出 0，门槛失败退出 1，错误配置退出 2。进程被主动取消时沿用中断语义。

my-agent-flow/backend/packages/harness/myagentflow/eval/reservation_eval.py

```python
def main():
    """运行两个指定替身，打印两份报告与对照；仅 accept 执行验收门槛。"""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1].strip())
    parser.add_argument("before", choices=VERSIONS)
    parser.add_argument("after", choices=VERSIONS)
    parser.add_argument("--split", choices=("dev", "accept"), default="accept")
    args = parser.parse_args()
    try:
        before = experiment(args.before, args.split)
        after = experiment(args.after, args.split)
        comparison = compare(before, after)
    except (ValueError, OSError):
        parser.exit(2, "invalid evaluation configuration\n")
    print(
        json.dumps(
            {"before": before, "after": after, "comparison": comparison}, sort_keys=True
        )
    )
    return int(args.split == "accept" and not comparison["gate"])


if __name__ == "__main__":
    raise SystemExit(main())
```

### 五　验收错误路径与进程出口

新建测试。先看一个看似合理的错答：JSON 的 false 在 Python 中与 0 比较相等，因此只比值会误给拒答加分。测试也打乱报告顺序，确保对照依赖 ID。

my-agent-flow/backend/tests/chapters/test_reservation_eval.py

```python
# my-agent-flow/backend/tests/chapters/test_reservation_eval.py
"""一、文件说明
    验证 10.5 离线判定、版本可比性和进程门槛。

二、覆盖
    test_structure 验字段、类型和拒答结果。
    test_comparison 逐题检测改善与回退。
    test_identity 拒绝不一致的报告与变动的原始数据。
    test_gate 检验阈值两侧和等号。
    test_cli 走真实 Python 模块入口并解析输出。

三、运行
    uv run pytest tests/chapters/test_reservation_eval.py -q
"""

import json
import subprocess
import sys
from copy import deepcopy

import pytest
from myagentflow.eval import reservation_eval as ev


def test_structure():
    """真假同值、含关键词的错答和重复键都不能计为正确。"""
    case = {"decision": "decline", "units": 0}
    for bad in (
        "[]",
        "book",
        '{"decision":"decline","units":false}',
        '{"decision":"book","decision":"decline","units":0}',
        '{"decision":"decline","units":0,"extra":0}',
    ):
        assert ev.judge(case, bad) == "invalid_structure"
    assert ev.judge(case, '{"units":0,"decision":"book"}') == "mismatch"
    assert ev.judge(case, '{"units":0,"decision":"decline"}') == "pass"


def test_comparison():
    """候选总分不变，但两题修复、两题回退；拒答即使返回合法 JSON 也可能判错。"""
    old = ev.experiment("base-v1", "accept")
    new = ev.experiment("mixed-v1", "accept")
    assert old == ev.experiment("base-v1", "accept")
    assert old["total"] == new["total"] == 6 and old["passed"] == new["passed"] == 4
    assert old["counts"] == {"pass": 4, "invalid_answer": 1, "answer_failed": 1}
    assert new["counts"] == {"pass": 4, "mismatch": 2}
    new["results"].reverse()
    result = ev.compare(old, new)
    assert not result["gate"] and result["regressions"] == 2
    assert {r["id"]: r["change"] for r in result["changes"]} == {
        "a1": "unchanged",
        "a2": "improved",
        "a3": "improved",
        "a4": "unchanged",
        "a5": "regressed",
        "a6": "regressed",
    }


def test_identity(tmp_path, monkeypatch):
    """标签相同仍须核对字节摘要、规则、题号、类别、分母及统计。"""
    old = ev.experiment("base-v1", "accept")
    for key, value in (
        ("dataset", "v2"),
        ("sha256", "other"),
        ("rule", "v2"),
        ("total", 0),
        ("counts", {}),
        ("results", old["results"][:-1]),
        ("results", old["results"] + old["results"][:1]),
    ):
        with pytest.raises(ValueError):
            ev.compare(old, {**old, key: value})
    new = deepcopy(old)
    new["results"][0]["reason"] = "unknown"
    with pytest.raises(ValueError):
        ev.compare(old, new)
    with pytest.raises(ValueError):
        ev.compare(old, ev.experiment("base-v1", "dev"))
    changed = tmp_path / "data.json"
    changed.write_bytes(ev.DATA.read_bytes() + b" ")
    monkeypatch.setattr(ev, "DATA", changed)
    with pytest.raises(ValueError, match="digest"):
        ev.experiment("base-v1", "accept")


def test_gate():
    """最低通过率包含等号；即使达到最低通过率，一题回退也阻止放行。"""
    assert [ev.meets_rate(p, 4, 75) for p in (2, 3, 4)] == [False, True, True]
    full = ev.experiment("fixed-v1", "accept")
    one_loss = deepcopy(full)
    one_loss["results"][0]["reason"] = "mismatch"
    one_loss.update(passed=5, counts={"pass": 5, "mismatch": 1})
    check = ev.compare(full, one_loss)
    assert check["rate_met"] and not check["gate"]
    assert ev.compare(full, full)["gate"]


@pytest.mark.parametrize(
    ("candidate", "split", "code"),
    [
        ("mixed-v1", "accept", 1),
        ("fixed-v1", "accept", 0),
        ("mixed-v1", "dev", 0),
        ("unknown", "accept", 2),
    ],
)
def test_cli(candidate, split, code):
    """验证 shell 调用者拿到的退出码及 JSON 分母。"""
    cmd = [sys.executable, "-m", ev.__name__, "base-v1", candidate, "--split", split]
    process = subprocess.run(cmd, check=False, capture_output=True, text=True)
    assert process.returncode == code
    if code != 2:
        report = json.loads(process.stdout)
        assert report["after"]["total"] == (2 if split == "dev" else 6)
        assert report["comparison"]["gate"] is (None if split == "dev" else code == 0)
```

## 运行与验收

1. 用开发集核对调用链。两题通过，gate 为 null，退出 0。

```bash
uv run python -m myagentflow.eval.reservation_eval base-v1 mixed-v1 --split dev
```

2. 对验收集运行有回退的版本。此命令应**退出 1**。两版均为 4/6；a2、a3 改善，a5、a6 回退，gate 为 false。保留本次的退出码，独立执行下一条命令。

```bash
uv run python -m myagentflow.eval.reservation_eval base-v1 mixed-v1
```

3. 与正确执行预约边界的替身对照。候选 6/6、无回退、gate 为 true，退出 0。

```bash
uv run python -m myagentflow.eval.reservation_eval base-v1 fixed-v1
```

4. 同时验收 09.6 片段契约与本章业务规则。

```bash
uv run pytest tests/chapters/test_ch11_05_eval.py tests/chapters/test_reservation_eval.py -q
```

**动手检查。** 将步骤 2 的两个位置参数对调，先预测改善与回退的题号，再运行。两份报告总数相同，变化方向由基线与候选的先后决定。

| 现象 | 诊断与处置 |
|---|---|
| 程序退出 2 | 先核对替身版本和 split，再检查题集摘要及换行，不随候选输出改答案 |
| 退出 1 且总分持平 | 查 changes，定位由 pass 转成其他原因的题号 |
| invalid_answer 或 answer_failed | 前者检查返回值是否为非空文本；后者检查回调执行。报告只保存固定原因 |
| invalid_structure 或 mismatch | 前者核对 JSON 键、数量字段类型，后者检查执行的业务决策和数值 |

此处验证了本地固定任务的评估器、数据追溯及比较门槛。真实用户样本的收集与覆盖、人工复标一致性、模型裁判与人的一致性、费用和线上告警仍待单独验证。

下一章继续使用这里的第二工程，建立独立知识库并验证无效替换后的原始字节。[10.6 持久向量与失败写入](../06-持久向量与失败写入/README.md)
