# 第 04.4 章　分享、导出与一致性

[章节目录](../README.md#章节) · [agent_learning · 分享读模型与撤销](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/04_data_protection.md)

**知识点**　分享记录承载访问范围与生效状态。消息从原会话读还是从分享快照读，决定导出日后变化的语义。

**动手观察**　走一次创建、读取、撤销、再读取的测试序列。记录两次读取的状态码，说明撤销检查发生在何处。

## 0. 前置与目录结构

**前置**：沿用04.1消息仓储与03.5应用入口；本章创建分享快照、访问检查和撤销接口。

**本章结束后你能**：创建 token 能解析到 `t1`；乱码 token 为 `missing`；revoke 后变 `revoked`；ttl 到期变 `expired`。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/collab/` 中的 `shares.py`、`export.py`。
- `app/gateway/routers/` 中的 `shares.py`。
- `app/gateway/` 中的 `main.py`。
- `packages/harness/myagentflow/config/` 中的 `paths.py`。
- `tests/chapters/` 中的 `test_ch02_04_shares.py`、`test_ch04_04_shares_api.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

### 功能

分享需要明确访问凭据、失效时间和读到哪一刻的消息。先理解 token 生命周期。

1. **创建**：`create(thread_id, ttl)` → 24 字节 URL-safe token，明文**只返回一次**。
2. **存储**：库里只存 `sha256(token)`；泄露库文件也拿不到可用 token。
3. **解析**：`resolve(token)` → `ok / missing / revoked / expired` + `thread_id`。
4. **吊销**：`revoke(token)` 置 `revoked_at`，旧 token 立即失效。

HTTP 创建入口冻结消息，查看接口读该快照，导出提供 Markdown 与 JSON。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 明文只出现一次 | `create` 返回值就是唯一一次明文 | 库里按哈希查 |
| 存哈希不存明文 | `_hash` = SHA-256 | 数据库列名 `token_hash` |
| 失效先于内容 | `resolve` 先判 revoked/expired | `status` 四值 |
| 撤销立即生效 | `revoked_at` 写入后下次 resolve 即 revoked | `test_share_revoked` |
| 过期不依赖撤销 | `expires_at > now` 判断 | `test_share_expired` |
| 不存在要区分 | `missing` 不等于 `revoked` | 排查「链接错」与「已撤销」不同 |

**最小验收**：创建 token 能解析到 `t1`；乱码 token 为 `missing`；revoke 后变 `revoked`；ttl 到期变 `expired`。

### 原理与调用逻辑：分享链接是一种访问能力

ShareStore把链接凭证映射到可分享内容和有效状态，导出层再做脱敏与格式转换。实时分享读取最新内容，快照分享固定创建时内容，两种一致性承诺不同。撤销应作用到所有受保护读取路径。

**带着问题实现：** 创建后读取、撤销后再读、导出再读分别验证。撤销链接不能收回别人此前下载的文件；脱敏规则也不能证明所有敏感内容都已移除，需明确字段范围与人工复核要求。

跨章节原理见[《事务检查点与恢复边界》](../../知识进阶/04-事务检查点与恢复边界.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[create thread_id ttl] --> B[secrets.token_urlsafe 24]
    B --> C[sha256 token]
    C --> D[(shares: token_hash, thread_id, expires_at)]
    B --> E[返回明文 token]
    E --> F[resolve token]
    F --> G[sha256 查行]
    G --> H{行存在?}
    H -- 否 --> I[missing]
    H -- 是 --> J{revoked_at?}
    J -- 有 --> K[revoked]
    J -- 无 --> L{过期?}
    L -- 是 --> M[expired]
    L -- 否 --> N[ok + thread_id]
```

### 2.1 先确定分享内容

创建时复制当前消息并保存 token 摘要；之后追加的消息只出现在原会话。读取时先检查撤销与过期，再返回该 token 的快照。导出同时提供 Markdown 与 JSON，两种格式都经过脱敏。撤销保留记录，方便区分无效链接与已撤销链接。

### 2.4 失败点

- 库文件可写：哈希也挡不住「删掉记录」——分享库要跟应用库分开权限。
- `ttl_seconds=None`：直接 `time.time() + None` 抛 TypeError；调用方必须给数。
- 同一 thread 可有多个 token。可以单个吊销，也可以按会话批量吊销。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `collab/shares.py` | token 存储与状态 | `ShareStore`、`ShareResult`、`_hash` |
| 2 | `backend/tests/chapters/test_ch02_04_shares.py` | 四种状态 | 3 个用例 |

### 2.5 为什么先做存储层

分享的「一致性」问题比 UI 更难：token 指向的 thread 可能在分享后被继续追加消息。先把 token 生命周期写死，再决定「分享时是否冻结快照」。

### 2.6 取舍：实时视图 vs 冻结快照

- 实时：分享链接永远看到最新对话，简单；但被分享者能看到后来所有内容。
- 冻结：创建时复制一份消息，分享内容稳定；存储翻倍，且「后续更正」看不到。

新建 HTTP 分享采用冻结快照；没有快照的旧记录读取实时消息。

### 按顺序保存本章文件

依次保存存储、序列化、HTTP 路由和应用工厂。导出从消息表读取，分享从创建时的快照读取；两个入口分别有 HTTP 断言。

`my-agent-flow/backend/packages/harness/myagentflow/collab/shares.py`

```python
"""分享链接：创建、解析、撤销。"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# 分享表只存 token 的哈希，不存明文：库泄露也拿不到可用链接（明文下发仅一次）。
_SCHEMA = """
CREATE TABLE IF NOT EXISTS shares (
    token_hash TEXT PRIMARY KEY,
    thread_id  TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL,
    revoked_at REAL,
    snapshot_json TEXT
);
"""


@dataclass(frozen=True)
class ShareResult:
    """分享 token 的解析结果：状态与对应线程。"""
    status: str          # ok | expired | revoked | missing
    thread_id: str | None = None


def _hash(token: str) -> str:
    """对分享 token 做 SHA-256；库里只存哈希，不存明文。"""
    return hashlib.sha256(token.encode()).hexdigest()


class ShareStore:
    """分享记录的 SQLite 存储：创建、解析、吊销。"""
    def __init__(self, db_path: str | Path):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.executescript(_SCHEMA)
        # 兼容旧库：新增列不能靠 CREATE TABLE IF NOT EXISTS 补上。
        columns = {row[1] for row in self._conn.execute("PRAGMA table_info(shares)")}
        if "snapshot_json" not in columns:
            self._conn.execute("ALTER TABLE shares ADD COLUMN snapshot_json TEXT")
            self._conn.commit()

    def create(
        self,
        thread_id: str,
        ttl_seconds: int = 7 * 86400,
        *,
        snapshot: list[dict[str, Any]] | None = None,
    ) -> str:
        token = secrets.token_urlsafe(24)
        payload = json.dumps(snapshot, ensure_ascii=False) if snapshot is not None else None
        self._conn.execute(
            "INSERT INTO shares (token_hash, thread_id, created_at, expires_at, snapshot_json)"
            " VALUES (?, ?, ?, ?, ?)",
            (_hash(token), thread_id, time.time(), time.time() + ttl_seconds, payload),
        )
        self._conn.commit()
        return token          # 明文只在这里出现一次

    def snapshot(self, token: str) -> list[dict[str, Any]] | None:
        """创建分享时冻结的消息；没有快照返回 None，由调用方决定是否读实时表。"""
        row = self._conn.execute(
            "SELECT snapshot_json FROM shares WHERE token_hash = ?",
            (_hash(token),),
        ).fetchone()
        if row is None or row[0] is None:
            return None
        try:
            data = json.loads(row[0])
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, list) else None

    def resolve(self, token: str, now: float | None = None) -> ShareResult:
        row = self._conn.execute(
            "SELECT thread_id, expires_at, revoked_at FROM shares WHERE token_hash = ?",
            (_hash(token),),
        ).fetchone()
        if row is None:
            return ShareResult("missing")
        thread_id, expires_at, revoked_at = row
        if revoked_at is not None:
            return ShareResult("revoked")
        if expires_at is not None and (now or time.time()) > expires_at:
            return ShareResult("expired")
        return ShareResult("ok", thread_id)

    def revoke(self, token: str) -> int:
        """吊销单个 token；返回受影响行数，0 表示 token 不存在或早已吊销。"""
        cur = self._conn.execute(
            "UPDATE shares SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL",
            (time.time(), _hash(token)),
        )
        self._conn.commit()
        return int(cur.rowcount or 0)

    def revoke_thread(self, thread_id: str) -> int:
        """按会话批量吊销：分享泄露时不必逐个找 token。"""
        cur = self._conn.execute(
            "UPDATE shares SET revoked_at = ? WHERE thread_id = ? AND revoked_at IS NULL",
            (time.time(), thread_id),
        )
        self._conn.commit()
        return int(cur.rowcount or 0)
```

`my-agent-flow/backend/packages/harness/myagentflow/collab/export.py`

```python
"""分享视图的导出与脱敏：分享是给外部看的，不能把密钥和本机路径带出去。"""
from __future__ import annotations

import json
import re
from typing import Any

# 只处理高置信度模式：宁可漏掉一个奇怪格式，也不要把正常正文改成乱码。
_SECRET_PATTERNS = (
    (re.compile(r"sk-[A-Za-z0-9_\-]{8,}"), "sk-***"),
    (
        re.compile(r"(?i)\b(api[_-]?key|access[_-]?token|token|password|secret|authorization)\b(\s*[=:]\s*)\S+"),
        r"\1\2***",
    ),
)
_HOME_PATTERNS = (
    re.compile(r"/Users/[^/\s\"']+"),
    re.compile(r"/home/[^/\s\"']+"),
)


def redact_text(text: str) -> str:
    """密钥与本机用户目录打码；返回新字符串，不修改入参。"""
    out = str(text or "")
    for pattern, replacement in _SECRET_PATTERNS:
        out = pattern.sub(replacement, out)
    for pattern in _HOME_PATTERNS:
        out = pattern.sub("~", out)
    return out


def redact_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """逐条脱敏，保留 seq/role 等结构字段。"""
    cleaned: list[dict[str, Any]] = []
    for row in messages:
        item = dict(row)
        item["content"] = redact_text(str(item.get("content") or ""))
        cleaned.append(item)
    return cleaned


def render_markdown(thread_id: str, messages: list[dict[str, Any]]) -> str:
    """Markdown 导出：角色加粗，正文逐段；适合直接发给别人看。"""
    lines = [f"# 会话 {thread_id}", ""]
    for row in redact_messages(messages):
        role = str(row.get("role") or "unknown")
        lines.append(f"**{role}**")
        lines.append("")
        lines.append(str(row.get("content") or ""))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_json(thread_id: str, messages: list[dict[str, Any]]) -> str:
    """JSON 导出：保留 seq，便于程序再处理。"""
    payload = {"thread_id": thread_id, "messages": redact_messages(messages)}
    return json.dumps(payload, ensure_ascii=False, indent=2)
```

`my-agent-flow/backend/app/gateway/routers/shares.py`

```python
"""分享接口：创建只读链接、查看快照、导出、吊销。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel

router = APIRouter()

_store = None


def get_share_store():
    """进程内单例；路径跟其它运行数据一样放 $MYAF_DATA_DIR。"""
    global _store
    if _store is None:
        from myagentflow.collab.shares import ShareStore
        from myagentflow.config.paths import Paths
        base = Paths().base_dir
        _store = ShareStore(base / "shares.sqlite")
    return _store


def reset_share_store() -> None:
    """测试用：换数据目录后必须丢掉旧连接。"""
    global _store
    _store = None


class ShareIn(BaseModel):
    thread_id: str
    ttl_seconds: int = 7 * 86400


def _load_messages(thread_id: str) -> list[dict]:
    from myagentflow.persistence.chat_message_repositories import list_messages

    return list_messages(thread_id)


def _resolve_or_raise(token: str):
    result = get_share_store().resolve(token)
    if result.status == "missing":
        raise HTTPException(status_code=404, detail="分享不存在")
    if result.status in {"revoked", "expired"}:
        raise HTTPException(status_code=410, detail=f"分享已{result.status}")
    return result


@router.post("/shares")
def create_share(body: ShareIn) -> dict:
    from myagentflow.persistence.chat_message_repositories import count_messages

    if count_messages(body.thread_id) == 0:
        raise HTTPException(status_code=404, detail=f"session {body.thread_id} 没有消息")
    snapshot = _load_messages(body.thread_id)
    token = get_share_store().create(
        body.thread_id,
        ttl_seconds=body.ttl_seconds,
        snapshot=snapshot,
    )
    return {"token": token, "thread_id": body.thread_id, "count": len(snapshot)}


@router.delete("/shares/thread/{thread_id}")
def revoke_thread_shares(thread_id: str) -> dict:
    revoked = get_share_store().revoke_thread(thread_id)
    return {"thread_id": thread_id, "revoked": revoked}


@router.get("/shares/{token}")
def read_share(token: str) -> dict:
    result = _resolve_or_raise(token)
    snapshot = get_share_store().snapshot(token)
    frozen = snapshot is not None
    messages = snapshot if frozen else _load_messages(result.thread_id or "")
    return {
        "thread_id": result.thread_id,
        "messages": messages,
        "count": len(messages),
        "snapshot": frozen,
    }


@router.get("/shares/{token}/export")
def export_share(
    token: str,
    format: str = Query(default="markdown", pattern="^(markdown|json)$"),
) -> Response:
    from myagentflow.collab.export import render_json, render_markdown

    result = _resolve_or_raise(token)
    snapshot = get_share_store().snapshot(token)
    messages = snapshot if snapshot is not None else _load_messages(result.thread_id or "")
    if format == "json":
        return Response(
            content=render_json(result.thread_id or "", messages),
            media_type="application/json",
        )
    return Response(
        content=render_markdown(result.thread_id or "", messages),
        media_type="text/markdown; charset=utf-8",
    )


@router.delete("/shares/{token}")
def revoke_share(token: str) -> dict:
    revoked = get_share_store().revoke(token)
    if revoked == 0:
        raise HTTPException(status_code=404, detail="分享不存在或已吊销")
    return {"token": token, "revoked": True}
```

`my-agent-flow/backend/app/gateway/main.py`

```python
"""课程 Gateway，集中装配已学路由。"""
from fastapi import FastAPI

from app.gateway.routers.approvals import router as approvals_router
from app.gateway.routers.chat import router as chat_router
from app.gateway.routers.cua import router as cua_router
from app.gateway.routers.sessions import router as sessions_router
from app.gateway.routers.shares import router as shares_router


def create_app() -> FastAPI:
    app = FastAPI(title="my-agent-flow")
    app.get("/health")(lambda: {"ok": True})
    app.include_router(cua_router, prefix="/api")
    app.include_router(approvals_router, prefix="/api")
    app.include_router(chat_router, prefix="/api")
    app.include_router(sessions_router, prefix="/api")
    app.include_router(shares_router, prefix="/api")
    return app


app = create_app()
```

### 按顺序保存本章文件

分享、知识库和记忆文件共用同一数据根目录。Paths 支持为每次实验显式设置 MYAF_DATA_DIR。

`my-agent-flow/backend/packages/harness/myagentflow/config/paths.py`

```python
"""数据目录解析：记忆、线程、Agent 文件都从这里取路径。"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path

_SAFE_THREAD_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


class Paths:
    """所有数据路径的根；base_dir 默认 $MYAF_DATA_DIR 或 ~/.myagentflow。"""

    def __init__(self, base_dir: str | Path | None = None) -> None:
        self._base_dir = Path(
            base_dir
            or os.environ.get("MYAF_DATA_DIR")
            or (Path.home() / ".myagentflow")
        )

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    @property
    def memory_file(self) -> Path:
        """全局记忆文件：{base_dir}/memory.json。"""
        return self.base_dir / "memory.json"

    @property
    def agents_dir(self) -> Path:
        return self.base_dir / "agents"

    def agent_dir(self, name: str) -> Path:
        """单个 Agent 目录：{base_dir}/agents/{name}/（名字统一小写）。"""
        return self.agents_dir / name.lower()

    def agent_memory_file(self, name: str) -> Path:
        """Agent 记忆文件：{base_dir}/agents/{name}/memory.json。"""
        return self.agent_dir(name) / "memory.json"

    def thread_dir(self, thread_id: str) -> Path:
        """线程目录：{base_dir}/threads/{thread_id}/；id 做安全校验。"""
        tid = str(thread_id or "").strip()
        if not _SAFE_THREAD_ID_RE.match(tid):
            raise ValueError(f"Invalid thread_id {thread_id!r}")
        return self.base_dir / "threads" / tid


_paths_lock = threading.Lock()
_paths_instance: Paths | None = None


def get_paths() -> Paths:
    """进程内单例，避免每轮重复解析。"""
    global _paths_instance
    with _paths_lock:
        if _paths_instance is None:
            _paths_instance = Paths()
        return _paths_instance


def reset_paths_cache() -> None:
    """测试换目录后清缓存。"""
    global _paths_instance
    with _paths_lock:
        _paths_instance = None
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_share_ok_and_missing` | 有效 token → ok + thread；乱码 → missing |
| 撤销 | `test_share_revoked` | revoke 后立即 revoked |
| 过期 | `test_share_expired` | ttl 到期 → expired，无需撤销 |

### 3.2 运行

在 `my-agent-flow/backend` 运行：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch02_04_shares.py -q
```

预期 `3 passed`；另运行 `uv run pytest tests/chapters/test_ch04_04_shares_api.py -q` 检查冻结快照、导出脱敏和两种撤销入口。

### 3.3 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch02_04_shares.py`

```python
"""一、文件说明
    02/04 分享：ok / missing / revoked / expired 四种状态。

二、覆盖
    test_share_ok_and_missing()   有效 token 能解析到线程；乱码 token 是 missing。
    test_share_revoked()          撤销后旧 token 立即变成 revoked。
    test_share_expired()          ttl 到期后变成 expired，且不依赖撤销。

三、运行
    uv run pytest tests/chapters/test_ch02_04_shares.py -q
"""

from __future__ import annotations


def test_share_ok_and_missing(tmp_path):
    """有效 token 解析到线程；乱码 token 归为 missing，不抛异常。"""
    """有效 token 能解析到线程；乱码 token 是 missing。"""
    from myagentflow.collab.shares import ShareStore

    store = ShareStore(tmp_path / "s.sqlite")
    token = store.create("t1", ttl_seconds=60)
    result = store.resolve(token)
    assert result.status == "ok"
    assert result.thread_id == "t1"
    assert store.resolve("bogus").status == "missing"

def test_share_revoked(tmp_path):
    """撤销后旧 token 立即变成 revoked。"""
    from myagentflow.collab.shares import ShareStore

    store = ShareStore(tmp_path / "s.sqlite")
    token = store.create("t1", ttl_seconds=60)
    store.revoke(token)
    assert store.resolve(token).status == "revoked"

def test_share_expired(tmp_path):
    """ttl 到期后变成 expired：时间戳比较，不靠定时任务。"""
    from myagentflow.collab.shares import ShareStore

    store = ShareStore(tmp_path / "s.sqlite")
    token = store.create("t1", ttl_seconds=50)
    expires_at = store._conn.execute(
        "SELECT expires_at FROM shares WHERE thread_id = ?", ("t1",)
    ).fetchone()[0]
    # 把「现在」推到过期之后一秒；没有撤销，状态必须自己走到 expired
    assert store.resolve(token, now=expires_at + 1).status == "expired"
```

`my-agent-flow/backend/tests/chapters/test_ch04_04_shares_api.py`

```python
"""04.4：分享 HTTP 路由、快照隔离、导出脱敏与批量吊销。"""

from __future__ import annotations


def _prepare(monkeypatch, tmp_path):
    """独立数据目录 + 独立分享库，并重置单例，保证用例之间互不影响。"""
    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))

    from myagentflow.persistence import db

    from app.gateway.routers.shares import reset_share_store

    db.reset_db()
    reset_share_store()

def _seed(thread_id: str, rows: list[tuple[str, str]]) -> None:
    """往消息表和会话表里塞几条历史，作为分享/导出的素材。"""
    from myagentflow.persistence.chat_message_repositories import append_message
    from myagentflow.persistence.session_repositories import upsert_session_row

    upsert_session_row(thread_id, title="分享测试")
    for role, content in rows:
        append_message(thread_id, role, content)

def test_share_snapshot_isolated_from_later_messages(monkeypatch, tmp_path):
    """分享是快照：创建后新增的消息不会进入已分享的视图（snapshot=true）。"""
    _prepare(monkeypatch, tmp_path)
    _seed("t-share", [("user", "第一问"), ("assistant", "第一答")])

    from fastapi.testclient import TestClient

    from app.gateway.main import create_app

    client = TestClient(create_app())
    created = client.post("/api/shares", json={"thread_id": "t-share"}).json()
    token = created["token"]
    assert created["count"] == 2

    from myagentflow.persistence.chat_message_repositories import append_message

    append_message("t-share", "user", "分享之后的新消息")

    view = client.get(f"/api/shares/{token}").json()
    assert view["snapshot"] is True
    assert [m["content"] for m in view["messages"]] == ["第一问", "第一答"]

    missing = client.get("/api/shares/not-a-token")
    assert missing.status_code == 404

    from myagentflow.persistence import db

    from app.gateway.routers.shares import reset_share_store

    db.reset_db()
    reset_share_store()

def test_export_redacts_secrets_and_home_paths(monkeypatch, tmp_path):
    """导出要脱敏：API key、家目录路径、密码都不能出现在 markdown/json 里。"""
    _prepare(monkeypatch, tmp_path)
    _seed(
        "t-redact",
        [
            ("user", "key 是 sk-abcdef123456，路径 /Users/alice/project"),
            ("assistant", "password= hunter2 已收到"),
        ],
    )

    from fastapi.testclient import TestClient

    from app.gateway.main import create_app

    client = TestClient(create_app())
    token = client.post("/api/shares", json={"thread_id": "t-redact"}).json()["token"]

    markdown = client.get(f"/api/shares/{token}/export", params={"format": "markdown"})
    assert markdown.status_code == 200
    assert "sk-abcdef123456" not in markdown.text
    assert "/Users/alice" not in markdown.text
    assert "hunter2" not in markdown.text

    as_json = client.get(f"/api/shares/{token}/export", params={"format": "json"}).json()
    assert as_json["thread_id"] == "t-redact"
    assert "sk-abcdef123456" not in as_json["messages"][0]["content"]

    from myagentflow.persistence import db

    from app.gateway.routers.shares import reset_share_store

    db.reset_db()
    reset_share_store()

def test_revoke_single_and_by_thread(monkeypatch, tmp_path):
    """撤销：单个 token 撤销后 410；按 thread 批量撤销返回条数。"""
    _prepare(monkeypatch, tmp_path)
    _seed("t-rev", [("user", "hi"), ("assistant", "hello")])

    from fastapi.testclient import TestClient

    from app.gateway.main import create_app

    client = TestClient(create_app())
    first = client.post("/api/shares", json={"thread_id": "t-rev"}).json()["token"]
    second = client.post("/api/shares", json={"thread_id": "t-rev"}).json()["token"]

    assert client.delete(f"/api/shares/{first}").json()["revoked"] is True
    assert client.get(f"/api/shares/{first}").status_code == 410

    bulk = client.delete("/api/shares/thread/t-rev").json()
    assert bulk["revoked"] == 1
    assert client.get(f"/api/shares/{second}").status_code == 410

    from myagentflow.persistence import db

    from app.gateway.routers.shares import reset_share_store

    db.reset_db()
    reset_share_store()
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch02_04_shares.py tests/chapters/test_ch04_04_shares_api.py -q
```

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

按§3.2的命令完成验收。

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

`POST /api/shares` 从消息表读取已有消息并冻结快照。有效 token 可通过 `GET /api/shares/{token}` 查看快照，也可经 `/export?format=markdown` 或 `/export?format=json` 导出。按 token 或 thread 有独立的吊销入口。

普通读取返回快照消息，脱敏在导出路径应用。检查分享可见性时分别测试查看与导出；访客口令、身份授权和过期清理留作产品级验收。

运行 §3 的两组测试。期望旧 token 生命周期、快照隔离、导出脱敏及两种吊销全部通过。用合成敏感字段分别比较原始快照和导出，追加消息后核对新建链接的快照仍停在创建时。

### 5.1 下一章依赖

第 05 篇的长期记忆与产物可以成为分享内容的一部分；分享脱敏必须先覆盖「记忆里的用户偏好」这类个人信息。
