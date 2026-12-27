# 第 06.3 章　Owned Knowledge 与知识地图

[章节目录](../README.md#章节) · [agent_learning · 知识库隔离与检索策略](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/04_retrieval_strategies.md)

**知识点**　知识库可见性先限定候选来源，混合检索再组合稀疏、向量或图上的候选。最终回答可带引用用于复核。

**动手观察**　先找 06 篇的无命中分支，再查原仓 Owned Knowledge 的可见性检查。记录同一查询用不同身份为什么可能返回不同候选。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线与已完成的前序章节，在 `my-agent-flow/backend` 同一工程中按本页目录树新建/修改文件。01–02 的 `AgentFlowBot` 代码不是本工程依赖；尚未学习的后续章节不作前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/knowledge/owned/` 中的 `kg.py`、`ids.py`、`service.py`。
- `packages/harness/myagentflow/knowledge/` 中的 `wiki_chunker.py`、`index_builder.py`。
- `tests/chapters/` 中的 `test_ch05_03_owned.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

把自有文档的所有权、来源与图关系串进一次检索。

- 库 ID 划定访问范围，文档 ID 区分同名来源，chunk ID 对应可引用片段。
- 知识图谱的边与向量相似度各表达一种关系。

### 原理与调用逻辑：拥有权先于知识地图

Owned Knowledge管理知识归属，图节点和边表达实体及关系。查询先确定允许的知识范围，再召回文本或关系；不能召回全部内容后交给模型自行判断哪些能透露。

**带着问题实现：** 同名实体放在两个知识库，验证节点、边和文档候选都不串库。图边需要可回溯证据，漂亮的图形和节点数量都不构成答案正确的证明。

跨章节原理见[《从切块到检索评估》](../../知识进阶/06-从切块到检索评估.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

原仓从 Owned Knowledge 路由进入 service，读 kb_visible_to_principal、上传和 ask/search。再从知识图库代码取一条三元组沿边追到展示数据。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/knowledge/owned/kg.py` 创建或修改 `add_triples`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch05_03_owned.py -q`，确认两个实体一条边；graph_payload 的 nodes/edges 与 stats 对得上。

节点和边的 JSON 属性来自 SQLite 列。旧数据的解码错误只令该列取默认值；查询失败或程序自身异常仍向上返回，避免呈现一个看似成功的空图。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/owned/kg.py

```python
"""一、文件说明
    使用 SQLite 保存知识实体及其关系；解析可选 JSON 属性时允许旧数据降级。

二、目录结构
    packages/harness/myagentflow/knowledge/owned/
    └── kg.py  ← 本文件

三、关键方法
    _loads 只处理解码失败；实体和关系的读写仍由对应查询报告数据库错误。
"""

from __future__ import annotations

import json
import re
from typing import Any

from myagentflow.knowledge.owned.db import db
from myagentflow.knowledge.owned.ids import new_id, utc_now


def upsert_node(
    kb_id: str,
    name: str,
    *,
    chunk_id: str | None = None,
    attrs: list[Any] | None = None,
) -> dict[str, Any]:
    """写入或更新实体节点；同名节点合并 chunk_ids 与 attrs。"""
    label = _norm_name(name)
    if not label:
        raise ValueError("entity name required")
    now = utc_now()
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM kg_nodes WHERE kb_id = ? AND name = ?", (kb_id, label)
        ).fetchone()
        if row:
            node_id = row["id"]
            chunk_ids = _loads(row["chunk_ids_json"], [])
            if chunk_id and chunk_id not in chunk_ids:
                chunk_ids.append(chunk_id)
            attrs_list = _loads(row["attrs_json"], [])
            for attr in attrs or []:
                if attr not in attrs_list:
                    attrs_list.append(attr)
            conn.execute(
                """
                UPDATE kg_nodes
                SET chunk_ids_json = ?, attrs_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    json.dumps(chunk_ids, ensure_ascii=False),
                    json.dumps(attrs_list, ensure_ascii=False),
                    now,
                    node_id,
                ),
            )
        else:
            node_id = new_id("kgn_")
            conn.execute(
                """
                INSERT INTO kg_nodes(id, kb_id, name, attrs_json, chunk_ids_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    node_id,
                    kb_id,
                    label,
                    json.dumps(attrs or [], ensure_ascii=False),
                    json.dumps([chunk_id] if chunk_id else [], ensure_ascii=False),
                    now,
                    now,
                ),
            )
        row = conn.execute("SELECT * FROM kg_nodes WHERE id = ?", (node_id,)).fetchone()
    return {
        "id": row["id"],
        "kbId": row["kb_id"],
        "name": row["name"],
        "attrs": _loads(row["attrs_json"], []),
        "chunkIds": _loads(row["chunk_ids_json"], []),
    }


def upsert_edge(kb_id: str, src_id: str, dst_id: str, rel_type: str) -> dict[str, Any]:
    """写入一条有向边；同 src/dst/rel 只保留一条，自环直接拒绝。"""
    rel = _norm_name(rel_type) or "related_to"
    if src_id == dst_id:
        raise ValueError("self-edge not allowed")
    now = utc_now()
    with db() as conn:
        existing = conn.execute(
            """
            SELECT * FROM kg_edges
            WHERE kb_id = ? AND src_node_id = ? AND dst_node_id = ? AND rel_type = ?
            """,
            (kb_id, src_id, dst_id, rel),
        ).fetchone()
        if existing:
            edge_id = existing["id"]
        else:
            edge_id = new_id("kge_")
            conn.execute(
                """
                INSERT INTO kg_edges(id, kb_id, src_node_id, dst_node_id, rel_type, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (edge_id, kb_id, src_id, dst_id, rel, now),
            )
    return {
        "id": edge_id,
        "kbId": kb_id,
        "srcNodeId": src_id,
        "dstNodeId": dst_id,
        "relType": rel,
    }


def add_triples(
    kb_id: str,
    triples: list[tuple[str, str, str]],
    *,
    chunk_id: str | None = None,
) -> dict[str, int]:
    """批量写 ``(src, rel, dst)``，返回节点触碰次数与边新增次数。"""
    nodes = 0
    edges = 0
    for src, rel, dst in triples:
        src_name = _norm_name(src)
        dst_name = _norm_name(dst)
        if not src_name or not dst_name or src_name == dst_name:
            continue
        source = upsert_node(kb_id, src_name, chunk_id=chunk_id)
        target = upsert_node(kb_id, dst_name, chunk_id=chunk_id)
        nodes += 2
        upsert_edge(kb_id, source["id"], target["id"], rel)
        edges += 1
    return {"nodesTouched": nodes, "edgesAdded": edges}


def find_nodes_by_query(
    kb_id: str, query: str, *, limit: int = 8
) -> list[dict[str, Any]]:
    """按名称子串查实体；空查询返回空列表。"""
    label = _norm_name(query)
    if not label:
        return []
    with db() as conn:
        rows = conn.execute(
            """
            SELECT * FROM kg_nodes
            WHERE kb_id = ? AND name LIKE ?
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (kb_id, f"%{label}%", max(1, int(limit))),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "kbId": row["kb_id"],
            "name": row["name"],
            "attrs": _loads(row["attrs_json"], []),
            "chunkIds": _loads(row["chunk_ids_json"], []),
        }
        for row in rows
    ]


def list_nodes(kb_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
    """列出实体节点，按更新时间倒序。"""
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM kg_nodes WHERE kb_id = ? ORDER BY updated_at DESC LIMIT ?",
            (kb_id, max(1, int(limit))),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "kbId": row["kb_id"],
            "name": row["name"],
            "attrs": _loads(row["attrs_json"], []),
            "chunkIds": _loads(row["chunk_ids_json"], []),
        }
        for row in rows
    ]


def graph_payload(
    kb_id: str, *, center: str | None = None, limit: int = 80
) -> dict[str, Any]:
    """输出力导向图需要的 nodes/edges；center 存在时只保留一跳邻居。"""
    nodes_raw = list_nodes(kb_id, limit=limit)
    by_id = {node["id"]: node for node in nodes_raw}
    if center and nodes_raw:
        center_node = next(
            (
                node
                for node in nodes_raw
                if node["name"] == center or node["id"] == center
            ),
            None,
        )
        if center_node:
            keep = {center_node["id"]}
            with db() as conn:
                rows = conn.execute(
                    """
                    SELECT src_node_id, dst_node_id FROM kg_edges
                    WHERE kb_id = ? AND (src_node_id = ? OR dst_node_id = ?)
                    """,
                    (kb_id, center_node["id"], center_node["id"]),
                ).fetchall()
            for row in rows:
                keep.add(row["src_node_id"])
                keep.add(row["dst_node_id"])
            nodes_raw = [by_id[node_id] for node_id in keep if node_id in by_id]

    node_ids = {node["id"] for node in nodes_raw}
    with db() as conn:
        if node_ids:
            placeholders = ",".join("?" * len(node_ids))
            edge_rows = conn.execute(
                f"""
                SELECT * FROM kg_edges
                WHERE kb_id = ? AND src_node_id IN ({placeholders}) AND dst_node_id IN ({placeholders})
                LIMIT ?
                """,
                [kb_id, *node_ids, *node_ids, max(1, int(limit)) * 3],
            ).fetchall()
        else:
            edge_rows = []

    nodes = [
        {
            "id": node["id"],
            "label": node["name"],
            "path": node["name"],
            "category": "entity",
        }
        for node in nodes_raw
    ]
    edges = [
        {
            "source": row["src_node_id"],
            "target": row["dst_node_id"],
            "type": row["rel_type"],
            "label": row["rel_type"],
        }
        for row in edge_rows
    ]
    return {
        "kbId": kb_id,
        "kind": "entity",
        "center": center,
        "nodes": nodes,
        "edges": edges,
        "nodeCount": len(nodes),
        "edgeCount": len(edges),
    }


def delete_by_kb(kb_id: str) -> None:
    """删除该库全部实体图数据。"""
    with db() as conn:
        conn.execute("DELETE FROM kg_edges WHERE kb_id = ?", (kb_id,))
        conn.execute("DELETE FROM kg_nodes WHERE kb_id = ?", (kb_id,))


def stats(kb_id: str) -> dict[str, int]:
    """返回节点数与边数。"""
    with db() as conn:
        node_count = conn.execute(
            "SELECT COUNT(*) AS c FROM kg_nodes WHERE kb_id = ?", (kb_id,)
        ).fetchone()["c"]
        edge_count = conn.execute(
            "SELECT COUNT(*) AS c FROM kg_edges WHERE kb_id = ?", (kb_id,)
        ).fetchone()["c"]
    return {"nodeCount": int(node_count), "edgeCount": int(edge_count)}


def _loads(raw: str | None, default: Any) -> Any:
    """安全解析 JSON 列；坏数据退回 default。"""
    try:
        return json.loads(raw or "") if raw else default
    except (ValueError, TypeError, RecursionError):
        return default


def _norm_name(name: str) -> str:
    """实体名归一：压缩空白并截断到 120 字符。"""
    return re.sub(r"\s+", " ", str(name or "").strip())[:120]
```

用仿写用例建立不同 owner scope 的库，在其中一库上传 Markdown 并写一条实体关系，记录库、文档、片段 ID。对照原仓 kb_visible_to_principal 的 principal 分支和 ask 的来源返回。

仿写代码对照见 [`h:knowledge/owned/service.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/owned/service.py)、[`h:knowledge/owned/kg.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/owned/kg.py)、[`t:test_ch05_03_owned.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch05_03_owned.py)。

### 按顺序保存本章文件

先生成知识条目标识，再把段落切块并补上索引字段；service 将它们与知识地图持久化到 06.2 的同一数据库。

`my-agent-flow/backend/packages/harness/myagentflow/knowledge/owned/ids.py`

```python
"""id 与时间工具：知识库里的文档、块、文件夹、图节点都用同一套前缀 id。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime


def new_id(prefix: str = "") -> str:
    """生成 ``prefix + uuid hex``；prefix 为空时只返回 hex。"""
    uid = uuid.uuid4().hex
    return f"{prefix}{uid}" if prefix else uid


def utc_now() -> str:
    """当前 UTC 时间，秒级精度，以 Z 结尾。"""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
```

`my-agent-flow/backend/packages/harness/myagentflow/knowledge/wiki_chunker.py`

```python
"""Wiki 式切块：先按 Markdown 标题切章节，再把过小的相邻章节合并，超长章节才走窗口切。"""

from __future__ import annotations

import re

from myagentflow.knowledge.chunker import _count_tokens, chunk_text

_MAX_SECTION_TOKENS = 900
_MIN_SECTION_TOKENS = 120
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)


def auto_chunk_document(text: str, *, file_name: str = "") -> list[dict]:
    """按文档结构切块，返回兼容 ``chunk_text`` 的字段并额外带 ``heading_path``。"""
    raw = (text or "").strip()
    if not raw:
        return []

    is_markdown = (
        file_name.lower().endswith(".md") or _HEADING_RE.search(raw) is not None
    )
    sections = (
        _split_markdown_sections(raw) if is_markdown else _split_plain_sections(raw)
    )
    merged = _merge_small_sections(sections)

    chunks: list[dict] = []
    for section in merged:
        content = section["content"].strip()
        if not content:
            continue
        chunks.append(
            {
                "content": content,
                "token_count": _count_tokens(content),
                "char_start": section["start"],
                "char_end": section["end"],
                "heading_path": section.get("heading_path")
                or section.get("title")
                or file_name
                or "正文",
                "title": section.get("title") or "",
                "index_text": "",
            }
        )
    if chunks:
        return chunks

    legacy = chunk_text(raw, chunk_size=512, overlap=50)
    for item in legacy:
        item["heading_path"] = file_name or "正文"
        item["title"] = ""
        item["index_text"] = ""
    return legacy


def _split_markdown_sections(text: str) -> list[dict]:
    """按 # 标题切段；heading_path 用标题栈拼成 ``一级 / 二级``。"""
    matches = list(_HEADING_RE.finditer(text))
    if not matches:
        return _split_plain_sections(text)

    sections: list[dict] = []
    heading_stack: list[tuple[int, str]] = []
    for index, match in enumerate(matches):
        level = len(match.group(1))
        title = match.group(2).strip()
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)

        while heading_stack and heading_stack[-1][0] >= level:
            heading_stack.pop()
        heading_stack.append((level, title))
        path = " / ".join(heading for _, heading in heading_stack)
        body = text[match.end() : end].strip()
        content = (
            f"{match.group(0).strip()}\n\n{body}".strip()
            if body
            else match.group(0).strip()
        )
        sections.append(
            {
                "start": start,
                "end": end,
                "title": title,
                "heading_path": path,
                "content": content,
                "tokens": _count_tokens(content),
            }
        )

    prefix = text[: matches[0].start()].strip()
    if prefix:
        sections.insert(
            0,
            {
                "start": 0,
                "end": matches[0].start(),
                "title": "概述",
                "heading_path": "概述",
                "content": prefix,
                "tokens": _count_tokens(prefix),
            },
        )
    return sections


def _split_plain_sections(text: str) -> list[dict]:
    """没有标题时按空行切段，首行作为这一段的标题。"""
    sections: list[dict] = []
    cursor = 0
    for part in re.split(r"\n\n+", text):
        stripped = part.strip()
        if not stripped:
            cursor += len(part) + 2
            continue
        start = text.find(stripped, cursor)
        end = start + len(stripped)
        title = stripped.split("\n", 1)[0][:48]
        sections.append(
            {
                "start": start,
                "end": end,
                "title": title,
                "heading_path": title,
                "content": stripped,
                "tokens": _count_tokens(stripped),
            }
        )
        cursor = end
    return sections


def _merge_small_sections(sections: list[dict]) -> list[dict]:
    """合并相邻小章节；超长章节再交给 ``chunk_text`` 做重叠窗口切。"""
    if not sections:
        return []

    merged: list[dict] = []
    buffer: dict | None = None

    def flush() -> None:
        nonlocal buffer
        if buffer:
            merged.append(buffer)
            buffer = None

    for section in sections:
        tokens = int(section.get("tokens") or _count_tokens(section["content"]))
        if tokens > _MAX_SECTION_TOKENS:
            flush()
            merged.append(section)
            continue
        if buffer is None:
            buffer = dict(section)
            continue
        combined = int(buffer.get("tokens") or 0) + tokens
        if combined <= _MAX_SECTION_TOKENS:
            buffer["content"] = f"{buffer['content']}\n\n{section['content']}".strip()
            buffer["end"] = section["end"]
            buffer["tokens"] = combined
            if buffer.get("title") != section.get("title") and section.get("title"):
                buffer["heading_path"] = (
                    f"{buffer.get('heading_path', '')} / {section.get('title', '')}".strip(
                        " /"
                    )
                )
        else:
            flush()
            buffer = dict(section)
    flush()

    out: list[dict] = []
    for section in merged:
        if _count_tokens(section["content"]) <= _MAX_SECTION_TOKENS:
            out.append(section)
            continue
        for piece in chunk_text(
            section["content"], chunk_size=_MAX_SECTION_TOKENS, overlap=40
        ):
            out.append(
                {
                    "start": section["start"] + piece["char_start"],
                    "end": section["start"] + piece["char_end"],
                    "title": section.get("title") or "",
                    "heading_path": section.get("heading_path")
                    or section.get("title")
                    or "正文",
                    "content": piece["content"],
                    "tokens": piece["token_count"],
                }
            )
    return out
```

`my-agent-flow/backend/packages/harness/myagentflow/knowledge/index_builder.py`

```python
"""规则式索引文本：生成文档摘要、给每个块加索引行，并决定喂给 embedding 的文本。"""

from __future__ import annotations

import json
import re


def build_document_summary(text: str, *, file_name: str = "") -> tuple[str, str]:
    """返回 ``(summary_text, summary_index)``；标题优先取一级标题，否则用文件名。"""
    raw = (text or "").strip()
    if not raw:
        return "", file_name or "空文档"

    title = file_name or "文档"
    first_block = re.split(r"\n\n+", raw, maxsplit=1)[0].strip()
    first_line = first_block.split("\n", 1)[0].strip()
    if first_line.startswith("#"):
        title = first_line.lstrip("#").strip() or title

    summary_parts: list[str] = [title]
    body_preview = first_block[:600].strip()
    if body_preview and body_preview != title:
        summary_parts.append(body_preview)
    summary_text = "\n\n".join(summary_parts)[:1200]
    keywords = _extract_keywords(raw, limit=12)
    summary_index = " · ".join([title, *keywords[:8]]) if keywords else title
    return summary_text, summary_index


def enrich_chunk_indexes(chunks: list[dict], *, file_name: str = "") -> list[dict]:
    """给每个块补 ``index_text`` 与 ``metadata_json``；不修改传入列表。"""
    out: list[dict] = []
    for index, chunk in enumerate(chunks):
        heading = str(
            chunk.get("heading_path")
            or chunk.get("title")
            or file_name
            or f"段落 {index + 1}"
        )
        keywords = _extract_keywords(chunk.get("content") or "", limit=6)
        index_text = " · ".join([heading, *keywords]) if keywords else heading
        meta = {
            "heading_path": heading,
            "index_text": index_text,
            "title": chunk.get("title") or "",
            "kind": "section",
        }
        enriched = dict(chunk)
        enriched["index_text"] = index_text
        enriched["metadata_json"] = json.dumps(meta, ensure_ascii=False)
        out.append(enriched)
    return out


def embedding_text_for_chunk(chunk: dict) -> str:
    """向量化文本：索引行不在正文里时拼在正文前，帮助专有名词与章节名命中。"""
    index_text = str(chunk.get("index_text") or "").strip()
    content = str(chunk.get("content") or "").strip()
    if index_text and index_text not in content:
        return f"{index_text}\n\n{content}"
    return content


def summary_vector_chunk_id(file_id: str) -> str:
    """文档摘要块的稳定 id；用前缀区分正文块。"""
    return f"summary_{file_id}"


def _extract_keywords(text: str, *, limit: int = 8) -> list[str]:
    """提取中文连续词与英文标识符，去重后截断；只作索引提示，不追求分词精度。"""
    tokens = re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z][A-Za-z0-9_-]{2,}", text or "")
    seen: set[str] = set()
    out: list[str] = []
    for token in tokens:
        key = token.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(token)
        if len(out) >= limit:
            break
    return out
```

`my-agent-flow/backend/packages/harness/myagentflow/knowledge/owned/service.py`

```python
"""Owned Knowledge 业务入口：知识库、归属范围、文档、目录与块的读写。"""

from __future__ import annotations

from typing import Any

from myagentflow.knowledge.index_builder import enrich_chunk_indexes
from myagentflow.knowledge.owned.db import db
from myagentflow.knowledge.owned.ids import new_id, utc_now
from myagentflow.knowledge.wiki_chunker import auto_chunk_document

_SKIP_FOLDER_NAMES = {".git", ".svn", "__pycache__", "node_modules", ".venv"}


def list_bases(owner_scope: str | None = None) -> list[dict[str, Any]]:
    """列出知识库；传 owner_scope 时只返回 public + 同 scope 的库。"""
    with db() as conn:
        if owner_scope:
            rows = conn.execute(
                "SELECT * FROM kb_bases WHERE owner_scope IN ('public', ?) ORDER BY created_at DESC",
                (owner_scope,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM kb_bases ORDER BY created_at DESC"
            ).fetchall()
    return [_row_base(row) for row in rows]


def create_base(payload: dict[str, Any]) -> dict[str, Any]:
    """按 payload 建库；name 必填，ownerScope 默认 public。"""
    name = str(payload.get("name") or payload.get("title") or "").strip()
    if not name:
        raise ValueError("base name is required")
    kb_id = str(payload.get("kbId") or payload.get("kb_id") or "").strip() or new_id(
        "kb_"
    )
    owner_scope = str(
        payload.get("ownerScope") or payload.get("owner_scope") or "public"
    ).strip()
    description = str(payload.get("description") or "").strip()
    now = utc_now()
    with db() as conn:
        conn.execute(
            """
            INSERT INTO kb_bases(kb_id, name, owner_scope, description, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (kb_id, name, owner_scope, description, now, now),
        )
    return get_base(kb_id) or {}


def get_base(kb_id: str) -> dict[str, Any] | None:
    """按 kb_id 取知识库；不存在返回 None。"""
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM kb_bases WHERE kb_id = ?", (kb_id,)
        ).fetchone()
    return _row_base(row) if row else None


def set_kb_owner_scope(kb_id: str, owner_scope: str) -> dict[str, Any]:
    """改知识库归属范围；用于把 public 库收归到某个工作区。"""
    scope = str(owner_scope or "").strip()
    if not scope:
        raise ValueError("owner_scope is required")
    with db() as conn:
        conn.execute(
            "UPDATE kb_bases SET owner_scope = ?, updated_at = ? WHERE kb_id = ?",
            (scope, utc_now(), kb_id),
        )
    return get_base(kb_id) or {}


def kb_visible_to_principal(kb_id: str, owner_scope: str | None) -> bool:
    """判断当前 scope 是否能看到该库；不存在的库一律不可见。"""
    base = get_base(kb_id)
    if not base:
        return False
    if base["ownerScope"] == "public":
        return True
    return bool(owner_scope and base["ownerScope"] == owner_scope)


def delete_base(kb_id: str) -> None:
    """删除知识库及其文档、块、目录与实体图；不触碰其他库。"""
    with db() as conn:
        conn.execute("DELETE FROM kb_chunks WHERE kb_id = ?", (kb_id,))
        conn.execute("DELETE FROM kb_documents WHERE kb_id = ?", (kb_id,))
        conn.execute("DELETE FROM kb_folders WHERE kb_id = ?", (kb_id,))
        conn.execute("DELETE FROM kg_edges WHERE kb_id = ?", (kb_id,))
        conn.execute("DELETE FROM kg_nodes WHERE kb_id = ?", (kb_id,))
        conn.execute("DELETE FROM kb_bases WHERE kb_id = ?", (kb_id,))


def list_documents(kb_id: str) -> list[dict[str, Any]]:
    """列出某库文档；附带 chunk 数，便于判断是否已经切块。"""
    with db() as conn:
        rows = conn.execute(
            """
            SELECT d.*, COUNT(c.chunk_id) AS chunk_count
            FROM kb_documents d
            LEFT JOIN kb_chunks c ON c.doc_id = d.doc_id
            WHERE d.kb_id = ?
            GROUP BY d.doc_id
            ORDER BY d.created_at DESC
            """,
            (kb_id,),
        ).fetchall()
    return [_row_doc(row) for row in rows]


def get_document(doc_id: str) -> dict[str, Any] | None:
    """按 doc_id 取文档正文与元数据。"""
    with db() as conn:
        row = conn.execute(
            """
            SELECT d.*, COUNT(c.chunk_id) AS chunk_count
            FROM kb_documents d
            LEFT JOIN kb_chunks c ON c.doc_id = d.doc_id
            WHERE d.doc_id = ?
            GROUP BY d.doc_id
            """,
            (doc_id,),
        ).fetchone()
    return _row_doc(row) if row else None


def upload_manual_markdown(
    kb_id: str,
    *,
    title: str,
    content: str,
    folder_path: str = "",
) -> dict[str, Any]:
    """写入一篇 Markdown 文档，按标题切块后落库。"""
    if not get_base(kb_id):
        raise ValueError("knowledge base not found")
    text = str(content or "")
    if not text.strip():
        raise ValueError("content is required")
    label = str(title or "").strip() or "note"
    file_name = f"{label}.md"
    folder = _resolve_folder_path(folder_path)
    now = utc_now()
    doc_id = new_id("doc_")

    with db() as conn:
        _ensure_folder_rows(conn, kb_id, folder, now=now)
        conn.execute(
            """
            INSERT INTO kb_documents(
                doc_id, kb_id, title, file_name, content, folder_path, source_type, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'manual', ?, ?)
            """,
            (doc_id, kb_id, label, file_name, text, folder, now, now),
        )

        chunks = enrich_chunk_indexes(
            auto_chunk_document(text, file_name=file_name), file_name=file_name
        )
        rows: list[tuple[Any, ...]] = []
        for ordinal, chunk in enumerate(chunks):
            rows.append(
                (
                    new_id("chunk_"),
                    kb_id,
                    doc_id,
                    ordinal,
                    chunk["content"],
                    chunk.get("heading_path") or "",
                    int(chunk.get("token_count") or 0),
                    int(chunk.get("char_start") or 0),
                    int(chunk.get("char_end") or 0),
                    now,
                )
            )
        if rows:
            conn.executemany(
                """
                INSERT INTO kb_chunks(
                    chunk_id, kb_id, doc_id, ordinal, content, heading_path,
                    token_estimate, char_start, char_end, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
    return get_document(doc_id) or {}


def list_chunks(doc_id: str) -> list[dict[str, Any]]:
    """列出某文档的全部块，按 ordinal 升序。"""
    with db() as conn:
        rows = conn.execute(
            """
            SELECT * FROM kb_chunks WHERE doc_id = ? ORDER BY ordinal ASC
            """,
            (doc_id,),
        ).fetchall()
    return [
        {
            "id": row["chunk_id"],
            "ordinal": row["ordinal"],
            "content": row["content"],
            "headingPath": row["heading_path"],
            "tokenEstimate": row["token_estimate"],
            "charStart": row["char_start"],
            "charEnd": row["char_end"],
        }
        for row in rows
    ]


def list_folders(kb_id: str) -> list[dict[str, Any]]:
    """返回目录地图：显式目录 + 文档路径推导出的隐式父目录。"""
    with db() as conn:
        explicit_rows = conn.execute(
            "SELECT path, created_at FROM kb_folders WHERE kb_id = ?", (kb_id,)
        ).fetchall()
        doc_rows = conn.execute(
            "SELECT folder_path FROM kb_documents WHERE kb_id = ?", (kb_id,)
        ).fetchall()

    explicit = {
        _resolve_folder_path(row["path"]): row["created_at"]
        for row in explicit_rows
        if row["path"]
    }
    paths: set[str] = set(explicit)
    for row in doc_rows:
        raw = _resolve_folder_path(row["folder_path"])
        if not raw:
            continue
        parts = raw.split("/")
        for index in range(1, len(parts) + 1):
            paths.add("/".join(parts[:index]))

    out: list[dict[str, Any]] = []
    for path in sorted(paths):
        out.append(
            {
                "path": path,
                "name": path.split("/")[-1],
                "explicit": path in explicit,
                "createdAt": explicit.get(path, ""),
            }
        )
    return out


def create_folder(kb_id: str, path: str) -> dict[str, Any]:
    """显式创建一个目录（含所有父目录）；重复创建返回既有的路径。"""
    if not get_base(kb_id):
        raise ValueError("knowledge base not found")
    folder = _resolve_folder_path(path)
    if not folder:
        raise ValueError("folder path required")
    now = utc_now()
    with db() as conn:
        _ensure_folder_rows(conn, kb_id, folder, now=now)
    return {"path": folder, "name": folder.split("/")[-1], "explicit": True}


def _resolve_folder_path(path: str | None) -> str:
    """归一化目录路径：斜杠分隔、去掉空段与危险段，拒绝隐藏目录。"""
    raw = str(path or "").strip().replace("\\", "/")
    parts = [part.strip() for part in raw.split("/") if part.strip()]
    if any(part in {".", ".."} or part.startswith(".") for part in parts):
        raise ValueError(f"hidden or unsafe folder path: {path}")
    if any(part in _SKIP_FOLDER_NAMES for part in parts):
        raise ValueError(f"skipped folder path: {path}")
    return "/".join(parts)


def _ensure_folder_rows(conn: Any, kb_id: str, path: str, *, now: str) -> None:
    """把 ``a/b/c`` 的每一层都写成显式目录行，父目录先于子目录。"""
    if not path:
        return
    parts = path.split("/")
    for index in range(1, len(parts) + 1):
        current = "/".join(parts[:index])
        conn.execute(
            """
            INSERT OR IGNORE INTO kb_folders(folder_id, kb_id, path, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (new_id("fld_"), kb_id, current, now, now),
        )


def _row_base(row: Any) -> dict[str, Any]:
    """把 kb_bases 行转成 API 使用的 camelCase 字段。"""
    return {
        "kbId": row["kb_id"],
        "name": row["name"],
        "ownerScope": row["owner_scope"],
        "description": row["description"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def _row_doc(row: Any) -> dict[str, Any]:
    """把 kb_documents 行转成 API 使用的 camelCase 字段。"""
    return {
        "id": row["doc_id"],
        "kbId": row["kb_id"],
        "title": row["title"],
        "fileName": row["file_name"],
        "folderPath": row["folder_path"],
        "sourceType": row["source_type"],
        "content": row["content"],
        "chunkCount": int(row["chunk_count"]),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch05_03_owned.py -q
```

能列出允许访问范围内的库，导入产生 chunks，关系图显示预期节点与边。产品验收再加未授权查询和含来源回答。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch05_03_owned.py`

```python
"""一、文件说明
    第 5 部分第 3 章：Owned Knowledge 的建库、归属过滤、文档切块、目录地图与实体图。

二、覆盖
    test_create_base_filters_owner_scope()   public 对所有 scope 可见，私有库只对本 scope。
    test_upload_markdown_creates_chunks()    上传 Markdown 后文档与块都落库。
    test_folders_include_implicit_parents()   目录地图包含显式与文档路径推导的父目录。
    test_kg_add_triples_and_graph()           三元组写节点/边，graph_payload 可渲染。

三、运行
    uv run pytest tests/chapters/test_ch05_03_owned.py -q
"""

from __future__ import annotations

import pytest
from myagentflow.config.paths import reset_paths_cache
from myagentflow.knowledge.owned import kg, service
from myagentflow.knowledge.owned.db import reset_db_state_for_tests


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    """每个用例换独立数据目录，避免 kb 行互相污染。"""
    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path))
    reset_paths_cache()
    reset_db_state_for_tests()
    yield tmp_path
    reset_db_state_for_tests()
    reset_paths_cache()

def test_create_base_filters_owner_scope(data_dir):
    """public 库对所有 scope 可见；personal:b 看不到 personal:a 的库。"""
    public = service.create_base({"name": "公共库", "ownerScope": "public"})
    private = service.create_base({"name": "A 的库", "ownerScope": "personal:a"})
    assert {item["kbId"] for item in service.list_bases("personal:a")} == {
        public["kbId"],
        private["kbId"],
    }
    assert {item["kbId"] for item in service.list_bases("personal:b")} == {
        public["kbId"]
    }
    assert service.kb_visible_to_principal(private["kbId"], "personal:a")
    assert not service.kb_visible_to_principal(private["kbId"], "personal:b")

def test_upload_markdown_creates_chunks(data_dir):
    """上传后文档可查，块带 heading_path 且 ordinal 从 0 开始。"""
    kb = service.create_base({"name": "手册"})
    doc = service.upload_manual_markdown(
        kb["kbId"],
        title="部署",
        content="# 部署\n\n使用 uvicorn 启动。\n\n## 回滚\n\n切回上一个版本。",
    )
    assert doc["chunkCount"] >= 1
    assert service.list_documents(kb["kbId"])[0]["id"] == doc["id"]

    chunks = service.list_chunks(doc["id"])
    assert chunks[0]["ordinal"] == 0
    assert chunks[0]["headingPath"]
    assert "部署" in chunks[0]["content"]

def test_folders_include_implicit_parents(data_dir):
    """上传到 work/notes 后，目录地图要自动补出 work 这一层。"""
    kb = service.create_base({"name": "目录测试"})
    service.upload_manual_markdown(
        kb["kbId"], title="笔记", content="# 笔记\n\n正文", folder_path="work/notes"
    )
    folders = service.list_folders(kb["kbId"])
    assert [item["path"] for item in folders] == ["work", "work/notes"]
    assert folders[0]["explicit"] is True

    created = service.create_folder(kb["kbId"], "readme/guides")
    assert created["path"] == "readme/guides"
    assert "readme" in {item["path"] for item in service.list_folders(kb["kbId"])}

def test_kg_add_triples_and_graph(data_dir):
    """两个实体一条边；graph_payload 的 nodes/edges 与 stats 对得上。"""
    kb = service.create_base({"name": "图测试"})
    report = kg.add_triples(kb["kbId"], [("代码索引", "uses", "SQLite FTS5")])
    assert report["edgesAdded"] == 1

    payload = kg.graph_payload(kb["kbId"])
    assert payload["nodeCount"] == 2
    assert payload["edgeCount"] == 1
    assert {node["label"] for node in payload["nodes"]} == {"代码索引", "SQLite FTS5"}
    assert kg.stats(kb["kbId"]) == {"nodeCount": 2, "edgeCount": 1}
    assert kg.find_nodes_by_query(kb["kbId"], "FTS")[0]["name"] == "SQLite FTS5"
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch05_03_owned.py -q
```

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch05_03_owned.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

仿写仓这组用例证明所有权过滤、切块与图存储。原仓的问答入口、知识地图与问答界面各有自己的契约。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
