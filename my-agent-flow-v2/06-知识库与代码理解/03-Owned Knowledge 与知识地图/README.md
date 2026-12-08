# 第 06.3 章　Owned Knowledge 与知识地图

[章节目录](../README.md#章节) · [agent_learning · 知识库隔离与检索策略](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/04_retrieval_strategies.md)

**知识点**　知识库可见性先限定候选来源，混合检索再组合稀疏、向量或图上的候选。最终回答可带引用用于复核。

**动手观察**　先找 06 篇的无命中分支，再查原仓 Owned Knowledge 的可见性检查。记录同一查询用不同身份为什么可能返回不同候选。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 03.3 章建好 `backend/packages/harness/myagentflow/memory/consolidate.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── knowledge/
    │               └── owned/
    │                   └── kg.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch05_03_owned.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

把自有文档的所有权、来源与图关系串进一次检索。

- 库 ID 划定访问范围，文档 ID 区分同名来源，chunk ID 对应可引用片段。
- 知识图谱的边与向量相似度各表达一种关系。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`create_base`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/knowledge_owned.py#L161) → [`kb_visible_to_principal`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/owned/service.py#L575) → [`ask`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/owned/service.py#L2250) → [`h:knowledge/owned/kg.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/owned/kg.py)

先修知识与实验：[agent_learning · 知识库隔离与检索策略](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/04_retrieval_strategies.md) · [篇级代码](../../06-%E7%9F%A5%E8%AF%86%E5%BA%93%E4%B8%8E%E4%BB%A3%E7%A0%81%E7%90%86%E8%A7%A3/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

原仓从 Owned Knowledge 路由进入 service，读 kb_visible_to_principal、上传和 ask/search。再从知识图库代码取一条三元组沿边追到展示数据。

**EvoFlow 阅读顺序**

1. [`create_base`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/knowledge_owned.py#L161)
2. [`kb_visible_to_principal`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/owned/service.py#L575)
3. [`ask`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/owned/service.py#L2250)
4. [`h:knowledge/owned/kg.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/owned/kg.py)

### 3.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/knowledge/owned/kg.py` 创建或修改 `add_triples`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch05_03_owned.py -q`，确认两个实体一条边；graph_payload 的 nodes/edges 与 stats 对得上。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/owned/kg.py

```python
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
```

用仿写用例建立不同 owner scope 的库，在其中一库上传 Markdown 并写一条实体关系，记录库、文档、片段 ID。对照原仓 kb_visible_to_principal 的 principal 分支和 ask 的来源返回。

仿写代码对照见 [`h:knowledge/owned/service.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/owned/service.py)、[`h:knowledge/owned/kg.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/owned/kg.py)、[`t:test_ch05_03_owned.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch05_03_owned.py)。

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch05_03_owned.py -q
```

能列出允许访问范围内的库，导入产生 chunks，关系图显示预期节点与边。产品验收再加未授权查询和含来源回答。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch05_03_owned.py`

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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch05_03_owned.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

仿写仓这组用例证明所有权过滤、切块与图存储。原仓的问答入口、知识地图与问答界面各有自己的契约。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
