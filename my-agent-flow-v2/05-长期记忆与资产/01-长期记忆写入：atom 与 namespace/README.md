# 第 05.1 章　长期记忆写入：atom 与 namespace

[章节目录](../README.md#章节) · [agent_learning · 长期条目与命名空间](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/03_long_term_memory.md)

**知识点**　条目需要可定位的来源和作用域。工作区、身份与业务键组合后，同名偏好可在各自作用域单独保存。

**动手观察**　在 05 篇给另一个工作区保存同名 key，保持用户一致，核对两个查询得到各自的值。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 01.1 章建好 `backend/packages/harness/myagentflow/persistence/chat_message_repositories.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：写一条 `subject_key=response_style` 的偏好 → 再写同键新值 → 只留一行、`revision=2`、召回得到新值；低置信度噪声 `remember` 返回 `None`。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── memory/
    │               └── facade.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch04_01_memory.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

### 功能

长期记忆的最小单位是 atom（一条可独立召回的事实），写入要解决四件事：

1. **命名空间**：`user:xxx` / `agent:xxx` / `workspace:xxx` / `person:xxx`；非法前缀归一成 `user:default`。
2. **分层**：`layer=semantic/episodic/procedural`，`kind=fact/preference/decision/...`。
3. **同主题替换**：带 `subject_key` 的新值会更新原行并 `revision+1`，不是插一条新的互相矛盾。
4. **噪声过滤**：`confidence < 0.55` 且非 pin、无 subject、来源不是 `user/manual/migrate` → 不写库。

`facade.remember()` 是唯一写入口；`upsert_atom` 负责 SQL，不暴露给业务层。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 命名空间是隔离边界 | `user_ns("u1")` 与 `agent_ns("a")` 不同前缀 | `test_namespaces_parse_and_prefix` |
| 非法命名空间不静默 | `parse_namespace` 归一成 `user:default` | 不抛异常但有默认值 |
| 同 subject 走替换 | `subject_key` 命中后更新原行 | `test_subject_key_replaces_old_value` |
| revision 可追溯 | 每次替换 `revision += 1` | 行内字段 |
| 低置信度不入库 | `remember` 返回 None | `test_facade_noise_filter_and_recall` |
| 软删可恢复 | `soft_delete_atom` 只写 `deleted_at` | 查询过滤而非物理删 |

**最小验收**：写一条 `subject_key=response_style` 的偏好 → 再写同键新值 → 只留一行、`revision=2`、召回得到新值；低置信度噪声 `remember` 返回 `None`。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:memory/namespaces.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/memory/namespaces.py) → [`h:memory/store.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/memory/store.py) → [`h:memory/document_codec.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/memory/document_codec.py)

先修知识与实验：[agent_learning · 长期条目与命名空间](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/03_long_term_memory.md) · [篇级代码](../../05-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E4%B8%8E%E8%B5%84%E4%BA%A7/README.md#章节)

**与 EvoFlow 的差异**：

EvoFlow 的写入还包含：LLM 抽取、防抖队列、向量写入、冲突检测、审计日志。本章只做「手工/程序化写入 + 替换 + 噪声过滤」，抽取在 05.4。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[facade.remember] --> B[confidence/importance 归一]
    B --> C{噪声判定}
    C -- 噪声 --> D[返回 None]
    C -- 可写 --> E[store.upsert_atom]
    E --> F{subject_key 已存在?}
    F -- 是 --> G[更新原行 revision+1]
    F -- 否 --> H[插入新行]
    G --> I[返回 atom id]
    H --> I
```

### 3.1 噪声过滤

my-agent-flow/backend/packages/harness/myagentflow/memory/facade.py
```python
if (conf < 0.55 and not pin and not subject_key
        and source not in {"user", "manual", "migrate"}):
    return None
```

四个豁免条件是「有理由相信它重要」：人工 pin、有主题键、明确来自用户/迁移。否则低置信度的模型抽取会不断污染记忆。

### 3.2 同主题替换

my-agent-flow/backend/packages/harness/myagentflow/memory/store.py
```text
if subject_key:
    查询同 namespace + subject_key 且未软删的活跃行
    找到时更新该行字段，并把 revision 加 1
    没找到时插入新行
```

不插第二行：两行互相矛盾的偏好同时存在，召回时只能靠「谁更新」猜，模型会随机选一条。

### 3.3 失败点

- 空 namespace：`remember` 里没有拦，`upsert_atom` 会 `ensure_namespace("")`，等于写进一个「空命名空间」；调用方必须给。
- 同 subject 但 layer 不同：当前仍合并；是否允许「语义层/情节层各存一条」需要策略。
- 软删后同 subject 再写：新行 revision 从 1 开始，旧行仍留 `deleted_at`，历史可查但不可召回。

### 3.4 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/memory/namespaces.py` 创建或修改 `agent_ns`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch04_01_memory.py -q`，确认命名空间是「类型:归属」；解析非法时按 workspace 兜底。

my-agent-flow/backend/packages/harness/myagentflow/memory/namespaces.py

```python
def agent_ns(agent_code: str | None) -> str:
    code = (agent_code or "").strip()
    if not code:
        return user_ns("default")
    return f"agent:{code}"
```

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `memory/namespaces.py` | 命名空间构造与解析 | `user_ns`、`agent_ns`、`parse_namespace` |
| 2 | `memory/store.py` | atom 表与 upsert | `upsert_atom`、`soft_delete_atom`、`set_pin` |
| 3 | `memory/facade.py` | 写入口与噪声过滤 | `remember`、`forget` |
| 4 | `tests/chapters/test_ch04_01_memory.py` | 写入/替换/召回 | 9 个用例（跨本章与 05.2） |

### 3.5 为什么 revision 不用时间戳

时间戳只能回答「谁更新」，`revision` 能回答「这是第几版」，且便于比较「哪条更新」。两者都存，各司其职。

### 3.6 取舍：软删 vs 物理删

软删保留回溯能力，代价是查询必须带 `deleted_at IS NULL`，漏一处就会召回已忘内容。当前所有读路径统一过滤，新增查询要遵守同一约定。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_short_and_long_memory_call_flow` | 短期写入与跨 thread 长期召回 |
| 正常 | `test_subject_key_replaces_old_value` | 同 subject 更新原行、revision 递增 |
| 边界 | `test_namespaces_parse_and_prefix` | 非法前缀归一 |
| 过滤 | `test_facade_noise_filter_and_recall` | 低置信度不写，关键词可召回 |
| 正常 | `test_get_core_and_format_block` | 核心记忆选择与格式 |

### 4.2 运行

工作目录：现有仿写项目 `my-agent-flow/backend`。

执行目录：`my-agent-flow/backend`

```bash
uv run pytest tests/chapters/test_ch04_01_memory.py -q
```

历史测试结果（未由本轮复跑）：`9 passed`（包含 05.2 的召回用例）。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch04_01_memory.py`

```python
"""一、文件说明
    第 4 部分第 1 章：短期/长期记忆、命名空间、原子表、门面与召回快照。

二、覆盖
    data_dir()                               每个用例隔离记忆文件和 SQLite 数据库。
    test_paths_and_agent_memory_roundtrip()  路径、Agent 记忆和 task 历史可读写。
    test_short_and_long_memory_call_flow()  同一事实分别走 thread 短期写入与跨 thread 长期召回。
    test_agent_memory_manager_is_cached()    同名 Agent 复用同一管理器。
    test_namespaces_parse_and_prefix()       命名空间前缀与非法值归一规则。
    test_subject_key_replaces_old_value()    同 subject 更新原行并递增 revision。
    test_facade_noise_filter_and_recall()    门面过滤低质量记忆并支持关键词召回。
    test_get_core_and_format_block()         核心记忆选择与注入文本格式。
    test_recall_snapshot_trims_and_copies()  快照限量、复制和线程隔离。

三、运行
    uv run pytest tests/chapters/test_ch04_01_memory.py -q
"""

from __future__ import annotations

import pytest
from myagentflow.agents.memory.agent_memory import (
    AgentMemoryManager,
    get_agent_memory_manager,
)
from myagentflow.config.paths import get_paths, reset_paths_cache
from myagentflow.memory import facade, recall_snapshot, store
from myagentflow.memory.namespaces import agent_ns, parse_namespace, user_ns

@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    """每个用例独立数据目录；记忆库也指到临时目录，避免污染 ~/.myagentflow。"""
    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MYAF_MEMORY_DB", str(tmp_path / "memory.sqlite"))
    reset_paths_cache()
    yield tmp_path
    reset_paths_cache()

def test_paths_and_agent_memory_roundtrip(data_dir):
    """路径由 base_dir 推导；agent/task 两层记忆各写各的，互不覆盖。"""
    paths = get_paths()
    assert paths.base_dir == data_dir
    manager = AgentMemoryManager("Planner")
    manager.save_agent_memory(
        {"facts": [{"text": "偏好简洁"}], "context": {"lang": "zh"}}
    )
    assert paths.agent_memory_file("planner").exists()
    assert manager.load_agent_memory()["context"]["lang"] == "zh"

    manager.add_to_task_history("thread-1", "user", "你好")
    task = manager.load_task_memory("thread-1")
    assert task["conversation_history"][0]["content"] == "你好"
    combined = manager.get_combined_memory("thread-1")
    assert combined["agent_memory"]["facts"][0]["text"] == "偏好简洁"
    assert combined["task_memory"]["conversation_history"][0]["role"] == "user"

def test_short_and_long_memory_call_flow(data_dir):
    """一轮输入进 task 历史；明确选出的事实写成长记忆，并在新 thread 召回。"""
    thread_id = "thread-current"
    namespace = user_ns("u1")
    manager = AgentMemoryManager("planner")

    manager.add_to_task_history(thread_id, "user", "我更喜欢简短的中文回答")
    manager.add_to_task_history(thread_id, "assistant", "好的，我会简洁地用中文回答。")
    atom_id = facade.remember(
        namespace,
        "用户偏好简短的中文回答",
        kind="preference",
        subject_key="response_style",
        importance=0.9,
        confidence=0.95,
        source="user",
    )
    assert atom_id is not None

    current = manager.load_task_memory(thread_id)
    assert len(current["conversation_history"]) == 2
    assert manager.load_task_memory("thread-next")["conversation_history"] == []

    hits = facade.recall([namespace], "中文回答", top_k=3)
    assert [atom["id"] for atom in hits] == [atom_id]
    recall_snapshot.record_thread_recall("thread-next", query="中文回答", hits=hits)
    snapshot = recall_snapshot.get_thread_recall("thread-next")
    assert snapshot["hit_count"] == 1
    assert "简短的中文回答" in facade.format_atoms_block(hits)

def test_agent_memory_manager_is_cached():
    """同名复用同一实例，避免每轮重复读盘。"""
    assert get_agent_memory_manager("planner") is get_agent_memory_manager("planner")

def test_namespaces_parse_and_prefix():
    """命名空间是「类型:归属」；解析非法时按 workspace 兜底。"""
    assert user_ns("u1") == "user:u1"
    assert agent_ns("planner") == "agent:planner"
    assert parse_namespace("user:u1") == ("user", "u1")
    assert parse_namespace("bad") == ("user", "bad")

def test_subject_key_replaces_old_value(data_dir):
    """同一 subject_key 再写会更新原行并升 revision，不堆重复事实。"""
    ns = user_ns("u1")
    first = store.upsert_atom(
        namespace_id=ns, content="喜欢喝美式", subject_key="drink"
    )
    second = store.upsert_atom(
        namespace_id=ns, content="喜欢喝拿铁", subject_key="drink"
    )
    assert first == second
    atom = store.get_atom(first)
    assert atom["content"] == "喜欢喝拿铁"
    assert atom["revision"] == 2
    assert store.count_active_atoms(ns) == 1

def test_facade_noise_filter_and_recall(data_dir):
    """低置信度噪声被丢；正常记忆可召回、可软删。"""
    ns = user_ns("u1")
    assert facade.remember(ns, "随便猜的", confidence=0.2, source="infer") is None
    aid = facade.remember(
        ns, "用户喜欢简洁回复", importance=0.9, confidence=0.9, source="user"
    )
    assert aid
    hits = facade.recall([ns], "简洁 回复")
    assert hits and hits[0]["id"] == aid
    assert facade.forget(aid) is True
    assert facade.recall([ns], "简洁") == []

def test_get_core_and_format_block(data_dir):
    """核心记忆取 pin/偏好；注入块必须带 <memory> 包裹。"""
    ns = user_ns("u1")
    facade.remember(ns, "回复用中文", kind="preference", pin=True, source="user")
    core = facade.get_core([ns])
    assert core
    block = facade.format_atoms_block(core)
    assert block.startswith("<memory>")

def test_recall_snapshot_trims_and_copies(data_dir):
    """快照只留 24 条、正文 240 字，返回副本防止调用方改内部状态。"""
    recall_snapshot.reset_for_tests()
    long = "x" * 500
    hits = [{"id": str(i), "content": long} for i in range(30)]
    recall_snapshot.record_thread_recall("t1", query="x", hits=hits)
    snap = recall_snapshot.get_thread_recall("t1")
    assert snap["hit_count"] == 24
    assert len(snap["hits"]) == 24
    assert len(snap["hits"][0]["content"]) == 240
    snap["hits"].clear()
    assert recall_snapshot.get_thread_recall("t1")["hit_count"] == 24
    recall_snapshot.clear_thread_recall("t1")
    assert recall_snapshot.get_thread_recall("t1") is None
```

## 5. 验收

### 5.1 验收

工作目录：现有仿写项目 `my-agent-flow/backend`。

执行目录：`my-agent-flow/backend`

```bash
uv run pytest tests/chapters/test_ch04_01_memory.py -q
```

预期：`9 passed`。失败时先查：`MYAF_MEMORY_DB` 是否隔离、`subject_key` 是否为空（空键不替换）、confidence 是否低于 0.55 且无豁免。

### 5.2 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch04_01_memory.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

1. **聊天入口写入**：现在只有测试和手工调用；回答后按策略抽取并写库（05.4 提供队列）。
2. **向量写入**：`embedding` 参数存在但没算；需要 embedding provider。
3. **冲突检测**：同 subject 但内容矛盾时，不只看 revision，还要保留「被推翻值」的证据。
4. **命名空间校验**：空 namespace 直接拒绝。
5. **写入配额**：单用户 atom 上限与清理策略，防止无限增长。
6. **审计**：谁在什么时候写了什么，支持撤回。

每项都要有独立测试；当前只完成组件级写入。

### 6.1 本章不做什么

- 不接聊天/工具入口；没有「什么值得记」的自动策略。
- 不算 embedding，不做向量检索。
- 不做跨用户权限；命名空间只是字符串隔离。
- 不做写入配额与审计。

### 6.2 下一章依赖

05.2 的召回只读已写入的 atom；如果写入没带 `subject_key`，召回会拿到多条相似事实，排序只能靠 importance。
