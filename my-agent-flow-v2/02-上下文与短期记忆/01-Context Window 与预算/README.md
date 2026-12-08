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
# 文件：myagentflow/context/budget.py
# 作用：上下文预算的全部「数字规则」：估算 token、何时压缩、压到多少、各类内容各占多少。
# 这些常量集中放，改策略只改这里。
import math

DEFAULT_CONTEXT = 256_000        # 默认上下文窗口大小（token）
AUTO_COMPACT_RATIO = 0.9         # 输入达到窗口的 90% 就触发自动压缩
ABSOLUTE_CAP = 150_000           # 无论窗口多大，阈值都不超过这个数（给输出留余量）
POST_COMPRESS_REFILL = 1.22      # 压缩后目标 = 阈值 / 1.22，即压到阈值的约 82%
SAME_TURN_REFILL = 1.5           # 同一轮内再压缩时压得更狠：阈值 / 1.5
SYSTEM_SHARE = 0.15              # system prompt 最多占可用预算的 15%
TOOL_SCHEMA_SHARE = 0.15         # 工具 schema 最多占 15%
TOOL_RESULT_SHARE = 0.25         # 工具结果最多占 25%；剩下的全给历史

def estimate_tokens(text: str) -> int:
    """粗估中英文本：CJK 字符按 1，其他字符按约 3 字符 1 token。

    只是估算，用于「要不要压缩」这种阈值判断；真实用量以供应商返回的 usage 为准。
    """
    units = sum(1.0 if 0x3400 <= ord(ch) <= 0x9FFF else 1 / 3 for ch in text)  # 0x3400–0x9FFF 是 CJK 统一表意文字区
    return math.ceil(units)

def compact_threshold(context_length: int = DEFAULT_CONTEXT) -> int:
    """压缩阈值 = 窗口 × 0.9，但不超过绝对上限。"""
    return min(int(context_length * AUTO_COMPACT_RATIO), ABSOLUTE_CAP)

def should_compact(input_tokens: int, context_length: int = DEFAULT_CONTEXT) -> bool:
    """输入 token 是否已经达到压缩线。"""
    return input_tokens >= compact_threshold(context_length)

def refill_target(threshold: int, same_turn: bool = False) -> int:
    """压缩后的目标大小：压得比阈值低一些，避免压完立刻又触发。"""
    ratio = SAME_TURN_REFILL if same_turn else POST_COMPRESS_REFILL
    return int(threshold / ratio)

def layered_quotas(context_length: int = DEFAULT_CONTEXT, *, system_tokens: int = 0,
                   tool_tokens: int = 0, tool_result_tokens: int = 0) -> dict[str, int]:
    """把可用预算切成四份：system / 工具 schema / 工具结果 / 历史。

    前三项按实际需要给，但各自有上限；剩下的全给历史（可以为 0）。
    """
    usable = compact_threshold(context_length)                     # 可用总量就是压缩阈值
    system = min(max(0, system_tokens), int(usable * SYSTEM_SHARE))          # 不超 15%
    tools = min(max(0, tool_tokens), int(usable * TOOL_SCHEMA_SHARE))        # 不超 15%
    results = min(max(0, tool_result_tokens), int(usable * TOOL_RESULT_SHARE))  # 不超 25%
    return {"system": system, "tools": tools, "tool_results": results,
            "history": max(0, usable - system - tools - results)}            # 历史拿剩余
```

先用同一个估算口径计数，再截断。字符预算小到放不下标记时，函数仍保证不超过 token 上限。

my-agent-flow/backend/packages/harness/myagentflow/context/tool_tokens.py
```python
# 文件：myagentflow/context/tool_tokens.py
# 作用：单独给「工具输出」一个计数入口。现在直接复用 estimate_tokens，
# 以后若要对 JSON/代码用不同估算，只改这里。
from myagentflow.context.budget import estimate_tokens

def count_tool_tokens(text: str) -> int:
    """工具输出的 token 数（当前与普通文本同口径）。"""
    return estimate_tokens(text)
```

my-agent-flow/backend/packages/harness/myagentflow/tools/tool_output_truncation.py
```python
# 文件：myagentflow/tools/tool_output_truncation.py
# 作用：把超长的工具输出截成「开头 + 省略标记 + 结尾」，并保证截后不超 token 预算。
# 策略：保留头尾（开头通常有结论、结尾通常有错误信息），从中间删。
from myagentflow.context.tool_tokens import count_tool_tokens

def truncate_text_to_token_budget(text: str, max_tokens: int) -> str:
    """截断到不超过 max_tokens；预算 ≤ 0 或原文为空时返回空串。"""
    raw = str(text or "")
    if not raw or max_tokens <= 0:
        return ""
    if count_tool_tokens(raw) <= max_tokens:
        return raw                                  # 没超就不动

    marker = "… [middle omitted] …"
    # 逐步缩短头尾；每次都用正式估算器检查结果，不依赖字符比例猜测。
    keep = len(raw)                                 # 先假设能保留全部字符
    while keep >= 0:
        head_len = (keep + 1) // 2                  # 头占一半（奇数时多 1 个）
        tail_len = keep // 2                        # 尾占另一半
        head = raw[:head_len]
        tail = raw[len(raw) - tail_len:] if tail_len else ""
        candidate = f"{head}{marker}{tail}"
        if count_tool_tokens(candidate) <= max_tokens:
            return candidate                        # 头尾 + 标记一起放进预算了 → 返回
        keep -= max(1, keep // 20)                  # 放不下就每次少留 5%（至少 1 个字符）
    # 极小预算可能连标记都放不下，返回可容纳的原文前缀。
    prefix = ""
    for char in raw:
        if count_tool_tokens(prefix + char) > max_tokens:
            break
        prefix += char
    return prefix
```

结果超过落盘阈值时，用内容哈希保存原文，并返回简短信封。目录由 `MYAF_DATA_DIR` 指定，默认写到当前目录下的 `.myagentflow/tool-results`。

my-agent-flow/backend/packages/harness/myagentflow/tools/large_result_store.py
```python
# 文件：myagentflow/tools/large_result_store.py
# 作用：超大的工具输出不直接进上下文，而是落盘保存，只把「路径 + 预览」的信封给模型。
# 信封格式以 <persisted-output> 开头，便于识别「这是落盘摘要，不是原文」。
import hashlib
import os
from pathlib import Path

from myagentflow.context.tool_tokens import count_tool_tokens
from myagentflow.tools.tool_output_truncation import truncate_text_to_token_budget

THRESHOLD_CHARS = 10_000          # 超过 1 万字符才落盘
SUMMARY_MAX_TOKENS = 200          # 落盘失败时的兜底摘要最多 200 token

def is_persisted_output_content(content: str) -> bool:
    """判断一段内容是否已经是落盘信封（避免对信封再落盘）。"""
    return content.lstrip().startswith("<persisted-output>")

def _store_dir() -> Path:
    """落盘目录：$MYAF_DATA_DIR/tool-results，环境变量未设置时用当前目录下 .myagentflow。"""
    root = Path(os.getenv("MYAF_DATA_DIR", ".myagentflow"))
    return root / "tool-results"

def _format_persisted_output_envelope(filepath: Path, content: str) -> str:
    """生成给模型看的信封：路径、字符数、约 40 token 的预览。"""
    preview = truncate_text_to_token_budget(content, 40)
    return ("<persisted-output>\n"
            f"path: {filepath}\nchars: {len(content)}\n"
            f"preview: {preview}\n"
            "</persisted-output>")

def maybe_persist(content: str, tool_name: str, tool_call_id: str,
                  *, max_tokens: int = SUMMARY_MAX_TOKENS) -> str:
    """不够大或已是信封 → 原样返回；够大 → 落盘并返回信封；落盘失败 → 返回截断摘要。"""
    if len(content) <= THRESHOLD_CHARS or is_persisted_output_content(content):
        return content
    # 文件名 = 工具名_调用id_内容哈希前 12 位：同一结果重复调用会命中同一文件
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:12]
    safe_tool = "".join(c if c.isalnum() or c in "-_." else "_" for c in tool_name)   # 工具名里的非法字符换成 _
    path = _store_dir() / f"{safe_tool}_{tool_call_id}_{digest}.txt"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():                       # 已存在就不重写（幂等）
            path.write_text(content, encoding="utf-8")
        return _format_persisted_output_envelope(path, content)
    except OSError:
        # 磁盘不可写等情况：退化为截断摘要，绝不因为落盘失败让工具调用失败
        summary = truncate_text_to_token_budget(content, max_tokens)
        return summary or f"[persist failed; {count_tool_tokens(content)} tokens omitted]"
```

## 4. 内嵌测试

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/context/test_ch02_01_budget.py` 不在 my-agent-flow 仓库中（审计登记的是练习目录里的最小测试，正文 §4 已给出代码）。

## 5. 验收

把以下测试保存为 `backend/tests/context/test_ch02_01_budget.py`。它验证压缩阈值与配额、200 token 头尾截断，以及完整文件落盘和重复调用稳定性；测试只调用本章刚创建的模块。

my-agent-flow/backend/tests/context/test_ch02_01_budget.py
```python
# 文件：backend/tests/context/test_ch02_01_budget.py
# 验证点：阈值/配额的数字规则；截断保留头尾且不超预算；大输出只落盘一次并能从信封路径读回原文。
from myagentflow.context.budget import compact_threshold, layered_quotas, refill_target, should_compact
from myagentflow.context.tool_tokens import count_tool_tokens
from myagentflow.tools.large_result_store import maybe_persist
from myagentflow.tools.tool_output_truncation import truncate_text_to_token_budget

def test_context_threshold_and_quotas():
    assert compact_threshold(256_000) == 150_000       # 256k×0.9=230k，但被绝对上限 150k 截住
    assert compact_threshold(100_000) == 90_000        # 100k×0.9=90k，未到上限
    assert should_compact(90_000, 100_000)             # 刚到阈值就算需要压缩
    assert refill_target(150_000) < 150_000            # 压缩目标必须低于阈值
    # 可用 18k：system 2k（<15%）、tools 3k→2.7k（被 15% 截住）、results 10k→4.5k（被 25% 截住）、历史 8.8k
    quotas = layered_quotas(20_000, system_tokens=2_000, tool_tokens=3_000,
                            tool_result_tokens=10_000)
    assert quotas == {"system": 2_000, "tools": 2_700,
                      "tool_results": 4_500, "history": 8_800}

def test_truncation_keeps_head_tail_within_budget():
    text = "HEAD " + ("x" * 4_000) + " TAIL"
    result = truncate_text_to_token_budget(text, 200)
    assert result.startswith("HEAD ") and result.endswith(" TAIL")   # 头尾都在
    assert "middle omitted" in result                                # 中间被替换成标记
    assert count_tool_tokens(result) <= 200                          # 且没超预算

def test_large_output_is_saved_once(tmp_path, monkeypatch):
    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path))   # 把落盘目录指到临时目录
    text = "tool-result-" * 2_000                         # 约 24k 字符，超过 1 万阈值
    first = maybe_persist(text, "search", "call-1")
    second = maybe_persist(text, "search", "call-1")      # 同样内容再调一次
    assert first == second and first.startswith("<persisted-output>")   # 两次信封一致（幂等）
    path_line = next(line for line in first.splitlines() if line.startswith("path: "))
    # 从信封里拿到路径，读出来应与原文完全一致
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
