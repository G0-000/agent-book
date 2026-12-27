# 第 06.1 章　文档解析与切块

[章节目录](../README.md#章节) · [agent_learning · 解析、切块与来源](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/02_document_loading.md)

**知识点**　解析把文件变成文本，切块把文本变成检索单位。段落号、文件名或页码让引用可以回到原文。

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线与已完成的前序章节，在 `my-agent-flow/backend` 同一工程中按本页目录树新建/修改文件。01–02 的 `AgentFlowBot` 代码不是本工程依赖；尚未学习的后续章节不作前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/knowledge/` 中的 `parser.py`、`chunker.py`、`ingest.py`、`__init__.py`。
- `tests/knowledge/` 中的 `test_ch06_01_chunker_minimal.py`、`__init__.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

本章从本地 UTF-8 文件读出文本，再把来源路径和字符区间交给索引。测试用每块记录的路径重新读取原文，验证引文能逐字对上。课程支持文本和 Markdown；真实工程还提供 Office 与可选 PDF 解析。

- 段落是语义边界，预算限制每块大小。
- 超长段落无法按空行拆分时，按字符窗口硬切。
- 相邻块保留少量重叠，降低关键词刚好落在边界时的召回损失。
- 每块记录 `char_start`、`char_end`，便于回到原文定位。

### 原理与调用逻辑：切块必须能映射回原文

chunk_text输入文档，输出有边界的片段。分段保证语义结构，硬切处理超长段，overlap帮助边界召回。起止位置的单位和文本规范化规则必须一致，否则引用看似存在却指错内容。

**带着问题实现：** 测试空文档、超长单段、Unicode和重复段；逐块把范围切回同一版本原文对比。相同文本的两个位置不应丢失位置身份，换文件名时也不能混为同一文档。

跨章节原理见[《从切块到检索评估》](../../知识进阶/06-从切块到检索评估.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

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

### 2.1 从空目录建立切块模块

在练习根目录创建包和测试目录。代码只依赖 Python 标准库，token 数按每 4 个字符约 1 个 token 估算。

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
mkdir -p backend/packages/harness/myagentflow/knowledge backend/tests/knowledge
touch backend/packages/harness/myagentflow/__init__.py backend/packages/harness/myagentflow/knowledge/__init__.py backend/tests/knowledge/__init__.py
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
    """超长段先取候选字符窗，再用同一个计数器验证。返回原文切片及全局位置。"""
    pieces = []
    start = 0
    while start < len(text):
        end = min(len(text), start + chunk_size * 4)
        while end > start + 1 and _count_tokens(text[start:end]) > chunk_size:
            end = start + (end - start) // 2
        value = text[start:end]
        if _count_tokens(value) > chunk_size:
            raise ValueError("单个字符已超出 token 预算，请增大 chunk_size")
        if value.strip():
            pieces.append((value, base_start + start, base_start + end))
        if end == len(text):
            break
        # 重叠只影响下一块的起点。至少前进一个字符，避免小窗口原地循环。
        start = max(start + 1, end - overlap * 4)
    return pieces


def chunk_text(text: str, chunk_size: int = 512, overlap: int = 50) -> list[dict]:
    """先按段落装箱，超长段再硬切；每块都携带原文的左闭右开字符区间。"""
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

        # 候选区间包含原文分隔符；插入空行或重拼段落都会使引文位置失真。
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

### 2.2 从本地文件生成可引用的块

先保存解析器，再保存调用解析器和切块器的文件入口。每个块的坐标都相对于本次解码后的字符序列。换行会按文本读取规则归一化，重新编辑文件后应重建引用。

`my-agent-flow/backend/packages/harness/myagentflow/knowledge/parser.py`

```python
"""第一阶段的文件入口：读取本地 UTF-8 文本，交给后续切块器。"""
from pathlib import Path


def parse_file(file_path: str | Path) -> str:
    """返回解码后的文本；格式或编码错误明确失败，避免用乱码建立搜索索引。"""
    path = Path(file_path)
    if path.suffix.lower() not in {".txt", ".md", ".markdown"}:
        raise ValueError(f"本章支持 .txt / .md / .markdown：{path.name}")
    return path.read_text(encoding="utf-8")
```

`my-agent-flow/backend/packages/harness/myagentflow/knowledge/ingest.py`

```python
"""把来源和切片一起交给索引层，让检索命中能回到本次解析得到的原文。"""
from pathlib import Path

from myagentflow.knowledge.chunker import chunk_text
from myagentflow.knowledge.parser import parse_file


def chunk_file(file_path: str | Path, *, chunk_size: int = 512, overlap: int = 50) -> list[dict]:
    """坐标以解析后的 Unicode 字符计；文档内容变化后应重新解析、切块并更新索引。"""
    path = Path(file_path)
    source = parse_file(path)
    return [dict(chunk, source=str(path))
            for chunk in chunk_text(source, chunk_size=chunk_size, overlap=overlap)]
```

my-agent-flow/backend/tests/knowledge/test_ch06_01_chunker_minimal.py
```python
# 测试目的：验证test_chunk_shape_and_offsets对应的行为；边界断言与本节最小验收一致。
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


def test_citation_points_to_exact_slice_across_irregular_blank_lines():
    """若分段后再用两个换行拼接，展示的引文与标注位置就会指向不同的正文。"""
    from myagentflow.knowledge.chunker import chunk_text

    source = "alpha\n  \n\nbeta\n\nomega"
    chunks = chunk_text(source, chunk_size=80, overlap=1)
    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk["content"] == source[chunk["char_start"]:chunk["char_end"]] == source


def test_measured_budget_controls_hard_split(monkeypatch):
    """把计数器替换成每字符一单位，复现稠密文本中固定四字符窗口超过预算的情况。"""
    from itertools import pairwise

    from myagentflow.knowledge import chunker

    monkeypatch.setattr(chunker, "_count_tokens", len)
    text = "春夏秋冬" * 16
    parts = chunker.chunk_text(text, chunk_size=5, overlap=1)
    assert max(item["token_count"] for item in parts) <= 5
    assert parts[0]["char_start"] == 0 and parts[-1]["char_end"] == len(text)
    assert all(left["char_start"] < right["char_start"] <= left["char_end"]
               for left, right in pairwise(parts))


def test_file_to_citable_chunks(tmp_path):
    """从磁盘进入主入口。用第二块的来源路径和字符区间回读，而非只检查键存在。"""
    import pytest
    from myagentflow.knowledge.ingest import chunk_file
    from myagentflow.knowledge.parser import parse_file

    path = tmp_path / "读书笔记.md"
    path.write_text("先识别输入格式。\n \n再保存每块的字符区间。" * 12, encoding="utf-8")
    parts = chunk_file(path, chunk_size=5, overlap=1)
    assert len(parts) > 1
    for part in parts:
        assert part["source"] == str(path)
        assert parse_file(part["source"])[part["char_start"]:part["char_end"]] == part["content"]
    binary = tmp_path / "unknown.bin"
    binary.write_bytes(b"\x01")
    with pytest.raises(ValueError):
        chunk_file(binary)
```

从练习根目录运行完整的本章测试：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/knowledge/test_ch06_01_chunker_minimal.py -q
```

预期 `8 passed`。测试覆盖文件回读、按实际计数器收缩窗口、段间不规则空白，以及 `_count_tokens` 定义与计数、原文偏移、段落分隔符预算、重叠后的预算和硬切。

- Markdown / Office / PDF 解析器应先产出纯文本，再调用 `chunk_text`。
- 标题路径可以作为独立元数据拼入块，但字符区间仍以原文件提取出的文本为准。
- 生产检索可换用 `tiktoken` 等 tokenizer；估算器与预算比较必须使用同一口径。

本章没有测试真实文件格式解析、索引构建或向量写入；这些步骤不属于本练习的输入闭环。

### 按顺序保存本章文件

目录首次出现时保存下列包入口，测试目录与实现目录分别初始化。

`my-agent-flow/backend/packages/harness/myagentflow/knowledge/__init__.py`

```python
"""本章包入口。"""
```

`my-agent-flow/backend/tests/knowledge/__init__.py`

```python
"""本章包入口。"""
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

### 3.1 完整测试文件（可直接保存后运行）

正文 §2.1 已提供独立最小测试的完整源码；它属于本练习工程，不要求从现成仓库复制。

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/knowledge/test_ch06_01_chunker_minimal.py -q
```

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/knowledge/test_ch06_01_chunker_minimal.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界
