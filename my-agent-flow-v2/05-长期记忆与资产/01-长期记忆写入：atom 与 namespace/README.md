# 第 05.1 章　长期记忆写入：atom 与 namespace

[章节目录](../README.md#章节) · [agent_learning · 长期条目与命名空间](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/03_long_term_memory.md)

**知识点**　条目需要可定位的来源和作用域。工作区、身份与业务键组合后，同名偏好可在各自作用域单独保存。

**动手观察**　在 05 篇给另一个工作区保存同名 key，保持用户一致，核对两个查询得到各自的值。

### 一条命中离开函数后归谁所有

先看 EvoFlow 的透明度入口。提示组装函数收集 `snapshot_hits`，按 thread 写入，界面查询时取出最近一次记录。它使用一把锁和一个进程内字典。读函数里的 `dict(snap)` 创建了新外壳，其中的 `hits` 列表和每个命中字典仍指向缓存里的对象。[上游写入点](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/agents/lead_agent/prompt.py#L1664) · [上游读写模块](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/memory/recall_snapshot.py) · [界面查询入口](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/gateway/routers/memory.py#L646)

假设缓存有一条内容为“简短回答”的命中。读取者改自己的 `hit_count`，缓存仍显示 1；若它修改 `hits[0]["content"]` 并向列表追加一条，浅复制会让下一位读者看到改过的文字和两条命中，计数却仍是 1。只复制列表也会共享其中的字典。锁只能协调获取同一把锁的操作，管不到函数返回后外部对共享对象的修改。

本章的教学改进分两步。写入时用新列表、新字典投影必要字段，让输入的 atom 可以独立变化。读回时在锁内选定当前条目并递归复制，只复制这个 thread 的有限摘要。退出锁后，读取者可以标注或清空自己的副本。其他读者和缓存各自保有原值。[Python 3.12 浅复制与深复制](https://docs.python.org/3.12/library/copy.html) · [线程锁](https://docs.python.org/3.12/library/threading.html#lock-objects)（2026-12-28 查阅）

同一 thread 下次写入会覆盖上次记录。读者已取得的旧副本仍可用于比较；清理、容量淘汰和重启都会让这份缓存失去相应条目。若要回答“某次运行最终给模型发了什么”，需要能按运行查回的请求证据。本章公开接口只按 thread 读取最近成功写入的候选摘要。旧笔记的 `6. 快照冻结本轮召回` 可以配合阅读，其中“稳定副本”的说法应用本章的嵌套修改实验来检验。[旧笔记](../../../my-agent-flow/04-记忆与长期资产/01-短期记忆与长期记忆.md)

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线与已完成的前序章节，在 `my-agent-flow/backend` 同一工程中按本页目录树新建/修改文件。01–02 的 `AgentFlowBot` 代码不是本工程依赖；尚未学习的后续章节不作前置。

**本章结束后你能**：写一条 `subject_key=response_style` 的偏好 → 再写同键新值 → 只留一行、`revision=2`、召回得到新值；低置信度噪声 `remember` 返回 `None`。

**本章目录结构**（相对练习根目录；“本章新建/修改”为本页步骤，“本章正文测试”为可保存测试，其余为前文依赖）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── memory/
    │               ├── facade.py ← 本章新建/修改
    │               ├── namespaces.py ← 本章新建/修改
    │               ├── store.py ← 本章新建/修改
    │               └── recall_snapshot.py ← 本章创建候选快照缓存
    └── tests/
        └── chapters/
            ├── test_ch04_01_memory.py ← 本章正文测试
            └── test_snapshot_ownership.py ← 写入者和读取者隔离
```

按上一章的工程继续。这里首次保存快照模块，到 05.2 才把它接进聊天请求。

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

### 原理与调用逻辑：原子记忆的身份和作用域

namespace说明记忆属于谁、在哪使用，atom说明一条独立事实。写入时保留来源，避免把整个对话作为不可更正的大块。相同文本在不同用户或工作区下不应因全局去重合并。

**带着问题实现：** 用两个作用域写入同样偏好，再只召回其中一个；更正与删除后核对旧项是否仍被检索。命名空间字符串是数据建模，入口仍需授权。

跨章节原理见[《记忆的生命周期与知识治理》](../../知识进阶/05-记忆的生命周期与知识治理.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

### 一条预算事实为什么有三个分数

先沿门面读写一条“北京 项目预算”。confidence 表示对事实的把握，remember 用它决定是否接收缺少来源的噪声。importance 表示对任务的价值，参与排序及常驻选择。vitality 表示经过闲置后仍适合普通关键词召回的程度。把 vitality 写成 0，原文和来源仍应可以按 ID 查到。省略时写入 1.0，显式传入 None 时仓储也归一为 1.0；SQLite 列为 NOT NULL。写入 0 表达了不同的状态，不能用布尔取默认值。上游门面的归档分支也有这个零值问题，以下完整文件修正它。[EvoFlow 召回过滤，第 294 行](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/memory/facade.py#L294)（2026-12-28 核对本地固定版本）

先在 §2.7 建仓储，再建门面。05.2 用两个查询词观察过滤，05.3 再让真实时间改变同一条数据的分数。此时可以调用 remember 和 recall，consolidate 的延迟导入要到 05.3 才有实现。

## 2. 最小实现 {#implementation}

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

### 2.0 统一时间戳模块

本章的 atom 写入、替换和访问时间都调用同一个 UTC helper。先创建完整文件，再写命名空间和 store；返回值固定为 UTC、秒精度且以 `Z` 结尾。

`my-agent-flow/backend/packages/harness/myagentflow/timeutil.py`
```python
"""为持久化记录生成可排序的 UTC ISO-8601 时间戳。"""
from datetime import UTC, datetime


def utc_now_iso_z() -> str:
    """返回当前 UTC 时间，精确到秒，并用 Z 表示零时区。"""
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
```

测试会解析时区偏移，避免只检查字符串形状而误收本地时间。

### 2.1 噪声过滤

my-agent-flow/backend/packages/harness/myagentflow/memory/facade.py
```python
# 文件职责：facade.py；本段实现“2.1 噪声过滤”涉及的输入、输出和边界处理。
if (conf < 0.55 and not pin and not subject_key
        and source not in {"user", "manual", "migrate"}):
    return None
```

四个豁免条件是「有理由相信它重要」：人工 pin、有主题键、明确来自用户/迁移。否则低置信度的模型抽取会不断污染记忆。

### 2.2 同主题替换

my-agent-flow/backend/packages/harness/myagentflow/memory/store.py
```text
if subject_key:
    查询同 namespace + subject_key 且未软删的活跃行
    找到时更新该行字段，并把 revision 加 1
    没找到时插入新行
```

不插第二行：两行互相矛盾的偏好同时存在，召回时只能靠「谁更新」猜，模型会随机选一条。

### 2.3 失败点

- 空 namespace：`remember` 里没有拦，`upsert_atom` 会 `ensure_namespace("")`，等于写进一个「空命名空间」；调用方必须给。
- 同 subject 但 layer 不同：当前仍合并；是否允许「语义层/情节层各存一条」需要策略。
- 软删后同 subject 再写：新行 revision 从 1 开始，旧行仍留 `deleted_at`，历史可查但不可召回。

### 2.4 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/memory/namespaces.py` 创建或修改 `agent_ns`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch04_01_memory.py -q`，确认命名空间是「类型:归属」；解析非法时按 workspace 兜底。

my-agent-flow/backend/packages/harness/myagentflow/memory/namespaces.py

```python
# 文件职责：namespaces.py；本段实现“2.4 本章实现步骤”涉及的输入、输出和边界处理。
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

### 2.5 为什么 revision 不用时间戳

时间戳只能回答「谁更新」，`revision` 能回答「这是第几版」，且便于比较「哪条更新」。两者都存，各司其职。

### 2.6 取舍：软删 vs 物理删

软删保留回溯能力，代价是查询必须带 `deleted_at IS NULL`，漏一处就会召回已忘内容。当前所有读路径统一过滤，新增查询要遵守同一约定。


### 2.7 可直接保存的完整记忆模块

以下按顺序保存为完整文件；前文片段用于解释局部逻辑，复现时以这里的整文件为准。

`my-agent-flow/backend/packages/harness/myagentflow/agents/memory/agent_memory.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/agents/memory/agent_memory.py
"""一、文件说明
    Agent 记忆：agent 级跨任务，thread 级随线程删。
    为什么读失败返回默认值：记忆是增强项，一条文件坏了不该让整轮对话失败。

二、目录结构
    packages/harness/myagentflow/agents/memory/
    ├── __init__.py
    ├── agent_memory.py  ← 本文件
    ├── prompt.py        记忆注入格式化
    └── ...

三、关键方法
    AgentMemoryManager             读写 agent/task 两层记忆文件。
    get_agent_memory_manager()     进程内按 agent_name 缓存管理器。
    load_agent_memory()            agent 级：facts + context。
    load_task_memory()             thread 级：conversation_history + task_context。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from myagentflow.config.paths import get_paths

logger = logging.getLogger(__name__)


class AgentMemoryManager:
    """读写 agent/task 两层记忆文件。

    - Agent 记忆：{base_dir}/agents/{agent_name}/memory.json，跨任务、跨会话；
    - Task 记忆：{base_dir}/threads/{thread_id}/agent_memory/{agent_name}.json，随线程删除。
    """

    def __init__(self, agent_name: str | None = None):
        self.agent_name = agent_name
        self.paths = get_paths()

    def get_agent_memory_path(self) -> Path:
        """取 agent 记忆路径；没有 agent_name 时退回全局 memory.json。"""
        if self.agent_name:
            return self.paths.agent_memory_file(self.agent_name)
        return self.paths.memory_file

    def get_task_memory_path(self, thread_id: str) -> Path:
        """取 task 记忆路径；没有 agent_name 时文件名用 global.json。"""
        return (
            self.paths.thread_dir(thread_id)
            / "agent_memory"
            / f"{self.agent_name or 'global'}.json"
        )

    def load_agent_memory(self) -> dict[str, Any]:
        """读 agent 记忆；文件不存在/坏 JSON 都返回空结构。"""
        memory_path = self.get_agent_memory_path()
        if not memory_path.exists():
            return {"facts": [], "context": {}}
        try:
            with open(memory_path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            logger.error("Failed to load agent memory: %s", e)
            return {"facts": [], "context": {}}

    def save_agent_memory(self, memory: dict[str, Any]) -> None:
        """写 agent 记忆；写失败只记日志，不抛异常打断对话。"""
        memory_path = self.get_agent_memory_path()
        memory_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(memory_path, "w", encoding="utf-8") as f:
                json.dump(memory, f, indent=2, ensure_ascii=False)
            logger.debug("Saved agent memory to %s", memory_path)
        except OSError as e:
            logger.error("Failed to save agent memory: %s", e)

    def load_task_memory(self, thread_id: str) -> dict[str, Any]:
        """读 task 记忆；结构固定为 conversation_history + task_context。"""
        memory_path = self.get_task_memory_path(thread_id)
        if not memory_path.exists():
            return {"conversation_history": [], "task_context": {}}
        try:
            with open(memory_path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            logger.error("Failed to load task memory: %s", e)
            return {"conversation_history": [], "task_context": {}}

    def save_task_memory(self, thread_id: str, memory: dict[str, Any]) -> None:
        """写 task 记忆；失败只记日志。"""
        memory_path = self.get_task_memory_path(thread_id)
        memory_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(memory_path, "w", encoding="utf-8") as f:
                json.dump(memory, f, indent=2, ensure_ascii=False)
        except OSError as e:
            logger.error("Failed to save task memory: %s", e)

    def get_combined_memory(self, thread_id: str | None = None) -> dict[str, Any]:
        """合并两层：agent_memory 一定返回，task_memory 按 thread_id 可选。"""
        result = {"agent_memory": self.load_agent_memory()}
        if thread_id:
            result["task_memory"] = self.load_task_memory(thread_id)
        return result

    def clear_task_memory(self, thread_id: str) -> None:
        """删 task 记忆文件；线程删除时调用。"""
        memory_path = self.get_task_memory_path(thread_id)
        if memory_path.exists():
            try:
                memory_path.unlink()
                logger.debug("Cleared task memory for thread %s", thread_id)
            except OSError as e:
                logger.error("Failed to clear task memory: %s", e)

    def add_fact_to_agent_memory(self, fact: str, confidence: float = 1.0) -> None:
        """追加一条事实；同文本已存在则不重复写。"""
        memory = self.load_agent_memory()
        facts = memory.get("facts", [])
        if any(f.get("text") == fact for f in facts):
            logger.debug("Fact already exists: %s", fact)
            return
        path = self.get_agent_memory_path()
        facts.append(
            {
                "text": fact,
                "confidence": confidence,
                "created_at": path.stat().st_mtime if path.exists() else 0,
            }
        )
        memory["facts"] = facts
        self.save_agent_memory(memory)

    def add_to_task_history(self, thread_id: str, role: str, content: str) -> None:
        """追加一条 task 对话历史。"""
        memory = self.load_task_memory(thread_id)
        history = memory.get("conversation_history", [])
        history.append({"role": role, "content": content})
        memory["conversation_history"] = history
        self.save_task_memory(thread_id, memory)


# 进程内缓存：同一 agent_name 复用同一个管理器
_agent_memory_managers: dict[str | None, AgentMemoryManager] = {}


def get_agent_memory_manager(agent_name: str | None = None) -> AgentMemoryManager:
    """取/建 agent 记忆管理器；按 agent_name 缓存。"""
    if agent_name not in _agent_memory_managers:
        _agent_memory_managers[agent_name] = AgentMemoryManager(agent_name)
    return _agent_memory_managers[agent_name]
```

`my-agent-flow/backend/packages/harness/myagentflow/memory/namespaces.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/memory/namespaces.py
"""一、文件说明
    记忆命名空间 id：user / agent / workspace / person。
    为什么要有命名空间：记忆进入 prompt 前必须知道「属于谁」，否则 A 用户的偏好
    会污染 B 用户；解析函数同时负责把非法/空 id 归一。

二、目录结构
    packages/harness/myagentflow/memory/
    ├── __init__.py
    ├── namespaces.py  ← 本文件
    ├── consolidate.py 确定性巩固
    ├── store.py       原子表读写
    ├── facade.py      remember / recall / forget
    └── recall_snapshot.py

三、关键方法
    user_ns()       用户命名空间，空值归 default。
    agent_ns()      Agent 命名空间，空值退回 user:default。
    workspace_ns()  工作区命名空间，空值抛 ValueError。
    person_ns()     人格命名空间，空值抛 ValueError。
    parse_namespace() 把 "kind:owner" 拆成 (kind, owner)。
"""

from __future__ import annotations


def user_ns(user_id: str = "default") -> str:
    return f"user:{(user_id or 'default').strip() or 'default'}"


def agent_ns(agent_code: str | None) -> str:
    code = (agent_code or "").strip()
    if not code:
        return user_ns("default")
    return f"agent:{code}"


def workspace_ns(workspace_key: str) -> str:
    key = (workspace_key or "").strip()
    if not key:
        raise ValueError("workspace_key required")
    # Accept raw path hash keys like ws-xxx or full workspace id.
    if key.startswith("workspace:"):
        return key
    return f"workspace:{key}"


def person_ns(agent_code: str) -> str:
    code = (agent_code or "").strip().lower()
    if not code:
        raise ValueError("agent_code required")
    return f"person:{code}"


def parse_namespace(ns_id: str) -> tuple[str, str]:
    raw = (ns_id or "").strip()
    if ":" not in raw:
        return "user", raw or "default"
    kind, _, owner = raw.partition(":")
    return kind.strip(), owner.strip()
```

创建仓储时先区分“怎么展示”和“怎么走遍”。列表按 pin、重要性和更新时间展示；多个条目可以同时更新，这些字段以后也能修改。写入时给每条 atom 一个唯一文本 id，同主题替换沿用原 id。05.3 会用这份稳定身份按页结算。下面在建表语句后同时创建活跃行索引：先按 namespace_id 定位，再按 id 排序；软删行留在表中，自动退出这棵索引。旧库下次打开同样执行建索引语句。

数据库中的 JSON 列可能为空、损坏或来自旧数据。解析器仅在数据形状、编码或嵌套深度无法解码时返回调用方给的默认值；与解码无关的实现异常继续向上传播。

`my-agent-flow/backend/packages/harness/myagentflow/memory/store.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/memory/store.py
"""一、文件说明
    记忆原子表：mem_namespaces + mem_atoms，一条记忆就是一个 atom。
    为什么用 atom 而不是一整份 JSON：召回要按条目打分、删除要精确到条，
    JSON 只能整份读写，做不到「只忘掉这一条」。

二、目录结构
    packages/harness/myagentflow/memory/
    ├── __init__.py
    ├── namespaces.py  命名空间 id
    ├── consolidate.py 确定性巩固
    ├── store.py       ← 本文件：原子表读写
    ├── facade.py      remember / recall / forget
    └── recall_snapshot.py

三、关键方法
    ensure_namespace()      建/更新命名空间，返回规范 id。
    upsert_atom()          写一条；subject_key 相同则替换旧值。
    soft_delete_atom()     软删：保留行，置 deleted_at。
    get_atom()             按 id 取活跃 atom。
    list_namespace_atoms() 按命名空间/layer/pin 列。
    search_keyword_ns()    关键词召回：词命中数 + 重要性排序。
    supersede_atom()       软删被取代 atom，并记录保留方。
    touch_accessed()       更新 atom 最近访问时间。
    set_pin()              设置或清除 atom 的 pin 标记。
    count_active_atoms()   命名空间活跃条数。
    update_atom_fields()   只更新传入的 atom 字段。
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from myagentflow.config.paths import get_paths
from myagentflow.memory.namespaces import parse_namespace
from myagentflow.timeutil import utc_now_iso_z

_VALID_LAYERS = frozenset({"episodic", "semantic", "procedural"})
_LAYER_ALIASES = {
    "journal": "episodic",
    "semantic_self": "semantic",
    "fact": "semantic",
    "episode": "episodic",
    "howto": "procedural",
}

_LATIN_TOKEN_RE = re.compile(r"[A-Za-z0-9_]{2,}")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]{2,}")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS mem_namespaces (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    owner_ref   TEXT NOT NULL,
    title       TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mem_atoms (
    id            TEXT PRIMARY KEY,
    namespace_id  TEXT NOT NULL,
    layer         TEXT NOT NULL,
    kind          TEXT NOT NULL,
    content       TEXT NOT NULL,
    summary       TEXT NOT NULL DEFAULT '',
    importance    REAL NOT NULL DEFAULT 0.5,
    confidence    REAL NOT NULL DEFAULT 0.7,
    vitality      REAL NOT NULL DEFAULT 1.0,
    subject_key   TEXT NOT NULL DEFAULT '',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    tags_json     TEXT NOT NULL DEFAULT '[]',
    source        TEXT NOT NULL DEFAULT '',
    source_path   TEXT NOT NULL DEFAULT '',
    revision      INTEGER NOT NULL DEFAULT 1,
    pin           INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    last_accessed_at TEXT,
    deleted_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_mem_atoms_ns ON mem_atoms(namespace_id, deleted_at, updated_at);
CREATE INDEX IF NOT EXISTS idx_mem_atoms_live_ns_id
    ON mem_atoms(namespace_id, id) WHERE deleted_at IS NULL;
"""


def _db_path() -> Path:
    """可测试的库路径：$MYAF_MEMORY_DB 优先，否则 {base_dir}/memory.sqlite。"""
    raw = os.environ.get("MYAF_MEMORY_DB", "").strip()
    if raw:
        p = Path(raw)
    else:
        p = get_paths().base_dir / "memory.sqlite"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    """每次操作开一条连接；短事务，避免长连接在测试/多线程里串状态。"""
    conn = sqlite3.connect(str(_db_path()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(_SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _loads_obj(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        return default


def _norm_layer(layer: str) -> str:
    """把 journal/fact/howto 等别名归一到三层层级。"""
    raw = (layer or "semantic").strip().lower()
    mapped = _LAYER_ALIASES.get(raw, raw)
    return mapped if mapped in _VALID_LAYERS else "semantic"


def clamp01(v: float, default: float = 0.5) -> float:
    """夹到 [0,1]；非法值用 default。"""
    try:
        return max(0.0, min(1.0, float(v)))
    except (TypeError, ValueError):
        return default


def _keyword_search_terms(query: str) -> list[str]:
    """拆关键词：拉丁词 + 连续中文段 + 中文二元组。"""
    q = (query or "").strip()
    if not q:
        return []
    terms: list[str] = []
    seen: set[str] = set()

    def _add(t: str) -> None:
        t = t.strip()
        if len(t) < 2 or t in seen:
            return
        seen.add(t)
        terms.append(t)

    safe = q.replace('"', " ").replace("'", " ")
    for tok in safe.split():
        _add(tok)
    for m in _LATIN_TOKEN_RE.finditer(safe):
        _add(m.group(0))
    for m in _CJK_RUN_RE.finditer(safe):
        run = m.group(0)
        _add(run)
        if len(run) >= 2:
            for i in range(len(run) - 1):
                _add(run[i : i + 2])
    if not terms:
        _add(safe)
    terms.sort(key=lambda t: (-len(t), t))
    return terms[:24]


def ensure_namespace(
    ns_id: str,
    *,
    title: str = "",
    org_id: str | None = None,
    owner_scope_id: str | None = None,
    created_by: str | None = None,
) -> str:
    """建/更新命名空间，返回规范 id；后三个参数只为签名兼容，当前不落库。"""
    del org_id, owner_scope_id, created_by
    kind, owner = parse_namespace(ns_id)
    nid = f"{kind}:{owner}" if kind and owner else ns_id
    now = utc_now_iso_z()
    with _db() as conn:
        row = conn.execute(
            "SELECT id FROM mem_namespaces WHERE id=?", (nid,)
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE mem_namespaces SET updated_at=?, title=CASE WHEN ?!='' THEN ? ELSE title END WHERE id=?",
                (now, title, title, nid),
            )
            return nid
        conn.execute(
            "INSERT INTO mem_namespaces(id, kind, owner_ref, title, created_at, updated_at) VALUES (?,?,?,?,?,?)",
            (nid, kind or "user", owner or "default", title or nid, now, now),
        )
    return nid


def _row_to_atom(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["evidence"] = _loads_obj(d.pop("evidence_json", None), {})
    d["tags"] = _loads_obj(d.pop("tags_json", None), [])
    d["pin"] = bool(int(d.get("pin") or 0))
    return d


def upsert_atom(
    *,
    namespace_id: str,
    content: str,
    layer: str = "semantic",
    kind: str = "fact",
    summary: str = "",
    importance: float = 0.5,
    confidence: float = 0.7,
    vitality: float = 1.0,
    subject_key: str = "",
    evidence: dict[str, Any] | None = None,
    tags: list[Any] | None = None,
    source: str = "",
    pin: bool = False,
    atom_id: str | None = None,
    embedding: list[float] | None = None,
    replace_subject: bool = True,
) -> str | None:
    """写一条记忆；subject_key 相同则替换旧值，避免同一事实堆多份。"""
    del embedding  # 向量召回尚未实现；字段保留只为签名兼容
    text = " ".join(str(content or "").strip().split())
    if not text:
        return None
    ns = ensure_namespace(namespace_id)
    now = utc_now_iso_z()
    layer_n = _norm_layer(layer)
    sk = (subject_key or "").strip()
    aid = (atom_id or "").strip() or str(uuid.uuid4())

    with _db() as conn:
        if replace_subject and sk:
            existing = conn.execute(
                """
                SELECT id, revision FROM mem_atoms
                WHERE namespace_id=? AND subject_key=? AND deleted_at IS NULL
                ORDER BY updated_at DESC LIMIT 1
                """,
                (ns, sk),
            ).fetchone()
            if existing:
                aid = existing["id"]
                rev = int(existing["revision"] or 1) + 1
                conn.execute(
                    """
                    UPDATE mem_atoms SET
                      layer=?, kind=?, content=?, summary=?, importance=?, confidence=?,
                      vitality=?, evidence_json=?, tags_json=?, source=?, revision=?,
                      pin=?, updated_at=?
                    WHERE id=?
                    """,
                    (
                        layer_n,
                        kind or "fact",
                        text,
                        summary or "",
                        clamp01(importance, 0.5),
                        clamp01(confidence, 0.7),
                        clamp01(vitality, 1.0),
                        _dumps(evidence or {}),
                        _dumps(tags or []),
                        source or "",
                        rev,
                        1 if pin else 0,
                        now,
                        aid,
                    ),
                )
                return aid

        conn.execute(
            """
            INSERT INTO mem_atoms(
              id, namespace_id, layer, kind, content, summary, importance, confidence,
              vitality, subject_key, evidence_json, tags_json, source, revision, pin,
              created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                aid,
                ns,
                layer_n,
                kind or "fact",
                text,
                summary or "",
                clamp01(importance, 0.5),
                clamp01(confidence, 0.7),
                clamp01(vitality, 1.0),
                sk,
                _dumps(evidence or {}),
                _dumps(tags or []),
                source or "",
                1,
                1 if pin else 0,
                now,
                now,
            ),
        )
    return aid


def soft_delete_atom(atom_id: str, *, source: str | None = None) -> bool:
    """软删：置 deleted_at，保留行以便审计/回溯。"""
    aid = (atom_id or "").strip()
    if not aid:
        return False
    now = utc_now_iso_z()
    with _db() as conn:
        cur = conn.execute(
            "UPDATE mem_atoms SET deleted_at=?, updated_at=?, source=CASE WHEN ?!='' THEN ? ELSE source END "
            "WHERE id=? AND deleted_at IS NULL",
            (now, now, source or "", source or "", aid),
        )
        return cur.rowcount > 0


def get_atom(atom_id: str) -> dict[str, Any] | None:
    """按 id 取活跃 atom；已删除返回 None。"""
    aid = (atom_id or "").strip()
    if not aid:
        return None
    with _db() as conn:
        row = conn.execute(
            "SELECT * FROM mem_atoms WHERE id=? AND deleted_at IS NULL", (aid,)
        ).fetchone()
        return _row_to_atom(row) if row else None


def list_namespace_atoms(
    namespace_id: str,
    *,
    layers: list[str] | None = None,
    pinned_only: bool = False,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """列命名空间内的活跃 atom；pin 优先，再按重要性/更新时间。"""
    ns = ensure_namespace(namespace_id)
    clauses = ["namespace_id=?", "deleted_at IS NULL"]
    args: list[Any] = [ns]
    if pinned_only:
        clauses.append("pin=1")
    if layers:
        norms = [_norm_layer(x) for x in layers]
        clauses.append(f"layer IN ({','.join('?' * len(norms))})")
        args.extend(norms)
    args.append(max(1, min(int(limit), 2000)))
    sql = f"""
        SELECT * FROM mem_atoms
        WHERE {" AND ".join(clauses)}
        ORDER BY pin DESC, importance DESC, updated_at DESC
        LIMIT ?
    """
    with _db() as conn:
        rows = conn.execute(sql, args).fetchall()
        return [_row_to_atom(r) for r in rows]


def search_keyword_ns(
    namespace_ids: list[str],
    query: str,
    *,
    top_k: int = 20,
    layers: list[str] | None = None,
) -> list[dict[str, Any]]:
    """关键词召回：按命中词长度加权，再按重要性/新鲜度排序。"""
    q = (query or "").strip()
    if not q or not namespace_ids:
        return []
    terms = _keyword_search_terms(q)
    ns_list = [ensure_namespace(n) for n in namespace_ids]
    scored: list[tuple[float, dict[str, Any]]] = []
    for ns in ns_list:
        for atom in list_namespace_atoms(ns, layers=layers, limit=2000):
            text = f"{atom.get('summary') or ''}\n{atom.get('content') or ''}".lower()
            score = 0.0
            for term in terms:
                if term.lower() in text:
                    score += max(1, len(term))
            if score <= 0:
                continue
            score += float(atom.get("importance") or 0) * 2
            if atom.get("pin"):
                score += 5
            scored.append((score, atom))
    scored.sort(key=lambda kv: (kv[0], kv[1].get("updated_at") or ""), reverse=True)
    out: list[dict[str, Any]] = []
    for score, atom in scored[: max(1, int(top_k))]:
        atom = dict(atom)
        atom["score"] = score
        out.append(atom)
    return out


def supersede_atom(
    atom_id: str, keeper_id: str, *, source: str = "consolidate"
) -> bool:
    """把被合并的 atom 软删，并在 source 里留下 keeper id。"""
    return soft_delete_atom(atom_id, source=f"{source}:{keeper_id}")


def touch_accessed(atom_ids: list[str]) -> None:
    """记一次访问；召回排序可据此降低久未使用条目的权重。"""
    ids = [a for a in atom_ids if a]
    if not ids:
        return
    now = utc_now_iso_z()
    with _db() as conn:
        for aid in ids:
            conn.execute(
                "UPDATE mem_atoms SET last_accessed_at=? WHERE id=?", (now, aid)
            )


def set_pin(atom_id: str, pin: bool) -> bool:
    """给一条记忆加/去 pin；pin 的条目不会被归档过滤掉。"""
    aid = (atom_id or "").strip()
    if not aid:
        return False
    now = utc_now_iso_z()
    with _db() as conn:
        cur = conn.execute(
            "UPDATE mem_atoms SET pin=?, updated_at=? WHERE id=? AND deleted_at IS NULL",
            (1 if pin else 0, now, aid),
        )
        return cur.rowcount > 0


def count_active_atoms(namespace_id: str) -> int:
    """命名空间内活跃 atom 数；用于触发巩固阈值。"""
    ns = ensure_namespace(namespace_id)
    with _db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM mem_atoms WHERE namespace_id=? AND deleted_at IS NULL",
            (ns,),
        ).fetchone()
        return int(row["c"] if row else 0)


def update_atom_fields(
    atom_id: str,
    *,
    content: str | None = None,
    summary: str | None = None,
    importance: float | None = None,
    confidence: float | None = None,
    vitality: float | None = None,
    source: str | None = None,
    source_path: str | None = None,
) -> bool:
    """局部更新 atom；只改传入的字段。"""
    aid = (atom_id or "").strip()
    if not aid:
        return False
    now = utc_now_iso_z()
    sets: list[str] = ["updated_at=?"]
    args: list[Any] = [now]
    if content is not None:
        sets.append("content=?")
        args.append(" ".join(str(content).strip().split()))
    if summary is not None:
        sets.append("summary=?")
        args.append(summary)
    if importance is not None:
        sets.append("importance=?")
        args.append(clamp01(importance, 0.5))
    if confidence is not None:
        sets.append("confidence=?")
        args.append(clamp01(confidence, 0.7))
    if vitality is not None:
        sets.append("vitality=?")
        args.append(clamp01(vitality, 1.0))
    if source is not None:
        sets.append("source=?")
        args.append(source)
    if source_path is not None:
        sets.append("source_path=?")
        args.append(str(source_path or ""))
    args.append(aid)
    with _db() as conn:
        cur = conn.execute(
            f"UPDATE mem_atoms SET {', '.join(sets)} WHERE id=? AND deleted_at IS NULL",
            args,
        )
        return cur.rowcount > 0
```

`my-agent-flow/backend/packages/harness/myagentflow/memory/facade.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/memory/facade.py
"""一、文件说明
    记忆门面：remember / recall / get_core / forget / consolidate。
    为什么不让调用方直接碰 store：门面负责置信度过滤、预算裁剪、归档过滤，
    这些规则一旦散到调用点就会各写一套。

二、目录结构
    packages/harness/myagentflow/memory/
    ├── __init__.py
    ├── namespaces.py
    ├── store.py       原子表
    ├── facade.py      ← 本文件
    ├── consolidate.py 巩固
    └── recall_snapshot.py

三、关键方法
    remember()          写一条记忆；低置信度且无来源的噪声直接丢。
    recall()            关键词召回 + 归档过滤 + 字符预算。
    get_core()          pin / 偏好 / 短背景，供 standing 注入。
    forget()            软删一条。
    consolidate()       显式巩固命名空间；本章不派发异步任务。
    format_atoms_block() 把 atom 列表格式化成可注入文本。
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from myagentflow.memory import store as mem_store

logger = logging.getLogger(__name__)


def _get_archive_floor() -> float:
    """归档下限：低于它的非 pin 记忆默认不召回。"""
    return 0.15


def remember(
    namespace: str,
    content: str,
    *,
    layer: str = "semantic",
    kind: str = "fact",
    summary: str = "",
    importance: float | None = None,
    confidence: float | None = None,
    vitality: float = 1.0,
    subject_key: str = "",
    evidence: dict[str, Any] | None = None,
    tags: list[Any] | None = None,
    source: str = "",
    pin: bool = False,
    atom_id: str | None = None,
    embedding: list[float] | None = None,
) -> str | None:
    """写一条记忆；返回 atom id，低置信度噪声返回 None。"""
    conf = mem_store.clamp01(confidence if confidence is not None else 0.7, 0.7)
    # 低置信度、非 pin、无 subject、非用户/手工来源 → 视为噪声
    if (
        conf < 0.55
        and not pin
        and not subject_key
        and source not in {"user", "manual", "migrate"}
    ):
        return None
    imp = mem_store.clamp01(importance if importance is not None else conf, 0.5)
    return mem_store.upsert_atom(
        namespace_id=namespace,
        content=content,
        layer=layer,
        kind=kind,
        summary=summary,
        importance=imp,
        confidence=conf,
        vitality=vitality,
        subject_key=subject_key,
        evidence=evidence,
        tags=tags,
        source=source,
        pin=pin,
        atom_id=atom_id,
        embedding=embedding,
    )


def forget(atom_id: str, *, mode: str = "soft") -> bool:
    """删一条；当前只有 soft，mode 参数为签名兼容。"""
    del mode
    return mem_store.soft_delete_atom(atom_id)


def consolidate(
    namespace: str,
    *,
    trigger: str = "manual",
    async_job: bool = False,
    decay_factor: float | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """巩固一个命名空间；async_job 需要任务队列，本章未实现。"""
    ns = (namespace or "").strip()
    if not ns:
        return {"ok": False, "error": "namespace required"}
    if async_job:
        return {"ok": False, "error": "async_job not implemented"}
    from myagentflow.memory.consolidate import consolidate_namespace

    return consolidate_namespace(
        ns, trigger=trigger, decay_factor=decay_factor, now=now
    )


def recall(
    namespaces: list[str],
    query: str,
    *,
    layers: list[str] | None = None,
    top_k: int = 8,
    max_chars: int = 1000,
    query_embedding: list[float] | None = None,
) -> list[dict[str, Any]]:
    """关键词召回；向量参数保留但当前不参与。"""
    del query_embedding
    ns = [n for n in namespaces if n]
    q = (query or "").strip()
    if not ns:
        return []
    if not q:
        hits: list[dict[str, Any]] = []
        for n in ns:
            hits.extend(mem_store.list_namespace_atoms(n, layers=layers, limit=top_k))
        hits.sort(
            key=lambda a: (float(a.get("importance") or 0), a.get("updated_at") or ""),
            reverse=True,
        )
        return _budget(hits[:top_k], max_chars)

    kw = mem_store.search_keyword_ns(ns, q, top_k=max(top_k * 3, 12), layers=layers)
    selected = _budget(_filter_archived(kw, q)[:top_k], max_chars)
    # 只有交给调用方的关键词结果才算访问；扫到又过滤的行仍然闲置。
    mem_store.touch_accessed([a["id"] for a in selected])
    return selected


def get_core(
    namespaces: list[str],
    *,
    max_chars: int = 1200,
    min_confidence: float = 0.0,
) -> list[dict[str, Any]]:
    """pin + 偏好/行为 + 短背景，供 standing 注入。"""
    prefer_kinds = {"preference", "behavior"}
    context_kinds = {"context"}
    picked: list[dict[str, Any]] = []
    seen: set[str] = set()
    for ns in namespaces:
        if not ns:
            continue
        for atom in mem_store.list_namespace_atoms(ns, pinned_only=True, limit=40):
            if atom["id"] in seen:
                continue
            if float(atom.get("confidence") or 0) < min_confidence:
                continue
            kind = str(atom.get("kind") or "")
            if kind.startswith("section:") or kind == "knowledge":
                continue
            seen.add(atom["id"])
            picked.append(atom)
        for atom in mem_store.list_namespace_atoms(
            ns, layers=["semantic", "procedural"], limit=60
        ):
            if atom["id"] in seen:
                continue
            if float(atom.get("confidence") or 0) < max(min_confidence, 0.7):
                continue
            kind = str(atom.get("kind") or "").strip().lower()
            if kind in prefer_kinds:
                pass
            elif kind in context_kinds:
                text = str(atom.get("content") or "")
                if len(text) > 180 or float(atom.get("importance") or 0) < 0.75:
                    continue
            else:
                continue
            if float(atom.get("importance") or 0) < 0.65 and not atom.get("pin"):
                continue
            seen.add(atom["id"])
            picked.append(atom)
    out: list[dict[str, Any]] = []
    used = 0
    for atom in picked:
        text = (atom.get("summary") or atom.get("content") or "").strip()
        if not text:
            continue
        if used + len(text) > max_chars and out:
            break
        out.append(atom)
        used += len(text) + 1
    return out


def _filter_archived(atoms: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    """丢掉低活力 atom，除非 pin 或查询词强命中。"""
    floor = _get_archive_floor()
    q = (query or "").strip().lower()
    out: list[dict[str, Any]] = []
    for atom in atoms:
        if atom.get("pin"):
            out.append(atom)
            continue
        vit = mem_store.clamp01(atom.get("vitality"), 1.0)
        if vit >= floor:
            out.append(atom)
            continue
        if not q:
            continue
        text = f"{atom.get('summary') or ''} {atom.get('content') or ''}".lower()
        tokens = [t for t in q.split() if len(t) > 1]
        if tokens and all(t in text for t in tokens):
            out.append(atom)
    return out


def format_atoms_block(
    atoms: list[dict[str, Any]],
    *,
    title: str = "Memory",
) -> str:
    """格式化成 <memory> 块；空列表返回空串。"""
    if not atoms:
        return ""
    lines: list[str] = []
    for atom in atoms:
        text = (atom.get("summary") or atom.get("content") or "").strip()
        if not text:
            continue
        layer = atom.get("layer") or ""
        kind = atom.get("kind") or ""
        prefix = ""
        if layer or kind:
            prefix = f"[{layer}:{kind}] " if kind else f"[{layer}] "
        pin = "★ " if atom.get("pin") else ""
        lines.append(f"- {pin}{prefix}{text}")
    if not lines:
        return ""
    body = "\n".join(lines)
    tag = title.lower().replace(" ", "_")
    return f"<{tag}>\n{body}\n</{tag}>"


def _budget(atoms: list[dict[str, Any]], max_chars: int) -> list[dict[str, Any]]:
    """按字符预算裁剪；至少保留第一条。"""
    out: list[dict[str, Any]] = []
    used = 0
    for atom in atoms:
        text = (atom.get("summary") or atom.get("content") or "").strip()
        if not text:
            continue
        if used + len(text) > max_chars and out:
            break
        out.append(atom)
        used += len(text) + 1
    return out
```

现在把门面返回的一组 atom 交给快照模块。依次读下面的三个操作：

1. `record_thread_recall` 跳过空命中，从输入中取字符串和布尔值。只保留最多 24 条，每条正文取前 240 个字符。
2. 在 `with _lock` 内按 thread 替换整条记录，超过 500 个 thread 就按更新时间淘汰旧条目。互斥覆盖写入和清理，读取只能选到一份完整记录。
3. `get_thread_recall` 在同一把锁内执行 `deepcopy`。试着把这行换回 `dict(snap)`，下节修改嵌套正文和列表的测试会失败。验完换回递归复制。

`my-agent-flow/backend/packages/harness/myagentflow/memory/recall_snapshot.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/memory/recall_snapshot.py
"""一、文件说明
    每个 thread 在进程中只保留最近一次写入的召回候选摘要。
    排查模型实际看到的背景时，还要核对格式化、预算和最终请求。

二、目录结构
    packages/harness/myagentflow/memory/
    ├── __init__.py
    ├── namespaces.py       命名空间 id
    ├── store.py       原子表
    ├── facade.py      门面
    ├── recall_snapshot.py  ← 本文件
    └── consolidate.py

三、关键方法
    record_thread_recall()  写一份快照，最多 24 条命中。
    get_thread_recall()     取快照（副本，防外部改内部）。
    clear_thread_recall()   删某线程快照。
"""

from __future__ import annotations

import threading
from copy import deepcopy
from typing import Any

from myagentflow.timeutil import utc_now_iso_z

_lock = threading.Lock()
_by_thread: dict[str, dict[str, Any]] = {}
_MAX_THREADS = 500


def _trim() -> None:
    """超过 500 个线程时按 updated_at 丢最旧的。"""
    if len(_by_thread) <= _MAX_THREADS:
        return
    ordered = sorted(
        _by_thread.items(),
        key=lambda kv: str(kv[1].get("updated_at") or ""),
    )
    for key, _ in ordered[: max(1, len(ordered) - _MAX_THREADS)]:
        _by_thread.pop(key, None)


def record_thread_recall(
    thread_id: str,
    *,
    query: str = "",
    standing_preview: str = "",
    hits: list[dict[str, Any]] | None = None,
    source: str = "turn",
) -> None:
    """写快照；空 thread_id 直接忽略。"""
    tid = (thread_id or "").strip()
    if not tid:
        return
    # 逐条新建字典，只投影字符串和布尔值，调用者随后修改 hits 也不会改到缓存。
    compact: list[dict[str, Any]] = []
    for h in hits or []:
        if not isinstance(h, dict):
            continue
        text = str(h.get("summary") or h.get("content") or "").strip()
        if not text:
            continue
        compact.append(
            {
                "id": str(h.get("id") or ""),
                "namespace_id": str(h.get("namespace_id") or ""),
                "layer": str(h.get("layer") or ""),
                "kind": str(h.get("kind") or ""),
                "content": text[:240],
                "pin": bool(h.get("pin")),
                "source_channel": str(h.get("source_channel") or ""),
            }
        )
        if len(compact) >= 24:
            break
    with _lock:
        # 一次替换整个条目，容量淘汰也在同一把锁内完成。
        _by_thread[tid] = {
            "thread_id": tid,
            "query": (query or "")[:500],
            "standing_preview": (standing_preview or "").strip()[:800],
            "hits": compact,
            "hit_count": len(compact),
            "source": source,
            "updated_at": utc_now_iso_z(),
        }
        _trim()


def get_thread_recall(thread_id: str) -> dict[str, Any] | None:
    """取快照副本；没有返回 None。"""
    tid = (thread_id or "").strip()
    if not tid:
        return None
    with _lock:
        snap = _by_thread.get(tid)
        # 锁决定读到哪个版本；递归复制使返回的命中列表与每个命中字典归读取者所有。
        return deepcopy(snap) if snap is not None else None


def clear_thread_recall(thread_id: str) -> None:
    """删某线程快照。"""
    tid = (thread_id or "").strip()
    if not tid:
        return
    with _lock:
        _by_thread.pop(tid, None)


def reset_for_tests() -> None:
    """测试清空全局快照。"""
    with _lock:
        _by_thread.clear()
```

## 3. 内嵌测试

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 时间 | `test_utc_now_iso_z` | 时间戳使用 UTC ISO-8601 且以 Z 结尾 |
| 正常 | `test_short_and_long_memory_call_flow` | 短期写入与跨 thread 长期召回 |
| 正常 | `test_subject_key_replaces_old_value` | 同 subject 更新原行、revision 递增 |
| 边界 | `test_namespaces_parse_and_prefix` | 非法前缀归一 |
| 过滤 | `test_facade_noise_filter_and_recall` | 低置信度不写，关键词可召回 |
| 正常 | `test_get_core_and_format_block` | 核心记忆选择与格式 |
| 快照 | `test_recall_snapshot_trims_and_copies` | 24 条、240 字符及顶层计数 |

### 3.2 运行

工作目录：现有仿写项目 `my-agent-flow/backend`。

执行目录：`my-agent-flow/backend`

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch04_01_memory.py -q
```

预期 9 项通过。此时尚未接聊天入口。

### 3.3 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch04_01_memory.py`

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
    test_utc_now_iso_z()                     持久化时间统一为 UTC。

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

def test_utc_now_iso_z():
    """共享时间 helper 带 UTC 时区，且序列化使用 Z。"""
    from datetime import datetime

    from myagentflow.timeutil import utc_now_iso_z

    value = utc_now_iso_z()
    parsed = datetime.fromisoformat(value)
    assert value.endswith("Z")
    assert parsed.utcoffset().total_seconds() == 0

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

### 3.4 让两个读取者各自修改副本

新建下面的完整测试文件。第一个用例分别改写入参数、一个读者的列表与列表中的字典，再从另一位读者和新读取结果同时检查正文、条数与计数。第二个让后台写入按确定顺序完成，再验证覆盖与清理只影响指定会话。第三个用固定时钟越过容量边界。

`my-agent-flow/backend/tests/chapters/test_snapshot_ownership.py`

```python
# my-agent-flow/backend/tests/chapters/test_snapshot_ownership.py
"""05.1 从写入者、两个读取者和两个会话观察同一份有限快照。"""
from concurrent.futures import ThreadPoolExecutor

import pytest
from myagentflow.memory import recall_snapshot as cache


@pytest.fixture(autouse=True)
def empty_cache():
    cache.reset_for_tests()
    yield
    cache.reset_for_tests()


def test_writer_and_readers_own_separate_hits():
    hits = [{"id": "1", "content": "原文"}]
    cache.record_thread_recall("A", hits=hits)
    hits[0]["content"] = "写入者的草稿"
    hits.clear()

    first = cache.get_thread_recall("A")
    second = cache.get_thread_recall("A")
    assert second["hits"][0]["content"] == "原文"
    first["hits"][0]["content"] = "读取者的标注"
    first["hits"].append({"id": "2"})
    first["hit_count"] = 9
    for snap in (second, cache.get_thread_recall("A")):
        assert snap["hit_count"] == len(snap["hits"]) == 1
        assert snap["hits"][0]["content"] == "原文"


def test_overwrite_and_clear_are_scoped_to_one_thread():
    # 后台写入完成后再继续读取，每一步由 future 决定先后。
    cache.record_thread_recall("A", hits=[{"content": "旧值"}])
    cache.record_thread_recall("B", hits=[{"content": "另一会话"}])
    old = cache.get_thread_recall("A")
    with ThreadPoolExecutor(max_workers=1) as writer:
        writer.submit(cache.record_thread_recall, "A", hits=[{"content": "新值"}]).result()
        new = cache.get_thread_recall("A")
        assert old["hits"][0]["content"] == "旧值"
        old["hits"].clear()
        assert new["hits"][0]["content"] == "新值"
        writer.submit(cache.clear_thread_recall, "A").result()
    assert cache.get_thread_recall("A") is None
    assert new["hits"][0]["content"] == "新值"
    assert cache.get_thread_recall("B")["hits"][0]["content"] == "另一会话"


def test_capacity_evicts_oldest_without_altering_returned_copy(monkeypatch):
    # 用可排序的固定时钟跨过第 500 个键，避免依赖墙钟精度。
    ticks = iter(f"{i:04}" for i in range(501))
    monkeypatch.setattr(cache, "utc_now_iso_z", lambda: next(ticks))
    cache.record_thread_recall("0", hits=[{"content": "最早"}])
    first = cache.get_thread_recall("0")
    for i in range(1, 501):
        cache.record_thread_recall(str(i))
    assert cache.get_thread_recall("0") is None
    assert all(cache.get_thread_recall(str(i)) is not None for i in range(1, 501))
    assert first["hits"][0]["content"] == "最早"
```

## 4. 验收

### 4.1 同时验证原测试与所有权

工作目录：现有仿写项目 `my-agent-flow/backend`。

执行目录：`my-agent-flow/backend`

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch04_01_memory.py tests/chapters/test_snapshot_ownership.py -q
```

预期：`12 passed`。出现“计数 1、实际 2”时检查读回是否只复制了外层；两个会话被同时清空时检查 `clear_thread_recall` 的键。其他失败先查：`MYAF_MEMORY_DB` 是否隔离、`subject_key` 是否为空（空键不替换）、confidence 是否低于 0.55 且无豁免。

### 4.2 章末复验

在 `my-agent-flow/backend` 运行。

```bash
uv run pytest tests/chapters/test_ch04_01_memory.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

1. **聊天入口写入**：现在只有测试和手工调用；回答后按策略抽取并写库（05.4 提供队列）。
2. **向量写入**：`embedding` 参数存在但没算；需要 embedding provider。
3. **冲突检测**：同 subject 但内容矛盾时，不只看 revision，还要保留「被推翻值」的证据。
4. **命名空间校验**：空 namespace 直接拒绝。
5. **写入配额**：单用户 atom 上限与清理策略，防止无限增长。
6. **审计**：谁在什么时候写了什么，支持撤回。

每项都要有独立测试；当前只完成组件级写入。

### 5.1 本章不做什么

- 不接聊天/工具入口；没有「什么值得记」的自动策略。
- 不算 embedding，不做向量检索。
- 不做跨用户权限；命名空间只是字符串隔离。
- 不做写入配额与审计。

### 5.2 下一章依赖

05.2 的召回只读已写入的 atom；如果写入没带 `subject_key`，召回会拿到多条相似事实，排序只能靠 importance。
