# 第 06.2 章　Embedding 与向量检索

[章节目录](../README.md#章节) · [agent_learning · Embedding 和相似度](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/03_embeddings_vectordb.md)

**知识点**　向量检索要让文档与查询使用一致的向量空间，候选再按相似度或过滤策略筛选；教学实验先用词重叠展示候选排序。

**动手观察**　在 06 篇比较 tests 与 publishing 是否命中同段，再用仿写向量测试核对召回排序、缓存和维度校验的断言。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 02.2 章建好 `backend/packages/harness/myagentflow/memory/injection.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── knowledge/
    │               └── embedding/
    │                   └── local_provider.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch05_02_vector.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

把文档片段变成向量，并解释命中顺序和失败原因。

- Embedding 将查询和片段映射到同一向量空间。
- 维度相同仍需用同一模型。
- top-k 是返回窗口，recall@k 以已标注的相关项计算。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`process_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/processor.py#L40) → [`h:knowledge/embedding/registry.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/embedding/registry.py) → [`VectorStore`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L83) → [`search`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/service.py#L534)

先修知识与实验：[agent_learning · Embedding 和相似度](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/03_embeddings_vectordb.md) · [篇级代码](../../06-%E7%9F%A5%E8%AF%86%E5%BA%93%E4%B8%8E%E4%BB%A3%E7%A0%81%E7%90%86%E8%A7%A3/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

原仓的 process_file 取数据集模型和维度，写 chunk，再写向量，最后标 ready。查询从知识库 service.search 沿向量存储读取命中。

**EvoFlow 阅读顺序**

1. [`process_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/processor.py#L40)
2. [`h:knowledge/embedding/registry.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/embedding/registry.py)
3. [`VectorStore`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L83)
4. [`search`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/service.py#L534)

### 3.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/knowledge/embedding/local_provider.py` 创建或修改 `embed_sync`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch05_02_vector.py -q`，确认同文本两次向量化结果一致，且 L2 范数为 1。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/embedding/local_provider.py

```python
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
```

先构造同维的三个小向量，观察查询的 top1。再读仿写的本地 embedding 和缓存测试，用不同维度写入并对照拒绝断言。读原仓的 processor 和 VectorStore，标出正文向量与摘要向量各自的来源。

仿写代码对照见 [`h:knowledge/embedding/local_provider.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/embedding/local_provider.py)、[`h:knowledge/vector/sqlite_vec.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/vector/sqlite_vec.py)、[`t:test_ch05_02_vector.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch05_02_vector.py)。

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch05_02_vector.py -q
```

手工可预测的向量排第一，错维失败。准备三个有标准答案的查询，对每个记录期望片段，计算 recall@1 和 recall@3。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch05_02_vector.py`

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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch05_02_vector.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

离线 provider 验证接口和确定性。真实 embedding 模型的语义召回、批量限流、重建与检索质量需要独立验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
