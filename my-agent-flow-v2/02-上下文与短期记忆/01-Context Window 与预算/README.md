# 第 02.1 章　Context Window 与预算

[章节目录](../README.md#章节) · [agent_learning · 输入预算与输出预留](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_context_engineering/02_context_window.md)

**知识点**　模型窗口不等于本轮可用预算。输入预算要给系统指令、工具定义、工具结果和历史分层；工具结果超限时保留头尾，特别大的结果写入文件并把路径交回上下文。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 01.1 章建好 `backend/packages/harness/myagentflow/config/model_config.py`、`backend/packages/harness/myagentflow/config/app_config.py`、`backend/packages/harness/myagentflow/models/factory.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           ├── context/
    │           │   ├── budget.py    ← 本章新建/修改
    │           │   └── tool_tokens.py    ← 本章新建/修改
    │           └── tools/
    │               ├── large_result_store.py    ← 本章新建/修改
    │               └── tool_output_truncation.py    ← 本章新建/修改
    └── tests/
        └── context/
            └── test_ch02_01_budget.py    ← 本章测试
```

## 1. 功能与知识点

本章承接01.1已经初始化的 `my-agent-flow` 练习根目录，实现两个小闭环：上下文预算估算与工具输出截断/落盘。不要再次运行 `uv init`；只在同一根目录补装本章依赖。估算值用于触发压缩，不能替代供应商返回的真实 usage。

- 压缩阈值取窗口比例与绝对上限中的较小值；压缩后按更低目标回填，避免下一轮马上再次超限。
- 系统提示和工具 schema 不应被截断；配额主要限制历史与工具结果。
- 普通超长输出保留开头和结尾，中间插入省略标记；超过字符阈值的完整结果落盘。
- 落盘使用内容哈希命名，同一结果重复处理会命中同一文件。目录不可写时退回截断摘要。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:context/model_request_token_estimate.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/context/model_request_token_estimate.py) → [`h:context/capability_token_estimate.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/context/capability_token_estimate.py) → [`h:context/tool_tokens.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/context/tool_tokens.py)

先修知识与实验：[agent_learning · 输入预算与输出预留](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_context_engineering/02_context_window.md) · [篇级代码](../../02-%E4%B8%8A%E4%B8%8B%E6%96%87%E4%B8%8E%E7%9F%AD%E6%9C%9F%E8%AE%B0%E5%BF%86/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

`256_000` 窗口按 90% 得到 `230_400`，但绝对上限将压缩阈值限制为 `150_000`；`100_000` 窗口按比例得到 `90_000`。压缩完成后，跨轮回填上限是阈值除以 `1.22`，同轮则除以 `1.5`。

在01.1创建的练习根目录补齐包、模块和测试目录；重复执行 `mkdir -p` 与 `touch` 不会重建工程。以下命令都从 `my-agent-flow` 运行。

```bash
mkdir -p backend/packages/harness/myagentflow/context backend/packages/harness/myagentflow/tools backend/tests/context
touch backend/packages/harness/myagentflow/__init__.py backend/packages/harness/myagentflow/context/__init__.py backend/packages/harness/myagentflow/tools/__init__.py backend/tests/context/__init__.py
uv add pytest
```

删除 `context/budget.py` 的空文件内容，写入阈值、压缩判断和分层配额。历史配额是剩余预算；系统与工具配额按实际输入封顶。

my-agent-flow/backend/packages/harness/myagentflow/context/budget.py
```python
import math

DEFAULT_CONTEXT = 256_000
AUTO_COMPACT_RATIO = 0.9
ABSOLUTE_CAP = 150_000
POST_COMPRESS_REFILL = 1.22
SAME_TURN_REFILL = 1.5
SYSTEM_SHARE = 0.15
TOOL_SCHEMA_SHARE = 0.15
TOOL_RESULT_SHARE = 0.25

def estimate_tokens(text: str) -> int:
    """粗估中英文本：CJK 字符按 1，其他字符按约 3 字符 1 token。"""
    units = sum(1.0 if 0x3400 <= ord(ch) <= 0x9FFF else 1 / 3 for ch in text)
    return math.ceil(units)

def compact_threshold(context_length: int = DEFAULT_CONTEXT) -> int:
    return min(int(context_length * AUTO_COMPACT_RATIO), ABSOLUTE_CAP)

def should_compact(input_tokens: int, context_length: int = DEFAULT_CONTEXT) -> bool:
    return input_tokens >= compact_threshold(context_length)

def refill_target(threshold: int, same_turn: bool = False) -> int:
    ratio = SAME_TURN_REFILL if same_turn else POST_COMPRESS_REFILL
    return int(threshold / ratio)

def layered_quotas(context_length: int = DEFAULT_CONTEXT, *, system_tokens: int = 0,
                   tool_tokens: int = 0, tool_result_tokens: int = 0) -> dict[str, int]:
    usable = compact_threshold(context_length)
    system = min(max(0, system_tokens), int(usable * SYSTEM_SHARE))
    tools = min(max(0, tool_tokens), int(usable * TOOL_SCHEMA_SHARE))
    results = min(max(0, tool_result_tokens), int(usable * TOOL_RESULT_SHARE))
    return {"system": system, "tools": tools, "tool_results": results,
            "history": max(0, usable - system - tools - results)}
```

先用同一个估算口径计数，再截断。字符预算小到放不下标记时，函数仍保证不超过 token 上限。

my-agent-flow/backend/packages/harness/myagentflow/context/tool_tokens.py
```python
from myagentflow.context.budget import estimate_tokens

def count_tool_tokens(text: str) -> int:
    return estimate_tokens(text)
```

my-agent-flow/backend/packages/harness/myagentflow/tools/tool_output_truncation.py
```python
from myagentflow.context.tool_tokens import count_tool_tokens

def truncate_text_to_token_budget(text: str, max_tokens: int) -> str:
    raw = str(text or "")
    if not raw or max_tokens <= 0:
        return ""
    if count_tool_tokens(raw) <= max_tokens:
        return raw

    marker = "… [middle omitted] …"
    # 逐步缩短头尾；每次都用正式估算器检查结果，不依赖字符比例猜测。
    keep = len(raw)
    while keep >= 0:
        head_len = (keep + 1) // 2
        tail_len = keep // 2
        head = raw[:head_len]
        tail = raw[len(raw) - tail_len:] if tail_len else ""
        candidate = f"{head}{marker}{tail}"
        if count_tool_tokens(candidate) <= max_tokens:
            return candidate
        keep -= max(1, keep // 20)
    # 极小预算可能连标记都放不下，返回可容纳的原文前缀。
    prefix = ""
    for char in raw:
        if count_tool_tokens(prefix + char) > max_tokens:
            break
        prefix += char
    return prefix


def formatted_truncate_tool_output(text: str, max_tokens: int) -> str:
    """在 token 预算内保留截断提示和原文首尾。"""
    raw = str(text or "")
    if not raw or max_tokens <= 0:
        return ""
    if count_tool_tokens(raw) <= max_tokens:
        return raw
    header = (
        f"Warning: truncated output (original token count: {count_tool_tokens(raw)})\n"
        f"Total output lines: {len(raw.splitlines()) or 1}"
    )
    return truncate_text_to_token_budget(f"{header}\n\n{raw}", max_tokens)
```

结果超过落盘阈值时，用内容哈希保存原文，并返回简短信封。目录由 `MYAF_DATA_DIR` 指定，默认写到当前目录下的 `.myagentflow/tool-results`。

my-agent-flow/backend/packages/harness/myagentflow/tools/large_result_store.py
```python
import hashlib
import os
from pathlib import Path

from myagentflow.context.tool_tokens import count_tool_tokens
from myagentflow.tools.tool_output_truncation import (
    formatted_truncate_tool_output,
    truncate_text_to_token_budget,
)

THRESHOLD_CHARS = 10_000
SUMMARY_MAX_TOKENS = 200

def is_persisted_output_content(content: str) -> bool:
    return content.lstrip().startswith("<persisted-output>")

def _store_dir() -> Path:
    root = Path(os.getenv("MYAF_DATA_DIR", ".myagentflow"))
    return root / "tool-results"

def _format_persisted_output_envelope(filepath: Path, content: str) -> str:
    preview = truncate_text_to_token_budget(content, 40)
    return ("<persisted-output>\n"
            f"path: {filepath}\nchars: {len(content)}\n"
            f"preview: {preview}\n"
            "</persisted-output>")

def maybe_persist(content: str, tool_name: str, tool_call_id: str,
                  *, max_tokens: int = SUMMARY_MAX_TOKENS) -> str:
    if len(content) <= THRESHOLD_CHARS or is_persisted_output_content(content):
        return content
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:12]
    safe_tool = "".join(c if c.isalnum() or c in "-_." else "_" for c in tool_name)
    path = _store_dir() / f"{safe_tool}_{tool_call_id}_{digest}.txt"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(content, encoding="utf-8")
        return _format_persisted_output_envelope(path, content)
    except OSError:
        summary = truncate_text_to_token_budget(content, max_tokens)
        return summary or f"[persist failed; {count_tool_tokens(content)} tokens omitted]"
```

## 4. 内嵌测试

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/context/test_ch02_01_budget.py` 不在 my-agent-flow 仓库中（审计登记的是练习目录里的最小测试，正文 §4 已给出代码）。

## 5. 验收

把以下测试保存为 `backend/tests/context/test_ch02_01_budget.py`。它验证压缩阈值与配额、200 token 头尾截断、带提示截断，以及完整文件落盘和重复调用稳定性；测试只调用本章刚创建的模块。

my-agent-flow/backend/tests/context/test_ch02_01_budget.py
```python
from myagentflow.context.budget import compact_threshold, layered_quotas, refill_target, should_compact
from myagentflow.context.tool_tokens import count_tool_tokens
from myagentflow.tools.large_result_store import maybe_persist
from myagentflow.tools.tool_output_truncation import truncate_text_to_token_budget

def test_context_threshold_and_quotas():
    assert compact_threshold(256_000) == 150_000
    assert compact_threshold(100_000) == 90_000
    assert should_compact(90_000, 100_000)
    assert refill_target(150_000) < 150_000
    quotas = layered_quotas(20_000, system_tokens=2_000, tool_tokens=3_000,
                            tool_result_tokens=10_000)
    assert quotas == {"system": 2_000, "tools": 2_700,
                      "tool_results": 4_500, "history": 8_800}

def test_truncation_keeps_head_tail_within_budget():
    text = "HEAD " + ("x" * 4_000) + " TAIL"
    result = truncate_text_to_token_budget(text, 200)
    assert result.startswith("HEAD ") and result.endswith(" TAIL")
    assert "middle omitted" in result
    assert count_tool_tokens(result) <= 200

def test_formatted_output_stays_within_token_budget():
    from myagentflow.tools.tool_output_truncation import formatted_truncate_tool_output

    text = "HEAD\n" + ("x" * 4_000) + "\nTAIL"
    result = formatted_truncate_tool_output(text, 200)
    assert "Warning: truncated output" in result
    assert count_tool_tokens(result) <= 200

def test_large_output_is_saved_once(tmp_path, monkeypatch):
    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path))
    text = "tool-result-" * 2_000
    first = maybe_persist(text, "search", "call-1")
    second = maybe_persist(text, "search", "call-1")
    assert first == second and first.startswith("<persisted-output>")
    path_line = next(line for line in first.splitlines() if line.startswith("path: "))
    assert open(path_line.removeprefix("path: "), encoding="utf-8").read() == text
```

从空练习目录运行：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_01_budget.py -q
```

预期 `3 passed`。本练习没有实现完整的对话压缩器，也不运行仿写仓库中依赖其他模块的历史测试；它验证本章的阈值、截断和落盘边界。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/context/test_ch02_01_budget.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

估算器只服务于本地预算决策，正式调用仍应记录供应商 usage。工具结果落盘目录需要受控访问；信封只包含文件路径和预览，不代表模型自动拥有读取该路径的权限。

### 6.1 下一章依赖

02.2 会在本章预算概念上比较全量、滑窗和摘要策略；本章代码不依赖下一章实现。
