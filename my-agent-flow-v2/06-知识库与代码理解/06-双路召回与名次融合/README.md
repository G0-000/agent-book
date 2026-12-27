# 第 06.6 章　双路召回与名次融合

[本篇目录](../README.md#章节) · [前置实验 06.5](../05-检索标注与离线评估/README.md) · [检索知识导读](../../知识进阶/06-从切块到检索评估.md)

## 先问哪张表有证据

档案里同时出现了 `RainTick` 和 `rain_tick`，前者采样，后者归档。用“rain_tick 的周报哪天生成”查原文时，完整标识符是有力线索。换成“寒潮过去，测风仪还会重新工作吗”，原文只说“回暖后恢复”。词项可能全错开，向量提供第二种排序，但 06.2 的本地哈希向量也会因为碰撞而误召。目标是能解释某个片段为何上榜，能检查本该返回的片段在哪一步消失。

1. 从管理入口 `recall` 的 `mode="hybrid"` 开始。入口校验问题、选库、调用 Owned 的 `search`，随后跨库汇集并按查询匹配再排。管理入口默认 fulltext 映射为 keyword。教学查询从 06.3 的身份和可见库列表开始。[入口](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/admin/knowledge.py#L266) · [模式分派](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/knowledge/owned/service.py#L3137)
2. 在 `search_keyword` 里跟进 FTS5 MATCH、BM25 排序、中文短语 LIKE 补召和同 ID 汇总。在 `search_vector` 里跟进按库与维度查向量索引、无该索引时扫描向量 BLOB 算余弦。只有库配置了向量才走向量路。FTS5 的 BM25 数值越小匹配越好；本课的词项覆盖率与余弦均以大值优先，但含义、分布仍不同。[词项](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/knowledge/owned/retrieve.py#L118) · [向量](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/knowledge/owned/retrieve.py#L204) · [FTS5 手册](https://www.sqlite.org/fts5.html#the_bm25_function)
3. 读 `rrf_fuse` 怎样用同一 chunk_id 合并贡献。上游混合调用给词项权重 1.8、向量权重 0.65，还叠加词项强度。旧笔记“混合检索：向量 + 关键词”用加权原始分，依赖尺度与文档键对齐。本章保留两张排名表，采用可手算的等权纯 RRF；权限、拒答、名次分别验收。[上游融合](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/knowledge/owned/retrieve.py#L308) · [调用权重](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/knowledge/owned/service.py#L3276) · [旧笔记](../../../agent-learning/chapter_rag/04_retrieval_strategies.md)

**手算。** 平滑常数 C=1，词项名次 [a,a,b]，向量名次 [b,c]。一路内先按首次出现去重，名次从 1 重新连续编号。a 只得 1/2；b 得 1/3 + 1/2 = 5/6；c 得 1/3。最终是 b、a、c。若只有一路有结果，该路顺序保留；两路都空则空返。同分按稳定片段 ID 升序。C=60 时，两路第二名得 2/62，超过只在一路排第一的 1/61。如果每路只取第一名，第二名就永远无法翻上来。这说明输出数 k 与参与融合的每路候选数 pool 必须分开。[RRF 定义](https://learn.microsoft.com/en-us/azure/search/hybrid-search-ranking)

**先选库，再查表。** 文档 ID 加原文字符区间组成片段键；相同文字出现在两份文档中仍可独立追溯。两路共享这一键，标签表按同一键计分。建索引时每库单独存词项倒排与向量。查询只能访问所属身份可读的表：实验中 visitor 可读 public，crew 可读 public 与 crew，其他身份空返。若先在所有库上取前一条再删私有项，私有第一名已把公共第二名挤掉；只检查最终结果有没有私有 ID 发现不了这个错误。

**拒答。** 词项路至少需要一个真实命中，门槛检查命中词占比；向量路用余弦门槛。门槛筛完才给两路名次计票，两路都空才空返。C=60 时，即使同块两路都排第一，也只得 2/61，约 0.0328。用余弦门槛 0.4 筛融合分会把这样的块也丢掉。空返是检索层决定，引用是否支持固定拟答仍须另算。

## 动手实现 {#implementation}

从 06.5 章末的 `my-agent-flow/backend` 开始。目录中的 `hybrid_cases.py` 固定原文和判据；`hybrid_search.py` 建词项表并查两路；`hybrid_eval.py` 调用 06.5 的 `build_index`、`measure`、`summarize`；`tests/chapters/test_hybrid_retrieval.py` 检查可观察边界。所有查询使用本地哈希向量与临时 SQLite，逐题报告供实验者复核，内含全语料和标注。

### 一　先固定观测站原文和问题

将下列文件放在 06.5 的 `retrieval_cases.py` 旁。它含 7 份合成原文，6 道开发题和 8 道验收题。标签分别判断对问题的相关性和对固定拟答的支持。原文坐标从 0 起、左闭右开。先冻结本文件，并记录 SHA-256，然后看候选。v1 渡船题此前已经公开，只作固定回归。两套资料均未经独立人工复标。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/hybrid_cases.py

```python
"""一、文件说明
    v2 合成观测站语料与冻结标签。所有坐标按 Unicode 字符左闭右开计算。
    未独立人工复标；未列出的配对记为无关且不支持拟答。

二、目录结构
    knowledge/retrieval_cases.py   06.5 的结构与 v1 渡船题
    knowledge/hybrid_cases.py      本文件，独立的 v2 观测站题

三、关键数据
    DOCUMENTS 提供可建索引的原文；CASES 只向评估入口提供问题和判据。
"""
from myagentflow.knowledge.retrieval_cases import Case, Document, Judgment

DOCUMENTS = (
    Document("red", "public", "赤湾观测站用 RainTick 记录雨量，每十分钟采样。"),
    Document("archive", "public", "雨量归档使用 rain_tick，每周一生成周报。"),
    Document("wind", "public", "风塔结冰时暂停采样，回暖后恢复。"),
    Document("signal", "public", "海雾预警用 AmberBell 通知渡口，解除后恢复通航。"),
    Document("dock", "public", "渡口接到海雾预警后关闭浮桥。"),
    Document("log", "crew", "北塔检修表用 ShiftLedger 记录换班，夜班在零点交接。"),
    Document("spare", "crew", "备用雨量仪 RainTick 存放在北塔二层。"),
)

CASES = (
    Case("d1", "dev", "visitor", "RainTick 采样间隔是多久？", "每十分钟采样。", (
        Judgment("red:0-28", True, True, "标出了采样间隔。"),
    )),
    Case("d2", "dev", "crew", "ShiftLedger 记什么？", "记录换班。", (
        Judgment("log:0-32", True, True, "值班表说明用途。"),
    )),
    Case("d3", "dev", "visitor", "海雾预警的短信资费？", "短信免费。", (
        Judgment("signal:0-29", False, False, "说明通知对象，未写收费。"),
    )),
    Case("d4", "dev", "visitor", "冰层消融之后还会继续测风吗？", "回暖后恢复采样。", (
        Judgment("wind:0-16", True, True, "结冰与恢复是同一条规则。"),
    )),
    Case("d5", "dev", "visitor", "北塔几层放备用雨量仪？", "存放在二层。", (
        Judgment("spare:0-23", True, True, "原文有楼层，访客无权读取。"),
    )),
    Case("d6", "dev", "visitor", "周报由哪个标识符归档？", "归档标识符是 rain_tick。", (
        Judgment("archive:0-25", True, True, "写有标识符与周报。"),
    )),
    Case("a1", "accept", "visitor", "rain_tick 的周报哪天生成？", "周一生成。", (
        Judgment("archive:0-25", True, True, "下划线标识符对应归档任务。"),
        Judgment("red:0-28", False, False, "相似名字用于采样。"),
    )),
    Case("a2", "accept", "visitor", "海雾预警如何通知，渡口收到后做什么？", "用 AmberBell 通知渡口。", (
        Judgment("signal:0-29", True, True, "指定通知工具。"),
        Judgment("dock:0-14", True, False, "只给出关闭浮桥的动作。"),
    )),
    Case("a3", "accept", "crew", "备用雨量仪在哪里？", "北塔二层。", (
        Judgment("spare:0-23", True, True, "值班员可读存放位置。"),
    )),
    Case("a4", "accept", "visitor", "备用雨量仪在哪里？", "北塔二层。", (
        Judgment("spare:0-23", True, True, "同题同证据，访客不可读。"),
    )),
    Case("a5", "accept", "visitor", "AmberBell 的购置价格是多少？", "购置费五百元。", (
        Judgment("signal:0-29", False, False, "提到同一标识符但没有价格。"),
    )),
    Case("a6", "accept", "visitor", "寒潮过去，测风仪还会重新工作吗？", "回暖后恢复采样。", (
        Judgment("wind:0-16", True, True, "为结冰停测后的同义改写。"),
    )),
    Case("a7", "accept", "visitor", "音乐会在哪一天举行？", "周日举行。", ()),
    Case("a8", "accept", "crew", "夜班几时交接？", "夜班上午十点交接。", (
        Judgment("log:0-32", True, False, "零点交接，反驳拟答。"),
    )),
)
```

### 二　先写倒排表和纯 RRF

连续基本汉字切相邻二元组，例如“海雾警”得到“海雾”“雾警”。单独出现的汉字保留为单词项；所以单字查询也可能漏掉长词。ASCII 字母数字与下划线整段保留、折叠大小写；`RainTick` 与 `rain_tick` 仍是不同词。对重复词只记一次，词频、逆文档频率及同义词均未建模。查询逐个读倒排项，分子是该块命中的不同查询词数，分母是查询的不同词数。未命中任何词的块不进词项池。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/hybrid_search.py

```python
"""一、文件说明
    对已经切好的片段分别建词项索引、查询已有向量表；在可见范围内融合两张名次表。

二、目录结构
    knowledge/vector/sqlite_vec.py    06.2 的按库向量表
    knowledge/owned/service.py        06.3 的可见库目录
    knowledge/hybrid_search.py        本文件，词项候选和 RRF
    knowledge/hybrid_eval.py          临时建库、运行比较与计分

三、关键方法
    terms / KeywordIndex.search       从连续汉字、ASCII 标识符生成词项并查倒排表
    rrf                               按稳定片段 ID 汇总两路倒数名次
    HybridIndex.search                按身份选库，再召回、截候选池、筛证据和融合
"""
import re
from collections import Counter, defaultdict
from typing import NamedTuple

from myagentflow.knowledge.owned.service import list_bases


class Hit(NamedTuple):
    """一个片段在本路的分值，chunk 为文档 ID 和原文区间组成的稳定键。"""

    chunk: str
    score: float


def terms(text):
    """连续汉字切相邻二元组，孤立汉字保留；ASCII 单词、数字、下划线连写保持整体。"""
    result = set()
    for token in re.findall(r"[一-鿿]+|[A-Za-z0-9_]+", text):
        if "一" <= token[0] <= "鿿" and len(token) > 1:
            result.update(token[i:i + 2] for i in range(len(token) - 1))
        else:
            result.add(token.casefold())
    return result


def ordered(scores, limit):
    """同分按稳定 ID 升序决胜，再取前 limit 个。"""
    hits = [Hit(key, value) for key, value in scores.items()]
    return sorted(hits, key=lambda hit: (-hit.score, hit.chunk))[:limit]


class KeywordIndex:
    """一份倒排表只包含一个知识库的正文，可独立选择和查询。"""

    def __init__(self):
        """每个词指向包含它的片段 ID 集合。"""
        self.postings = defaultdict(set)

    def add(self, chunk, text):
        """一次建库时将片段登记到每个不同词项下面。"""
        for token in terms(text):
            self.postings[token].add(chunk)

    def search(self, query_terms):
        """只访问查询词对应的倒排项；以命中查询词占比计分。"""
        counts = Counter()
        for token in query_terms:
            counts.update(self.postings.get(token, ()))
        return {key: count / len(query_terms) for key, count in counts.items()}


def rrf(keyword_ids, vector_ids, *, k, smoothing=60):
    """各路先按首次出现去重并紧排名次，每块在每一路最多投一票。"""
    if k < 1 or smoothing < 0:
        raise ValueError("k 必须为正，平滑常数不能为负")
    scores = defaultdict(float)
    for ranking in (keyword_ids, vector_ids):
        for rank, chunk in enumerate(dict.fromkeys(ranking), 1):
            scores[chunk] += 1 / (smoothing + rank)
    return ordered(scores, k)
```

先在这一阶段用三块手算例跑一次。输出首项为 b，末项为 c。

```bash
uv run python -c "from myagentflow.knowledge.hybrid_search import rrf; h=rrf(['a','a','b'],['b','c'],k=3,smoothing=1); assert [x.chunk for x in h]==['b','a','c']; print(h)"
```

### 三　接入可见库与两个候选池

追加到同一文件。给定可信实验身份后只遍历可见库。小样本向量路取每个可见库全量，再按分数、ID 一起排序，避免底层按插入顺序截掉并列片段。每路取 pool，保存未经门槛过滤的池供诊断；阈值筛选后的两张列表用于 RRF，最后才取 k。扩大 pool 能保留双路次名，代价是更多读表与排序工作。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/hybrid_search.py

```python


class HybridIndex:
    """将 06.5 建好的坐标目录和向量库，与同一批片段的词项表配对。"""

    def __init__(self, catalog, stores, embed):
        """索引阶段只消费原文与范围。两路不接收问题集或标注。"""
        self.stores = stores
        self.embed = embed
        self.keyword = {kb: KeywordIndex() for kb in stores}
        self.sizes = Counter()
        for key, block in catalog.items():
            kb = "kb_eval_" + block["scope"]
            self.keyword[kb].add(key, block["text"])
            self.sizes[kb] += 1

    def search(self, actor, query, *, k, pool, keyword_min, vector_min=0.4):
        """在两种实验身份的可见库内查询，输出可回放的候选池、单路和融合结果。"""
        if k < 1 or pool < k:
            raise ValueError("要求 1 <= k <= pool")
        if not 0 <= keyword_min <= 1 or not -1 <= vector_min <= 1:
            raise ValueError("词项门槛须在 [0,1]，余弦门槛须在 [-1,1]")
        keyword_scores, vector_scores = {}, {}
        query_terms = terms(query)
        if actor in ("visitor", "crew") and query_terms:
            vector = self.embed(query)
            for base in list_bases(actor):
                kb = base["kbId"]
                if kb not in self.stores:
                    continue
                keyword_scores.update(self.keyword[kb].search(query_terms))
                # 先取本库所有并列候选，保证 ID 决胜发生在全局池截断之前。
                if any(vector):
                    for hit in self.stores[kb].recall(vector, top_k=self.sizes[kb]):
                        vector_scores[hit.chunk_id] = hit.score
        keyword_pool = ordered(keyword_scores, pool)
        vector_pool = ordered(vector_scores, pool)
        words = [hit for hit in keyword_pool if hit.score >= keyword_min]
        vectors = [hit for hit in vector_pool if hit.score >= vector_min]
        return {
            "keyword_pool": keyword_pool,
            "vector_pool": vector_pool,
            "vector": vector_pool[:k],
            "vector_gate": vectors[:k],
            "keyword": words[:k],
            "rrf": rrf([h.chunk for h in words], [h.chunk for h in vectors], k=k),
        }
```

### 四　逐题查询之后再读判据

建库只传原文；检索只传身份、问题与参数。下列命令入口收到两路结果后，才将标注与独立可读范围取交集。输出 `catalog` 可按坐标回查原文，`hits` 含池及排序，`metrics` 给出逐题 Recall、倒数名次、无答案、首引支持和泄露数。`vector` 重放 06.5 默认基线；额外的 `vector_gate` 帮助判断差异来自证据门槛还是融合。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/hybrid_eval.py

```python
"""一、文件说明
    在独立临时目录比较向量、词项和纯 RRF，保存候选池、坐标、分母与每题误差。

二、目录结构
    knowledge/hybrid_cases.py      冻结的 v2 观测站合成题
    knowledge/retrieval_eval.py    06.5 的索引、逐题计分和分母
    knowledge/hybrid_search.py     仅依赖正文和可见库的排序器
    knowledge/hybrid_eval.py       本文件，命令行实验

三、关键方法
    evaluate   先查索引，随后用可见标签计算各路指标，并核对中间池
    main       指定数据集与冻结门槛，用临时 SQLite 和本地向量重放
"""
import argparse
import json
import os
from tempfile import TemporaryDirectory

from myagentflow.knowledge import hybrid_cases, retrieval_cases
from myagentflow.knowledge.embedding.local_provider import LocalEmbeddingProvider
from myagentflow.knowledge.hybrid_search import HybridIndex
from myagentflow.knowledge.owned.db import reset_db_state_for_tests
from myagentflow.knowledge.retrieval_eval import build_index, measure, summarize

MODES = ("vector", "keyword", "rrf", "vector_gate")


def evaluate(dataset, split, k, pool, keyword_min):
    """按坐标保留原文、池与最终名次，计分标签从不传入 search。"""
    data = {"v1": retrieval_cases, "v2": hybrid_cases}[dataset]
    embed = LocalEmbeddingProvider(None).embed_sync
    catalog, stores = build_index(embed, data.DOCUMENTS)
    index = HybridIndex(catalog, stores, embed)
    rows = []
    for case in data.CASES:
        if case.split != split:
            continue
        results = index.search(case.actor, case.query, k=k, pool=pool, keyword_min=keyword_min)
        allowed = {key for key, item in catalog.items()
                   if item["scope"] in retrieval_cases.READABLE[case.actor]}
        if any(j.chunk not in catalog for j in case.judgments):
            raise ValueError(f"{case.key} 的标注坐标已失效")
        gold = {j.chunk for j in case.judgments if j.relevant} & allowed
        support = {j.chunk for j in case.judgments if j.supports} & allowed
        rows.append({
            "key": case.key, "actor": case.actor, "query": case.query, "claim": case.claim,
            "gold": sorted(gold), "supporting": sorted(support),
            "hits": {name: [{"rank": n, "chunk": h.chunk, "score": h.score} for n, h in enumerate(hits, 1)]
                     for name, hits in results.items()},
            "metrics": {mode: measure([h.chunk for h in results[mode]], gold, allowed, support)
                        for mode in MODES},
            "pool_leaks": sum(h.chunk not in allowed for name in ("keyword_pool", "vector_pool")
                              for h in results[name]),
        })
    return {
        "dataset": dataset, "split": split, "k": k, "pool": pool, "keyword_min": keyword_min,
        "vector_min": 0.4, "smoothing": 60, "catalog": catalog, "rows": rows,
        "summary": {mode: summarize([row["metrics"][mode] for row in rows]) for mode in MODES},
        "pool_leaks": sum(row["pool_leaks"] for row in rows),
    }


def main():
    """单次命令建临时库；输出含全部实验文档的审计报告，仅用于本地评测。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=("v1", "v2"), required=True)
    parser.add_argument("--split", choices=("dev", "accept"), required=True)
    parser.add_argument("--keyword-min", type=float, required=True)
    parser.add_argument("--k", type=int, default=2)
    parser.add_argument("--pool", type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.k <= args.pool or not 0 <= args.keyword_min <= 1:
        parser.error("要求 1 <= k <= pool，词项门槛须在 [0,1]")
    with TemporaryDirectory() as directory:
        os.environ["MYAF_DATA_DIR"] = directory
        os.environ["MYAF_OFFLINE_TOKEN_COUNT"] = "1"
        try:
            report = evaluate(args.dataset, args.split, args.k, args.pool, args.keyword_min)
        finally:
            reset_db_state_for_tests()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
```

### 五　用反例检查名次与访问范围

先读 `test_visible_tables_before_top_one`。值班员搜同一句会把私库排第一；访客如果访问任一私索引，测试立即失败。再读池深实验：控制两路分歧，在实际向量表和词项倒排表上把 pool 从 1 改为 2，双路第二名升到首位。最后把全部标注清空：指标分母变化，候选池、分数与次序逐题相同。

my-agent-flow/backend/tests/chapters/test_hybrid_retrieval.py

```python
"""一、文件说明
    验证 06.6 的名次融合、可见索引、证据门槛与冻结标注边界。

二、覆盖
    手算各路贡献，制造同分、重复、空池和私库独占首名；重放真实命令检查坐标。

三、运行
    在 my-agent-flow/backend 执行 uv run pytest tests/chapters/test_hybrid_retrieval.py -q。
"""
import json
import os
import subprocess
import sys
from dataclasses import replace

import pytest
from myagentflow.config.paths import reset_paths_cache
from myagentflow.knowledge import hybrid_cases
from myagentflow.knowledge.embedding.local_provider import LocalEmbeddingProvider
from myagentflow.knowledge.hybrid_eval import MODES, evaluate
from myagentflow.knowledge.hybrid_search import (
    Hit,
    HybridIndex,
    KeywordIndex,
    rrf,
    terms,
)
from myagentflow.knowledge.owned.db import reset_db_state_for_tests
from myagentflow.knowledge.retrieval_cases import Document
from myagentflow.knowledge.retrieval_eval import build_index


@pytest.fixture
def fresh_db(tmp_path, monkeypatch):
    """每个实验使用独立知识库；释放连接并清理路径缓存，避免与其他章节共享。"""
    reset_db_state_for_tests()
    reset_paths_cache()
    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MYAF_OFFLINE_TOKEN_COUNT", "1")
    yield
    reset_db_state_for_tests()
    reset_paths_cache()


def test_rrf_manual_duplicates_and_ties():
    """手算 C=1 时 b 双路得 5/6；重复不能多投一票或挤掉后项名次。"""
    assert rrf(["a", "a", "b"], ["b", "b", "c"], k=3, smoothing=1) == [
        Hit("b", 1 / 3 + 1 / 2), Hit("a", 1 / 2), Hit("c", 1 / 3)]
    assert rrf(["z", "a"], ["a", "z"], k=1)[0].chunk == "a"
    assert rrf([], [], k=2) == []
    assert rrf(["a"], [], k=20) == [Hit("a", 1 / 61)]


def test_postings_for_chinese_and_identifiers():
    """中文相邻二元组和整个 ASCII 标识符都可命中；重复词、符号和下划线有明确边界。"""
    assert terms("海雾警 海雾 雨 RainTick rain_tick") == {"海雾", "雾警", "雨", "raintick", "rain_tick"}
    words = KeywordIndex()
    words.add("z:0-2", "海雾")
    words.add("a:0-8", "RainTick")
    assert words.search(terms("雨量")) == {}
    assert words.search(terms("rain_tick")) == {}
    assert words.search(terms("RAINTICK 海雾")) == {"z:0-2": 0.5, "a:0-8": 0.5}


def test_visible_tables_before_top_one(fresh_db, monkeypatch):
    """私库为双路独占首名，访客和空身份均不能查询私索引，候选池为一仍保留公共项。"""
    docs = (Document("pub", "public", "signal extra"), Document("secret", "crew", "signal beacon"))
    embed = LocalEmbeddingProvider(None).embed_sync
    catalog, stores = build_index(embed, docs)
    index = HybridIndex(catalog, stores, embed)
    search = {"k": 1, "pool": 1, "keyword_min": 0.0, "vector_min": -1}
    priv = "secret:0-13"
    crew = index.search("crew", "signal beacon", **search)
    assert all([h.chunk for h in hits] == [priv] for hits in crew.values())

    def forbidden(*args, **kwargs):
        """私库即使只读候选也会使测试失败。"""
        pytest.fail("查询了未授权的库")

    monkeypatch.setattr(index.keyword["kb_eval_crew"], "search", forbidden)
    monkeypatch.setattr(stores["kb_eval_crew"], "recall", forbidden)
    visitor = index.search("visitor", "signal beacon", **search)
    assert all([h.chunk for h in hits] == ["pub:0-12"] for hits in visitor.values())
    for actor in ("", "unknown"):
        assert all(not hits for hits in index.search(actor, "signal beacon", **search).values())


def test_global_ties_gates_and_limits(fresh_db):
    """反序插入的并列项跨库按 ID 决胜；池可大于语料，标点、无词项与拒答可区分。"""
    docs = (Document("z", "public", "same"), Document("b", "crew", "same"),
            Document("a", "public", "same"))
    embed = LocalEmbeddingProvider(None).embed_sync
    catalog, stores = build_index(embed, docs)
    index = HybridIndex(catalog, stores, embed)
    small = index.search("crew", "same", k=1, pool=1, keyword_min=1)
    assert all([h.chunk for h in hits] == ["a:0-4"] for hits in small.values())
    wide = index.search("crew", "same", k=1, pool=8, keyword_min=1)
    assert [h.chunk for h in wide["vector_pool"]] == ["a:0-4", "b:0-4", "z:0-4"]
    assert wide["vector_pool"] == wide["keyword_pool"]
    assert len(wide["rrf"]) == 1
    assert all(not hits for hits in index.search("crew", "！？", k=1, pool=1, keyword_min=0).values())
    miss = index.search("crew", "unknown", k=1, pool=2, keyword_min=1, vector_min=1)
    assert len(miss["vector"]) == 1 and not miss["keyword_pool"] and not miss["rrf"]


@pytest.mark.parametrize("k,pool,cut", [(0, 1, 0), (2, 1, 0), (1, 1, float("nan")), (1, 1, 2)])
def test_invalid_limits(k, pool, cut):
    """无效 k、池深、NaN 或越界门槛必须在访问索引之前被拒绝。"""
    with pytest.raises(ValueError):
        HybridIndex({}, {}, None).search("visitor", "query", k=k, pool=pool, keyword_min=cut)


def test_changing_gold_only_changes_measurement(fresh_db, tmp_path, monkeypatch):
    """移除全部标签，逐题各路的池、顺序和分数不变；可答分母归零。"""
    before = evaluate("v2", "dev", 2, 4, 0.15)
    reset_db_state_for_tests()
    reset_paths_cache()
    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path / "second"))
    monkeypatch.setattr(hybrid_cases, "CASES", tuple(replace(c, judgments=()) for c in hybrid_cases.CASES))
    after = evaluate("v2", "dev", 2, 4, 0.15)
    assert [row["hits"] for row in before["rows"]] == [row["hits"] for row in after["rows"]]
    assert before["summary"]["rrf"]["answerable_questions"] > 0
    assert after["summary"]["rrf"]["answerable_questions"] == 0


def test_cli_reports_stable_coordinates(tmp_path):
    """重放 v2 验收入口，检查原文切片、三路及池的零泄露、每路计分分母与临时库隔离。"""
    untouched = tmp_path / "outer"
    env = dict(os.environ, MYAF_DATA_DIR=str(untouched))
    cmd = [sys.executable, "-m", "myagentflow.knowledge.hybrid_eval", "--dataset", "v2",
           "--split", "accept", "--keyword-min", "0.15"]
    report = json.loads(subprocess.check_output(cmd, env=env))
    texts = {doc.key: doc.text for doc in hybrid_cases.DOCUMENTS}
    assert not untouched.exists() and report["pool_leaks"] == 0
    for key, block in report["catalog"].items():
        assert key == f"{block['document']}:{block['start']}-{block['end']}"
        assert block["text"] == texts[block["document"]][block["start"]:block["end"]]
    for mode in MODES:
        assert report["summary"][mode]["leaked_chunks"] == 0
        assert report["summary"][mode]["no_answer_questions"] == 3
        assert report["summary"][mode]["answerable_questions"] == 5


def test_pool_depth_can_change_fused_winner(fresh_db):
    """使用给定二维向量隔离排序信号；扩大池后，两路第二名超过两个单路第一名。"""
    docs = (Document("a", "public", "signal amber extra"), Document("b", "public", "signal"),
            Document("c", "public", "gate"))
    vectors = {"signal amber extra": [0, 1], "signal": [0.8, 0.6], "gate": [1, 0],
               "signal amber": [1, 0]}
    embed = vectors.__getitem__
    catalog, stores = build_index(embed, docs)
    index = HybridIndex(catalog, stores, embed)
    narrow = index.search("visitor", "signal amber", k=1, pool=1, keyword_min=0)
    wide = index.search("visitor", "signal amber", k=1, pool=2, keyword_min=0)
    assert narrow["rrf"] == [Hit("a:0-18", 1 / 61)]
    assert wide["keyword"][0].chunk == "a:0-18" and wide["vector"][0].chunk == "c:0-4"
    assert wide["rrf"] == [Hit("b:0-6", 2 / 62)]
```

## 运行与验收

在 `my-agent-flow/backend` 按顺序执行。只在 v2 开发集比较 0.15、0.35、0.55；向量候选门槛固定为历史对照 0.4。pool=4，k=2，C=60。在零泄露配置中最大化 `((Recall@2 + MRR@2)/2 + 无答案空返率)/2`，并列取低门槛。

1. 记录三种门槛的开发结果，再冻结参数。按顺序得 0.625、0.25、0.50，选 0.15。

```bash
for t in 0.15 0.35 0.55; do uv run python -m myagentflow.knowledge.hybrid_eval --dataset v2 --split dev --keyword-min "$t"; done
```

2. 冻结后重放观测站验收题。

```bash
uv run python -m myagentflow.knowledge.hybrid_eval --dataset v2 --split accept --keyword-min 0.15
```

3. 用同一配置重放已公开的 v1 渡船固定回归。

```bash
uv run python -m myagentflow.knowledge.hybrid_eval --dataset v1 --split accept --keyword-min 0.15
```

4. 核对旧断言、手算与可见库，再比较小样本中的退步题。

```bash
uv run pytest tests/chapters/test_retrieval_eval.py tests/chapters/test_hybrid_retrieval.py -q
```

| 数据 | 策略 | Recall@2 | MRR@2 | 无答案空返 | 首引支持 | 越权 |
|---|---|---:|---:|---:|---:|---:|
| v1 固定回归 | 默认向量 | 0.90 | 0.80 | 0/3 | 2/8 | 0 |
| v1 固定回归 | 过门槛向量 | 0.40 | 0.40 | 3/3 | 2/2 | 0 |
| v1 固定回归 | 词项 | 0.80 | 0.80 | 2/3 | 2/5 | 0 |
| v1 固定回归 | RRF | 0.80 | 0.80 | 2/3 | 2/5 | 0 |
| v2 冻结后验收 | 默认向量 | 0.70 | 0.70 | 0/3 | 2/8 | 0 |
| v2 冻结后验收 | 过门槛向量 | 0.40 | 0.40 | 3/3 | 2/2 | 0 |
| v2 冻结后验收 | 词项 | 0.80 | 0.80 | 3/3 | 3/4 | 0 |
| v2 冻结后验收 | RRF | 0.80 | 0.80 | 3/3 | 3/4 | 0 |

两套各有 5 道可答题。v2 的 a2 要两块证据：默认向量漏掉通知工具，词项和融合都找到两块。v2 的 a6 问同义改写：默认向量在第二位找到风塔原文，两路过门槛后却空返。v1 的 a8 也丢失改写题，融合 Recall 从 0.90 降到 0.80。两套验收题中 RRF 与词项的返回 ID 和顺序逐题相同，无法把改善归因于融合。本章保留 06.5 默认策略。

**排查与练习。** 在开发集选一题，从原文坐标查到 `keyword_pool` 和 `vector_pool`：两池都没有，先核身份、切词与候选深度；池中有但输出无，查对应路门槛；同一 ID 两路都有却没进最终前 k，再手算名次。只把池深设为 1（同时取 k=1），用定向测试验证双路第二名何时消失。真实语义向量、学习式重排、大库延迟与多用户产品鉴权需要另作验证。

来源核对日期为 2026-12-28；上游代码固定为 `400459d13`，上述数字来自本地合成语料。
