# 第 06.4 章　Workspace 代码索引

[章节目录](../README.md#章节) · [agent_learning · 代码符号与增量索引](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_23_coding_agent/02_code_understanding.md)

**知识点**　函数名、类型和导入关系适合结构化索引。文件变化后应更新受影响符号，并移除已删除的旧条目。

**动手观察**　跑代码索引用例，找出符号增加、更新或删除对应的断言；在原仓定位建索引与查询的入口。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线与已完成的前序章节，在 `my-agent-flow/backend` 同一工程中按本页目录树新建/修改文件。01–02 的 `AgentFlowBot` 代码不是本工程依赖；尚未学习的后续章节不作前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/code_index/` 中的 `symbols.py`、`tokenize.py`、`import_bindings.py`、`internal_refs.py`、`store.py`。
- `tests/chapters/` 中的 `test_ch05_04_code_index.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

在一个小工作区找定义和调用方，并验证重建后旧符号消失。

- AST 或语法树生成结构化符号。
- 声明、引用和 import binding 是三类证据。
- 增量索引依靠文件变更判断并清除旧索引项。

### 原理与调用逻辑：代码索引不是普通文本搜索

extract_symbols从语法树提取函数和类，引用解析器处理模块与别名，文本词项补充自然语言查询。代码位置要带版本；编辑后旧行号不能继续当准确引用。

**带着问题实现：** 依次新增、改名、删除一个文件再更新索引，检查旧符号消失且新引用可跳转。动态导入和语言语法覆盖范围要明确，正则回退不能被称为完整语义分析。

跨章节原理见[《从切块到检索评估》](../../知识进阶/06-从切块到检索评估.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

原仓从 store.build_index 追到文件索引和 extract_symbols，再看 search_index。读 watcher 了解目录变化从哪里进入。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/code_index/symbols.py` 创建或修改 `extract_symbols`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch05_04_code_index.py -q`，确认索引后按符号名能拿到准确的 path/line/kind。

my-agent-flow/backend/packages/harness/myagentflow/code_index/symbols.py

```python
"""符号抽取：Python 用 ast 拿类/函数/方法，其他语言退化为正则；只抽本章查询要用的名字与行号。"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_PY_DEF_RE = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
_GENERIC_DEF_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?(?:def|class|function|func|interface|type|enum)\s+"
    r"([A-Za-z_$][A-Za-z0-9_$]*)"
)


def extract_symbols(
    workspace_root: str | Path | None,
    relative_path: str,
    text: str,
    *,
    for_full_build: bool = False,
) -> list[dict]:
    """抽取符号；``workspace_root`` 目前只用于统一路径语义，不参与解析。"""
    del workspace_root, for_full_build  # 保持与上游同名参数，当前实现不需要工作区上下文
    path = str(relative_path or "")
    if path.endswith(".py"):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return _regex_python_symbols(path, text)
        symbols: list[dict] = []
        _walk_python(tree, text, symbols)
        return symbols
    return _generic_symbols(path, text)


def _walk_python(tree: ast.AST, text: str, out: list[dict]) -> None:
    """遍历 Python AST，给每个类/函数/方法补签名与行号。"""
    lines = text.splitlines()

    def visit(node: ast.AST, container: str = "") -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            kind = (
                "class"
                if isinstance(node, ast.ClassDef)
                else ("method" if container else "function")
            )
            symbol = {
                "name": node.name,
                "kind": kind,
                "line": int(node.lineno),
                "end_line": int(
                    getattr(node, "end_lineno", node.lineno) or node.lineno
                ),
                "signature": _signature(lines, node.lineno),
                "container": container,
            }
            _append(out, symbol)
            child_container = node.name if kind in {"class", "method"} else container
            for child in getattr(node, "body", []):
                visit(child, child_container)
            return
        for child in ast.iter_child_nodes(node):
            visit(child, container)

    visit(tree)


def _regex_python_symbols(path: str, text: str) -> list[dict]:
    """AST 解析失败时按行匹配 def/class，至少保证名字能搜到。"""
    out: list[dict] = []
    lines = text.splitlines()
    for index, line in enumerate(lines, start=1):
        match = _PY_DEF_RE.match(line)
        if not match:
            continue
        name = match.group(1)
        kind = (
            "class"
            if line.lstrip().startswith(("class ", "async class "))
            else "function"
        )
        _append(
            out,
            {
                "name": name,
                "kind": kind,
                "line": index,
                "end_line": index,
                "signature": line.strip(),
                "container": "",
            },
        )
    return out


def _generic_symbols(path: str, text: str) -> list[dict]:
    """非 Python 文件用通用正则抽顶层声明，够用于定位文件与行号。"""
    out: list[dict] = []
    for index, line in enumerate(text.splitlines(), start=1):
        match = _GENERIC_DEF_RE.match(line)
        if not match:
            continue
        keyword = line.strip().split()[0]
        kind = (
            "class" if keyword in {"class", "interface", "type", "enum"} else "function"
        )
        _append(
            out,
            {
                "name": match.group(1),
                "kind": kind,
                "line": index,
                "end_line": index,
                "signature": line.strip()[:240],
                "container": "",
            },
        )
    return out


def _append(out: list[dict], symbol: dict) -> None:
    """去重：同名同 kind 同行只保留一条。"""
    key = (symbol["name"], symbol["kind"], symbol["line"])
    if any((item["name"], item["kind"], item["line"]) == key for item in out):
        return
    out.append(symbol)


def _signature(lines: list[str], lineno: int) -> str:
    """取定义首行，最多 240 字符，供搜索结果直接展示。"""
    if 1 <= lineno <= len(lines):
        return lines[lineno - 1].strip()[:240]
    return ""
```

用两个 Python 文件定义并调用一个函数，跟跑仿写的定义、引用和增量用例。把定义重命名，比较改名前后索引；给依赖目录放同名符号验证排除。

仿写代码对照见 [`h:code_index/symbols.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/code_index/symbols.py)、[`h:code_index/store.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/code_index/store.py)、[`h:code_index/internal_refs.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/code_index/internal_refs.py)、[`t:test_ch05_04_code_index.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch05_04_code_index.py)。

### 按顺序保存本章文件

符号提取只解决“定义在哪里”。保存以下分词、导入关系、内部引用及 SQLite 存储文件，再运行索引更新与检索断言。

`my-agent-flow/backend/packages/harness/myagentflow/code_index/tokenize.py`

```python
"""代码检索用的轻量分词：拆 CamelCase/snake_case，抽标识符与中文二元组，拼 FTS 辅助文本。"""

from __future__ import annotations

import re

_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{1,}")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_STOPWORDS = {
    "def",
    "class",
    "return",
    "import",
    "from",
    "self",
    "none",
    "true",
    "false",
    "async",
    "await",
    "function",
    "const",
    "let",
    "var",
}


def split_identifier(identifier: str) -> list[str]:
    """把 ``HTTPServer`` / ``snake_case`` 拆成可检索片段。"""
    raw = str(identifier or "").strip()
    if not raw:
        return []
    pieces = [piece for piece in re.split(r"[_\W]+", raw) if piece]
    out: list[str] = []
    for piece in pieces:
        out.append(piece)
        out.extend(part for part in _CAMEL_RE.sub(" ", piece).split() if part)
    return out


def tokens_from_text(text: str, *, max_tokens: int = 400) -> list[str]:
    """从代码文本抽 token；标识符拆词、中文取二元组，去重后截断。"""
    seen: set[str] = set()
    out: list[str] = []

    def add(token: str) -> None:
        key = token.casefold()
        if len(key) < 2 or key in _STOPWORDS or key in seen:
            return
        seen.add(key)
        out.append(token)

    raw = str(text or "")
    for match in _IDENTIFIER_RE.finditer(raw):
        for piece in split_identifier(match.group(0)):
            add(piece)
    for match in _CJK_RE.finditer(raw):
        run = match.group(0)
        add(run)
        for index in range(len(run) - 1):
            add(run[index : index + 2])
    return out[:max_tokens]


def build_fts_aux_text(
    *, path: str, symbols: list[dict], text: str = "", max_chars: int = 20000
) -> str:
    """拼 FTS 文本：路径 + 符号名 + 源码，符号权重靠前。"""
    parts: list[str] = [str(path or "")]
    for symbol in symbols:
        name = str(symbol.get("name") or "").strip()
        if name:
            parts.append(name)
    if text:
        parts.append(text[:max_chars])
    return "\n".join(parts)
```

`my-agent-flow/backend/packages/harness/myagentflow/code_index/import_bindings.py`

```python
"""Python import 别名解析：把 `from pkg.mod import helper as h` 里的 h 映射到真实文件路径。"""

from __future__ import annotations

import ast
from pathlib import Path


def python_import_aliases(
    tree: ast.AST,
    from_rel: str | Path,
    workspace_root: str | Path,
) -> dict[str, str]:
    """收集 Python import 别名；解析不到工作区文件的条目直接跳过。"""
    root = Path(workspace_root).resolve()
    from_path = Path(from_rel)
    aliases: dict[str, str] = {}

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            base_parts = _relative_base(from_path, node.level)
            module_parts = [part for part in (node.module or "").split(".") if part]
            for alias in node.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                direct = _module_file(root, [*base_parts, *module_parts, alias.name])
                package = _module_file(root, [*base_parts, *module_parts])
                target = direct or package
                if target:
                    aliases[local] = _rel(target, root)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                parts = [part for part in alias.name.split(".") if part]
                target = _module_file(root, parts)
                if target:
                    aliases[alias.asname or parts[-1]] = _rel(target, root)
    return aliases


def _relative_base(from_path: Path, level: int) -> list[str]:
    """相对导入的基准包：level=1 是当前文件所在包，level=2 往上一层。"""
    if level <= 0:
        return []
    parent_parts = list(from_path.parent.parts)
    trim = max(0, level - 1)
    return parent_parts[: len(parent_parts) - trim] if trim else parent_parts


def _module_file(root: Path, parts: list[str]) -> Path | None:
    """点分模块 → 文件；优先 ``x.py``，再 ``x/__init__.py``。"""
    if not parts:
        return None
    candidate = root.joinpath(*parts).with_suffix(".py")
    if candidate.is_file():
        return candidate
    package = root.joinpath(*parts) / "__init__.py"
    if package.is_file():
        return package
    return None


def _rel(path: Path, root: Path) -> str:
    """工作区内相对路径，统一用 /。"""
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()
```

`my-agent-flow/backend/packages/harness/myagentflow/code_index/internal_refs.py`

```python
"""内部引用抽取：在 Python 文件里找「调用了工作区另一个文件里的符号」的位置。"""

from __future__ import annotations

import ast
from pathlib import Path

from myagentflow.code_index.import_bindings import python_import_aliases


def extract_internal_refs(
    workspace_root: str | Path | None,
    relative_path: str,
    text: str,
    *,
    for_full_build: bool = False,
) -> list[dict]:
    """抽取内部调用引用；非 Python 文件当前返回空列表。"""
    del for_full_build
    if not str(relative_path).endswith(".py") or not workspace_root:
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    return extract_python_internal_refs(tree, relative_path, workspace_root)


def extract_python_internal_refs(
    tree: ast.AST,
    from_rel: str | Path,
    workspace_root: str | Path,
) -> list[dict]:
    """遍历 AST 的 Call，把 import 别名解析成目标文件并记录调用行。"""
    root = Path(workspace_root).resolve()
    aliases = python_import_aliases(tree, from_rel, root)
    from_posix = Path(from_rel).as_posix()
    out: list[dict] = []
    seen: set[tuple[str, int, str, str]] = set()

    def add(to_path: str, line: int, symbol: str) -> None:
        key = (to_path, line, symbol, "call")
        if key in seen:
            return
        seen.add(key)
        out.append(
            {
                "from_path": from_posix,
                "to_path": to_path,
                "line": line,
                "ref_kind": "call",
                "symbol": symbol,
            }
        )

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id in aliases:
            add(aliases[func.id], int(node.lineno), func.id)
        elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            base = func.value.id
            if base in aliases:
                add(aliases[base], int(node.lineno), func.attr)
    return out
```

索引替换先删旧行，再写符号、引用和全文行，这些写入应在同一个文件事务内完成。失败先回滚，再收录到 failed，允许下一文件提交；批次结束时间另行提交。用独立连接重新查询，才能检出漏提交和误提交。

`my-agent-flow/backend/packages/harness/myagentflow/code_index/store.py`

```python
"""一、文件说明
    用 SQLite 保存工作区的符号、全文与内部引用。

二、目录结构
    packages/harness/myagentflow/code_index/
    └── store.py  ← 本文件

三、关键方法
    index_file 与 build_index 按文件提交；search_index 合并命中；index_status 从新连接读状态。
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from myagentflow.code_index.internal_refs import extract_internal_refs
from myagentflow.code_index.symbols import extract_symbols
from myagentflow.code_index.tokenize import build_fts_aux_text, tokens_from_text

CODE_INDEX_REL_DIR = Path(".myaf") / "code_index"
CODE_INDEX_DB_NAME = "index.db"
_MAX_FILE_BYTES = 2 * 1024 * 1024
_MAX_FILES = 2000
_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".myaf",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "dist",
    "build",
    ".mypy_cache",
    ".pytest_cache",
}
_SOURCE_SUFFIXES = {
    ".py",
    ".pyi",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".java",
    ".go",
    ".rs",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cs",
    ".rb",
    ".php",
    ".swift",
    ".kt",
    ".kts",
    ".scala",
    ".sh",
}


def resolve_index_root(
    workspace_root: str | Path | None = None,
    *,
    thread_id: str | None = None,
) -> str:
    """确定工作区根；显式 root 优先，否则用当前目录，thread_id 只作为隔离目录名。"""
    if workspace_root:
        return str(Path(workspace_root).expanduser().resolve())
    if thread_id:
        return str((Path.cwd() / ".myaf" / "threads" / str(thread_id)).resolve())
    return str(Path.cwd().resolve())


def index_db_path(
    workspace_root: str | Path | None = None, *, thread_id: str | None = None
) -> str:
    """索引库路径：``{root}/.myaf/code_index/index.db``。"""
    root = Path(resolve_index_root(workspace_root, thread_id=thread_id))
    return str(root / CODE_INDEX_REL_DIR / CODE_INDEX_DB_NAME)


def index_file(
    workspace_root: str | Path | None = None,
    *,
    relative_path: str,
    thread_id: str | None = None,
    deleted: bool = False,
) -> dict[str, Any]:
    """增量索引一个文件；deleted=True 或文件消失时只做删除。"""
    root = Path(resolve_index_root(workspace_root, thread_id=thread_id))
    rel = _normalize_rel(relative_path)
    path = root / rel
    with _connect(root) as conn, conn:
        return _index_one(conn, root, rel, path, deleted=deleted)


def build_index(
    workspace_root: str | Path | None = None,
    *,
    thread_id: str | None = None,
    max_files: int = _MAX_FILES,
) -> dict[str, Any]:
    """全量扫描并索引；每个文件独立写入，单个文件失败不拖垮整批。"""
    root = Path(resolve_index_root(workspace_root, thread_id=thread_id))
    indexed = 0
    skipped = 0
    failed: list[str] = []
    with _connect(root) as conn:
        for rel, path in _iter_source_files(root, max_files=max_files):
            try:
                with conn:
                    result = _index_one(conn, root, rel, path)
                if result["action"] == "indexed":
                    indexed += 1
                else:
                    skipped += 1
            except Exception as exc:
                failed.append(f"{rel}: {exc}")
                skipped += 1
        with conn:
            _touch_meta(conn, "last_full_build")
    return {
        "root": str(root),
        "dbPath": index_db_path(root),
        "indexed": indexed,
        "skipped": skipped,
        "failed": failed,
    }


def search_index(
    workspace_root: str | Path | None = None,
    query: str = "",
    *,
    queries: list[str] | None = None,
    thread_id: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """查符号、全文与内部引用；query/queries 合并成一个检索词集合。"""
    root = Path(resolve_index_root(workspace_root, thread_id=thread_id))
    db_file = Path(index_db_path(root))
    terms: list[str] = []
    seen: set[str] = set()
    for item in [query, *(queries or [])]:
        for token in _query_terms(str(item or "")):
            key = token.casefold()
            if key not in seen:
                seen.add(key)
                terms.append(token)
    if not terms or not db_file.exists():
        return {"query": query, "hits": [], "internal_ref_users": [], "total": 0}

    with _connect(root) as conn:
        hits = _search_symbols(conn, terms)
        hits.extend(_search_fts(conn, terms))
        refs = _search_refs(conn, terms)
        grouped: dict[tuple[str, int, str], dict[str, Any]] = {}
        for hit in hits:
            key = (str(hit["path"]), int(hit.get("line") or 0), str(hit["kind"]))
            if key not in grouped or hit.get("score", 0) > grouped[key].get("score", 0):
                grouped[key] = hit
        final_hits = sorted(
            grouped.values(),
            key=lambda item: (-item.get("score", 0), item["path"], item.get("line", 0)),
        )
        return {
            "query": query,
            "hits": final_hits[: max(1, int(limit))],
            "internal_ref_users": refs,
            "total": len(final_hits),
        }


def index_status(
    workspace_root: str | Path | None = None,
    *,
    thread_id: str | None = None,
) -> dict[str, Any]:
    """返回索引是否存在、文件/符号/引用数量与最后构建时间。"""
    root = Path(resolve_index_root(workspace_root, thread_id=thread_id))
    db_file = Path(index_db_path(root))
    if not db_file.exists():
        return {
            "root": str(root),
            "dbPath": str(db_file),
            "exists": False,
            "files": 0,
            "symbols": 0,
            "refs": 0,
        }
    with _connect(root) as conn:
        files = conn.execute(
            "SELECT COUNT(DISTINCT path) AS c FROM symbols"
        ).fetchone()["c"]
        symbols = conn.execute("SELECT COUNT(*) AS c FROM symbols").fetchone()["c"]
        refs = conn.execute("SELECT COUNT(*) AS c FROM internal_refs").fetchone()["c"]
        meta = conn.execute(
            "SELECT value FROM meta WHERE key = 'last_full_build'"
        ).fetchone()
    return {
        "root": str(root),
        "dbPath": str(db_file),
        "exists": True,
        "files": int(files),
        "symbols": int(symbols),
        "refs": int(refs),
        "lastFullBuild": meta["value"] if meta else "",
    }


@contextmanager
def _connect(root: Path) -> Iterator[sqlite3.Connection]:
    """打开索引库并确保 schema 存在；退出时关闭连接。"""
    db_file = Path(index_db_path(root))
    db_file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_file), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        _ensure_schema(conn)
        yield conn
    finally:
        conn.close()


def _ensure_schema(conn: sqlite3.Connection) -> None:
    """建符号表、FTS5 全文表、引用表与 meta 表。"""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS symbols (
            path TEXT NOT NULL,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            line INTEGER NOT NULL,
            end_line INTEGER NOT NULL,
            signature TEXT NOT NULL DEFAULT '',
            container TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
        CREATE INDEX IF NOT EXISTS idx_symbols_path ON symbols(path);

        CREATE VIRTUAL TABLE IF NOT EXISTS fts_content USING fts5(
            path UNINDEXED,
            content
        );

        CREATE TABLE IF NOT EXISTS internal_refs (
            from_path TEXT NOT NULL,
            to_path TEXT NOT NULL,
            line INTEGER NOT NULL,
            ref_kind TEXT NOT NULL,
            symbol TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_refs_symbol ON internal_refs(symbol);

        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """
    )
    conn.commit()


def _index_one(
    conn: sqlite3.Connection,
    root: Path,
    rel: str,
    path: Path,
    *,
    deleted: bool = False,
) -> dict[str, Any]:
    """单文件索引：先清旧行，再写符号、引用与 FTS。"""
    _delete_path(conn, rel)
    if deleted or not path.exists() or not _should_index_file(path):
        _touch_meta(conn, "last_index_change")
        return {"path": rel, "action": "deleted"}

    text = path.read_text(encoding="utf-8", errors="replace")
    symbols = extract_symbols(root, rel, text)
    refs = extract_internal_refs(root, rel, text)

    for symbol in symbols:
        conn.execute(
            """
            INSERT INTO symbols(path, name, kind, line, end_line, signature, container)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rel,
                symbol["name"],
                symbol["kind"],
                int(symbol["line"]),
                int(symbol.get("end_line") or symbol["line"]),
                str(symbol.get("signature") or ""),
                str(symbol.get("container") or ""),
            ),
        )
    for ref in refs:
        conn.execute(
            """
            INSERT INTO internal_refs(from_path, to_path, line, ref_kind, symbol)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                ref["from_path"],
                ref["to_path"],
                int(ref["line"]),
                ref["ref_kind"],
                ref["symbol"],
            ),
        )
    conn.execute(
        "INSERT INTO fts_content(path, content) VALUES (?, ?)",
        (rel, build_fts_aux_text(path=rel, symbols=symbols, text=text)),
    )
    _touch_meta(conn, "last_index_change")
    return {
        "path": rel,
        "action": "indexed",
        "symbols": len(symbols),
        "refs": len(refs),
    }


def _delete_path(conn: sqlite3.Connection, rel: str) -> None:
    """删掉某路径在符号、引用、FTS 中的全部旧行。"""
    conn.execute("DELETE FROM symbols WHERE path = ?", (rel,))
    conn.execute("DELETE FROM internal_refs WHERE from_path = ?", (rel,))
    conn.execute("DELETE FROM fts_content WHERE path = ?", (rel,))


def _iter_source_files(root: Path, *, max_files: int) -> list[tuple[str, Path]]:
    """深度优先扫描源码；跳过依赖/缓存目录与超大文件。"""
    out: list[tuple[str, Path]] = []
    if not root.exists():
        return out
    for path in root.rglob("*"):
        if len(out) >= max_files:
            break
        if not path.is_file():
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in _SKIP_DIRS for part in rel_parts):
            continue
        if not _should_index_file(path):
            continue
        out.append((path.relative_to(root).as_posix(), path))
    return out


def _should_index_file(path: Path) -> bool:
    """扩展名在白名单内、文件不超 2MB 才索引。"""
    if path.suffix.lower() not in _SOURCE_SUFFIXES:
        return False
    try:
        return path.stat().st_size <= _MAX_FILE_BYTES
    except OSError:
        return False


def _normalize_rel(relative_path: str) -> str:
    """相对路径归一化，拒绝逃出工作区。"""
    raw = str(relative_path or "").replace("\\", "/").lstrip("/")
    parts = [part for part in raw.split("/") if part and part != "."]
    if not parts or any(part == ".." for part in parts):
        raise ValueError(f"unsafe relative path: {relative_path}")
    return "/".join(parts)


def _query_terms(text: str) -> list[str]:
    """单标识符保留完整名字，避免 ``old_name`` 被拆成 old/name 后误命中 ``new_name``。"""
    raw = text.strip()
    if re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]{1,}", raw):
        return [raw]
    return tokens_from_text(raw)


def _search_symbols(conn: sqlite3.Connection, terms: list[str]) -> list[dict[str, Any]]:
    """符号表打分：精确 100、前缀 85、包含 70、签名 40、路径 20。"""
    rows = conn.execute(
        "SELECT path, name, kind, line, end_line, signature, container FROM symbols"
    ).fetchall()
    lowered_terms = [term.casefold() for term in terms]
    hits: list[dict[str, Any]] = []
    for row in rows:
        name = str(row["name"])
        name_lower = name.casefold()
        score = 0
        for term in lowered_terms:
            if name_lower == term:
                score = max(score, 100)
            elif name_lower.startswith(term):
                score = max(score, 85)
            elif term in name_lower:
                score = max(score, 70)
            elif term in str(row["signature"]).casefold():
                score = max(score, 40)
            elif term in str(row["path"]).casefold():
                score = max(score, 20)
        if score:
            hits.append(
                {
                    "path": row["path"],
                    "line": int(row["line"]),
                    "endLine": int(row["end_line"]),
                    "kind": "symbol",
                    "symbolKind": row["kind"],
                    "name": name,
                    "signature": row["signature"],
                    "container": row["container"],
                    "score": score,
                }
            )
    return hits


def _search_fts(conn: sqlite3.Connection, terms: list[str]) -> list[dict[str, Any]]:
    """FTS 全文查询；查询词全部加引号，避免用户输入被当成 FTS 语法。"""
    escaped = [term.replace('"', '""') for term in terms[:10]]
    match_query = " OR ".join(f'"{term}"' for term in escaped)
    rows = conn.execute(
        """
        SELECT path, snippet(fts_content, 1, '', '', '…', 16) AS snip, bm25(fts_content) AS rank
        FROM fts_content
        WHERE fts_content MATCH ?
        ORDER BY rank
        LIMIT 40
        """,
        (match_query,),
    ).fetchall()
    hits: list[dict[str, Any]] = []
    for row in rows:
        rank = abs(float(row["rank"] or 0))
        hits.append(
            {
                "path": row["path"],
                "line": 1,
                "kind": "content",
                "snippet": re.sub(r"\s+", " ", str(row["snip"] or "")).strip(),
                "score": max(10, 60 - rank),
            }
        )
    return hits


def _search_refs(conn: sqlite3.Connection, terms: list[str]) -> list[dict[str, Any]]:
    """查内部引用：symbol 精确或前缀命中，返回 who-calls 列表。"""
    rows = conn.execute(
        "SELECT from_path, to_path, line, ref_kind, symbol FROM internal_refs ORDER BY from_path, line"
    ).fetchall()
    lowered = [term.casefold() for term in terms]
    out: list[dict[str, Any]] = []
    for row in rows:
        symbol = str(row["symbol"])
        symbol_lower = symbol.casefold()
        if any(
            symbol_lower == term or symbol_lower.startswith(term) for term in lowered
        ):
            out.append(
                {
                    "fromPath": row["from_path"],
                    "toPath": row["to_path"],
                    "line": int(row["line"]),
                    "refKind": row["ref_kind"],
                    "symbol": symbol,
                }
            )
    return out


def _touch_meta(conn: sqlite3.Connection, key: str) -> None:
    """写一条 meta 时间戳。"""
    from myagentflow.knowledge.owned.ids import utc_now

    conn.execute(
        "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, utc_now())
    )
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch05_04_code_index.py -q
```

搜索结果含路径或符号，调用方可定位；重建后无旧符号，依赖目录的内容不会干扰结果。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch05_04_code_index.py`

```python
"""一、文件说明
    第 5 部分第 4 章：工作区代码索引的符号、全文、增量更新与内部引用。

二、覆盖
    test_index_python_symbols_and_hits()       Python 类/函数可定位到文件与行号。
    test_incremental_update_drops_old_symbol() 改文件后旧符号不残留。
    test_internal_refs_returns_callers()       from import 别名能解析出调用方。
    test_build_index_skips_dependency_dirs()   跳过 .venv，只索引工作区源码。

三、运行
    uv run pytest tests/chapters/test_ch05_04_code_index.py -q
"""

from __future__ import annotations

from myagentflow.code_index.store import build_index, index_file, search_index


def test_index_python_symbols_and_hits(tmp_path):
    """索引后按符号名能拿到准确的 path/line/kind。"""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "service.py").write_text(
        "class Service:\n    def run(self):\n        return 'ok'\n", encoding="utf-8"
    )
    result = index_file(root, relative_path="service.py")
    assert result["action"] == "indexed"
    assert result["symbols"] == 2

    payload = search_index(root, "Service")
    assert payload["hits"][0]["path"] == "service.py"
    assert payload["hits"][0]["line"] == 1
    assert payload["hits"][0]["kind"] == "symbol"

def test_incremental_update_drops_old_symbol(tmp_path):
    """同一文件重索引会先清旧符号，避免 Agent 跳到已删除的函数。"""
    root = tmp_path / "repo"
    root.mkdir()
    path = root / "old.py"
    path.write_text("def old_name():\n    return 1\n", encoding="utf-8")
    index_file(root, relative_path="old.py")

    path.write_text("def new_name():\n    return 2\n", encoding="utf-8")
    index_file(root, relative_path="old.py")
    assert search_index(root, "old_name")["hits"] == []
    assert search_index(root, "new_name")["hits"][0]["line"] == 1

def test_internal_refs_returns_callers(tmp_path):
    """a.py from b import helper 后，搜索 helper 要能返回调用行。"""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "b.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    (root / "a.py").write_text(
        "from b import helper\n\ndef call():\n    return helper()\n", encoding="utf-8"
    )
    build_index(root)
    payload = search_index(root, "helper")
    assert payload["internal_ref_users"] == [
        {
            "fromPath": "a.py",
            "toPath": "b.py",
            "line": 4,
            "refKind": "call",
            "symbol": "helper",
        }
    ]

def test_build_index_skips_dependency_dirs(tmp_path):
    """build_index 不扫 .venv；文本命中走 FTS。"""
    root = tmp_path / "repo"
    (root / ".venv").mkdir(parents=True)
    (root / ".venv" / "secret.py").write_text(
        "def hidden():\n    pass\n", encoding="utf-8"
    )
    (root / "main.py").write_text(
        "# needle 关键词\ndef visible():\n    pass\n", encoding="utf-8"
    )
    report = build_index(root)
    assert report["indexed"] == 1
    assert search_index(root, "needle")["hits"]
    assert search_index(root, "hidden")["hits"] == []
```

### 先建上一个可用索引，再让本次扫描的一份文件失败，最后从新连接查询

创建独立回归测试。

`my-agent-flow/backend/tests/chapters/test_index_transactions.py`

```python
"""一、文件说明
    验证代码索引的两层提交：每个文件的替换和批次完成时间。
二、覆盖
    test_failed_replacement_keeps_old_index  下一文件成功提交时保留失败文件的旧索引。
    test_full_build_timestamp_survives_reopen  新连接能读到扫描时间。
三、运行
    uv run pytest tests/chapters/test_index_transactions.py -q
"""
from myagentflow.code_index import store


def test_failed_replacement_keeps_old_index(tmp_path, monkeypatch):
    """旧文件清除后模拟解析失败，随后成功索引另一文件，再打开数据库查询。"""
    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    first.write_text("def original_symbol(): pass\n")
    store.index_file(tmp_path, relative_path=first.name)
    second.write_text("def later_symbol(): pass\n")
    original = store.extract_symbols

    def parse(root, rel, text):
        """只在第一份文件失败，让第二份能走到真实的 SQLite 提交。"""
        if rel == first.name:
            raise OSError("parser interrupted")
        return original(root, rel, text)

    monkeypatch.setattr(store, "extract_symbols", parse)
    monkeypatch.setattr(store, "_iter_source_files", lambda *a, **kw: [(p.name, p) for p in (first, second)])
    result = store.build_index(tmp_path)
    assert result["indexed"] == 1 and result["failed"] == ["first.py: parser interrupted"]
    assert store.search_index(tmp_path, "later_symbol")["total"] > 0
    assert store.search_index(tmp_path, "original_symbol")["total"] > 0


def test_full_build_timestamp_survives_reopen(tmp_path):
    """空目录同样完成了一次扫描，关闭连接后仍应能读到批次时间。"""
    store.build_index(tmp_path)
    assert store.index_status(tmp_path)["lastFullBuild"]
```

在 `my-agent-flow/backend` 运行。

```bash
uv run pytest tests/chapters/test_index_transactions.py -q
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch05_04_code_index.py tests/chapters/test_index_transactions.py -q
```

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch05_04_code_index.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

本章只覆盖 Python 组件；多语言语法树、LSP、混合检索、异步构建与索引租约需要单独设计和验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
