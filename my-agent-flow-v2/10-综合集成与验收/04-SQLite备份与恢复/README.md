# 第 10.4 章　SQLite 备份与恢复

[学习卡 10.4](%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.4.md)

[本篇目录](../README.md#章节) · [上一章](../03-发布、回归与运维/README.md) · [知识进阶：数据迁移与回退](../../知识进阶/10-从教学闭环走向可维护系统.md#数据迁移与回退)

如果应用刚保存的会话在恢复后消失，操作者要回答两件事：最后一条能找回的提交是哪一条，多久可以重新提供服务？**RPO** 是业务能接受的数据损失窗口，**RTO** 是中断后恢复服务的目标用时。例如每小时成功备份一次，10:00 的副本在 10:45 故障时可能缺少 45 分钟数据；这只是演算。要验证 RTO，还要计入找包、校验、恢复、业务验收和切流。本练习只观察其中的本地恢复环节。

## 两份包都能恢复，该选哪一份？ {#message-cut}

用户在会话 A 问“何时出发”，助手答“十点出发”。两份备份都能打开，标题都叫“起航”。如果用户要找回这句回答，应该先查什么？

1. **包有效吗？** 恢复时核对清单、摘要、库结构和会话数。早一分钟生成的包也可能全部通过。
2. **要回到哪次提交？** 在目标备份前把指定会话和已提交的末条 `(seq, role, content)` 单独记下。序号限定位置，角色区分提问与回复，正文确认答了什么。
3. **恢复后真能读到吗？** 在新进程用只读连接按键读会话和末条消息，与包外记录比较。只查标题会把两份包都判成成功。

## 从产品会话追到磁盘

1. EvoFlow 的 `patch_session_context` 先检查访问权限，普通写路径调用 `upsert_session_row`，然后 `get_session_row_for_ui` 回读。无外部连接时仓储通过 `run_db_transaction` 执行写入；读路径查询 `evoflow_chat_sessions`。教学 04.1 用 `sessions` 表的键、标题和时间戳保留最小会话行为。[Gateway 入口](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/gateway/routers/chat_sessions.py#L2039) · [写仓储](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/session_repositories.py#L1038) · [读仓储](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/session_repositories.py#L1357)
2. 在 `get_db` 里跟到 `_open_shared_connection`。它配置连接、打开 WAL 并调用 `ensure_app_schema`。上游读取 `user_version`，按已有库状态应用基线、补表或补列。04.1 教学库只有本课所需的精简契约；直接用上游库做练习会走出该范围。[连接](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/db.py#L763) · [打开](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/db.py#L558) · [WAL](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/db.py#L303) · [上游建表与版本处理](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/schema.py#L2943)
3. 再看消息表。上游 [`append_message`](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/chat_message_repositories.py#L889) 接收 `session_key` 和可选的 `thread_id`，[`list_messages`](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/chat_message_repositories.py#L1146) 按 `session_key` 取最近的消息。[09.1 教学仓储](../../09-产品化与治理/01-Gateway%20与聊天%20API/01-会话表与消息顺序.md) 用 `sessions.session_key` 查标题，用 `chat_messages.thread_id` 查消息。本例约定两者都填 `"A"`，只比较这个线程内的序号。教学版 `list_messages("A", limit=1, conn=conn)` 按序号降序取一条，允许指定恢复库连接。
4. 上游 `_vacuum_observability_rebuild` 对观测库执行 `VACUUM INTO` 压缩，协调写入者、尝试替换文件，失败有回退处理。数据库启动预检也有完整性检查。核对固定提交的后端持久化、Gateway 和脚本后，本章的“会话快照包 → 校验 → 恢复到新路径”作为**教学扩展**实现。[观测库压缩](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/data_retention.py#L318) · [启动预检](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/persistence/db.py#L895)

| 上游文件与用途 | 仿写工程中的落点（相对 backend） | 这次核对的边界 |
|---|---|---|
| `persistence/db.py` 连接、日志模式与事务；`schema.py` 维护版本 | `packages/harness/myagentflow/persistence/db.py` 的 `get_db` | 用现成教学应用库造临时源，不迁移 schema |
| `persistence/session_repositories.py` 会话写入与查询 | 同名教学仓储的 `upsert_session_row`、`get_session_row_for_ui` | 写业务记录、恢复后从新连接按键读取 |
| `persistence/data_retention.py` 维护与压缩 | 新增 `packages/harness/myagentflow/persistence/session_snapshot.py` | 单独的运维模块；没有接到上游压缩或在线替换入口 |

## 为什么主文件可以通过体检，却少一条会话

事务提交决定其他连接何时能看到一组变化。WAL 模式先把变更页和提交记录写入预写日志，检查点随后将已提交页写回主文件。在写连接仍打开时，主文件和 WAL 可能分别代表不同的进度。事务性读者由 SQLite 组合两者；操作系统复制单个主文件可能留下一个较早且结构合法的库。[SQLite WAL 工作方式](https://sqlite.org/wal.html#how_wal_works) · [读写事务与快照](https://sqlite.org/lang_transaction.html#read_transactions_versus_write_transactions)

备份保存一个可回到的时间点，持续复制会继续传播之后的修改和误删。本章只取一个 `main` 数据库快照。先开启读事务并执行第一次读，固定可见的提交，再分批调用 `Connection.backup`。设置页数只控制批次；未固定读视图时，其他连接的写入可让增量备份重新开始。读事务越长，写入频繁时 WAL 可能越大。[SQLite 在线备份与锁](https://www.sqlite.org/backup.html) · [Python sqlite3.backup](https://docs.python.org/3.12/library/sqlite3.html#sqlite3.Connection.backup)

旧笔记“部署检查清单”的备份项提醒我们追问持久化位置。本章把它变成能被反例推翻的验收：让标题相同、末条不同的两个包都通过结构检查，再以回复区分恢复时点。以上源码固定在 EvoFlow `400459d13`。[部署检查清单](../../../agent-learning/chapter_22_deployment/05_practice_production_agent.md#部署检查清单)

## 在临时会话库中实作 {#implementation}

**前置工程。** 按 [03 篇阶段基线](../../03-工具与行动/03-stage-baseline.md) 从空目录创建 `my-agent-flow/backend`，按正文顺序保存 07.1 至 [10.3](../03-发布、回归与运维/README.md) 的文件并通过已有累计测试。直接复验已有工程时，先确认 [09.1](../../09-产品化与治理/01-Gateway%20与聊天%20API/README.md) 创建的应用库、会话仓储、消息仓储和测试已就位。操作需要 Python 3.12 及以上、uv、支持硬链接的本地文件系统。下列命令在同一终端的 `my-agent-flow/backend` 执行。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/persistence/
│   ├── db.py                       09.1 承接的应用连接
│   ├── session_repositories.py     09.1 承接的会话读写
│   ├── chat_message_repositories.py  09.1 的消息追加与回读
│   └── session_snapshot.py         第二步新建，第三步追加
└── tests/chapters/
    ├── test_session_wal_copy.py    第一步的反例
    └── test_session_snapshot.py    第四步的故障与恢复验收
```

### 一　先保存漏拷反例

新建并完整保存下面的测试文件。输入是 pytest 建立的新临时目录。把表结构检查点写回主文件，关闭自动检查点，提交 A，保持写连接打开，只复制主文件。这里的检查点只为了稳定重现旧副本；正确备份流程无需操作源库的检查点。

my-agent-flow/backend/tests/chapters/test_session_wal_copy.py

```python
"""一、文件说明
    在活动 WAL 连接上复现只复制主文件漏掉最后一次提交。

二、覆盖
    test_main_file_can_be_valid_and_stale  同一时刻源可见一行，结构完好的裸副本读不到。

三、运行
    uv run pytest tests/chapters/test_session_wal_copy.py -q
"""

import shutil
import sqlite3
from contextlib import closing

from myagentflow.persistence import db
from myagentflow.persistence.session_repositories import (
    get_session_row_for_ui,
    upsert_session_row,
)


def test_main_file_can_be_valid_and_stale(tmp_path, monkeypatch):
    """先把表结构刷回主库，再只让新会话留在 WAL，维持写连接直到读完副本。"""
    live, copied = tmp_path / "live.sqlite", tmp_path / "bad.sqlite"
    monkeypatch.setenv("MYAF_DB_PATH", str(live))
    db.reset_db()
    try:
        writer = db.get_db()
        assert writer.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        writer.execute("PRAGMA wal_autocheckpoint=0")
        assert writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone() == (0, 0, 0)
        upsert_session_row("A", title="before")
        assert (tmp_path / "live.sqlite-wal").stat().st_size > 0
        shutil.copyfile(live, copied)  # 故意复现错误方法。
        with closing(sqlite3.connect(copied)) as stale:
            assert stale.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert get_session_row_for_ui("A", conn=stale) is None
        assert get_session_row_for_ui("A", conn=writer)["title"] == "before"
    finally:
        db.reset_db()
```

运行反例。预期 1 项通过：原库能读到 A，裸副本完整性为 `ok`，按键却找不到 A。

```bash
uv run pytest tests/chapters/test_session_wal_copy.py -q
```

### 二　固定一次读视图，生成备份包

新建下方模块，先保存到 `backup` 返回为止。它用独立只读连接打开显式源路径，避免调用会自动建库的应用入口。SQLite 把已提交页写到目标目录下的私有暂存库；关闭写连接前切换这个副本到 DELETE 日志模式。逐页检查完整性、外键、版本和会话表，再把数据库与 JSON 清单写入同一 ZIP 文件。最后用同盘硬链接占用最终名字，两个操作者同时写同一目标时只有一个成功。

清单只有包格式、`user_version`、会话数量和数据库字节的 SHA-256。清单不存路径、标题、正文或密钥；**包内的数据库含原始业务数据**。摘要可检出拷贝损坏，单独持有一份包无法鉴别能够同时改写数据库和清单的人。操作假定输入与父目录由演练者控制。

my-agent-flow/backend/packages/harness/myagentflow/persistence/session_snapshot.py

```python
"""一、文件说明
    对显式指定的教学会话库制作离线恢复包，在本地新路径验证恢复。
    API 与命令行共用发布步骤，最终文件名只在校验成功之后出现。

二、目录结构
    persistence/
    ├── db.py                   应用的读写连接和建表
    ├── session_repositories.py  会话表的写入和回读
    └── session_snapshot.py      ← 本文件，运维时使用独立连接

三、关键方法
    backup()   固定读事务，把一致的数据库和最小清单装在一个包内。
    restore()  解包到私有暂存目录，核对字节和会话表，再发布为新库。
    main()     读取显式路径，成功只输出清单，失败返回非零。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sqlite3
import sys
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import BinaryIO
from zipfile import ZIP_STORED, BadZipFile, ZipFile

from myagentflow.persistence.session_repositories import get_session_row_for_ui

DB_MEMBER = "snapshot.sqlite"
MANIFEST = "manifest.json"


def _prepare(source: Path, target: Path, timeout: float) -> float:
    """拒绝缺失源、占用的目标名和非有限时限，返回整次操作的截止时刻。"""
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    if not source.is_file():
        raise FileNotFoundError("source must be an existing regular file")
    if os.path.lexists(target):
        raise FileExistsError("target already exists (including aliases)")
    if target.name.lower().endswith(("-wal", "-shm", "-journal")):
        raise ValueError("reserved SQLite sidecar name")
    if not target.parent.is_dir():
        raise FileNotFoundError("target directory must already exist")
    return time.monotonic() + timeout


def _check_time(deadline: float) -> None:
    """在页批次或文件块之间中止超时工作，避免锁重试无上限。"""
    if time.monotonic() >= deadline:
        raise TimeoutError("snapshot deadline exceeded")


def _transfer(reader: BinaryIO, writer: BinaryIO, deadline: float) -> str:
    """按块复制单一成员，同时计算实际写入内容的 SHA-256。"""
    digest = hashlib.sha256()
    while chunk := reader.read(1024 * 1024):
        _check_time(deadline)
        writer.write(chunk)
        digest.update(chunk)
    return digest.hexdigest()


def _inspect(path: Path, deadline: float) -> dict:
    """只读检查独立库的物理结构、外键和会话仓储契约，不把业务行写进清单。"""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        _check_time(deadline)
        if db.execute("PRAGMA journal_mode").fetchone() != ("delete",):
            raise ValueError("expected standalone DELETE journal mode")
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("integrity check failed")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("foreign key check failed")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version != 0:
            raise ValueError("only teaching database user_version 0 is supported")
        kind = db.execute(
            "SELECT type FROM sqlite_schema WHERE name='sessions'"
        ).fetchone()
        columns = [
            (r[1], r[2].upper(), r[5])
            for r in db.execute("PRAGMA table_info(sessions)")
        ]
        expected = [
            ("session_key", "TEXT", 1),
            ("title", "TEXT", 0),
            ("created_at", "REAL", 0),
            ("updated_at", "REAL", 0),
        ]
        if kind != ("table",) or columns != expected:
            raise ValueError("incompatible sessions table")
        count = db.execute("SELECT count(*) FROM sessions").fetchone()[0]
        if count:
            key = db.execute(
                "SELECT session_key FROM sessions ORDER BY session_key LIMIT 1"
            ).fetchone()[0]
            if get_session_row_for_ui(key, conn=db) is None:
                raise ValueError("session repository readback failed")
    return {"format": 1, "user_version": version, "sessions": count}


def _publish(staged: Path, target: Path, deadline: float) -> None:
    """仅在同文件系统创建新硬链接，另一个进程先占名时保留胜者。"""
    staged.chmod(0o600)
    _check_time(deadline)
    os.link(staged, target)


def backup(
    source: Path,
    target: Path,
    *,
    timeout: float = 10.0,
    progress: Callable[[int, int, int], None] | None = None,
) -> dict:
    """以第一次读确定快照；每批页可观察或抛异常取消，最终发布单个 ZIP。"""
    deadline = _prepare(source, target, timeout)

    def advanced(status: int, remaining: int, total: int) -> None:
        """每次 backup_step 后检查截止时刻，再通知调用者已处理多少页。"""
        _check_time(deadline)
        if progress is not None:
            progress(status, remaining, total)

    with TemporaryDirectory(prefix=".snapshot-", dir=target.parent) as tmp:
        snapshot = Path(tmp) / DB_MEMBER
        archive = Path(tmp) / "bundle.zip"
        uri = source.resolve().as_uri() + "?mode=ro"
        with closing(
            sqlite3.connect(uri, uri=True, timeout=min(timeout, 0.05))
        ) as live:
            live.execute("BEGIN")
            live.execute("SELECT rootpage FROM sqlite_schema LIMIT 1").fetchone()
            with closing(sqlite3.connect(snapshot)) as dest:
                live.backup(dest, pages=16, progress=advanced, sleep=0.01)
                # 把包成员转回单文件日志模式，恢复时无需源库的任何旁文件。
                if dest.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                    raise ValueError("snapshot is not standalone")
        meta = _inspect(snapshot, deadline)
        with ZipFile(archive, "x", compression=ZIP_STORED) as bundle:
            with (
                snapshot.open("rb") as reader,
                bundle.open(DB_MEMBER, "w", force_zip64=True) as writer,
            ):
                meta["sha256"] = _transfer(reader, writer, deadline)
            bundle.writestr(MANIFEST, json.dumps(meta, sort_keys=True))
        _publish(archive, target, deadline)
    return meta


```

1. 给本次演练分配新目录，后面几步复用这个路径。如果某步已成功，要重做则从本步骤重新开始。

```bash
export LAB="$(mktemp -d "${TMPDIR:-/tmp}/session-drill.XXXXXXXX")"
```

2. 在新目录写入会话 A。先提交问题，立刻做旧包。再提交回复，核实源库末条，把会话和回复的预期单独写到 `expected.json`。演练只使用合成文本，真实会话内容不应复制到操作日志。填充表让复制分成多批，便于观察下一步。

```bash
MYAF_DB_PATH="$LAB/live.sqlite" uv run python - <<'PYTHON'
import json
import os
from pathlib import Path
from myagentflow.persistence import db
from myagentflow.persistence.chat_message_repositories import append_message, list_messages
from myagentflow.persistence.session_repositories import upsert_session_row
from myagentflow.persistence.session_snapshot import backup

lab = Path(os.environ["LAB"])
key = thread_id = "A"
writer = db.get_db()
page_size = writer.execute("PRAGMA page_size").fetchone()[0]
writer.execute("CREATE TABLE padding(value BLOB)")
writer.execute("INSERT INTO padding VALUES (zeroblob(?))", (32 * page_size,))
writer.commit()
upsert_session_row(key, title="起航", conn=writer)
assert append_message(thread_id, "user", "何时出发", conn=writer) == 1
backup(lab / "live.sqlite", lab / "old.zip")

# 把已提交的第 2 条与输入核对，趁目标备份还没开始，留下包外记录。
seq = append_message(thread_id, "assistant", "十点出发", conn=writer)
assert seq == 2 and not writer.in_transaction
reply, = list_messages(thread_id, limit=1, conn=writer)
expected = [seq, "assistant", "十点出发"]
assert [reply["seq"], reply["role"], reply["content"]] == expected
with (lab / "expected.json").open("x", encoding="utf-8") as record:
    json.dump({"session": [key, "起航"], "thread_id": thread_id, "last": expected},
              record, ensure_ascii=False)
db.reset_db()
print(expected)
PYTHON
```

3. 制作目标包。先预测第 3 条会落在哪里。`backup` 已在第一次读时固定视图，另一个连接在复制部分页后才写入第 3 条。回调只写一次，未触发就让练习失败。预期打印会话数 `1` 和复制中写入的序号 `[3]`。

```bash
MYAF_DB_PATH="$LAB/live.sqlite" uv run python - <<'PYTHON'
import os
from pathlib import Path
from myagentflow.persistence import db
from myagentflow.persistence.chat_message_repositories import append_message
from myagentflow.persistence.session_snapshot import backup

lab = Path(os.environ["LAB"])
writer = db.get_db()
during = []

def write_during(status, remaining, total):
    # 至少复制过一批，且还有页未复制。
    if not during and 0 < remaining < total:
        during.append(append_message("A", "user", "复制中", conn=writer))
        assert not writer.in_transaction

meta = backup(lab / "live.sqlite", lab / "target.zip", progress=write_during)
assert meta["sessions"] == 1 and during == [3]
db.reset_db()
print(meta["sessions"], during)
PYTHON
```

### 三　先验包，再把恢复库交到新路径

**追加到同一个模块末尾**，保留第二步全部内容。只接受固定成员，读取时先核对 SHA-256，再运行 `integrity_check` 和 `foreign_key_check`。后者覆盖前者不检查的外键约束。版本契约是包格式 1、库 `user_version=0`、`sessions` 表四个列名／顺序／声明类型及主键位置符合 04.1；同一库内的附加表随整库带走。空会话表合法；非空时还用仓储实际读取一个键。额外字段、类型改变或新版本会被拒绝，需要另行设计迁移。[SQLite 完整性检查](https://sqlite.org/pragma.html#pragma_integrity_check)

my-agent-flow/backend/packages/harness/myagentflow/persistence/session_snapshot.py

```python
def _check_sidecars(target: Path) -> None:
    """主文件虽不存在，遗留日志仍可能影响打开结果；交给操作者另选名字。"""
    if any(
        os.path.lexists(str(target) + suffix) for suffix in ("-wal", "-shm", "-journal")
    ):
        raise FileExistsError("restore target has SQLite sidecar files")


def restore(source: Path, target: Path, *, timeout: float = 10.0) -> dict:
    """验证固定两个成员、摘要和应用读回后，发布新 SQLite 文件。"""
    deadline = _prepare(source, target, timeout)
    _check_sidecars(target)
    with TemporaryDirectory(prefix=".restore-", dir=target.parent) as tmp:
        staged = Path(tmp) / DB_MEMBER
        with ZipFile(source) as bundle:
            if sorted(bundle.namelist()) != sorted([DB_MEMBER, MANIFEST]):
                raise ValueError("unexpected archive members")
            if any(
                item.compress_type != ZIP_STORED or item.flag_bits & 1
                for item in bundle.infolist()
            ):
                raise ValueError("expected uncompressed, unencrypted archive")
            if bundle.getinfo(MANIFEST).file_size > 1024:
                raise ValueError("oversized manifest")
            manifest = json.loads(bundle.read(MANIFEST))
            if (
                type(manifest) is not dict
                or type(manifest.get("format")) is not int
                or manifest["format"] != 1
            ):
                raise ValueError("unsupported manifest format")
            with bundle.open(DB_MEMBER) as reader, staged.open("xb") as writer:
                digest = _transfer(reader, writer, deadline)
        if digest != manifest.get("sha256"):
            raise ValueError("snapshot checksum mismatch")
        expected = {**_inspect(staged, deadline), "sha256": digest}
        # JSON 比较保留字段类型，防止 true 或 1.0 冒充整数字段。
        if json.dumps(manifest, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise ValueError("manifest does not match database")
        _check_sidecars(target)
        _publish(staged, target, deadline)
    return expected


def main() -> int:
    """命令行只接受操作、显式源和新目标，可指定秒数；不读取应用配置。"""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1].strip())
    parser.add_argument("action", choices=("backup", "restore"))
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args()
    action = backup if args.action == "backup" else restore
    try:
        meta = action(args.source, args.target, timeout=args.timeout)
    except (OSError, sqlite3.Error, BadZipFile, ValueError) as exc:
        print(f"{args.action} failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(meta, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

4. 目标备份已返回。只在临时源库提交第 4 条并修改 A 的标题。预测两份恢复库的标题是否相同，再写下三份库各自的末条序号。

```bash
MYAF_DB_PATH="$LAB/live.sqlite" uv run python - <<'PYTHON'
from myagentflow.persistence import db
from myagentflow.persistence.chat_message_repositories import append_message
from myagentflow.persistence.session_repositories import upsert_session_row

writer = db.get_db()
assert append_message("A", "assistant", "复制后", conn=writer) == 4
upsert_session_row("A", title="靠岸", conn=writer)
assert not writer.in_transaction
db.reset_db()
PYTHON
```

5. 分别恢复到两个新路径。两次都应退出 0，清单里 `sessions` 都是 1。先恢复旧包。

```bash
uv run python -m myagentflow.persistence.session_snapshot restore "$LAB/old.zip" "$LAB/old.sqlite"
```

再恢复目标包。命令成功只说明各自通过了包与数据库检查。

```bash
uv run python -m myagentflow.persistence.session_snapshot restore "$LAB/target.zip" "$LAB/target.sqlite"
```

6. 启动新解释器。先读第 2 步的包外记录，再用 `mode=ro` 打开每个文件。两个仓储都显式传入同一个 `conn`，省略时可能读到默认应用库。这里额外列出 A 的序号，检查第 3、4 条确实留在源库。

```bash
uv run python - <<'PYTHON'
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from myagentflow.persistence.chat_message_repositories import list_messages
from myagentflow.persistence.session_repositories import get_session_row_for_ui

lab = Path(os.environ["LAB"])
expected = json.loads((lab / "expected.json").read_text(encoding="utf-8"))
key, thread_id = expected["session"][0], expected["thread_id"]

def read(name):
    uri = (lab / name).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        row = get_session_row_for_ui(key, conn=conn)
        assert row is not None, name
        last = list_messages(thread_id, limit=1, conn=conn)
        seqs = [m["seq"] for m in list_messages(thread_id, conn=conn)]
        message = [[m["seq"], m["role"], m["content"]] for m in last]
        session = [row["session_key"], row["title"]]
        print(name, session, message, seqs)
        return session, message, seqs

old, old_last, old_seqs = read("old.sqlite")
target, target_last, target_seqs = read("target.sqlite")
live, live_last, live_seqs = read("live.sqlite")
assert old == target == expected["session"]
assert old_last == [[1, "user", "何时出发"]]
assert target_last == [expected["last"]], "TARGET_LAST_MESSAGE"
assert live == ["A", "靠岸"] and live_last == [[4, "assistant", "复制后"]]
assert [old_seqs, target_seqs, live_seqs] == [[1], [1, 2], [1, 2, 3, 4]]
PYTHON
```

| 只读文件 | A 的标题 | 末条 `(seq, role, content)` | 哪次提交已可见 |
|---|---|---|---|
| `old.sqlite` | 起航 | `(1, user, 何时出发)` | 只有提问 |
| `target.sqlite` | 起航 | `(2, assistant, 十点出发)` | 提问和回复 |
| `live.sqlite` | 靠岸 | `(4, assistant, 复制后)` | 还包含复制中的第 3 条和结束后的第 4 条 |

**怎样解释这个差别？** 如果业务要求至少找回这次回复，旧包就太早。目标包恰好覆盖该回复。第 3、4 条在读视图固定之后才提交，应排除在目标包之外。序号差不能换算成 RPO 的分钟数。要判断是否满足 RPO，还要知道故障时间、实际可恢复时点和允许丢失的时长。这里控制了写入顺序，真实并发下记录期望与首次读之间还可能有新提交。

### 四　保存故障测试

新建下方测试文件，整块保存。`test_same_title_last_message_at_cut` 把刚才的练习写成回归测试，备份前用元组保存期望，新进程只返回实际读数。`test_snapshot_cut_and_fresh_reader` 在尚有页待复制时从另一个连接提交 B，备份返回后再提交 C、修改 A。最后一次读来自第三个解释器。注入故障的回调在至少一批页已复制时抛异常；同名重试验证清理效果。损坏测试还用重算过摘要的截断库检验数据库层能独立拒绝。

my-agent-flow/backend/tests/chapters/test_session_snapshot.py

```python
# my-agent-flow/backend/tests/chapters/test_session_snapshot.py
"""一、文件说明
    对 10.4 的活动 WAL 源、备份包和新恢复库做进程与故障演练。

二、覆盖
    test_snapshot_cut_and_fresh_reader    快照前、复制中、复制后分别提交，再由新进程回读。
    test_same_title_last_message_at_cut  同标题两份包，按指定线程核对最后一条消息。
    test_cancel_then_retry                非末页中止，清理暂存后可原名重做。
    test_expired_copy                     推进单调时钟，下一批页必须超时。
    test_locked_source                    独占锁最多短等即失败。
    test_paths                            缺失、同名、链接、已有目标或遗留日志必须保留现场。
    test_bad_inputs                       拒绝截断、坏数据库、错摘要、错清单和不兼容版本。
    test_source_contract                  未建表库、错误表结构和不同版本的源不得出包。
    test_competing_writers                两个发布者只允许一个占用最终名。
    test_empty_and_cli                    空表能恢复，命令失败可从退出码观察。

三、运行
    uv run pytest tests/chapters/test_session_snapshot.py -q
"""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from zipfile import BadZipFile, ZipFile

import pytest
from myagentflow.persistence import db
from myagentflow.persistence import session_snapshot as snap
from myagentflow.persistence.chat_message_repositories import (
    append_message,
    list_messages,
)
from myagentflow.persistence.session_repositories import (
    get_session_row_for_ui,
    upsert_session_row,
)


@pytest.fixture
def live(tmp_path, monkeypatch):
    """用真实仓储建临时应用库，并写入足够多的页，使快照存在非末批回调。"""
    path = tmp_path / "live #?.sqlite"
    monkeypatch.setenv("MYAF_DB_PATH", str(path))
    db.reset_db()
    try:
        writer = db.get_db()
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("CREATE TABLE padding(value BLOB)")
        writer.execute("INSERT INTO padding VALUES (zeroblob(250000))")
        upsert_session_row("A", title="demo-private-title", conn=writer)
        yield path, writer
    finally:
        db.reset_db()


def cli(*args):
    """新解释器调用正文的模块入口，保留退出码与清单输出。"""
    return subprocess.run(
        [sys.executable, "-m", snap.__name__, *map(str, args)],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_snapshot_cut_and_fresh_reader(live, tmp_path):
    """第一页批后同库写入 B，完成后写 C 与修改 A；恢复库只见原 A。"""
    source, writer = live
    archive, recovered = tmp_path / "snapshot.zip", tmp_path / "new.sqlite"
    during = []

    def write_during(status, remaining, total):
        """在首次未完成的回调中提交 B，证明读事务在后台写入前已固定。"""
        if not during and 0 < remaining < total:
            upsert_session_row("B", title="during", conn=writer)
            during.append(remaining)

    meta = snap.backup(source, archive, progress=write_during)
    assert during and get_session_row_for_ui("B", conn=writer)["title"] == "during"
    upsert_session_row("C", title="after", conn=writer)
    upsert_session_row("A", title="changed", conn=writer)
    with ZipFile(archive) as z:
        assert set(z.namelist()) == {snap.DB_MEMBER, snap.MANIFEST}
        assert (
            meta
            == json.loads(z.read(snap.MANIFEST))
            == {
                "format": 1,
                "user_version": 0,
                "sessions": 1,
                "sha256": hashlib.sha256(z.read(snap.DB_MEMBER)).hexdigest(),
            }
        )
    result = cli("restore", archive, recovered)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == meta
    reader = """
import json, sqlite3, sys
from contextlib import closing
from pathlib import Path
from myagentflow.persistence.session_repositories import get_session_row_for_ui
with closing(sqlite3.connect(Path(sys.argv[1]).as_uri() + "?mode=ro", uri=True)) as db:
    rows = [get_session_row_for_ui(k, conn=db) for k in ("A", "B", "C")]
    print(json.dumps([None if r is None else (r["session_key"], r["title"]) for r in rows]))
"""
    fresh = subprocess.run(
        [sys.executable, "-c", reader, str(recovered)],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert json.loads(fresh.stdout) == [["A", "demo-private-title"], None, None]
    assert get_session_row_for_ui("A", conn=writer)["title"] == "changed"


def test_cancel_then_retry(live, tmp_path):
    """注入已处理部分页的异常，找不到半成品或最终名，随后同名重试成功。"""
    source, _ = live
    target = tmp_path / "cancelled.zip"

    def cancel(status, remaining, total):
        """在第一批实际复制后中断，避免仅测试输入预检失败。"""
        assert 0 < remaining < total
        raise InterruptedError("cancel at partial page batch")

    before = set(tmp_path.iterdir())
    with pytest.raises(InterruptedError, match="partial"):
        snap.backup(source, target, progress=cancel)
    assert set(tmp_path.iterdir()) == before
    assert snap.backup(source, target)["sessions"] == 1


def test_expired_copy(live, tmp_path, monkeypatch):
    """回调推进单调时钟，下一批页触发截止期，最终名仍为空。"""
    now = [10.0]
    monkeypatch.setattr(snap, "time", SimpleNamespace(monotonic=lambda: now[0]))

    def advance(status, remaining, total):
        """模拟批次间过了两秒，不让测试依赖系统调度速度。"""
        assert remaining > 0
        now[0] += 2

    target = tmp_path / "late.zip"
    with pytest.raises(TimeoutError):
        snap.backup(live[0], target, timeout=1, progress=advance)
    assert not target.exists()


def test_locked_source(live, tmp_path):
    """回滚日志模式下持有排他锁，在持锁进程不释放时命令仍能非零退出。"""
    source, writer = live
    assert writer.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",)
    writer.execute("BEGIN EXCLUSIVE")
    target = tmp_path / "locked.zip"
    result = cli("backup", source, target, "--timeout", "0.1")
    assert result.returncode == 1 and "locked" in result.stderr
    assert not target.exists()


@pytest.mark.parametrize("operation", ["backup", "restore"])
def test_paths(operation, live, tmp_path):
    """两条路线拒绝同一文件、硬软链接、缺失源和已占用名，恢复还拒绝旧旁文件。"""
    source = live[0]
    if operation == "restore":
        source = tmp_path / "archive.zip"
        snap.backup(live[0], source)
    action = getattr(snap, operation)
    existing = tmp_path / "protected"
    existing.write_bytes(b"keep")
    hard, soft, dangling = (tmp_path / s for s in ("hard", "soft", "dangling"))
    os.link(source, hard)
    soft.symlink_to(source)
    missing = tmp_path / "missing"
    dangling.symlink_to(missing)
    for path in (source, hard, soft, existing, dangling):
        with pytest.raises(FileExistsError):
            action(source, path)
    target = tmp_path / "new"
    with pytest.raises(FileNotFoundError):
        action(missing, target)
    for timeout in (0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            action(source, target, timeout=timeout)
    with pytest.raises(ValueError, match="reserved"):
        action(source, tmp_path / "other.sqlite-wal")
    if operation == "restore":
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(str(target) + suffix)
            sidecar.write_bytes(b"leftover")
            with pytest.raises(FileExistsError):
                action(source, target)
            assert sidecar.read_bytes() == b"leftover"
            sidecar.unlink()
    assert existing.read_bytes() == b"keep" and dangling.is_symlink()
    assert not target.exists() and not missing.exists()


@pytest.mark.parametrize(
    "damage",
    ["truncated-zip", "truncated-db", "digest", "count", "format", "db-version"],
)
def test_bad_inputs(damage, live, tmp_path):
    """即使坏库有重新计算的 SHA-256，恢复仍检查数据库本体、版本与真实行数。"""
    source = tmp_path / "archive.zip"
    target = tmp_path / "restore.sqlite"
    meta = snap.backup(live[0], source)
    if damage == "truncated-zip":
        source.write_bytes(source.read_bytes()[:100])
    else:
        with ZipFile(source) as z:
            payload = z.read(snap.DB_MEMBER)
        if damage == "truncated-db":
            payload = payload[: len(payload) // 2]
            meta["sha256"] = hashlib.sha256(payload).hexdigest()
        elif damage == "db-version":
            # SQLite 文件头 60..63 四字节正是 PRAGMA user_version。
            payload = payload[:60] + (2).to_bytes(4, "big") + payload[64:]
            meta["sha256"] = hashlib.sha256(payload).hexdigest()
        elif damage == "digest":
            meta["sha256"] = "0" * 64
        elif damage == "format":
            meta["format"] = 2
        else:
            meta["sessions"] += 1
        with ZipFile(source, "w") as z:
            z.writestr(snap.DB_MEMBER, payload)
            z.writestr(snap.MANIFEST, json.dumps(meta))
    with pytest.raises((BadZipFile, ValueError, sqlite3.DatabaseError)):
        snap.restore(source, target)
    assert not target.exists() and not list(tmp_path.glob(".restore-*"))


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE other(x)",
        "CREATE TABLE sessions(session_key TEXT)",
        "PRAGMA user_version=1",
    ],
)
def test_source_contract(statement, tmp_path):
    """输入即使是合法 SQLite，错误的课程表或版本也不能发布为受支持的备份。"""
    source, target = tmp_path / "other.sqlite", tmp_path / "invalid.zip"
    with closing(sqlite3.connect(source)) as conn:
        conn.execute(statement)
        conn.commit()
    with pytest.raises(ValueError):
        snap.backup(source, target)
    assert not target.exists()


def test_competing_writers(live, tmp_path):
    """让两个备份都越过预检，再争抢同一最终名；胜者的包能恢复。"""
    source, _ = live
    target = tmp_path / "winner.zip"
    barrier = Barrier(2, timeout=4)

    def ready(status, remaining, total):
        """已复制全部页但尚未发布时，同步两个工作线程。"""
        if remaining == 0:
            barrier.wait()

    def contender():
        """独立打开源库，把最终名已存在作为本线程竞争失败。"""
        try:
            snap.backup(source, target, progress=ready)
        except FileExistsError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(contender) for _ in range(2)]
        assert sorted(f.result(timeout=8) for f in futures) == [False, True]
    assert snap.restore(target, tmp_path / "verified.sqlite")["sessions"] == 1


def test_empty_and_cli(live, tmp_path):
    """合法空表能备份、恢复；CLI 成功只打印清单，重复恢复明确失败。"""
    source, writer = live
    writer.execute("DELETE FROM sessions")
    writer.commit()
    bundle, restored = tmp_path / "empty.zip", tmp_path / "empty.sqlite"
    result = cli("backup", source, bundle)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["sessions"] == 0
    assert cli("restore", bundle, restored).returncode == 0
    with closing(sqlite3.connect(restored)) as conn:
        assert conn.execute("SELECT count(*) FROM sessions").fetchone() == (0,)
    assert cli("restore", bundle, restored).returncode == 1


def test_same_title_last_message_at_cut(live, tmp_path):
    """两个合法包都有 A。用备份前记录的回复，辨认目标包和复制期间的写入。"""
    source, writer = live
    # 本例约定会话键和消息线程键同值，消息序号只在这个线程内比较。
    key = thread_id = "A"
    upsert_session_row(key, title="起航", conn=writer)
    old, target = tmp_path / "old.zip", tmp_path / "target.zip"
    assert append_message(thread_id, "user", "何时出发", conn=writer) == 1
    old_meta = snap.backup(source, old)

    seq = append_message(thread_id, "assistant", "十点出发", conn=writer)
    assert seq == 2 and not writer.in_transaction
    # 在调用目标备份之前固定期望，后续源库的写入不会改变这个元组。
    expected = (seq, "assistant", "十点出发")
    (reply,) = list_messages(thread_id, limit=1, conn=writer)
    assert (reply["seq"], reply["role"], reply["content"]) == expected
    during = []

    def write_during(status, remaining, total):
        """首次非末批写第三条，防止在复制已经结束时才触发。"""
        if not during and 0 < remaining < total:
            during.append(append_message(thread_id, "user", "复制中", conn=writer))
            assert not writer.in_transaction

    target_meta = snap.backup(source, target, progress=write_during)
    assert during == [3]
    assert append_message(thread_id, "assistant", "复制后", conn=writer) == 4
    upsert_session_row(key, title="靠岸", conn=writer)
    assert not writer.in_transaction

    # 各自通过清单检查，再让全新进程读取三份文件，避免命中进程共享连接。
    earlier, recovered = tmp_path / "old.sqlite", tmp_path / "target.sqlite"
    for archive, path, meta in (
        (old, earlier, old_meta),
        (target, recovered, target_meta),
    ):
        result = cli("restore", archive, path)
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == meta and meta["sessions"] == 1

    reader = """
import json, sqlite3, sys
from contextlib import closing
from pathlib import Path
from myagentflow.persistence.chat_message_repositories import list_messages
from myagentflow.persistence.session_repositories import get_session_row_for_ui

key, thread_id = sys.argv[1:3]
for path in sys.argv[3:]:
    with closing(sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True)) as conn:
        row = get_session_row_for_ui(key, conn=conn)
        last = list_messages(thread_id, limit=1, conn=conn)
        seqs = [m["seq"] for m in list_messages(thread_id, conn=conn)]
        print(json.dumps(dict(session=[row["session_key"], row["title"]], last=last, seqs=seqs)))
"""
    fresh = subprocess.run(
        [
            sys.executable,
            "-c",
            reader,
            key,
            thread_id,
            str(earlier),
            str(recovered),
            str(source),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    before, at_cut, after = map(json.loads, fresh.stdout.splitlines())
    assert before["session"] == at_cut["session"] == [key, "起航"]
    assert after["session"] == [key, "靠岸"]

    def last_message(observation):
        """保留空结果，让断言也能说明完全没有消息时出了什么问题。"""
        rows = observation["last"]
        return [(m["seq"], m["role"], m["content"]) for m in rows]

    assert last_message(before) == [(1, "user", "何时出发")]
    assert last_message(at_cut) == [expected], "TARGET_LAST_MESSAGE"
    assert last_message(after) == [(4, "assistant", "复制后")]
    assert [obs["seqs"] for obs in (before, at_cut, after)] == [
        [1],
        [1, 2],
        [1, 2, 3, 4],
    ]
```

7. 检查新章正反例、超时、版本与并发占名。原 18 项和同标题末条消息测试共 19 项应通过。

```bash
uv run pytest tests/chapters/test_session_wal_copy.py tests/chapters/test_session_snapshot.py -q
```

8. 与同一工程原来的测试一起回归。不同工程的历史用例数不同，需看本次收集和退出码。

```bash
uv run pytest -q
```

**改一处再预测。** 第 6 步只把 `read("target.sqlite")` 改为 `read("old.sqlite")`，复用同一个 `LAB`。会话断言依然通过，`TARGET_LAST_MESSAGE` 会指出读到的是问题。换回目标文件重跑第 6 步，应全部通过。这个练习只验证 A 的标题、序号列表和指定末条，不能据此断言其他会话、每一行正文或其他数据库都已恢复。

## 故障处理与交付判断

| 观测 | 在哪一步停下 | 下一次如何复验 |
|---|---|---|
| 标题相同却读到问题 | 两包都能恢复，但第 6 步的末条与包外记录不同 | 核对目标包、恢复路径和线程键，保留原预期，查清时点后再切换 |
| 源不存在 | 打开前失败，同时使用 `mode=ro` 防止竞态下误建空库 | 核对本轮临时源名；空数据库和已有结构但零会话要区分 |
| 路径相同、已占用、路径别名或恢复目标有旁文件 | 拒绝既有最终名（含硬链接、软链接和悬空链接），保留文件；拒绝恢复名遗留的 `-wal/-shm/-journal` | 在已有且受控的目录另取全新名字 |
| `locked`、截止期或 `interrupted` | 首次读取遇排他锁最多短等 50 毫秒；分批复制、长 SQL 与文件块之间检查总时限，CLI 默认 10 秒，可用 `--timeout` 调整；注入取消会清理暂存 | 释放演练锁后重试；慢磁盘系统调用与调用者自定义回调不能被 Python 强制抢占 |
| ZIP 截断、摘要或行数不符、结构损坏、版本不同 | 在私有暂存中拒绝，未取得最终名 | 保存故障包，换另一个已验证备份；SHA 对了仍须读库 |
| 文件系统拒绝硬链接或写入 | 暂存与发布须使用支持硬链接的同一文件系统 | 换到可写的本地演练目录，保留原源和已有目标 |

**恢复**产生独立新库；**校验**检查其字节、结构与业务记录；**切换**需要单独控制应用流量和连接；**回滚**还要决定切换期间产生的新写入如何对账。本实验始终让原连接使用原库。它验证一个本地 SQLite 文件的读视图；会话库、记忆库、向量库和文件产物没有共同提交点，恢复单库也不会撤销已投递消息或异步外部写入。断电持久性、在线替换、异地／加密存储、多机与真实业务数据须另做演练。
