# 第 06.3 章　Owned Knowledge 与知识地图



[章节目录](../README.md#章节) · [agent_learning · 知识库隔离与检索策略](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/04_retrieval_strategies.md)

**知识点**　知识库可见性先限定候选来源，混合检索再组合稀疏、向量或图上的候选。最终回答可带引用用于复核。

**动手观察**　先找 06 篇的无命中分支，再查原仓 Owned Knowledge 的可见性检查。记录同一查询用不同身份为什么可能返回不同候选。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

把自有文档的所有权、来源与图关系串进一次检索。

- 库 ID 划定访问范围，文档 ID 区分同名来源，chunk ID 对应可引用片段。
- 知识图谱的边与向量相似度各表达一种关系。

## 2. 最小调用链

原仓从 Owned Knowledge 路由进入 service，读 kb_visible_to_principal、上传和 ask/search。再从知识图库代码取一条三元组沿边追到展示数据。

**EvoFlow 阅读顺序**

1. [`create_base`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/knowledge_owned.py#L161)
2. [`kb_visible_to_principal`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/owned/service.py#L575)
3. [`ask`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/owned/service.py#L2250)
4. [`h:knowledge/owned/kg.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/owned/kg.py)

### 本章实现：03-Owned Knowledge 与知识地图 {#implementation}

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/knowledge/owned/kg.py` 创建或修改 `add_triples`，将紧接着的代码写入该模块；从仓库根目录运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_ch05_03_owned.py -q`，确认两个实体一条边；graph_payload 的 nodes/edges 与 stats 对得上。


my-agent-flow/backend/packages/harness/myagentflow/knowledge/owned/kg.py

```python
def add_triples(
    kb_id: str,
    triples: list[tuple[str, str, str]],
    *,
    chunk_id: str | None = None,
) -> dict[str, int]:
    """批量写 ``(src, rel, dst)``，返回节点触碰次数与边新增次数。"""
    nodes = 0
    edges = 0
    for src, rel, dst in triples:
        src_name = _norm_name(src)
        dst_name = _norm_name(dst)
        if not src_name or not dst_name or src_name == dst_name:
            continue
        source = upsert_node(kb_id, src_name, chunk_id=chunk_id)
        target = upsert_node(kb_id, dst_name, chunk_id=chunk_id)
        nodes += 2
        upsert_edge(kb_id, source["id"], target["id"], rel)
        edges += 1
    return {"nodesTouched": nodes, "edgesAdded": edges}
```

## 3. 仿写与练习

用仿写用例建立不同 owner scope 的库，在其中一库上传 Markdown 并写一条实体关系，记录库、文档、片段 ID。对照原仓 kb_visible_to_principal 的 principal 分支和 ask 的来源返回。

仿写代码对照见 [`h:knowledge/owned/service.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/owned/service.py)、[`h:knowledge/owned/kg.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/owned/kg.py)、[`t:test_ch05_03_owned.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch05_03_owned.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch05_03_owned.py -q
```

能列出允许访问范围内的库，导入产生 chunks，关系图显示预期节点与边。产品验收再加未授权查询和含来源回答。

## 5. 完整化

仿写仓这组用例证明所有权过滤、切块与图存储。原仓的问答入口、知识地图与问答界面各有自己的契约。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
