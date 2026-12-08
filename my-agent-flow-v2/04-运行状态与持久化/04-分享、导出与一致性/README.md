# 第 04.4 章　分享、导出与一致性

[章节目录](../README.md#章节) · [agent_learning · 分享读模型与撤销](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/04_data_protection.md)

**知识点**　分享记录承载访问范围与生效状态。消息从原会话读还是从分享快照读，决定导出日后变化的语义。

**动手观察**　走一次创建、读取、撤销、再读取的测试序列。记录两次读取的状态码，说明撤销检查发生在何处。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 04.4 章建好 `backend/packages/harness/myagentflow/tools/builtins/shell.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：创建 token 能解析到 `t1`；乱码 token 为 `missing`；revoke 后变 `revoked`；ttl 到期变 `expired`。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── collab/
    │               └── shares.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            ├── test_ch02_04_shares.py    ← 本章测试
            └── test_ch04_04_shares_api.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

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

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`g:routers/share.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/share.py) → [`h:persistence/chat_share_repositories.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/chat_share_repositories.py)

先修知识与实验：[agent_learning · 分享读模型与撤销](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/04_data_protection.md) · [篇级代码](../../04-%E8%BF%90%E8%A1%8C%E7%8A%B6%E6%80%81%E4%B8%8E%E6%8C%81%E4%B9%85%E5%8C%96/README.md#章节)

**与 EvoFlow 的差异**：

对照原仓的分享路由与仓储，分别读写入、读取和失效判定。仿写的路由、冻结策略和导出格式由下方测试验证。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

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

### 3.1 创建

my-agent-flow/backend/packages/harness/myagentflow/collab/shares.py
```python
token = secrets.token_urlsafe(24)
self._conn.execute(
    "INSERT INTO shares (token_hash, thread_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
    (_hash(token), thread_id, time.time(), time.time() + ttl_seconds),
)
```

用 `secrets` 不用 `random`：分享 token 等价于「读这段对话的凭证」，必须密码学随机。

### 3.2 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/collab/shares.py` 创建或修改 `resolve`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch02_04_shares.py tests/chapters/test_ch04_04_shares_api.py -q`，确认撤销后旧 token 立即变成 revoked。

my-agent-flow/backend/packages/harness/myagentflow/collab/shares.py

```python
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
```

### 3.3 解析顺序

my-agent-flow/backend/packages/harness/myagentflow/collab/shares.py
```python
if row is None: return ShareResult("missing")
if revoked_at is not None: return ShareResult("revoked")
if expires_at is not None and (now or time.time()) > expires_at: return ShareResult("expired")
return ShareResult("ok", thread_id)
```

先 revoked 后 expired：已撤销的链接不该因为「还没过期」而看起来可用。

### 3.4 失败点

- 库文件可写：哈希也挡不住「删掉记录」——分享库要跟应用库分开权限。
- `ttl_seconds=None`：直接 `time.time() + None` 抛 TypeError；调用方必须给数。
- 同一 thread 可有多个 token。可以单个吊销，也可以按会话批量吊销。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `collab/shares.py` | token 存储与状态 | `ShareStore`、`ShareResult`、`_hash` |
| 2 | `tests/chapters/test_ch02_04_shares.py` | 四种状态 | 3 个用例 |

### 3.5 为什么先做存储层

分享的「一致性」问题比 UI 更难：token 指向的 thread 可能在分享后被继续追加消息。先把 token 生命周期写死，再决定「分享时是否冻结快照」。

### 3.6 取舍：实时视图 vs 冻结快照

- 实时：分享链接永远看到最新对话，简单；但被分享者能看到后来所有内容。
- 冻结：创建时复制一份消息，分享内容稳定；存储翻倍，且「后续更正」看不到。

新建 HTTP 分享采用冻结快照；没有快照的旧记录读取实时消息。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_share_ok_and_missing` | 有效 token → ok + thread；乱码 → missing |
| 撤销 | `test_share_revoked` | revoke 后立即 revoked |
| 过期 | `test_share_expired` | ttl 到期 → expired，无需撤销 |

### 4.2 运行

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch02_04_shares.py tests/chapters/test_ch04_04_shares_api.py -q
```

token 与 HTTP 用例共 6 项。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch02_04_shares.py`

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

`backend/tests/chapters/test_ch04_04_shares_api.py`

```python
"""04.4：分享 HTTP 路由、快照隔离、导出脱敏与批量吊销。"""

from __future__ import annotations

def _prepare(monkeypatch, tmp_path):
    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "chat.sqlite"))

    from myagentflow.persistence import db

    from app.gateway.routers.shares import reset_share_store

    db.reset_db()
    reset_share_store()

def _seed(thread_id: str, rows: list[tuple[str, str]]) -> None:
    from myagentflow.persistence.chat_message_repositories import append_message
    from myagentflow.persistence.session_repositories import upsert_session_row

    upsert_session_row(thread_id, title="分享测试")
    for role, content in rows:
        append_message(thread_id, role, content)

def test_share_snapshot_isolated_from_later_messages(monkeypatch, tmp_path):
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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch02_04_shares.py backend/tests/chapters/test_ch04_04_shares_api.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

`POST /api/shares` 从消息表读取已有消息并冻结快照。有效 token 可通过 `GET /api/shares/{token}` 查看快照，也可经 `/export?format=markdown` 或 `/export?format=json` 导出。按 token 或 thread 有独立的吊销入口。

普通读取返回快照消息，脱敏在导出路径应用。检查分享可见性时分别测试查看与导出；访客口令、身份授权和过期清理留作产品级验收。

运行 §4 的两组测试。期望旧 token 生命周期、快照隔离、导出脱敏及两种吊销全部通过。用合成敏感字段分别比较原始快照和导出，追加消息后核对新建链接的快照仍停在创建时。

### 6.1 下一章依赖

第 05 篇的长期记忆与产物可以成为分享内容的一部分；分享脱敏必须先覆盖「记忆里的用户偏好」这类个人信息。
