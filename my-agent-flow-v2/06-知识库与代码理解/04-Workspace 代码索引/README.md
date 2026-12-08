# 第 06.4 章　Workspace 代码索引

[章节目录](../README.md#章节) · [agent_learning · 代码符号与增量索引](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_23_coding_agent/02_code_understanding.md)

**知识点**　函数名、类型和导入关系适合结构化索引。文件变化后应更新受影响符号，并移除已删除的旧条目。

**动手观察**　跑代码索引用例，找出符号增加、更新或删除对应的断言；在原仓定位建索引与查询的入口。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**：沿用01.1建立的同一练习工程与环境；本章需要的新模块按本页§2顺序创建。尚未学习的后续章节不作为前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章目录结构**（相对练习根目录；“本章新建/修改”为本页步骤，“本章正文测试”为可保存测试，其余为前文依赖）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── code_index/
    │               ├── internal_refs.py ← 本章新建/修改
    │               ├── store.py ← 本章新建/修改
    │               └── symbols.py ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch05_04_code_index.py ← 本章正文测试
```

> **复现状态**：本章尚未完成逐章空目录复现；具体缺口见逐章审计。

## 1. 功能与知识点

在一个小工作区找定义和调用方，并验证重建后旧符号消失。

- AST 或语法树生成结构化符号。
- 声明、引用和 import binding 是三类证据。
- 增量索引依靠文件变更判断并清除旧索引项。

## 2. 最小实现 {#implementation}

原仓从 store.build_index 追到文件索引和 extract_symbols，再看 search_index。读 watcher 了解目录变化从哪里进入。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/code_index/symbols.py` 创建或修改 `extract_symbols`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch05_04_code_index.py -q`，确认索引后按符号名能拿到准确的 path/line/kind。

my-agent-flow/backend/packages/harness/myagentflow/code_index/symbols.py

```python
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
```

用两个 Python 文件定义并调用一个函数，跟跑仿写的定义、引用和增量用例。把定义重命名，比较改名前后索引；给依赖目录放同名符号验证排除。

仿写代码对照见 [`h:code_index/symbols.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/code_index/symbols.py)、[`h:code_index/store.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/code_index/store.py)、[`h:code_index/internal_refs.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/code_index/internal_refs.py)、[`t:test_ch05_04_code_index.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch05_04_code_index.py)。

## 3. 内嵌测试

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

## 4. 验收

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch05_04_code_index.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

本章只覆盖 Python 组件；多语言语法树、LSP、混合检索、异步构建与索引租约需要单独设计和验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
