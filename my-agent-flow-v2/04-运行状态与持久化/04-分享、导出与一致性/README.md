# 第 04.4 章　分享、导出与一致性

[章节目录](../README.md#章节) · [agent_learning · 分享读模型与撤销](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/04_data_protection.md)

**知识点**　分享记录承载访问范围与生效状态。消息从原会话读还是从分享快照读，决定导出日后变化的语义。

**动手观察**　走一次创建、读取、撤销、再读取的测试序列。记录两次读取的状态码，说明撤销检查发生在何处。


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

## 2. 最小调用链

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

### 2.1 创建

my-agent-flow/backend/packages/harness/myagentflow/collab/shares.py
```python
token = secrets.token_urlsafe(24)
self._conn.execute(
    "INSERT INTO shares (token_hash, thread_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
    (_hash(token), thread_id, time.time(), time.time() + ttl_seconds),
)
```

用 `secrets` 不用 `random`：分享 token 等价于「读这段对话的凭证」，必须密码学随机。

### 本章实现：04-分享、导出与一致性 {#implementation}

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/collab/shares.py` 创建或修改 `resolve`，将紧接着的代码写入该模块；从仓库根目录运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_ch02_04_shares.py tests/chapters/test_ch04_04_shares_api.py -q`，确认撤销后旧 token 立即变成 revoked。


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

### 2.2 解析顺序

my-agent-flow/backend/packages/harness/myagentflow/collab/shares.py
```python
if row is None: return ShareResult("missing")
if revoked_at is not None: return ShareResult("revoked")
if expires_at is not None and (now or time.time()) > expires_at: return ShareResult("expired")
return ShareResult("ok", thread_id)
```

先 revoked 后 expired：已撤销的链接不该因为「还没过期」而看起来可用。

### 2.3 失败点

- 库文件可写：哈希也挡不住「删掉记录」——分享库要跟应用库分开权限。
- `ttl_seconds=None`：直接 `time.time() + None` 抛 TypeError；调用方必须给数。
- 同一 thread 可有多个 token。可以单个吊销，也可以按会话批量吊销。

## 3. 代码创建

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `collab/shares.py` | token 存储与状态 | `ShareStore`、`ShareResult`、`_hash` |
| 2 | `tests/chapters/test_ch02_04_shares.py` | 四种状态 | 3 个用例 |

### 3.1 为什么先做存储层

分享的「一致性」问题比 UI 更难：token 指向的 thread 可能在分享后被继续追加消息。先把 token 生命周期写死，再决定「分享时是否冻结快照」。

### 3.2 取舍：实时视图 vs 冻结快照

- 实时：分享链接永远看到最新对话，简单；但被分享者能看到后来所有内容。
- 冻结：创建时复制一份消息，分享内容稳定；存储翻倍，且「后续更正」看不到。

新建 HTTP 分享采用冻结快照；没有快照的旧记录读取实时消息。

### 3.3 上游对照

对照原仓的分享路由与仓储，分别读写入、读取和失效判定。仿写的路由、冻结策略和导出格式由下方测试验证。

## 4. 测试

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

## 5. 完整化

`POST /api/shares` 从消息表读取已有消息并冻结快照。有效 token 可通过 `GET /api/shares/{token}` 查看快照，也可经 `/export?format=markdown` 或 `/export?format=json` 导出。按 token 或 thread 有独立的吊销入口。

普通读取返回快照消息，脱敏在导出路径应用。检查分享可见性时分别测试查看与导出；访客口令、身份授权和过期清理留作产品级验收。

## 6. 边界与验收

运行 §4 的两组测试。期望旧 token 生命周期、快照隔离、导出脱敏及两种吊销全部通过。用合成敏感字段分别比较原始快照和导出，追加消息后核对新建链接的快照仍停在创建时。

### 下一章依赖

第 05 篇的长期记忆与产物可以成为分享内容的一部分；分享脱敏必须先覆盖「记忆里的用户偏好」这类个人信息。
