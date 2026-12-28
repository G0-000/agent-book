# 第 04.2 章　Checkpoint 与恢复

[章节目录](../README.md#章节) · [agent_learning · Checkpoint 与继续执行](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/05_human_in_the_loop.md)

**知识点**　检查点保存图停到哪及后续需要的状态。会话文本和图检查点回答的是不同查询。

**动手观察**　以相同 thread 读取检查点，另用新 thread 验证隔离。说明 04 篇事件回放只重建输出顺序，图恢复还需要哪些状态。

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线的 `myagentflow` 图与04.1消息仓储；01.4只作为概念回顾，不导入 `AgentFlowBot` 的代码。本章增加checkpoint后端、读取和恢复接线。

**本章结束后你能**：sqlite 后端连续两次 `get_checkpointer()` 返回同一对象且 `checkpoints` 表存在；读不存在线程返回 `None`；同 thread 第二轮带第一轮历史。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/agents/checkpointer/` 中的 `omit_transcript.py`、`provider.py`、`thread_state_reader.py`、`__init__.py`。
- `tests/` 中的 `test_omit_transcript_minimal.py`。
- `packages/harness/myagentflow/config/` 中的 `checkpointer_config.py`、`app_config.py`。
- `app/gateway/routers/` 中的 `chat.py`。
- `tests/chapters/` 中的 `test_ch04_02_sqlite_http.py`、`test_ch01_02_r0_e2e.py`、`test_ch02_01_checkpointer.py`。
- `packages/harness/` 中的 `pyproject.toml`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

### 功能

检查点解决「同一 thread 第二轮还能看到第一轮」，并允许换后端：

1. **三种后端**：`memory`（默认，进程内）、`sqlite`（WAL + busy_timeout）、`postgres`（DSN）。
2. **单例**：`get_checkpointer()` 进程内只建一次；`reset_checkpointer()` 给测试用。
3. **只读快照**：`read_thread_state()` 返回 `checkpoint_id/values/metadata`，不 compile 图。
4. **写前剥对话**：`OmitTranscriptCheckpointer` 可把 `messages/ui_messages` 清空，但有未配对 `tool_calls` 时必须保留。
5. **同线程恢复**：`/api/chat` 传 `{"configurable":{"thread_id":...}}`，第二轮带历史。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 后端可换、协议不变 | 三个 `_build` 分支返回同一个 `Checkpointer` 接口 | 改 `MYAF_CHECKPOINTER` 不动业务代码 |
| 默认要能跑 | `memory` 是默认后端 | 什么都不配也能起服务 |
| 连接要长持有 | SqliteSaver 复用 connection | 避免 setup 反复执行/锁表 |
| 读写并发 | WAL 模式 | 通常可并行读写；写者仍只有一个，仍需处理锁竞争 |
| 缺连接串要指名 | `POSTGRES_CONN_REQUIRED` 写明环境变量 | 报错可执行 |
| 剥对话不能剥断工具 | `has_unresolved_tool_calls` 时保留 | 防止恢复后 `tool_call_id` 丢失 |

**最小验收**：sqlite 后端连续两次 `get_checkpointer()` 返回同一对象且 `checkpoints` 表存在；读不存在线程返回 `None`；同 thread 第二轮带第一轮历史。

### 消息、检查点与长期记忆

消息库用于回读对话；检查点保存图执行状态；长期记忆保存跨会话事实。三者的提交不天然是同一个事务。重启要使用同一持久库与 thread_id，进程内 memory 后端只保证本进程连续运行。同步 `invoke` 与异步 `ainvoke` 还要求对应的检查点方法；09.3 的线程桥接处理同步 SQLite saver，不能只换调用名字。[LangGraph 持久化说明](https://docs.langchain.com/oss/python/langgraph/persistence)于2026-12-28复核。

### 原理与调用逻辑：恢复位置与历史文本

消息表供展示与检索，checkpointer保存图运行状态，二者不应各自重复追加完整历史。OmitTranscriptCheckpointer裁剪消息时还需保留未完成工具调用所需的配对信息。异步执行要选择支持异步接口的saver并管理连接生命周期。

**带着问题实现：** 新进程使用相同thread_id重开后，分别查看消息历史和图的下一步。仅看最终答案相同可能掩盖重复工具执行；应同时计数模型输入、工具调用与持久化消息。

跨章节原理见[《事务检查点与恢复边界》](../../知识进阶/04-事务检查点与恢复边界.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

```mermaid
flowchart TD
    A["/api/chat"] --> B[get_checkpointer]
    B --> C{backend}
    C -- memory --> D[InMemorySaver]
    C -- sqlite --> E[SqliteSaver + WAL]
    C -- postgres --> F[PostgresSaver]
    D --> G[build_graph compile]
    E --> G
    F --> G
    G --> H[astream_events thread_id]
    H --> I[写检查点]
    I --> J[第二轮 get_tuple 读回]
```

### 2.1 构建

my-agent-flow/backend/packages/harness/myagentflow/agents/checkpointer/provider.py
```python
# sqlite 是最小可用的持久化后端：单文件、无需服务端，本机学习/单机部署够用。
# check_same_thread=False：FastAPI 的请求可能落在不同线程，必须放开线程检查。
if backend == "sqlite":
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    # WAL 改善读写并发，但不取消单写者、锁竞争与 checkpoint 的限制
    conn.execute("PRAGMA busy_timeout=5000")
    # busy_timeout：写冲突时最多等 5 秒再报错，避免高频「database is locked」
    saver = SqliteSaver(conn)
    saver.setup()
    # setup() 建表：第一次跑就建好 checkpoint 相关表，后面直接用
```

`check_same_thread=False` 是因为 FastAPI 线程池与图执行可能不同线程；WAL + 5s busy_timeout 是本课程的单机配置；`check_same_thread=False` 不会自动串行化并发写入，仍需连接管理与短事务。

### 2.2 剥对话的边界

my-agent-flow/backend/packages/harness/myagentflow/agents/checkpointer/omit_transcript.py
```python
# 判断必须先于裁剪：工具调用还没拿到结果时把对话剥掉，恢复就不知道该等谁的结果
if has_unresolved_tool_calls(messages):
    return checkpoint          # 有未配对工具调用，剥掉会让恢复找不到结果
return omit_transcript_channels(checkpoint)
```

剥掉的是「人看的对话副本」，不是「图的执行状态」；一旦有 `AIMessage.tool_calls` 还没收到对应 `ToolMessage`，必须保留，否则恢复后的图会缺一条工具结果。

### 2.3 本章实现步骤

将下方完整实现保存到 `my-agent-flow/backend/packages/harness/myagentflow/agents/checkpointer/omit_transcript.py`，测试保存为 `my-agent-flow/backend/tests/test_omit_transcript_minimal.py`。在 `my-agent-flow/backend` 运行；配对消息应清空对话通道并保留其他状态，未配对工具调用应原样保留检查点。

my-agent-flow/backend/packages/harness/myagentflow/agents/checkpointer/omit_transcript.py

```python
from __future__ import annotations

import os
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver


def has_unresolved_tool_calls(messages: list[Any] | None) -> bool:
    """是否存在「发了工具调用但没收到结果」的消息。有则返回 True。
    做法：遍历所有消息，遇到 tool_calls 就把 id 记进待办集合，
    遇到 tool_call_id 就销账；最后集合非空说明还有悬空调用。
    """
    pending: set[str] = set()
    for message in messages or []:
        for call in getattr(message, "tool_calls", None) or []:
            call_id = call.get("id") if isinstance(call, dict) else getattr(call, "id", None)
            # tool_calls 里既可能是 dict 也可能是对象，两种形态都要兼容
            if call_id:
                pending.add(str(call_id))
        result_id = getattr(message, "tool_call_id", None)
        if result_id:
            pending.discard(str(result_id))
    return bool(pending)

def omit_transcript_channels(checkpoint: dict[str, Any]) -> dict[str, Any]:
    """安全时清空 messages / ui_messages，返回浅拷贝；不安全或没东西可剥就原样返回。

    返回新 dict 而不是原地改：checkpoint 可能还被调用方持有，原地改会污染它的状态。
    """
    if not isinstance(checkpoint, dict):
        return checkpoint

    channel_values = checkpoint.get("channel_values")
    if not isinstance(channel_values, dict):
        return checkpoint

    messages = channel_values.get("messages")
    if has_unresolved_tool_calls(messages):
        return checkpoint

    # 没有对话也没有 UI 消息：不用白拷一份
    if not messages and not channel_values.get("ui_messages"):
        return checkpoint

    new_values = dict(channel_values)
    new_values["messages"] = []
    if "ui_messages" in new_values:
        new_values["ui_messages"] = []
    out = dict(checkpoint)
    out["channel_values"] = new_values
    return out


def omit_transcript_on_checkpoint_put_enabled():
    return os.getenv("MYAF_CHECKPOINT_OMIT_TRANSCRIPT", "1").lower() not in {"0", "false", "off", "no"}


class OmitTranscriptCheckpointer(BaseCheckpointSaver[Any]):
    """包在真 saver 外面：put/aput 前剥对话，其余方法显式透传。

    LangGraph 现在用 isinstance 校验 checkpointer，单纯 __getattr__ 转发不够；
    必须继承 BaseCheckpointSaver，并把读写方法显式挂到类上。
    """

    def __init__(self, inner: Any) -> None:
        super().__init__(serde=getattr(inner, "serde", None))
        self._inner = inner

    @property
    def config_specs(self) -> list:
        return getattr(self._inner, "config_specs", [])

    def get_tuple(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.get_tuple(*args, **kwargs)

    def list(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.list(*args, **kwargs)

    def get_next_version(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.get_next_version(*args, **kwargs)

    def put_writes(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.put_writes(*args, **kwargs)

    def delete_thread(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.delete_thread(*args, **kwargs)

    def delete_for_runs(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.delete_for_runs(*args, **kwargs)

    def copy_thread(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.copy_thread(*args, **kwargs)

    def prune(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.prune(*args, **kwargs)

    async def aget_tuple(self, *args: Any, **kwargs: Any) -> Any:
        return await self._inner.aget_tuple(*args, **kwargs)

    async def alist(self, *args: Any, **kwargs: Any) -> Any:
        async for item in self._inner.alist(*args, **kwargs):
            yield item

    async def aput_writes(self, *args: Any, **kwargs: Any) -> Any:
        return await self._inner.aput_writes(*args, **kwargs)

    async def adelete_thread(self, *args: Any, **kwargs: Any) -> Any:
        return await self._inner.adelete_thread(*args, **kwargs)

    async def adelete_for_runs(self, *args: Any, **kwargs: Any) -> Any:
        return await self._inner.adelete_for_runs(*args, **kwargs)

    async def acopy_thread(self, *args: Any, **kwargs: Any) -> Any:
        return await self._inner.acopy_thread(*args, **kwargs)

    async def aprune(self, *args: Any, **kwargs: Any) -> Any:
        return await self._inner.aprune(*args, **kwargs)

    def put(self, config: Any, checkpoint: Any, metadata: Any, new_versions: Any) -> Any:
        """写检查点前剥对话；开关关闭时原样写。"""
        if omit_transcript_on_checkpoint_put_enabled() and isinstance(checkpoint, dict):
            checkpoint = omit_transcript_channels(checkpoint)
        return self._inner.put(config, checkpoint, metadata, new_versions)

    async def aput(self, config: Any, checkpoint: Any, metadata: Any, new_versions: Any) -> Any:
        """异步写入口，规则与 put 相同。"""
        if omit_transcript_on_checkpoint_put_enabled() and isinstance(checkpoint, dict):
            checkpoint = omit_transcript_channels(checkpoint)
        return await self._inner.aput(config, checkpoint, metadata, new_versions)

# =============================================================================
# 说明：这个文件到底在干什么（读代码前先看这一段）
# =============================================================================
#
# 一句话

```

my-agent-flow/backend/tests/test_omit_transcript_minimal.py
```python
# 测试目的：验证test_safe_checkpoint_is_copied_and_cleared对应的行为；边界断言与本节最小验收一致。
from types import SimpleNamespace

from myagentflow.agents.checkpointer.omit_transcript import omit_transcript_channels


def test_safe_checkpoint_is_copied_and_cleared():
    """安全时返回新副本并清空对话，但其它通道（如 plan）原样保留，原对象不被改。"""
    original = {"channel_values": {"messages": [SimpleNamespace(tool_calls=[])], "ui_messages": ["shown"], "plan": {"step": 1}}}
    cleaned = omit_transcript_channels(original)
    assert cleaned is not original
    assert cleaned["channel_values"]["messages"] == []
    assert cleaned["channel_values"]["ui_messages"] == []
    assert cleaned["channel_values"]["plan"] == {"step": 1}
    assert original["channel_values"]["messages"]
    # 断言原对象没被改：说明是浅拷贝返回，调用方手里的检查点仍然有效

def test_unpaired_tool_call_is_kept():
    """有未配对工具调用时必须原样返回（同一个对象），不能剥。"""
    message = SimpleNamespace(tool_calls=[{"id": "call-1"}])
    checkpoint = {"channel_values": {"messages": [message]}}
    assert omit_transcript_channels(checkpoint) is checkpoint
```

### 2.4 失败点

- sqlite 路径目录不存在：`os.makedirs(dirname or ".", exist_ok=True)` 兜底；路径为纯文件名时 `dirname` 为空串，写成 `"."`。
- postgres 缺包：报「安装：uv add langgraph-checkpoint-postgres…」，不是裸 ImportError。
- 进程重启 + memory 后端：历史全丢，这是后端选择的结果，不是 bug。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `agents/checkpointer/provider.py` | 后端选择、单例、pragma | `get_checkpointer`、`_build` |
| 2 | `agents/checkpointer/omit_transcript.py` | 写前剥对话 | `OmitTranscriptCheckpointer`、`has_unresolved_tool_calls` |
| 3 | `agents/checkpointer/thread_state_reader.py` | 只读快照 | `read_thread_state` |
| 4 | `app/gateway/routers/chat.py` | 传 thread_id | `configurable` |
| 5 | `backend/tests/chapters/test_ch02_01_checkpointer.py` | 单例/建表/剥离 | 5 个用例 |
| 6 | `backend/tests/chapters/test_ch01_02_r0_e2e.py` | 同 thread 历史 | 1 个用例 |

### 2.5 为什么单例

`setup()` 会建表；每次请求 new 一个 saver 等于每次重跑 DDL，还会在 sqlite 上抢锁。单例是正确性要求，不只是性能优化。

### 2.6 取舍：剥对话 vs 保留

- 剥：检查点小，但消息表必须可靠（现在聊天不回读，剥了第二轮就失忆）。
- 保留：恢复简单，但检查点随对话增长。

当前默认不剥，用环境变量显式开启；等 04.1 的回读接完再切默认。

### 按顺序保存本章文件

SQLite saver、消息通道包装器和线程读取共用同一个检查点。本节末尾的依赖差异声明了 SQLite saver。保存本节文件并同步依赖；本阶段提供 memory 和 sqlite 两种后端。

`my-agent-flow/backend/packages/harness/myagentflow/config/checkpointer_config.py`

```python
"""LangGraph 检查点的配置节：存哪种后端、连到哪。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# 检查点的存放方式：
#   memory   —— 进程内字典，重启即丢，只适合测试
#   sqlite   —— 单文件库，本地开发默认；需要 langgraph-checkpoint-sqlite
#   postgres —— 多实例共享，需要 langgraph-checkpoint-postgres + DSN
CheckpointerType = Literal["memory", "sqlite", "postgres"]


class CheckpointerConfig(BaseModel):
    """Configuration for LangGraph state persistence checkpointer."""

    type: CheckpointerType = Field(
        default="memory",
        description=(
            "后端类型。memory 只在进程内；sqlite 落文件（需要 langgraph-checkpoint-sqlite）；"
            "postgres 需要 langgraph-checkpoint-postgres 与 MYAF_CHECKPOINT_PG_DSN"
        ),
    )
    connection_string: str | None = Field(
        default=None,
        description="sqlite 时为文件路径，如 `.myagentflow/checkpoints.db`；postgres 时为 DSN",
    )


# 全局单例：None 表示没配。provider 从这里取配置，不自己 new 对象
_checkpointer_config: CheckpointerConfig | None = None


def get_checkpointer_config() -> CheckpointerConfig | None:
    """Get the current checkpointer configuration, or None if not configured."""
    return _checkpointer_config


def set_checkpointer_config(config: CheckpointerConfig | None) -> None:
    """Set the checkpointer configuration."""
    global _checkpointer_config
    _checkpointer_config = config
```

SELECT 1 探测实际持有的连接。SQLite 连接关闭会发出 sqlite3.Error，取单例时可据此重建；没有连接句柄的内存后端直接复用。教学工程在此阶段只实现内存和 SQLite。

`my-agent-flow/backend/packages/harness/myagentflow/agents/checkpointer/provider.py`

```python
"""一、文件说明
    创建、探活和释放图检查点实例。

二、目录结构
    packages/harness/myagentflow/agents/checkpointer/
    └── provider.py  ← 本文件

三、关键方法
    get_checkpointer 按配置复用；reset_checkpointer 释放单例；checkpointer_context 限定一次使用范围。
"""
from __future__ import annotations

import contextlib
import logging
import os
import sqlite3
import threading
from collections.abc import Iterator

from langgraph.types import Checkpointer

logger = logging.getLogger(__name__)

# 错误文案写成常量：报错时直接把「装什么」告诉人
SQLITE_INSTALL = "需要 langgraph-checkpoint-sqlite。安装：uv add langgraph-checkpoint-sqlite"
# 每条报错都写清「装什么」，而不是只抛一句 NotImplementedError
POSTGRES_INSTALL = (
    "需要 langgraph-checkpoint-postgres。"
    "安装：uv add langgraph-checkpoint-postgres psycopg[binary] psycopg-pool"
)
# postgres 没有连接串就无法连库，这条错误必须点名环境变量
POSTGRES_CONN_REQUIRED = "postgres 后端必须提供连接串（MYAF_CHECKPOINT_PG_DSN）"


def _checkpointer_config():
    """配置来源：AppConfig.checkpointer（type / connection_string）。

    环境变量只在测试里当覆盖用（`MYAF_CHECKPOINTER` / `MYAF_CHECKPOINT_SQLITE_PATH`），
    生产路径一律走 config.yaml。
    """
    from myagentflow.config.app_config import get_app_config
    from myagentflow.config.checkpointer_config import CheckpointerConfig

    cfg = get_app_config().checkpointer
    backend = (os.getenv("MYAF_CHECKPOINTER") or "").strip().lower()
    if backend:
        return CheckpointerConfig(
            type=backend,
            connection_string=os.getenv("MYAF_CHECKPOINT_SQLITE_PATH") or cfg.connection_string,
        )
    return cfg


def _backend() -> str:
    """读后端类型；默认 memory —— 保证「什么配置都没有」也能跑起来。"""
    return _checkpointer_config().type


def _sqlite_path() -> str:
    """检查点库文件路径。放 .myaf/ 下，跟仓库源码分开。"""
    return _checkpointer_config().connection_string or ".myaf/checkpoints.sqlite"


def _pg_dsn() -> str:
    """读 Postgres 检查点的 DSN 环境变量；没配返回空串。"""
    return os.getenv("MYAF_CHECKPOINT_PG_DSN", "").strip()


def _wrap_omit_transcript(saver: Checkpointer) -> Checkpointer:
    """显式开启时才套「写前剥对话」；默认不包。

    当前聊天历史仍由 checkpointer 提供，消息表只是归档副本。若默认剥掉
    messages，同 thread 第二轮就拿不到历史。等消息表回读接完，再把默认切回来。
    """
    import os

    from myagentflow.agents.checkpointer.omit_transcript import (
        OmitTranscriptCheckpointer,
    )

    if (os.getenv("MYAF_CHECKPOINT_OMIT_TRANSCRIPT") or "").strip().lower() not in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return saver
    return OmitTranscriptCheckpointer(saver)


def _build(backend: str) -> Checkpointer:
    """按 backend 造一个全新的 saver（不缓存）。"""
    if backend == "memory":
        from langgraph.checkpoint.memory import InMemorySaver

        return _wrap_omit_transcript(InMemorySaver())

    if backend == "sqlite":
        try:
            from langgraph.checkpoint.sqlite import SqliteSaver
        except ImportError as exc:  # 缺包给「怎么装」
            raise RuntimeError(SQLITE_INSTALL) from exc

        path = _sqlite_path()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

        # 长连接而非每次 new：SqliteSaver 持有 connection，
        # 频繁开关会导致 setup 反复执行，并发时还会互相锁表。
        conn = sqlite3.connect(path, check_same_thread=False)
        # WAL：读不阻塞写、写不阻塞读。检查点是「短写 + 高频读」，收益最大。
        conn.execute("PRAGMA journal_mode=WAL")
        # busy_timeout：并发写最多等 5s 再报 locked，不设就直接抛 database is locked。
        conn.execute("PRAGMA busy_timeout=5000")

        # SqliteSaver exposes synchronous persistence. The SSE graph awaits the same operations.
        import asyncio

        class ThreadedSqliteSaver(SqliteSaver):
            async def aget_tuple(self, config):
                return await asyncio.to_thread(self.get_tuple, config)

            async def aput(self, *args, **kwargs):
                return await asyncio.to_thread(self.put, *args, **kwargs)

            async def aput_writes(self, *args, **kwargs):
                return await asyncio.to_thread(self.put_writes, *args, **kwargs)

            async def alist(self, *args, **kwargs):
                rows = await asyncio.to_thread(lambda: list(self.list(*args, **kwargs)))
                for row in rows:
                    yield row

        saver = ThreadedSqliteSaver(conn)
        saver.setup()  # 建表：v3.x 实测为 checkpoints + writes（版本不同表名会变，以实际为准）
        return _wrap_omit_transcript(saver)

    raise RuntimeError(f"未知的 checkpointer 后端：{backend}")


def _checkpointer_connection_alive(cp: Checkpointer) -> bool:
    """长连接可能已被关闭：取用前 SELECT 1 探活，失败就让单例重建。"""
    inner = getattr(cp, "_inner", cp)
    conn = getattr(inner, "conn", None) or getattr(cp, "conn", None)
    if conn is None:            # memory / postgres pool 没有 .conn，视为活着
        return True
    try:
        conn.execute("SELECT 1")
        return True
    except sqlite3.Error:
        return False


_lock = threading.RLock()
_singleton: Checkpointer | None = None
_singleton_key: tuple[str, str] | None = None


def _close(saver: Checkpointer) -> None:
    """关掉 saver 底下的真实连接。不是所有后端都暴露 .conn，所以探测着来。"""
    conn = getattr(getattr(saver, "_inner", saver), "conn", None)
    if conn is not None:
        with contextlib.suppress(Exception):
            conn.close()


def get_checkpointer() -> Checkpointer:
    """取全局 saver：同一份配置返回同一对象，配置变了自动重建。"""
    global _singleton, _singleton_key
    backend = _backend()
    key = (backend, _pg_dsn() or _sqlite_path())

    with _lock:  # 两个线程同时首次调用时，只允许一个真的去 build
        if _singleton is not None and _singleton_key == key:
            if _checkpointer_connection_alive(_singleton):
                return _singleton
            _close(_singleton)      # 连接已死：清掉，下面重建
        if _singleton is not None:  # 旧配置：先关连接
            _close(_singleton)
        _singleton = _build(backend)
        _singleton_key = key
        logger.info("checkpointer 初始化完成 backend=%s", backend)
        return _singleton


def reset_checkpointer() -> None:
    """测试与「运行中改配置」用：关连接 + 清空单例。"""
    global _singleton, _singleton_key
    with _lock:
        if _singleton is not None:
            _close(_singleton)
        _singleton = None
        _singleton_key = None


@contextlib.contextmanager
def checkpointer_context() -> Iterator[Checkpointer]:
    """一次性 saver：进入时新建，退出时必定关闭。

    适用：CLI 跑一次图就退出、测试要隔离连接。
    不适用：常驻 Gateway —— 反复建连接会让 WAL 文件持续增长。
    """
    saver = _build(_backend())
    try:
        yield saver
    finally:
        _close(saver)
```

`my-agent-flow/backend/packages/harness/myagentflow/agents/checkpointer/thread_state_reader.py`

```python
"""只读检查点读线程状态：不编译图。"""
from __future__ import annotations

from typing import Any

from langgraph.types import Checkpointer


def read_thread_state(checkpointer: Checkpointer, thread_id: str) -> dict[str, Any] | None:
    """返回最新检查点的最小快照；线程不存在返回 None。

    返回结构刻意收窄：只给 checkpoint_id / values / metadata。
    图状态的 messages 会随检查点保存，其中可含工具消息。用户可见的会话归档从消息表读取。
    """
    config = {"configurable": {"thread_id": str(thread_id)}}
    tup = checkpointer.get_tuple(config)
    if tup is None:
        return None

    checkpoint = tup.checkpoint or {}
    return {
        "checkpoint_id": checkpoint.get("id"),
        "values": checkpoint.get("channel_values", {}),
        "metadata": dict(tup.metadata or {}),
    }
```

`my-agent-flow/backend/packages/harness/myagentflow/agents/checkpointer/__init__.py`

```python
"""检查点层：对外只暴露「拿 saver / 重置 / 一次性上下文」三件事。"""
from .provider import checkpointer_context, get_checkpointer, reset_checkpointer

__all__ = ["checkpointer_context", "get_checkpointer", "reset_checkpointer"]
```

在上一章配置上加入检查点配置。

`my-agent-flow/backend/packages/harness/myagentflow/config/app_config.py`

```diff
--- a/packages/harness/myagentflow/config/app_config.py
+++ b/packages/harness/myagentflow/config/app_config.py
@@ -6,6 +6,7 @@
 from pydantic import BaseModel, Field

 from myagentflow.config.chat_config import ChatConfig
+from myagentflow.config.checkpointer_config import CheckpointerConfig
 from myagentflow.config.mcp_config import McpConfig
 from myagentflow.config.storage_config import StorageConfig

@@ -20,6 +21,7 @@

 class AppConfig(BaseModel):
     app: dict[str, Any] = Field(default_factory=dict)
+    checkpointer: CheckpointerConfig = Field(default_factory=CheckpointerConfig)
     storage: StorageConfig = Field(default_factory=StorageConfig)
     chat: ChatConfig = Field(default_factory=ChatConfig)
     models: list[ModelEntry] = Field(default_factory=lambda: [ModelEntry()])
```

让 HTTP 与检查点读取端共用同一个 saver；下方差异只改建图调用。

`my-agent-flow/backend/app/gateway/routers/chat.py`

```diff
--- a/app/gateway/routers/chat.py
+++ b/app/gateway/routers/chat.py
@@ -142,7 +142,9 @@
     register_shell(tools)
     tools.defer(register_configured_mcp_tools(tools) or ())
     executor = ToolExecutor(tools, [AuditMiddleware(), PolicyMiddleware(get_approval_store())])
-    return build_graph(create_chat_model(), tools=tools, tool_executor=executor)
+    from myagentflow.agents.checkpointer import get_checkpointer
+
+    return build_graph(create_chat_model(), get_checkpointer(), tools=tools, tool_executor=executor)


 @router.post("/chat")
```

### 按顺序保存本章文件

把同一对话改用 SQLite，再关闭连接、重建应用，验证第二次请求接到落盘状态。

`my-agent-flow/backend/tests/chapters/test_ch04_02_sqlite_http.py`

```python
from fastapi.testclient import TestClient
from myagentflow.agents.checkpointer import get_checkpointer, reset_checkpointer
from myagentflow.agents.checkpointer.thread_state_reader import read_thread_state
from myagentflow.persistence import db

from app.gateway.main import create_app


def test_http_sqlite_survives_reopen(tmp_path, monkeypatch):
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "messages.db"))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "sqlite")
    monkeypatch.setenv("MYAF_CHECKPOINT_SQLITE_PATH", str(tmp_path / "state.db"))
    reset_checkpointer()
    db.reset_db()
    try:
        for text in ["第一轮", "第二轮"]:
            with TestClient(create_app()) as client:
                reply = client.post("/api/chat", json={"thread_id": "sqlite", "text": text})
            assert "event: done" in reply.text and f"echo: {text}" in reply.text
            reset_checkpointer()
        values = read_thread_state(get_checkpointer(), "sqlite")["values"]
        assert [m.content for m in values["messages"]] == [
            "第一轮", "echo: 第一轮", "第二轮", "echo: 第二轮"]
    finally:
        reset_checkpointer()
        db.reset_db()
```

在 harness 的依赖列表加入 SQLite saver 后，在 backend 执行 `uv sync --group dev`。

`my-agent-flow/backend/packages/harness/pyproject.toml`

```diff
--- a/packages/harness/pyproject.toml
+++ b/packages/harness/pyproject.toml
@@ -2,7 +2,7 @@
 name = "myagentflow-harness"
 version = "0.1.0"
 requires-python = ">=3.12"
-dependencies = ["langchain-core>=1.0", "langgraph>=1.0,<2", "pyyaml>=6", "jsonschema>=4.26,<5"]
+dependencies = ["langchain-core>=1.0", "langgraph>=1.0,<2", "pyyaml>=6", "jsonschema>=4.26,<5", "langgraph-checkpoint-sqlite>=3,<4"]

 [build-system]
 requires = ["setuptools>=68"]
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_sqlite_setup_and_singleton` | 单例 + `checkpoints` 表 |
| 边界 | `test_read_unknown_thread` | 不存在的线程返回 None |
| 边界 | `test_omit_transcript_on_put` | 正常轮次剥掉 messages |
| 边界 | `test_keep_messages_for_unresolved_tool_call` | 工具未配对时保留 |
| 开关 | `test_omit_switch_off` | 关闭时原样写入 |
| 端到端 | `test_http_chat_streams_and_second_turn_sees_history` | 第二轮带历史 + 消息表四条 |

### 3.2 运行

在 `my-agent-flow/backend` 运行：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/test_omit_transcript_minimal.py -q
```

历史测试结果（未由本轮复跑）：5 + 1 = 6 passed。

### 3.3 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch01_02_r0_e2e.py`

```python
"""R0 端到端：HTTP /api/chat → 流式模型 → checkpointer → 消息归档。"""

from __future__ import annotations

import json
from typing import Any, ClassVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult


class StreamingE2EModel(BaseChatModel):
    """真实 LangChain ChatModel 替身：按字符流式输出，并记录每次看到的上下文。"""

    calls: ClassVar[list[list[BaseMessage]]] = []

    @property
    def _llm_type(self) -> str:
        return "e2e-stream"

    def bind_tools(self, tools: Any, **kwargs: Any) -> StreamingE2EModel:
        del tools, kwargs
        return self

    def _reply(self, messages: list[BaseMessage]) -> str:
        self.calls.append(list(messages))
        return f"回答{len(self.calls)}"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        """非流式路径：LangChain 回退调用它时也要能产出完整回答。"""
        del stop, run_manager, kwargs
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self._reply(messages)))])

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ):
        """流式路径：逐字符 yield，模拟真实模型的 token 流。"""
        del stop, run_manager, kwargs
        for ch in self._reply(messages):
            yield ChatGenerationChunk(message=AIMessageChunk(content=ch))

def _sse_text(response) -> str:
    """把 token 事件里的文本拼回来；SSE 每帧是独立 JSON。"""
    parts = []
    event = ""
    for line in response.text.splitlines():
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:") and event == "token":
            parts.append(json.loads(line[5:].strip()).get("text", ""))
    return "".join(parts)

def test_http_chat_streams_and_second_turn_sees_history(monkeypatch, tmp_path):
    """一轮 HTTP 全链路：SSE 流式返回 + 第二轮能看到第一轮历史（证明检查点生效）。"""
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    monkeypatch.setenv("MYAF_CHECKPOINT_SQLITE_PATH", str(tmp_path / "checkpoints.sqlite"))

    from fastapi.testclient import TestClient
    from myagentflow.agents.checkpointer import reset_checkpointer
    from myagentflow.persistence import db

    db.reset_db()
    reset_checkpointer()

    model = StreamingE2EModel()
    monkeypatch.setattr("myagentflow.models.factory.create_chat_model", lambda: model)

    from app.gateway.main import create_app

    client = TestClient(create_app())
    first = client.post("/api/chat", json={"thread_id": "t-e2e", "text": "ping"})
    assert first.status_code == 200
    assert "event: done" in first.text
    assert _sse_text(first) == "回答1"

    second = client.post("/api/chat", json={"thread_id": "t-e2e", "text": "再来"})
    assert second.status_code == 200
    assert _sse_text(second) == "回答2"

    # 第二轮模型必须看到第一轮的用户消息与回答，证明 checkpointer 真带历史。
    assert any(getattr(m, "content", "") == "ping" for m in model.calls[1])
    assert any(getattr(m, "content", "") == "回答1" for m in model.calls[1])

    from myagentflow.persistence.chat_message_repositories import list_messages

    roles = [m["role"] for m in list_messages("t-e2e")]
    assert roles == ["user", "assistant", "user", "assistant"]
    db.reset_db()
    reset_checkpointer()
```

`my-agent-flow/backend/tests/chapters/test_ch02_01_checkpointer.py`

```python
"""一、文件说明
    02/01 检查点：单例、建表、空线程读取。

二、覆盖
    test_sqlite_setup_and_singleton()  两次取检查点返回同一对象，且 setup() 建出了 checkpoints 表。
    test_read_unknown_thread()         读不存在的线程返回 None，不抛异常。
    test_omit_transcript_on_put()      正常轮次写入前把 messages / ui_messages 清空。
    test_keep_messages_for_unresolved_tool_call()  工具没配对的轮次必须保留 messages。
    test_omit_switch_off()             开关关闭时原样写入，不剥对话。

三、运行
    uv run pytest tests/chapters/test_ch02_01_checkpointer.py -q
"""

from __future__ import annotations

import sqlite3


def test_sqlite_setup_and_singleton(tmp_path, monkeypatch):
    """两次取检查点返回同一对象，且 setup() 建出了 checkpoints 表。"""
    db = tmp_path / "cp.sqlite"
    monkeypatch.setenv("MYAF_CHECKPOINTER", "sqlite")
    monkeypatch.setenv("MYAF_CHECKPOINT_SQLITE_PATH", str(db))

    from myagentflow.agents.checkpointer import provider

    provider.reset_checkpointer()  # 清掉上一条用例留下的单例
    cp1 = provider.get_checkpointer()
    cp2 = provider.get_checkpointer()
    assert cp1 is cp2  # 单例

    tables = {
        row[0]
        for row in sqlite3.connect(db).execute(
            "select name from sqlite_master where type='table'"
        )
    }
    assert "checkpoints" in tables  # setup() 真的跑过

    provider.reset_checkpointer()

def test_read_unknown_thread(tmp_path, monkeypatch):
    """读不存在的线程返回 None，不抛异常。"""
    monkeypatch.setenv("MYAF_CHECKPOINTER", "sqlite")
    monkeypatch.setenv("MYAF_CHECKPOINT_SQLITE_PATH", str(tmp_path / "x.sqlite"))

    from myagentflow.agents.checkpointer import provider
    from myagentflow.agents.checkpointer.thread_state_reader import read_thread_state

    provider.reset_checkpointer()
    assert read_thread_state(provider.get_checkpointer(), "nope") is None
    provider.reset_checkpointer()

class _RecordingSaver:
    """记录 put 收到什么的假 saver：只验证「写之前被改成了什么」。"""

    def __init__(self) -> None:
        """初始化记录字段；不连接真实 saver。"""
        self.checkpoint = None

    def put(self, config, checkpoint, metadata, new_versions):
        """同步写入：只记下最终 checkpoint，供断言剥离结果。"""
        self.checkpoint = checkpoint

    async def aput(self, config, checkpoint, metadata, new_versions):
        """异步写入：与 put 相同，只记最终 checkpoint。"""
        self.checkpoint = checkpoint

def test_omit_transcript_on_put(monkeypatch):
    """正常轮次（工具都配对）写入前把两个对话通道清空，其他通道保留。"""
    monkeypatch.delenv("MYAF_CHECKPOINT_OMIT_TRANSCRIPT", raising=False)
    from langchain_core.messages import AIMessage, HumanMessage
    from myagentflow.agents.checkpointer.omit_transcript import (
        OmitTranscriptCheckpointer,
    )

    inner = _RecordingSaver()
    cp = OmitTranscriptCheckpointer(inner)
    cp.put(
        {"configurable": {"thread_id": "t1"}},
        {
            "channel_values": {
                "messages": [HumanMessage(content="hi"), AIMessage(content="ok")],
                "ui_messages": [{"type": "human"}],
                "plan": {"steps": 1},
            }
        },
        {},
        {},
    )
    assert inner.checkpoint["channel_values"]["messages"] == []
    assert inner.checkpoint["channel_values"]["ui_messages"] == []
    assert inner.checkpoint["channel_values"]["plan"] == {
        "steps": 1
    }  # 非对话通道不许动

def test_keep_messages_for_unresolved_tool_call(monkeypatch):
    """AI 带 tool_call、还没有对应 ToolMessage 时，messages 必须原样保留。"""
    monkeypatch.delenv("MYAF_CHECKPOINT_OMIT_TRANSCRIPT", raising=False)
    from langchain_core.messages import AIMessage
    from myagentflow.agents.checkpointer.omit_transcript import (
        OmitTranscriptCheckpointer,
    )

    messages = [
        AIMessage(
            content="",
            tool_calls=[{"name": "echo", "args": {"text": "x"}, "id": "call-1"}],
        )
    ]
    inner = _RecordingSaver()
    cp = OmitTranscriptCheckpointer(inner)
    cp.put(
        {"configurable": {"thread_id": "t1"}},
        {"channel_values": {"messages": messages}},
        {},
        {},
    )
    assert inner.checkpoint["channel_values"]["messages"] == messages

def test_omit_switch_off(monkeypatch):
    """开关设 0 时，put 收到的 checkpoint 保持原样。"""
    monkeypatch.setenv("MYAF_CHECKPOINT_OMIT_TRANSCRIPT", "0")
    from langchain_core.messages import HumanMessage
    from myagentflow.agents.checkpointer.omit_transcript import (
        OmitTranscriptCheckpointer,
    )

    messages = [HumanMessage(content="hi")]
    inner = _RecordingSaver()
    cp = OmitTranscriptCheckpointer(inner)
    cp.put(
        {"configurable": {"thread_id": "t1"}},
        {"channel_values": {"messages": messages}},
        {},
        {},
    )
    assert inner.checkpoint["channel_values"]["messages"] == messages

def test_provider_does_not_strip_by_default(monkeypatch):
    """默认不包剥对话：聊天历史仍由 checkpointer 提供。"""
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    monkeypatch.delenv("MYAF_CHECKPOINT_OMIT_TRANSCRIPT", raising=False)

    from myagentflow.agents.checkpointer import provider
    from myagentflow.agents.checkpointer.omit_transcript import (
        OmitTranscriptCheckpointer,
    )

    provider.reset_checkpointer()
    cp = provider.get_checkpointer()
    assert not isinstance(cp, OmitTranscriptCheckpointer)
    provider.reset_checkpointer()

def test_omit_wrapper_accepted_by_langgraph(monkeypatch):
    """显式开启剥对话时，包装也必须能通过 LangGraph 的 saver 校验。"""
    monkeypatch.setenv("MYAF_CHECKPOINTER", "memory")
    monkeypatch.setenv("MYAF_CHECKPOINT_OMIT_TRANSCRIPT", "1")

    from myagentflow.agents.checkpointer import provider
    from myagentflow.agents.lead_agent.graph import build_graph

    provider.reset_checkpointer()
    cp = provider.get_checkpointer()
    graph = build_graph(object(), cp)  # 只编译，不调用模型
    assert graph.checkpointer is cp
    provider.reset_checkpointer()
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/test_omit_transcript_minimal.py tests/chapters/test_ch04_02_sqlite_http.py tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch02_01_checkpointer.py -q
```

### 4.1 验收

执行目录：`my-agent-flow` 项目根目录

按§3.2运行同一正文命令。

预期：`5 passed`。失败时先查：`provider.reset_checkpointer()` 是否调用、`MYAF_CHECKPOINTER` 与路径是否成对设置、`setup()` 是否真的执行。

### 4.2 空目录验收命令

空目录仍沿用03篇阶段基线初始化的工程；按§3.2命令运行，不在 backend 子目录重复拼接 backend 路径。

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

1. **跨进程恢复**：同一 sqlite 文件被两个 worker 打开时的锁竞争与版本冲突。
2. **断点续跑**：`interrupt` 后从检查点 resume；现在审批走异常，没有挂起点。
3. **清理策略**：按 thread 保留最近 N 个检查点，旧版本删除。
4. **检查点与消息表对账**：启动时抽样比对，发现「图有表无」要能修。
5. **迁移**：memory → sqlite 的导入工具。
6. **剥对话默认化**：回读接完后把默认切成「剥」，并做兼容开关。

每项都要有独立测试；当前只完成同进程恢复。

### 5.1 本章不做什么

- 不做跨进程/多 worker 恢复验证。
- 不做 `interrupt` 挂起与 resume。
- 不做检查点清理与迁移。
- 不做消息表与检查点自动对账。

### 5.2 下一章依赖

04.3 的 run 生命周期不存检查点，它只记「这次执行到哪」；两者不能混为一份状态。

## 审计补充：恢复前的工具回执配对 {#audit-receipt-pairs}

恢复 checkpoint 可能停在请求与工具结果之间。上游 `dangling_tool_call_middleware.sanitize_tool_call_pairs(messages)` 在模型调用前修复不完整历史；这不等于 checkpoint 持久化本身。仿写 `graph.py::call_tools` 正常返回带原 ID 的 ToolMessage，但没有恢复前 sanitize。输入是恢复后的消息列表，输出是修正后的列表或 None；缺失或错位回执是处理边界。本轮核对路径和符号，未运行恢复测试。详见[覆盖矩阵 01.5/04.2](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。

跨章阅读：[ 01.5 历史工具回执配对 ](../../01-最小可运行 Agent/05-工具调用循环/README.md#audit-receipt-pairs)。
