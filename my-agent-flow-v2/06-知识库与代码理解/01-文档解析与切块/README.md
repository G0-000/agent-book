# 第 06.1 章　文档解析与切块

[章节目录](../README.md#章节) · [agent_learning · 解析、切块与来源](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/02_document_loading.md)

**知识点**　解析把文件变成文本，切块把文本变成检索单位。段落号、文件名或页码让引用可以回到原文。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 01.1 章建好 `backend/packages/harness/myagentflow/memory/facade.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── knowledge/
    │               └── chunker.py    ← 本章新建/修改
    └── tests/
        └── knowledge/
            └── test_ch06_01_chunker_minimal.py    ← 本章测试
```

## 1. 功能与知识点

本章先把纯文本切成块。文件格式解析器（Markdown、Office、PDF）负责产生输入文本，下一步再把文本交给切块器；这里的闭环从已提取的字符串开始。

- 段落是语义边界，预算限制每块大小。
- 超长段落无法按空行拆分时，按字符窗口硬切。
- 相邻块保留少量重叠，降低关键词刚好落在边界时的召回损失。
- 每块记录 `char_start`、`char_end`，便于回到原文定位。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`upload_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/knowledge.py#L184) → [`process_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/processor.py#L40) → [`parse_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/parser.py#L61) → [`chunk_text`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/chunker.py#L37)

先修知识与实验：[agent_learning · 解析、切块与来源](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/02_document_loading.md) · [篇级代码](../../06-%E7%9F%A5%E8%AF%86%E5%BA%93%E4%B8%8E%E4%BB%A3%E7%A0%81%E7%90%86%E8%A7%A3/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[已解析的文本] --> B[_split_paragraphs]
    B --> C{段落超过预算?}
    C -- 否 --> D[段落装箱]
    C -- 是 --> E[_hard_split 字符窗口]
    D --> F[_make_chunk]
    E --> F
    F --> G[content + token_count + 字符区间]
```

### 3.1 从空目录建立切块模块

在练习根目录创建包和测试目录。代码只依赖 Python 标准库，token 数按每 4 个字符约 1 个 token 估算。

```bash
mkdir -p backend/packages/harness/myagentflow/knowledge backend/tests/knowledge
touch backend/packages/harness/myagentflow/__init__.py backend/packages/harness/myagentflow/knowledge/__init__.py backend/tests/knowledge/__init__.py
uv init --bare
uv add pytest
```

在模块中按顺序写入 token 估算、段落解析、块结构、长段落切分和主入口。每个返回块的字符区间都对应原文坐标。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/chunker.py
```python
import re

def _count_tokens(text: str) -> int:
    """轻量估算；空串为 0，非空文本按 4 字符约 1 token。"""
    return (len(text) + 3) // 4

def _split_paragraphs(text: str) -> list[dict]:
    result: list[dict] = []
    cursor = 0
    for part in re.split(r"(\n\s*\n)", text):
        if not part or re.fullmatch(r"\n\s*\n", part):
            cursor += len(part)
            continue
        stripped = part.strip()
        if stripped:
            start = cursor + len(part) - len(part.lstrip())
            result.append({"text": stripped, "start": start, "end": start + len(stripped)})
        cursor += len(part)
    return result

def _make_chunk(text: str, char_start: int, char_end: int) -> dict:
    content = text[char_start:char_end]
    return {"content": content, "token_count": _count_tokens(content),
            "char_start": char_start, "char_end": char_end}

def _hard_split(text: str, *, chunk_size: int, overlap: int,
                base_start: int) -> list[tuple[str, int, int]]:
    window = max(1, chunk_size * 4)
    step = max(1, window - overlap * 4)
    chunks = []
    for start in range(0, len(text), step):
        piece = text[start:start + window]
        if piece.strip():
            chunks.append((piece, base_start + start, base_start + start + len(piece)))
        if start + window >= len(text):
            break
    return chunks

def chunk_text(text: str, chunk_size: int = 512, overlap: int = 50) -> list[dict]:
    if not text or not text.strip():
        return []
    chunk_size = max(1, int(chunk_size))
    overlap = max(0, min(int(overlap), chunk_size - 1))
    paragraphs = _split_paragraphs(text)
    chunks: list[dict] = []
    start: int | None = None
    end = 0
    overlap_chars = overlap * 4

    for para in paragraphs:
        value = para["text"]
        count = _count_tokens(value)
        if count > chunk_size:
            if start is not None:
                chunks.append(_make_chunk(text, start, end))
                start = None
            for piece, piece_start, piece_end in _hard_split(
                value, chunk_size=chunk_size, overlap=overlap, base_start=para["start"]
            ):
                chunks.append(_make_chunk(text, piece_start, piece_end))
            continue

        if start is not None and _count_tokens(text[start:para["end"]]) > chunk_size:
            chunks.append(_make_chunk(text, start, end))
            candidate_start = max(start, end - overlap_chars)
            while (candidate_start < end and
                   _count_tokens(text[candidate_start:para["end"]]) > chunk_size):
                candidate_start += 1
            if candidate_start < end:
                start = candidate_start
            else:
                start = para["start"]
        if start is None:
            start = para["start"]
        end = para["end"]

    if start is not None:
        chunks.append(_make_chunk(text, start, end))
    return chunks
```

用正文示例和本章的最小测试验证主入口。测试文件不要从现成仓库复制。

my-agent-flow/backend/tests/knowledge/test_ch06_01_chunker_minimal.py
```python
from myagentflow.knowledge.chunker import _count_tokens, _make_chunk, chunk_text

def test_chunk_shape_and_offsets():
    text = "第一段。\n\n第二段。"
    chunks = chunk_text(text, chunk_size=20, overlap=2)
    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk["content"] == text
    assert chunk["token_count"] == _count_tokens(text)
    assert (chunk["char_start"], chunk["char_end"]) == (0, len(text))

def test_make_chunk_defines_token_count():
    chunk = _make_chunk("xxxhellozz", 3, 8)
    assert chunk == {"content": "hello", "token_count": 2, "char_start": 3, "char_end": 8}

def test_long_paragraph_is_split_with_overlap():
    text = "切块保留来源。" * 200
    chunks = chunk_text(text, chunk_size=20, overlap=5)
    assert len(chunks) > 1
    assert all(chunk["token_count"] <= 20 for chunk in chunks)
    assert all(0 <= c["char_start"] < c["char_end"] <= len(text) for c in chunks)
    assert all(text[c["char_start"]:c["char_end"]] == c["content"] for c in chunks)
    assert any(chunks[i]["content"][-20:] in chunks[i + 1]["content"]
               for i in range(len(chunks) - 1))

def test_paragraph_separator_counts_toward_budget():
    chunks = chunk_text("aaaa\n\nbbbb", chunk_size=2, overlap=0)
    assert [chunk["content"] for chunk in chunks] == ["aaaa", "bbbb"]
    assert all(chunk["token_count"] <= 2 for chunk in chunks)

def test_overlap_preserves_budget_and_source_offsets():
    text = "abcdefgh\n\nijklmnop"
    chunks = chunk_text(text, chunk_size=3, overlap=1)
    assert all(chunk["token_count"] <= 3 for chunk in chunks)
    second = chunks[1]
    assert second["content"] == "gh\n\nijklmnop"
    assert text[second["char_start"]:second["char_end"]] == second["content"]
```

从练习根目录运行完整的本章测试：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/knowledge/test_ch06_01_chunker_minimal.py -q
```

预期 `5 passed`。测试覆盖 `_count_tokens` 定义与计数、原文偏移、段落分隔符预算、重叠后的预算和硬切。

- Markdown / Office / PDF 解析器应先产出纯文本，再调用 `chunk_text`。
- 标题路径可以作为独立元数据拼入块，但字符区间仍以原文件提取出的文本为准。
- 生产检索可换用 `tiktoken` 等 tokenizer；估算器与预算比较必须使用同一口径。

本章没有测试真实文件格式解析、索引构建或向量写入；这些步骤不属于本练习的输入闭环。

## 4. 内嵌测试

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/knowledge/test_ch06_01_chunker_minimal.py` 不在 my-agent-flow 仓库中（审计登记的是练习目录里的最小测试，正文 §4 已给出代码）。

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/knowledge/test_ch06_01_chunker_minimal.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界
