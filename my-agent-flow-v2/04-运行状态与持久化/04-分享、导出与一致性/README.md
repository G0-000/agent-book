# 第 04.4 章　分享、导出与一致性

[章节目录](../README.md#章节) · [agent_learning · 分享读模型与撤销](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/04_data_protection.md)

**知识点**　分享记录承载访问范围与生效状态。消息从原会话读还是从分享快照读，决定导出日后变化的语义。

**动手观察**　走一次创建、读取、撤销、再读取的测试序列。记录两次读取的状态码，说明撤销检查发生在何处。

## 0. 前置与目录结构

**前置**：沿用04.1消息仓储与03.5应用入口；本章创建分享快照、访问检查和撤销接口。

**本章结束后你能**：创建 token 能解析到 `t1`；乱码 token 为 `missing`；revoke 后变 `revoked`；ttl 到期变 `expired`。

**本章目录结构**（相对练习根目录；“本章新建/修改”为本页步骤，“本章正文测试”为可保存测试，其余为前文依赖）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── collab/
    │               └── shares.py ← 本章新建/修改
    └── tests/
        └── chapters/
            ├── test_ch02_04_shares.py ← 本章正文测试
            └── test_ch04_04_shares_api.py ← 本章正文测试
```

> **复现状态**：ShareStore 的3项正文存储测试已在同一练习工程复现；HTTP快照、导出脱敏及应用挂载尚未闭环。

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

### 2.1 创建、解析与撤销

将前面的零散SQL片段合并为 `collab/shares.py` 的完整存储模块。明文 token 只在创建时返回，表内仅保留 SHA-256；`resolve` 按 missing、revoked、expired、ok 的顺序给出状态。

my-agent-flow/backend/packages/harness/myagentflow/collab/shares.py
```python
# 只把 token 的哈希存库、明文只返回一次：库泄露也拿不到可用链接。
# 24 字节 urlsafe ≈ 32 个字符，足够抗暴力枚举。
token = secrets.token_urlsafe(24)
self._conn.execute(
# expires_at 在建库时就写死：过期判断只比时间戳，不依赖任何定时任务
    "INSERT INTO shares (token_hash, thread_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
    (_hash(token), thread_id, time.time(), time.time() + ttl_seconds),
)
```

import hashlib
import secrets
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ShareResult:
    status: str
    thread_id: str | None = None


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class ShareStore:
    def __init__(self, path: str | Path) -> None:
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS shares (
                token_hash TEXT PRIMARY KEY,
                thread_id TEXT NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL,
                revoked_at REAL
            )
        """)
        self._conn.commit()

    def create(self, thread_id: str, ttl_seconds: int = 3600) -> str:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds 必须大于0")
        token = secrets.token_urlsafe(24)
        now = time.time()
        self._conn.execute(
            "INSERT INTO shares(token_hash, thread_id, created_at, expires_at, revoked_at) "
            "VALUES (?, ?, ?, ?, NULL)",
            (_hash(token), thread_id, now, now + ttl_seconds),
        )
        self._conn.commit()
        return token

    def resolve(self, token: str, now: float | None = None) -> ShareResult:
            """把 token 解析成分享状态：missing / revoked / expired / ok。
            now 参数只为测试注入「未来时间」，生产调用不传。
            """
        row = self._conn.execute(
            "SELECT thread_id, expires_at, revoked_at FROM shares WHERE token_hash = ?",
            (_hash(token),),
        ).fetchone()
        if row is None:
        # 查不到一律 missing：不区分「从没存在」和「拼错」，避免给枚举者反馈
            return ShareResult("missing")
        thread_id, expires_at, revoked_at = row
        if revoked_at is not None:
            return ShareResult("revoked")
        if expires_at is not None and (time.time() if now is None else now) > expires_at:
            return ShareResult("expired")
        return ShareResult("ok", thread_id)

    def revoke(self, token: str) -> bool:
        cur = self._conn.execute(
            "UPDATE shares SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL",
            (time.time(), _hash(token)),
        )
        self._conn.commit()
        return cur.rowcount == 1

    def revoke_thread(self, thread_id: str) -> int:
        cur = self._conn.execute(
            "UPDATE shares SET revoked_at = ? WHERE thread_id = ? AND revoked_at IS NULL",
            (time.time(), thread_id),
        )
        self._conn.commit()
        return cur.rowcount
```

撤销只更新状态，不删除记录；审计仍能区分「token错误」与「已撤销」。`revoke_thread` 用于按会话批量作废。

### 2.2 实现步骤

先保存本节完整 `ShareStore`，再运行§3.2的存储用例。快照、HTTP路由与导出脱敏仍需接入消息仓储和 `create_app()`；未完成这些步骤前，本章的最小状态测试不代表分享API已闭环。

### 2.3 解析顺序

my-agent-flow/backend/packages/harness/myagentflow/collab/shares.py
```python
# 四种状态的判定顺序：存在性 → 撤销 → 过期 → 正常，前一步不成立才看下一步
if row is None: return ShareResult("missing")
if revoked_at is not None: return ShareResult("revoked")
if expires_at is not None and (now or time.time()) > expires_at: return ShareResult("expired")
return ShareResult("ok", thread_id)
```

先 revoked 后 expired：已撤销的链接不该因为「还没过期」而看起来可用。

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

## 3. 内嵌测试

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_share_ok_and_missing` | 有效 token → ok + thread；乱码 → missing |
| 撤销 | `test_share_revoked` | revoke 后立即 revoked |
| 过期 | `test_share_expired` | ttl 到期 → expired，无需撤销 |

### 3.2 运行

在 `my-agent-flow` 项目根目录运行：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch02_04_shares.py -q
```

预期 `3 passed`；快照API、导出脱敏和路由挂载尚未完成，不能以这3项宣称本章闭环。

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
    uv run pytest backend/tests/chapters/test_ch02_04_shares.py -q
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
