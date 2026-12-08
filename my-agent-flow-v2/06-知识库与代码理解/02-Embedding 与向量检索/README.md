# 第 06.2 章　Embedding 与向量检索



[章节目录](../README.md#章节) · [agent_learning · Embedding 和相似度](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/03_embeddings_vectordb.md)

**知识点**　向量检索要让文档与查询使用一致的向量空间，候选再按相似度或过滤策略筛选；教学实验先用词重叠展示候选排序。

**动手观察**　在 06 篇比较 tests 与 publishing 是否命中同段，再用仿写向量测试核对召回排序、缓存和维度校验的断言。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

把文档片段变成向量，并解释命中顺序和失败原因。

- Embedding 将查询和片段映射到同一向量空间。
- 维度相同仍需用同一模型。
- top-k 是返回窗口，recall@k 以已标注的相关项计算。

## 2. 最小调用链

原仓的 process_file 取数据集模型和维度，写 chunk，再写向量，最后标 ready。查询从知识库 service.search 沿向量存储读取命中。

**EvoFlow 阅读顺序**

1. [`process_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/processor.py#L40)
2. [`h:knowledge/embedding/registry.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/embedding/registry.py)
3. [`VectorStore`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L83)
4. [`search`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/service.py#L534)

### 本章实现：02-Embedding 与向量检索 {#implementation}

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/knowledge/embedding/local_provider.py` 创建或修改 `embed_sync`，将紧接着的代码写入该模块；从仓库根目录运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_ch05_02_vector.py -q`，确认同文本两次向量化结果一致，且 L2 范数为 1。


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

## 3. 仿写与练习

先构造同维的三个小向量，观察查询的 top1。再读仿写的本地 embedding 和缓存测试，用不同维度写入并对照拒绝断言。读原仓的 processor 和 VectorStore，标出正文向量与摘要向量各自的来源。

仿写代码对照见 [`h:knowledge/embedding/local_provider.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/embedding/local_provider.py)、[`h:knowledge/vector/sqlite_vec.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/vector/sqlite_vec.py)、[`t:test_ch05_02_vector.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch05_02_vector.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch05_02_vector.py -q
```

手工可预测的向量排第一，错维失败。准备三个有标准答案的查询，对每个记录期望片段，计算 recall@1 和 recall@3。

## 5. 完整化

离线 provider 验证接口和确定性。真实 embedding 模型的语义召回、批量限流、重建与检索质量需要独立验证。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
