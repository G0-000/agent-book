# 第 06.2 章　Embedding 与向量检索

[章节目录](../README.md#章节) · [agent_learning · Embedding 和相似度](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/03_embeddings_vectordb.md)

**知识点**　向量检索要让文档与查询使用一致的向量空间，候选再按相似度或过滤策略筛选；教学实验先用词重叠展示候选排序。

**动手观察**　在 06 篇比较 tests 与 publishing 是否命中同段，再用仿写向量测试核对召回排序、缓存和维度校验的断言。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线与已完成的前序章节，在 `my-agent-flow/backend` 同一工程中按本页目录树新建/修改文件。01–02 的 `AgentFlowBot` 代码不是本工程依赖；尚未学习的后续章节不作前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/knowledge/embedding/` 中的 `local_provider.py`、`base.py`、`registry.py`。
- `packages/harness/myagentflow/config/` 中的 `model_config.py`。
- `packages/harness/myagentflow/knowledge/owned/` 中的 `schema.py`、`db.py`。
- `packages/harness/myagentflow/knowledge/vector/` 中的 `sqlite_vec.py`。
- `tests/knowledge/` 中的 `test_cached_dimension.py`。
- `tests/chapters/` 中的 `test_ch05_02_vector.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

把文档片段变成向量，并解释命中顺序和失败原因。

- Embedding 将查询和片段映射到同一向量空间。
- 维度相同仍需用同一模型。
- top-k 是返回窗口，recall@k 以已标注的相关项计算。

### 先分清检索质量与回答质量

用独立的小数据集标注每个问题的相关片段集合 R；recall@k 是前 k 个命中中相关片段数除以 R 的大小，不能把 top-k 当成召回率。无相关片段的问题单独统计正确拒答，避免除以零。再检查答案引用是否真能支持结论：检索正确仍可能回答错误。课程本地向量用于接口测试，不代表真实语义质量；更换 embedding 模型需同时更新文档与查询向量并重建索引。

### 原理与调用逻辑：缓存命中也要匹配表示空间

EmbeddingProvider隔离具体模型，EmbeddingLRUCache减少重复计算；查询向量与文档向量必须来自兼容配置。维度检查只是最低条件，不能识别同维度但不同模型。

**带着问题实现：** 固定文本更换模型配置，检查是否错误复用缓存；检索测试同时看来源和排序。教学本地向量可以验证流程，真实语义能力仍需标注问题集和实际服务。

跨章节原理见[《从切块到检索评估》](../../知识进阶/06-从切块到检索评估.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

原仓的 process_file 取数据集模型和维度，写 chunk，再写向量，最后标 ready。查询从知识库 service.search 沿向量存储读取命中。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/knowledge/embedding/local_provider.py` 创建或修改 `embed_sync`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch05_02_vector.py -q`，确认同文本两次向量化结果一致，且 L2 范数为 1。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/embedding/local_provider.py

```python
"""离线 Embedding Provider：用 BLAKE2 特征哈希生成确定性向量，不下载模型、不访问网络。"""

from __future__ import annotations

import hashlib
import math
import re

from myagentflow.knowledge.embedding.base import (
    DEFAULT_EMBEDDING_DIM,
    EmbeddingProvider,
)

_ASCII_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]{1,}")
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]{2,}")
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


class LocalEmbeddingProvider(EmbeddingProvider):
    """确定性哈希向量；同文本同模型永远得到同一向量。"""

    def __init__(self, model_config) -> None:
        super().__init__(model_config)
        raw_dim = getattr(model_config, "embedding_dim", None)
        self._dim = max(8, int(raw_dim or DEFAULT_EMBEDDING_DIM))

    async def embed(self, text: str) -> list[float]:
        """单条文本向量化；空文本返回全零向量。"""
        return self.embed_sync(text)

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """批量向量化，返回顺序与输入一致。"""
        return [self.embed_sync(text) for text in texts]

    def embed_sync(self, text: str) -> list[float]:
        """同步实现；测试与批处理都走这里，避免再包一层事件循环。"""
        vector = [0.0] * self._dim
        for token in _tokens(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=16).digest()
            index = int.from_bytes(digest[:8], "big") % self._dim
            sign = 1.0 if digest[8] & 1 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm <= 0:
            return vector
        return [value / norm for value in vector]


def _tokens(text: str) -> list[str]:
    """抽出英文标识符、CamelCase 片段与中文二元组；只做轻量词法，不引分词库。"""
    raw = str(text or "").strip()
    if not raw:
        return []
    out: list[str] = []
    seen: set[str] = set()

    def add(token: str) -> None:
        token = token.strip()
        if len(token) < 2:
            return
        key = token.casefold()
        if key in seen:
            return
        seen.add(key)
        out.append(token)

    for match in _ASCII_TOKEN.finditer(raw):
        token = match.group(0)
        add(token)
        for piece in _CAMEL_BOUNDARY.sub(" ", token.replace("_", " ")).split():
            add(piece)
    for match in _CJK_RUN.finditer(raw):
        run = match.group(0)
        add(run)
        for index in range(len(run) - 1):
            add(run[index : index + 2])
    return out
```

先构造同维的三个小向量，观察查询的 top1。再读仿写的本地 embedding 和缓存测试，用不同维度写入并对照拒绝断言。读原仓的 processor 和 VectorStore，标出正文向量与摘要向量各自的来源。

仿写代码对照见 [`h:knowledge/embedding/local_provider.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/embedding/local_provider.py)、[`h:knowledge/vector/sqlite_vec.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/vector/sqlite_vec.py)、[`t:test_ch05_02_vector.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch05_02_vector.py)。

### 按顺序保存本章文件

本地 provider 只把文本变成向量。按下面顺序补上配置、共享缓存、知识库连接和向量表。最后从 registry 查询缓存，再用 VectorStore 核对排序与维度。

`my-agent-flow/backend/packages/harness/myagentflow/config/model_config.py`

```python
"""单个模型的配置：连接信息 + 采样参数。"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

# 单轮输出预算默认值：多数 OpenAI 兼容网关按这个上限截断一次输出
DEFAULT_MODEL_MAX_OUTPUT_TOKENS = 65536
# 历史默认值：早期面板统一写 8192。现在读到这个值要当成「没配」升级到 65536，
# 否则老配置文件会把输出硬卡在 8K。
_LEGACY_DEFAULT_MAX_OUTPUT_TOKENS = 8192


def resolve_model_max_output_tokens(raw: int | None) -> int:
    """把 DB/API 里的 max_tokens 归一：未设或历史 8192 → 64k。

    含 8192 这个历史值特判：老配置把它当默认写死，读到就该升级，而不是照用。
    """
    if raw is None or raw <= 0:
        return DEFAULT_MODEL_MAX_OUTPUT_TOKENS
    if raw == _LEGACY_DEFAULT_MAX_OUTPUT_TOKENS:
        return DEFAULT_MODEL_MAX_OUTPUT_TOKENS
    return int(raw)


class ModelConfig(BaseModel):
    """一条模型的配置。"""

    @model_validator(mode="before")
    @classmethod
    def _drop_reserved_model_config_key(cls, data: Any) -> Any:
        """Pydantic 的类级配置叫 model_config，数据里混进来同名键要剔掉。

        不剔掉就会和 Pydantic 的类级配置撞名，建类直接失败。
        """
        if isinstance(data, dict) and "model_config" in data:
            data = dict(data)
            data.pop("model_config", None)
        return data

    vendor: str | None = Field(default=None, description="英文厂商 id（openai/aliyun/...）")
    name: str = Field(..., description="这条配置的唯一名称，primary_model 引用它")
    display_name: str | None = Field(default=None, description="界面上显示的名字")
    description: str | None = Field(default=None, description="说明")
    use: str = Field(..., description="provider 类路径，如 langchain_openai:ChatOpenAI")
    model: str = Field(..., description="真实模型 ID")

    # 连接
    base_url: str | None = Field(default=None, description="自建网关地址")
    api_key: str | None = Field(default=None, description="密钥")

    # 参数
    request_timeout: float | None = Field(default=None, description="请求超时（秒）")
    max_retries: int | None = Field(default=None, description="重试次数")
    max_tokens: int | None = Field(default=None, description="单轮输出上限，未设按 65536")
    context_length: int | None = Field(default=None, description="输入上下文窗口")
    temperature: float | None = Field(default=None, description="采样温度")

    model_config = ConfigDict(extra="allow")
```

`my-agent-flow/backend/packages/harness/myagentflow/knowledge/embedding/base.py`

```python
"""Embedding 抽象层：错误类型、Provider 接口与进程内 LRU 缓存。"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from collections import OrderedDict

DEFAULT_EMBEDDING_MODEL = "hash-local-v1"
DEFAULT_EMBEDDING_DIM = 64
MAX_BATCH_SIZE = 100
_LRU_MAX_ENTRIES = 512


class EmbeddingError(RuntimeError):
    """Embedding 调用失败；网络、配置、后端缺依赖都归到这里。"""


class EmbeddingDimensionError(EmbeddingError):
    """返回向量维度与期望不一致。"""


class EmbeddingLRUCache:
    """按访问顺序淘汰的向量缓存；键里带 query/passage 角色，避免混用。"""

    def __init__(self, max_entries: int = _LRU_MAX_ENTRIES) -> None:
        self._max = max_entries
        self._store: OrderedDict[str, list[float]] = OrderedDict()

    def get(self, key: str) -> list[float] | None:
        """取缓存并移到队尾；没有返回 None。"""
        if key not in self._store:
            return None
        self._store.move_to_end(key)
        return self._store[key]

    def set(self, key: str, value: list[float]) -> None:
        """写入缓存；超出容量时淘汰队头。"""
        if key in self._store:
            self._store.move_to_end(key)
        self._store[key] = value
        while len(self._store) > self._max:
            self._store.popitem(last=False)

    def clear(self) -> None:
        """清空缓存；测试换模型时用。"""
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)


_cache = EmbeddingLRUCache()


def clear_embedding_cache() -> None:
    """清空全局缓存。"""
    _cache.clear()


def _cache_key(text: str, model: str, *, is_query: bool = False) -> str:
    """稳定缓存键：同一文本、同一模型、同一角色才复用。"""
    role = "q" if is_query else "p"
    raw = f"{text}\x00{model}\x00{role}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class EmbeddingProvider(ABC):
    """Embedding 后端接口；一个实例绑定一个模型配置。"""

    def __init__(self, model_config) -> None:
        self.model_config = model_config
        self._model_name = str(getattr(model_config, "model", "") or "").strip()

    @property
    def model_name(self) -> str:
        return self._model_name

    @abstractmethod
    async def embed(self, text: str) -> list[float]:
        """把单条文本转成稠密向量。"""

    @abstractmethod
    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """批量转换，返回顺序与输入一致。"""
```

先区分配置读取与模型选择。有效配置中没有 embedding 条目时才使用离线默认；查找指定名称未命中返回 None。配置解析错误直接交还调用者。维度探针按设计允许后端临时失败，返回指定 fallback 并标记异常类型，正式向量写入仍检查维度。上游 get_embedding_config 还会容忍读配置异常，本课在此作了更严格的选择。

`my-agent-flow/backend/packages/harness/myagentflow/knowledge/embedding/registry.py`

```python
"""一、文件说明
    读取向量配置，按模型与用途缓存离线向量。

二、目录结构
    packages/harness/myagentflow/knowledge/embedding/
    └── registry.py  ← 本文件

三、关键方法
    get_embedding_config 和 resolve_embedding_model_config 读取模型；get_embeddings 校验批次；detect_embedding_dim 探测维度。
"""

from __future__ import annotations

import logging

from myagentflow.config.app_config import get_app_config
from myagentflow.config.model_config import ModelConfig
from myagentflow.knowledge.embedding.base import (
    DEFAULT_EMBEDDING_DIM,
    DEFAULT_EMBEDDING_MODEL,
    MAX_BATCH_SIZE,
    EmbeddingDimensionError,
    EmbeddingError,
    EmbeddingProvider,
    _cache,
    _cache_key,
)
from myagentflow.knowledge.embedding.local_provider import LocalEmbeddingProvider

logger = logging.getLogger(__name__)

DEFAULT_EMBEDDING_USE = (
    "myagentflow.knowledge.embedding.local_provider:LocalEmbeddingProvider"
)


def get_embedding_config() -> ModelConfig:
    """从应用配置挑一个 embedding 模型；没有就用离线哈希 provider 兜底。"""
    cfg = get_app_config()
    models = getattr(cfg, "models", None) or []
    for model in models:
        name = str(getattr(model, "name", "") or "").lower()
        model_id = str(getattr(model, "model", "") or "").lower()
        vendor = str(getattr(model, "vendor", "") or "").lower()
        if "embedding" in name or "embedding" in model_id or vendor == "local":
            return model
    return ModelConfig(
        name="hash-local",
        vendor="local",
        use=DEFAULT_EMBEDDING_USE,
        model=DEFAULT_EMBEDDING_MODEL,
        embedding_dim=DEFAULT_EMBEDDING_DIM,
    )


def resolve_embedding_model_config(identifier: str) -> ModelConfig | None:
    """按配置名、模型 id 或显示名查模型；找不到返回 None。"""
    ident = str(identifier or "").strip()
    if not ident:
        return None
    cfg = get_app_config()
    for model in getattr(cfg, "models", None) or []:
        for field in ("name", "model", "display_name"):
            if ident == str(getattr(model, field, "") or "").strip():
                return model
    return None


def _is_local_config(model_config: ModelConfig) -> bool:
    """本地 provider 的判定：vendor=local，或模型名是本章的 hash-local。"""
    vendor = str(getattr(model_config, "vendor", "") or "").strip().lower()
    model = str(getattr(model_config, "model", "") or "").strip().lower()
    return vendor == "local" or model.startswith("hash-local")


def _resolve_provider(model_config: ModelConfig) -> EmbeddingProvider:
    """按配置造 provider；本章只实现离线本地后端，云/本地模型留到后续章节。"""
    if _is_local_config(model_config):
        return LocalEmbeddingProvider(model_config)
    raise EmbeddingError(
        "本章只实现离线 hash-local embedding；请在配置里使用 vendor=local 或 hash-local 模型"
    )


async def get_embedding(
    text: str,
    model_config: ModelConfig | None = None,
    *,
    expected_dim: int | None = None,
    purpose: str | None = None,
    kb_id: str | None = None,
) -> list[float]:
    """单条文本向量化；参数语义与批量入口一致。"""
    del kb_id  # 本章没有用量计费，保留签名便于后续接入
    return (
        await get_embeddings(
            [text],
            model_config,
            expected_dim=expected_dim,
            purpose=purpose,
        )
    )[0]


async def get_embeddings(
    texts: list[str],
    model_config: ModelConfig | None = None,
    *,
    expected_dim: int | None = None,
    batch_size: int = MAX_BATCH_SIZE,
    purpose: str | None = None,
    kb_id: str | None = None,
) -> list[list[float]]:
    """批量向量化：缓存命中直接复用，未命中按 batch_size 分批请求。"""
    del kb_id  # 本章没有用量计费，保留签名便于后续接入
    if not texts:
        raise ValueError("texts must not be empty")

    config = model_config or get_embedding_config()
    provider = _resolve_provider(config)
    model_name = provider.model_name
    is_query = str(purpose or "").strip().lower() == "query"

    results: list[list[float] | None] = [None] * len(texts)
    uncached_indexes: list[int] = []
    uncached_texts: list[str] = []
    for index, text in enumerate(texts):
        key = _cache_key(text, model_name, is_query=is_query)
        hit = _cache.get(key)
        if hit is not None:
            if expected_dim is not None and len(hit) != expected_dim:
                raise EmbeddingDimensionError(
                    f"Embedding dimension mismatch at index {index}: expected {expected_dim}, got {len(hit)}"
                )
            results[index] = list(hit)
        else:
            uncached_indexes.append(index)
            uncached_texts.append(text)

    if uncached_texts:
        size = max(1, min(int(batch_size), MAX_BATCH_SIZE))
        fetched: list[list[float]] = []
        for start in range(0, len(uncached_texts), size):
            batch = uncached_texts[start : start + size]
            vectors = await provider.embed_batch(batch)
            if len(vectors) != len(batch):
                raise EmbeddingError(
                    f"Embedding backend returned {len(vectors)} vectors for {len(batch)} inputs"
                )
            fetched.extend(vectors)

        for offset, vector in enumerate(fetched):
            if expected_dim is not None and len(vector) != expected_dim:
                raise EmbeddingDimensionError(
                    f"Embedding dimension mismatch at index {uncached_indexes[offset]}: "
                    f"expected {expected_dim}, got {len(vector)}"
                )
            index = uncached_indexes[offset]
            results[index] = vector
            _cache.set(
                _cache_key(uncached_texts[offset], model_name, is_query=is_query),
                list(vector),
            )

    out: list[list[float]] = []
    for vector in results:
        if vector is None:  # pragma: no cover - 防御式兜底
            raise EmbeddingError("Internal error: unfilled embedding slot")
        out.append(vector)
    return out


async def detect_embedding_dim(
    model_config: ModelConfig | None = None,
    *,
    fallback: int = DEFAULT_EMBEDDING_DIM,
) -> int:
    """用一条探针文本测维度；失败返回 fallback，不阻断建库。"""
    config = model_config or get_embedding_config()
    try:
        vector = await get_embedding("dimension probe", config, purpose="probe")
        return len(vector) if vector else fallback
    except Exception as exc:
        logger.warning("embedding dimension probe failed: %s", type(exc).__name__)
        return fallback
```

`my-agent-flow/backend/packages/harness/myagentflow/knowledge/owned/schema.py`

```python
"""Owned Knowledge 表结构：知识库、文档、目录、块、实体节点与边。"""

from __future__ import annotations

import sqlite3

SCHEMA_VERSION = "ch05_owned_v1"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS kb_schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kb_bases (
    kb_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    owner_scope TEXT NOT NULL DEFAULT 'public',
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kb_documents (
    doc_id TEXT PRIMARY KEY,
    kb_id TEXT NOT NULL,
    title TEXT NOT NULL,
    file_name TEXT NOT NULL,
    content TEXT NOT NULL,
    folder_path TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_kb_documents_kb ON kb_documents(kb_id);

CREATE TABLE IF NOT EXISTS kb_folders (
    folder_id TEXT PRIMARY KEY,
    kb_id TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_kb_folders_path ON kb_folders(kb_id, path);

CREATE TABLE IF NOT EXISTS kb_chunks (
    chunk_id TEXT PRIMARY KEY,
    kb_id TEXT NOT NULL,
    doc_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    content TEXT NOT NULL,
    heading_path TEXT NOT NULL DEFAULT '',
    token_estimate INTEGER NOT NULL DEFAULT 0,
    char_start INTEGER NOT NULL DEFAULT 0,
    char_end INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_kb_chunks_doc ON kb_chunks(doc_id, ordinal);

CREATE TABLE IF NOT EXISTS kg_nodes (
    id TEXT PRIMARY KEY,
    kb_id TEXT NOT NULL,
    name TEXT NOT NULL,
    attrs_json TEXT NOT NULL DEFAULT '[]',
    chunk_ids_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_kg_nodes_kb_name ON kg_nodes(kb_id, name);

CREATE TABLE IF NOT EXISTS kg_edges (
    id TEXT PRIMARY KEY,
    kb_id TEXT NOT NULL,
    src_node_id TEXT NOT NULL,
    dst_node_id TEXT NOT NULL,
    rel_type TEXT NOT NULL DEFAULT 'related_to',
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_kg_edges_unique
    ON kg_edges(kb_id, src_node_id, dst_node_id, rel_type);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    """建表并记录版本；重复调用不会清数据。"""
    conn.executescript(_SCHEMA)
    conn.execute(
        "INSERT OR REPLACE INTO kb_schema_meta(key, value) VALUES ('schema_version', ?)",
        (SCHEMA_VERSION,),
    )
    conn.commit()
```

`my-agent-flow/backend/packages/harness/myagentflow/knowledge/owned/db.py`

```python
"""Owned Knowledge 的 SQLite 连接：一个进程一条连接，schema 只初始化一次。"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from myagentflow.config.paths import get_paths
from myagentflow.knowledge.owned.schema import ensure_schema

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
_schema_ready = False


def owned_db_path() -> Path:
    """知识库库文件：{base_dir}/knowledge/owned.sqlite。"""
    return get_paths().base_dir / "knowledge" / "owned.sqlite"


def _connect() -> sqlite3.Connection:
    """打开连接：WAL + busy_timeout + Row 工厂。"""
    path = owned_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _ensure_conn() -> sqlite3.Connection:
    """取连接；首次或 schema 版本变化时初始化表。"""
    global _conn, _schema_ready
    if _conn is None:
        _conn = _connect()
    if not _schema_ready:
        ensure_schema(_conn)
        _schema_ready = True
    return _conn


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    """共享连接上下文；整个代码块串行执行，避免同库多写互相抢锁。"""
    with _lock:
        conn = _ensure_conn()
        try:
            yield conn
            if conn.in_transaction:
                conn.commit()
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise


def reset_db_state_for_tests() -> None:
    """测试辅助：关闭共享连接，下次调用重新打开并建表。"""
    global _conn, _schema_ready
    with _lock:
        if _conn is not None:
            with suppress(Exception):  # 关连接失败不应影响测试清理
                _conn.close()
            _conn = None
        _schema_ready = False
```

`my-agent-flow/backend/packages/harness/myagentflow/knowledge/vector/sqlite_vec.py`

```python
"""向量存储：每个知识库一张普通 SQLite 表，向量用 float32 BLOB 落库，余弦在 Python 里算。"""

from __future__ import annotations

import hashlib
import math
import re
import struct
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from myagentflow.knowledge.owned.db import db

DEFAULT_EMBEDDING_DIM = 64
_VECTORS_TABLE_PREFIX = "evoflow_kb_vectors_"


class VectorStoreError(RuntimeError):
    """向量存储误用：维度不一致、dataset_id 为空等。"""


def _safe_table_name(dataset_id: str) -> str:
    """dataset_id 只允许字母数字下划线；其余字符折成下划线，避免 SQL 表名注入。"""
    safe = re.sub(r"[^A-Za-z0-9_]", "_", str(dataset_id or ""))
    if not safe:
        safe = hashlib.sha256(str(dataset_id).encode()).hexdigest()[:16]
    return f"{_VECTORS_TABLE_PREFIX}{safe}"


def _vectors_table_for(dataset_id: str) -> str:
    """返回该 dataset 的向量表名。"""
    return _safe_table_name(dataset_id)


@dataclass(frozen=True)
class RecallHit:
    """一条召回结果；score 是余弦相似度，distance = 1 - score。"""

    chunk_id: str
    distance: float
    score: float

    def as_dict(self) -> dict[str, Any]:
        """转成普通 dict，方便直接进入工具结果。"""
        return {
            "chunk_id": self.chunk_id,
            "distance": self.distance,
            "score": self.score,
        }


def _pack_vector(values: Sequence[float]) -> bytes:
    """打包成 little-endian float32 BLOB。"""
    return struct.pack(f"{len(values)}f", *values)


def _unpack_vector(blob: bytes, dim: int) -> list[float]:
    """按已知维度解包 float32 BLOB。"""
    return list(struct.unpack(f"{dim}f", blob))


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """余弦相似度；维度不等或零向量返回 0，不静默截断。"""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a <= 0 or norm_b <= 0:
        return 0.0
    return dot / (norm_a * norm_b)


class VectorStore:
    """一个 dataset 一张表的向量存储；实例绑定维度。"""

    def __init__(self, dataset_id: str, dim: int | None = None) -> None:
        if not dataset_id:
            raise VectorStoreError("dataset_id is required")
        self.dataset_id = dataset_id
        self._dim = int(dim) if dim is not None else None
        if self._dim is not None and self._dim <= 0:
            raise VectorStoreError(f"dim must be positive, got {dim}")

    @property
    def dim(self) -> int:
        """当前维度；未初始化时先按默认维度建表。"""
        if self._dim is None:
            self.init()
        return int(self._dim or DEFAULT_EMBEDDING_DIM)

    def init(self, *, name: str | None = None, embedding_model: str = "") -> int:
        """建表并返回维度；重复调用幂等。"""
        del name, embedding_model  # 本章不维护 dataset 元数据，保留签名便于后续接入
        dim = self._dim or DEFAULT_EMBEDDING_DIM
        self._dim = dim
        table = _vectors_table_for(self.dataset_id)
        with db() as conn:
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {table} (
                    chunk_id TEXT PRIMARY KEY,
                    embedding BLOB NOT NULL
                )
                """
            )
        return dim

    def insert(self, chunk_id: str, embedding: Sequence[float]) -> None:
        """写入单条向量；维度不一致直接拒绝。"""
        self.insert_many([(chunk_id, embedding)])

    def insert_many(self, items: Iterable[tuple[str, Sequence[float]]]) -> int:
        """批量写入，返回写入条数。"""
        dim = self.dim
        rows: list[tuple[str, bytes]] = []
        for chunk_id, embedding in items:
            if len(embedding) != dim:
                raise VectorStoreError(
                    f"embedding dimension mismatch for chunk {chunk_id}: expected {dim}, got {len(embedding)}"
                )
            rows.append((str(chunk_id), _pack_vector(embedding)))
        if not rows:
            return 0
        table = _vectors_table_for(self.dataset_id)
        with db() as conn:
            conn.executemany(
                f"INSERT OR REPLACE INTO {table} (chunk_id, embedding) VALUES (?, ?)",
                rows,
            )
        return len(rows)

    def delete(self, chunk_id: str) -> None:
        """删除单条向量；不存在时是 no-op。"""
        self.delete_many([chunk_id])

    def delete_many(self, chunk_ids: Iterable[str]) -> int:
        """批量删除，返回实际删除条数。"""
        ids = [str(chunk_id) for chunk_id in chunk_ids]
        if not ids:
            return 0
        table = _vectors_table_for(self.dataset_id)
        with db() as conn:
            cursor = conn.executemany(
                f"DELETE FROM {table} WHERE chunk_id = ?",
                [(chunk_id,) for chunk_id in ids],
            )
        return int(cursor.rowcount or 0)

    def delete_by_dataset(self) -> int:
        """清空该 dataset 的全部向量。"""
        table = _vectors_table_for(self.dataset_id)
        with db() as conn:
            cursor = conn.execute(f"DELETE FROM {table}")
        return int(cursor.rowcount or 0)

    def recall(
        self, query_embedding: Sequence[float], *, top_k: int = 5
    ) -> list[RecallHit]:
        """按余弦相似度召回 top_k；维度不一致直接报错。"""
        dim = self.dim
        if len(query_embedding) != dim:
            raise VectorStoreError(
                f"query embedding dimension mismatch: expected {dim}, got {len(query_embedding)}"
            )
        table = _vectors_table_for(self.dataset_id)
        with db() as conn:
            rows = conn.execute(f"SELECT chunk_id, embedding FROM {table}").fetchall()
        hits: list[RecallHit] = []
        for chunk_id, blob in rows:
            score = _cosine(query_embedding, _unpack_vector(blob, dim))
            hits.append(
                RecallHit(chunk_id=str(chunk_id), distance=1.0 - score, score=score)
            )
        hits.sort(key=lambda hit: hit.distance)
        return hits[: max(1, int(top_k))]
```

### 按顺序保存本章文件

即使相同文本已经命中缓存，新调用指定的维度仍需校验。调用方也不能通过修改返回向量污染缓存。

`my-agent-flow/backend/tests/knowledge/test_cached_dimension.py`

```python
import asyncio

import pytest
from myagentflow.knowledge.embedding import registry
from myagentflow.knowledge.embedding.base import (
    EmbeddingDimensionError,
    clear_embedding_cache,
)


def test_cached_vector_obeys_request_dimension_and_is_not_shared():
    clear_embedding_cache()
    initial = asyncio.run(registry.get_embedding("缓存"))
    expected = list(initial)
    initial[0] += 1
    assert asyncio.run(registry.get_embedding("缓存")) == expected
    with pytest.raises(EmbeddingDimensionError):
        asyncio.run(registry.get_embedding("缓存", expected_dim=len(expected) + 1))
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch05_02_vector.py -q
```

手工可预测的向量排第一，错维失败。准备三个有标准答案的查询，对每个记录期望片段，计算 recall@1 和 recall@3。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch05_02_vector.py`

```python
"""一、文件说明
    第 5 部分第 2 章：离线 Embedding、LRU 缓存、向量写入与余弦召回。

二、覆盖
    test_local_embedding_is_deterministic()     同文本同向量且已归一化。
    test_embedding_cache_skips_second_backend_call() 第二次调用只走缓存。
    test_vector_store_recall_orders_hits()       余弦召回按相似度排序。
    test_vector_store_rejects_dimension_mismatch() 写入/查询维度不一致要拒绝。

三、运行
    uv run pytest tests/chapters/test_ch05_02_vector.py -q
"""

from __future__ import annotations

import asyncio

import pytest
from myagentflow.config.paths import reset_paths_cache
from myagentflow.knowledge.embedding import registry
from myagentflow.knowledge.embedding.base import clear_embedding_cache
from myagentflow.knowledge.embedding.local_provider import LocalEmbeddingProvider
from myagentflow.knowledge.owned.db import reset_db_state_for_tests
from myagentflow.knowledge.vector.sqlite_vec import VectorStore, VectorStoreError


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    """每个用例独立的 SQLite 数据目录。"""
    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path))
    reset_paths_cache()
    reset_db_state_for_tests()
    clear_embedding_cache()
    yield tmp_path
    reset_db_state_for_tests()
    reset_paths_cache()

def test_local_embedding_is_deterministic():
    """同文本两次向量化结果一致，且 L2 范数为 1。"""
    provider = LocalEmbeddingProvider(registry.get_embedding_config())
    first = provider.embed_sync("FTS5 向量检索 knowledge")
    second = provider.embed_sync("FTS5 向量检索 knowledge")
    assert first == second
    assert len(first) == 64
    assert abs(sum(value * value for value in first) - 1.0) < 1e-9

def test_embedding_cache_skips_second_backend_call(monkeypatch):
    """相同文本第二次调用命中缓存，不再请求 provider。"""

    class FakeProvider:
        """记录批次数的最小替身。"""

        model_name = "fake-embedding"

        def __init__(self) -> None:
            self.calls = 0

        async def embed_batch(self, texts):
            """返回固定向量并累计调用次数。"""
            self.calls += 1
            return [[1.0, 0.0] for _ in texts]

    fake = FakeProvider()
    monkeypatch.setattr(registry, "_resolve_provider", lambda config: fake)
    config = registry.get_embedding_config()
    first = asyncio.run(registry.get_embeddings(["a", "b"], config))
    second = asyncio.run(registry.get_embeddings(["a", "b"], config))
    assert first == second
    assert fake.calls == 1

def test_vector_store_recall_orders_hits(data_dir):
    """查询向量与 c1 同向，召回第一条应是 c1，score 接近 1。"""
    store = VectorStore("vec-a", dim=3)
    store.init()
    store.insert_many([("c1", [1.0, 0.0, 0.0]), ("c2", [0.0, 1.0, 0.0])])
    hits = store.recall([1.0, 0.0, 0.0], top_k=2)
    assert [hit.chunk_id for hit in hits] == ["c1", "c2"]
    assert hits[0].score == pytest.approx(1.0)

def test_vector_store_rejects_dimension_mismatch(data_dir):
    """写入 2 维向量到 3 维表时报错，不静默补齐。"""
    store = VectorStore("vec-b", dim=3)
    store.init()
    with pytest.raises(VectorStoreError):
        store.insert("bad", [1.0, 0.0])
    with pytest.raises(VectorStoreError):
        store.recall([1.0, 0.0])
```

### 给两个配置读取入口注入同一种错误，核对它们都保留失败原因

创建独立回归测试。

`my-agent-flow/backend/tests/chapters/test_embedding_config_error.py`

```python
"""一、文件说明
    区分没有配置 embedding 模型与配置文件读取失败。
二、覆盖
    test_configuration_errors_propagate  读取或按名称查找均须保留原错误。
三、运行
    uv run pytest tests/chapters/test_embedding_config_error.py -q
"""
from unittest.mock import Mock

import pytest
from myagentflow.knowledge.embedding import registry


@pytest.mark.parametrize("entry,args", [("get_embedding_config", ()), ("resolve_embedding_model_config", ("local",))])
def test_configuration_errors_propagate(entry, args, monkeypatch):
    """配置有错误时不能静默换模型或把它当成名称未命中。"""
    monkeypatch.setattr(registry, "get_app_config", Mock(side_effect=ValueError("invalid config")))
    with pytest.raises(ValueError, match="invalid config"):
        getattr(registry, entry)(*args)
```

在 `my-agent-flow/backend` 运行。

```bash
uv run pytest tests/chapters/test_embedding_config_error.py -q
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/knowledge/test_cached_dimension.py tests/chapters/test_ch05_02_vector.py tests/chapters/test_embedding_config_error.py -q
```

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch05_02_vector.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

离线 provider 验证接口和确定性。真实 embedding 模型的语义召回、批量限流、重建与检索质量需要独立验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
