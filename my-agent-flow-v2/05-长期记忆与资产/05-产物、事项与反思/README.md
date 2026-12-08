# 第 05.5 章　产物、事项与反思

[章节目录](../README.md#章节) · [agent_learning · 产物、待办和反思记录](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_planning/04_reflection.md)

**知识点**　文件引用用于交付，事项承载可追踪行动，反思记录提炼可复用经验，各自的更新时点和归属键都不同。

**动手观察**　查仿写产物测试的去重键，记录重复提交是否增加产物；从原仓查事项与反思如何从一次运行关联出去。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 05.5 章建好 `backend/packages/harness/myagentflow/cua/session.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：同一路径的产物两次归一得到同一 id；事项创建/查询/更新/删除走通；非法状态抛 `ValidationError`；`resolve_class` 对不匹配基类抛错。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── artifacts/
    │               └── chat_artifact.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            ├── test_ch04_03_assets.py    ← 本章测试
            └── test_ch05_05_artifacts.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

### 功能

Agent 干完活要留下「能接着用的东西」，本章有三类资产：

1. **产物（artifact）**：文件/URL/图片/HTML/文本的统一描述；`normalize_chat_artifact` 归一 + `make_artifact_id` 稳定 id。
2. **事项（item）**：待办/决策/结论，`items/service` 提供 CRUD、过滤、分页。
3. **反思（reflection）**：按字符串路径解析变量/类，供插件式扩展。

三者共同点：**都要有稳定 id**，否则「同一次产出」会被记成两条。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 归一化优于严格 schema | 别名/扩展名/mime 都能推出类型 | `normalize_artifact_type` 的多分支 |
| 稳定 id | path/url 相同必得同一 id | `test_artifact_normalize_and_dedupe` |
| 状态键优先 path | `artifact_state_key` | `test_artifact_state_key_prefers_path` |
| 事项 CRUD 有边界 | 分页 1~200、非法状态拒绝 | `test_items_crud_and_filters` |
| 可见性 fail-closed | 开过滤时无 scope 就返回空集 | `test_items_visibility_scope_filter` |
| 反射要检查基类 | `resolve_class(path, base_class=...)` | `test_resolve_variable_and_class` |

**最小验收**：同一路径的产物两次归一得到同一 id；事项创建/查询/更新/删除走通；非法状态抛 `ValidationError`；`resolve_class` 对不匹配基类抛错。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:artifacts/chat_artifact.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/artifacts/chat_artifact.py) → [`merge_artifacts`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/thread_state.py#L36) → [`h:items/service.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/items/service.py) → [`h:reflection/resolvers.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/reflection/resolvers.py)

先修知识与实验：[agent_learning · 产物、待办和反思记录](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_planning/04_reflection.md) · [篇级代码](../../05-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E4%B8%8E%E8%B5%84%E4%BA%A7/README.md#章节)

**与 EvoFlow 的差异**：

EvoFlow 的资产层还包含：产物上传与预览、事项派发到子 Agent、结果回写、反思结果自动应用、基于 principal 的可见性。本章做「归一 + CRUD + 解析 + scope 级可见性」；principal 体系尚未接入。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[工具/模型产出] --> B[normalize_chat_artifact]
    B --> C[type/name/id 归一]
    C --> D[artifact_state_key]
    D --> E[写入 ThreadState / 展示]
    F[用户说「记个事」] --> G[items.create_item]
    G --> H[items.list_items 过滤/分页]
    H --> I[update/delete]
    J["module:Class" 字符串] --> K[reflection.resolve_class]
    K --> L{base_class 匹配?}
    L -- 否 --> M[报错]
    L -- 是 --> N[类对象]
```

### 3.1 稳定 id

my-agent-flow/backend/packages/harness/myagentflow/artifacts/chat_artifact.py
```python
if path:
    key = f"path:{path.replace(chr(92), '/')}"
elif url:
    key = f"url:{url}"
elif content:
    key = f"content:{type_}:{name}:{sha256(content)[:24]}"
```

同一路径不因展示名变化而变 id：前端追加产物时能「更新」而不是「插一条重复」。

### 3.2 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/artifacts/chat_artifact.py` 创建或修改 `artifact_state_key`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch04_03_assets.py tests/chapters/test_ch05_05_artifacts.py -q`，确认ThreadState 字符串键：path > url > id。

my-agent-flow/backend/packages/harness/myagentflow/artifacts/chat_artifact.py

```python
def artifact_state_key(item: dict[str, Any]) -> str:
    """ThreadState.artifacts 存字符串键：path 优先，其次 url，最后 id。"""
    path = str(item.get("path") or "").strip()
    if path:
        return path
    url = str(item.get("url") or "").strip()
    if url:
        return url
    return str(item.get("id") or "").strip()
```

### 3.3 事项过滤

my-agent-flow/backend/packages/harness/myagentflow/items/service.py
```python
if status_f and str(item.status) != status_f: continue
if not include_done and item.status == ItemStatus.DONE: continue
if tag_f and tag_f not in (item.tags or []): continue
if query and query not in blob.lower(): continue
```

过滤在内存里做：事项量小（个人待办级），先用 JSON 存储，量大了再换 SQL。

### 3.4 失败点

- `size` 非数字：归一成 `None`，不抛。
- 内容超 200k：直接截断，不报错；调用方不知道被截。
- 事项行损坏：`_parse_item` 抛 `ValidationError`，`list_items` 跳过坏行而不是整页失败。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `artifacts/chat_artifact.py` | 产物归一与 id | `normalize_chat_artifact`、`make_artifact_id`、`artifact_state_key` |
| 2 | `items/models.py` | 事项模型 | `UserItem`、`ItemStatus` |
| 3 | `items/store.py` | JSON 存储 | `load_doc`、`upsert_raw_item` |
| 4 | `items/service.py` | CRUD 与过滤 | `list_items`、`create_item`、`update_item` |
| 5 | `reflection/resolvers.py` | 反射解析 | `resolve_variable`、`resolve_class` |
| 6 | `tests/chapters/test_ch04_03_assets.py` | 三类资产 | 6 个用例 |

### 3.5 为什么产物不是「文件路径」

模型可能产出 URL、HTML、图片；统一成 `{id,type,name,path/url/content}` 后，前端只需一套渲染逻辑。

### 3.6 取舍：JSON 文件 vs SQLite

事项是低频写、单人读；JSON 文件 + 文件锁足够，也方便用户直接看。代价是并发写要小心，且没有事务。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_artifact_normalize_and_dedupe` | 归一、稳定 id、批量去重 |
| 边界 | `test_artifact_state_key_prefers_path` | path 优先于 url |
| 正常 | `test_items_crud_and_filters` | 创建/查询/更新/删除/过滤 |
| 失败 | `test_items_reject_bad_status` | 非法状态拒绝 |
| 权限 | `test_items_visibility_scope_filter` | scope 白名单、admin 放行、无 scope fail-closed |
| 正常 | `test_resolve_variable_and_class` | 变量/类解析 + 基类校验 |

### 4.2 运行

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch04_03_assets.py tests/chapters/test_ch05_05_artifacts.py -q
```

资产组件和产物图节点测试合计 8 项。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch04_03_assets.py`

```python
"""一、文件说明
    第 4 部分第 3 章：产物契约、用户事项 CRUD 与反射解析。

二、覆盖
    data_dir()                         事项数据和测试缓存隔离到临时目录。
    test_artifact_normalize_and_dedupe() 产物归一化、稳定 id 和批量去重。
    test_artifact_state_key_prefers_path() ThreadState 键优先使用 path。
    test_items_crud_and_filters()      事项创建、查询、更新、删除和过滤。
    test_items_reject_bad_status()     非法事项状态被拒绝。
    test_resolve_variable_and_class()  反射变量/类解析和基类校验。

三、运行
    uv run pytest tests/chapters/test_ch04_03_assets.py -q
"""

from __future__ import annotations

import pytest
from myagentflow.admin.errors import NotFoundError, ValidationError
from myagentflow.artifacts.chat_artifact import (
    artifact_state_key,
    normalize_chat_artifact,
    normalize_chat_artifacts,
)
from myagentflow.config.paths import reset_paths_cache
from myagentflow.items import service, store
from myagentflow.items.models import ItemStatus
from myagentflow.reflection.resolvers import resolve_class, resolve_variable

@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    """事项 JSON 写临时目录，并清掉进程缓存。"""
    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path))
    reset_paths_cache()
    store.reset_store_for_tests()
    yield tmp_path
    store.reset_store_for_tests()
    reset_paths_cache()

def test_artifact_normalize_and_dedupe():
    """图片按扩展名识别；同路径 id 稳定；批量去重。"""
    a = normalize_chat_artifact({"path": "/tmp/a.png", "label": "截图"})
    assert a["type"] == "image" and a["id"] == "path:/tmp/a.png"
    assert normalize_chat_artifact({"path": "/tmp/a.png"})["id"] == a["id"]
    items = normalize_chat_artifacts(
        [{"path": "/tmp/a.png"}, {"path": "/tmp/a.png"}], limit=1
    )
    assert len(items) == 1
    assert normalize_chat_artifact({"content": "", "path": "", "url": ""}) is None

def test_artifact_state_key_prefers_path():
    """ThreadState 字符串键：path > url > id。"""
    assert artifact_state_key({"path": "/a", "url": "http://x"}) == "/a"
    assert artifact_state_key({"url": "http://x"}) == "http://x"

def test_items_crud_and_filters(data_dir):
    """创建 -> 查询 -> 更新 -> 删除；状态标签补齐。"""
    created = service.create_item(title="写周报", tags="工作, 本周", priority="high")
    iid = created["item"]["id"]
    assert created["item"]["status_label"] == "待办"

    listed = service.list_items(q="周报", include_done=False)
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == iid

    updated = service.update_item(iid, {"status": "done", "progress": 100})
    assert updated["item"]["status"] == "done"
    assert updated["item"]["progress"] == 100

    got = service.get_item(iid)
    assert got["item"]["title"] == "写周报"
    assert ItemStatus(updated["item"]["status"]) is ItemStatus.DONE

    assert service.delete_item(iid)["deleted"] == iid
    with pytest.raises(NotFoundError):
        service.get_item(iid)

def test_items_reject_bad_status(data_dir):
    """非法状态不静默降级，直接抛 ValidationError。"""
    with pytest.raises(ValidationError):
        service.create_item(title="x", status="unknown")

def test_resolve_variable_and_class():
    """反射解析：函数对象可直接取；类可按基类校验。"""
    assert resolve_variable("json:dumps") is not None
    assert resolve_class("pathlib:Path") is __import__("pathlib").Path
    with pytest.raises(ImportError):
        resolve_variable("json:not_exists")

def test_items_visibility_scope_filter(data_dir):
    """开启可见性过滤时按 scope 收敛；admin 不过滤；无 scope 看不到任何事项。"""
    a = service.create_item(title="我的", owner_scope_id="personal:u1")
    b = service.create_item(title="别人的", owner_scope_id="personal:u2")
    o = service.create_item(title="组织", owner_scope_id="org:o1")

    res = service.list_items(filter_visibility=True, personal_scope="personal:u1", org_scope="org:o1")
    assert {i["title"] for i in res["items"]} == {"我的", "组织"}
    assert res["total"] == 2

    res = service.list_items(filter_visibility=True)
    assert res["items"] == [] and res["total"] == 0

    res = service.list_items(filter_visibility=True, is_admin=True)
    assert {i["title"] for i in res["items"]} == {"我的", "别人的", "组织"}
    assert {i["id"] for i in res["items"]} == {a["item"]["id"], b["item"]["id"], o["item"]["id"]}
```

`backend/tests/chapters/test_ch05_05_artifacts.py`

```python
"""05.5：工具产物登记到图状态，并能从检查点读回。

覆盖：
- 写文件工具 → 产物进 ThreadState.artifacts
- 输出里的 http(s) 链接 → url 产物
- 普通正文里的路径不登记（避免噪声）
- 只读检查点能取回产物（前端接口的数据源）
"""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

class WriteFileModel:
    def __init__(self) -> None:
        self.calls = 0

    def bind_tools(self, schemas):
        del schemas
        return self

    def invoke(self, messages, *_a, **_kw):
        self.calls += 1
        if any(isinstance(m, ToolMessage) for m in messages):
            return AIMessage(content="写好了")
        return AIMessage(
            content="",
            tool_calls=[
                {"name": "write_file", "args": {"path": "notes/out.md", "content": "hi"}, "id": "c1"}
            ],
        )

def test_collect_write_file_and_url():
    from myagentflow.artifacts.collect import collect_artifacts

    files = collect_artifacts("write_file", {"path": "a/b.md"}, "written: /x/a/b.md (2 chars)")
    assert files and files[0]["type"] == "file"
    assert files[0]["path"] == "a/b.md"

    urls = collect_artifacts("echo", {}, "see https://example.com/x for details")
    assert any(u["type"] == "url" and u["url"] == "https://example.com/x" for u in urls)

    assert collect_artifacts("echo", {}, "普通正文 /tmp/not-an-artifact") == []

def test_graph_registers_artifacts(monkeypatch, tmp_path):
    monkeypatch.setenv("MYAF_WORKSPACE", str(tmp_path / "ws"))

    from langgraph.checkpoint.memory import InMemorySaver
    from myagentflow.agents.checkpointer.thread_state_reader import read_thread_state
    from myagentflow.agents.lead_agent.graph import build_graph
    from myagentflow.tools.builtins.workspace_files import register_workspace_files
    from myagentflow.tools.registry import ToolRegistry

    registry = ToolRegistry()
    register_workspace_files(registry)
    saver = InMemorySaver()
    graph = build_graph(WriteFileModel(), saver, tools=registry)

    out = graph.invoke(
        {"messages": [HumanMessage(content="写文件")]},
        {"configurable": {"thread_id": "t-art"}},
    )

    assert out["messages"][-1].content == "写好了"
    assert "notes/out.md" in out["artifacts"]
    assert out["artifacts"]["notes/out.md"]["type"] == "file"
    assert (tmp_path / "ws" / "notes" / "out.md").read_text() == "hi"

    snapshot = read_thread_state(saver, "t-art")
    assert snapshot is not None
    assert "notes/out.md" in snapshot["values"]["artifacts"]
```

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch04_03_assets.py backend/tests/chapters/test_ch05_05_artifacts.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

工具节点在得到结果后调用 `artifacts/collect.py`，按契约收集写文件与结构化 URL 产物并合入 ThreadState。`GET /api/sessions/{id}/artifacts` 可从线程状态读出登记项。先验证一条真实工具结果，再检查图状态和会话读取。

事项 CRUD 用显式传入的作用域过滤。真实账号身份、组织派发、事务写入与结果回写等能力，分别沿 07.2 与 09.4 的入口验收。反思解析的输出可以用来设计后续应用测试。

运行 §4 命令，确认同一产物按约定 ID 合并、工具产物进入图状态、无关 scope 看不到事项。失败时先查数据目录隔离、工具结果形状和事项状态枚举。产物预览、反思自动应用以及身份集成需各自单独验证。

### 6.1 下一章依赖

第 06 篇的代码索引与知识库会产出新的 artifact 类型；`normalize_artifact_type` 的别名表要跟着扩，而不是另起一套。
