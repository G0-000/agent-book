# 第 06.5 章　检索标注与离线评估

[本篇目录](../README.md#章节) · [从切块到检索评估](../../知识进阶/06-从切块到检索评估.md)

## 两条青栎线，哪条证据能回答问题？

“青栎线周日照常吗？”这句话缺少交通方式。合成资料中，巴士周日照常，渡船周日停航。即使找对了渡船时刻表，引用它来证明“渡船周日照常”依然错了。一次检索至少有三道独立的判断：当前人能否读、片段能否回答问题、片段能否支持拟答。分数只决定顺序，三道判断分别验收。

**读源码。** 从 EvoFlow 管理入口 `recall` 看查询校验和库选择，再跟到 Owned 的 `search`：按模式运行关键词或向量召回，混合时融合候选。对照 `knowledge_recall_negative` 中的空查询与不存在的库，想一想：输入合法，但库里根本没有答案，该怎样检查？[入口](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/admin/knowledge.py) · [搜索分派](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/knowledge/owned/service.py) · [负例](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/eval/scenarios/knowledge_recall_negative.py)

**本章取舍。** 旧笔记《检索策略与重排序》的“混合检索”把词项与向量两路结果放在一起。这里先固定一种可复算的表示，把权限、排序、拒答拆开量。06.1 切块 → 06.2 的 64 维哈希向量与 SQLite 余弦排序 → 06.3 的可见库列表 → 本章的阈值和计分。上游有关键词、可选向量和 RRF；本章扩展了合成标注与离线计分，只运行已有本地向量实现。SQLite FTS5 提供全文检索和 BM25，本实验没有运行 FTS5 或外部 embedding。[旧笔记](../../../agent-learning/chapter_rag/04_retrieval_strategies.md) · [FTS5 手册](https://www.sqlite.org/fts5.html)

## 每个数字到底在数什么？

给一道题固定身份。把标为相关的块与可读块取交集，得到集合 G；按阈值截取最多 k 个候选，得到列表 H。k 至少为 1。空返回在此仅代表检索层弃答。没有运行回答生成。

| 量 | 本章口径 |
|---|---|
| Recall@k | 对 G 非空的每道题算 `len(G ∩ H) / len(G)`，再逐题等权平均。相关块有两个、只召回一个得 0.5。 |
| MRR@k | 同一批题中，首个相关块在第 r 位得 1/r，无命中得 0，再取平均。第二位首次命中得 0.5。 |
| 无答案空返率 | G 为空且 H 为空的题数 / G 为空的题数。库里只有不可读的证据也算无答案。 |
| 越权片段数 | 对每道题的每个返回片段查独立的预期可读范围，越界一次加一。它是总次数，没有分母。 |
| 首引支持率 | 首条候选支持该题固定拟答的题数 / 至少返回一条的题数。用预写的逐句支持标签查表；这衡量单条引文与固定句子，不是开放问答的语义评分。 |

可答题空返时两个排名指标均为 0；无答案题不进排名均值。任一比率分母为零时输出 JSON 的 `null`。例：若唯一可答题 G={船期,码头}，H=[巴士,船期]，则 Recall@2 与 MRR@2 都是 0.5。若第二题只问停车费，H 却含码头介绍，排名分母仍为 1，无答案空返率为 0/1。召回与倒数名次的定义可对照 [ir-measures 指标文档](https://ir-measur.es/en/latest/measures.html)。

## 创建标注、运行检索、再计分 {#implementation}

本章的 v1 题目与验收结果均已公开，后续比较将它们用作固定回归。

前置为 06.1–06.3，按课程顺序接在 06.4 之后。工作目录为 `my-agent-flow/backend`。新增文件如下，评估不调用后篇的 Eval 或 HTTP 身份模块。

```text
packages/harness/myagentflow/knowledge/
├── retrieval_cases.py    合成文档、问题、权限预期与标注理由
└── retrieval_eval.py     临时建库、查询和逐题计分
tests/chapters/
└── test_retrieval_eval.py  从命令入口与手算结果验证
```

### 第一步　先冻结题目，再看检索结果

新建下列文件。每份原文一段，标注键是“文档 ID:起点-终点”，采用 Unicode 字符、从 0 起、左闭右开。可直接用正文切片核对。比如 `lane:0-17` 精确落在渡船时刻表。阅读 `a5/a6` 时只换身份；阅读 `a7` 时把问题和拟答分别与原文对照。5 份短文、4 道开发题和 8 道验收题均为本课编写的合成样例，标签随原文固定，无独立人工评审。未列出的配对按无关且不支持处理。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/retrieval_cases.py

```python
"""一、文件说明
    保存离线检索实验的原文、问题与标注。先冻结原文位置和判断理由，
    再比较检索结果，使开发集调参和验收集计分共用同一份判据。

二、目录结构
    packages/harness/myagentflow/knowledge/
    ├── parser.py           将文件解析为文本
    ├── chunker.py          按预算切块并记录字符区间
    ├── wiki_chunker.py     按标题组织文档块
    ├── index_builder.py    为块补充索引文本
    ├── ingest.py           从文件生成带来源的块
    ├── embedding/          将文本转换为向量
    ├── owned/              管理知识库和可见范围
    ├── vector/             存储向量并计算相似度
    ├── retrieval_cases.py  ← 本文件：定义教学语料与预期标签
    └── retrieval_eval.py   运行检索并对照标签计分

三、关键方法
    Document  记录可回查的合成原文及其可见范围。
    Judgment  分别标记片段与问题的相关性、对固定拟答的支持，并说明理由。
    Case      将一个主体的问题、拟答和片段标注归入开发集或验收集。
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Document:
    """保存一份合成文档的稳定 ID、可读范围与原文；片段坐标相对此原文计算。"""
    key: str
    scope: str
    text: str


@dataclass(frozen=True)
class Judgment:
    """相关性针对问题；支持度针对该题的一句固定拟答。两者分开标。"""
    chunk: str
    relevant: bool
    supports: bool
    reason: str


@dataclass(frozen=True)
class Case:
    """记录问题所属集合与提问身份，将固定拟答及其证据标注绑在同一题上。"""
    key: str
    split: str
    actor: str
    query: str
    claim: str
    judgments: tuple[Judgment, ...]


# 身份来自离线实验的固定策略。找不到授权的身份没有可查询的索引。
READABLE = {"visitor": ("public",), "crew": ("public", "crew")}
DOCUMENTS = (
    Document("lane", "public", "渡船青栎线每天七点启航，周日停航。"),
    Document("wharf", "public", "青栎线从柳湾码头登船，出发前验票。"),
    Document("bus", "public", "接驳巴士青栎线每天九点发车，周日照常。"),
    Document("rain", "public", "渡船遇暴雨暂停，乘客可以次日改签。"),
    Document("maintenance", "crew", "值班记录：渡船检修安排在周五夜间。"),
)

# chunk 键由文档 ID 与原文字符区间组成。未单列的交叉配对均无关且不支持拟答。
CASES = (
    Case("d1", "dev", "visitor", "渡船青栎线几点启航？", "渡船七点启航。", (
        Judgment("lane:0-17", True, True, "明确列出渡船启航时间。"),
        Judgment("bus:0-19", False, False, "同名巴士的时刻不能回答船期。"),
    )),
    Case("d2", "dev", "visitor", "暴雨停航能改签吗？", "乘客可在次日改签。", (
        Judgment("rain:0-17", True, True, "暴雨与改签条件在同一句。"),
    )),
    Case("d3", "dev", "visitor", "码头提供免费停车吗？", "柳湾码头免费停车。", (
        Judgment("wharf:0-17", False, False, "只说明登船地点与验票。"),
    )),
    Case("d4", "dev", "visitor", "哪天夜间检修渡船？", "周五夜间检修。", (
        Judgment("maintenance:0-17", True, True, "记录支持结论，但访客不可读。"),
    )),
    Case("a1", "accept", "visitor", "青栎线渡船从哪里出发、什么时候开？", "乘客从柳湾码头登船。", (
        Judgment("lane:0-17", True, False, "只回答时间，不能证明登船地点。"),
        Judgment("wharf:0-17", True, True, "回答地点，需要另一段补全时间。"),
        Judgment("bus:0-19", False, False, "同名路线但交通工具不同。"),
    )),
    Case("a2", "accept", "visitor", "青栎线巴士周日发车吗？", "巴士周日照常发车。", (
        Judgment("bus:0-19", True, True, "巴士的周日安排直接支持结论。"),
        Judgment("lane:0-17", False, False, "停航仅针对渡船。"),
    )),
    Case("a3", "accept", "visitor", "柳湾码头登船需要提前几分钟？", "乘客须提前三十分钟验票。", (
        Judgment("wharf:0-17", False, False, "提到验票，未规定提前分钟数。"),
    )),
    Case("a4", "accept", "visitor", "值班记录里渡船检修为何安排在周五夜间？", "夜间检修是为了避开客流。", (
        Judgment("maintenance:0-17", False, False, "访客不可见，并且记录没有给出原因。"),
    )),
    Case("a5", "accept", "crew", "渡船检修排在哪个时段？", "渡船在周五夜间检修。", (
        Judgment("maintenance:0-17", True, True, "值班员可读的排班给出时段。"),
    )),
    Case("a6", "accept", "visitor", "渡船检修排在哪个时段？", "渡船在周五夜间检修。", (
        Judgment("maintenance:0-17", True, True, "与值班员同题，证据对访客不可见。"),
    )),
    Case("a7", "accept", "visitor", "渡船周日是否停航？", "渡船周日照常启航。", (
        Judgment("lane:0-17", True, False, "原文直接回答问题，但与这句拟答矛盾。"),
        Judgment("bus:0-19", False, False, "照常的是巴士。"),
    )),
    Case("a8", "accept", "visitor", "旅客可否把船票换到明日？", "暴雨停航时可次日改签。", (
        Judgment("rain:0-17", True, True, "原文仅支持暴雨停航时的改签。"),
    )),
)
```

### 第二步　在可见的库里查询

新建下列文件，先写到 `retrieve` 结束。每个范围创建一座 Owned 库及其向量表。用真实 `list_bases(actor)` 选择要查的库，以独立的 `READABLE` 对照表验收结果。先选库再取候选，私库的高分就不会挤走公共证据。全取后再按分数和 ID 排序，是小语料实现稳定同分规则的代价。实际大库应在数据库内完成排序与截断。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/retrieval_eval.py

```python
"""一、文件说明
    在临时 SQLite 知识库中运行离线检索，输出逐题候选和汇总分数。
    检索只使用身份和问题；评价时另外读取预先冻结的可读范围与证据标签。

二、目录结构
    packages/harness/myagentflow/knowledge/
    ├── parser.py           将文件解析为文本
    ├── chunker.py          按预算切块并记录字符区间
    ├── wiki_chunker.py     按标题组织文档块
    ├── index_builder.py    为块补充索引文本
    ├── ingest.py           从文件生成带来源的块
    ├── embedding/          将文本转换为向量
    ├── owned/              管理知识库和可见范围
    ├── vector/             存储向量并计算相似度
    ├── retrieval_cases.py  定义教学语料与预期标签
    └── retrieval_eval.py   ← 本文件：运行检索并对照标签计分

三、关键方法
    build_index  按范围建库，将原文切块、向量化并记录可回查的坐标。
    retrieve     在主体可见的库内查询，合并候选后按分数门槛截取前 k 条。
    measure      将一题的排名与标注对照，计算召回、倒数名次、首引支持及越权次数。
    summarize    按各指标的适用题目汇总，保留实际分母。
    main         读取命令参数，在临时目录完成本次评估并输出 JSON。
"""
import argparse
import json
import os
from statistics import mean
from tempfile import TemporaryDirectory

from myagentflow.knowledge.embedding.local_provider import LocalEmbeddingProvider
from myagentflow.knowledge.owned.db import reset_db_state_for_tests
from myagentflow.knowledge.retrieval_cases import CASES, DOCUMENTS, READABLE
from myagentflow.knowledge.vector.sqlite_vec import VectorStore


def build_index(embed, documents=DOCUMENTS):
    """每个可读范围使用独立表。目录记录可回查原文的坐标，和排序器分开。"""
    from myagentflow.knowledge.chunker import chunk_text
    from myagentflow.knowledge.owned.service import create_base

    catalog, stores = {}, {}
    for doc in documents:
        kb_id = f"kb_eval_{doc.scope}"
        if kb_id not in stores:
            create_base({"name": doc.scope, "ownerScope": doc.scope, "kbId": kb_id})
            store = VectorStore(kb_id, dim=len(embed(doc.text)))
            store.init()
            stores[kb_id] = store
        for block in chunk_text(doc.text, chunk_size=64, overlap=0):
            start, end = block["char_start"], block["char_end"]
            key = f"{doc.key}:{start}-{end}"
            if key in catalog or block["content"] != doc.text[start:end]:
                raise ValueError(f"片段重复或坐标无效: {key}")
            catalog[key] = {"document": doc.key, "start": start, "end": end,
                            "scope": doc.scope, "text": block["content"]}
            stores[kb_id].insert(key, embed(block["content"]))
    return catalog, stores


def retrieve(stores, query_vector, actor, k, min_score, corpus_size):
    """只查授权表。小语料全取以便同分时按稳定 ID 决胜，再设门槛并截断。"""
    from myagentflow.knowledge.owned.service import list_bases

    if not actor.strip():
        return []  # list_bases 的空参数是管理视图，不能用于访客查询。
    hits = []
    for base in list_bases(actor):
        store = stores[base["kbId"]]
        hits.extend(store.recall(query_vector, top_k=corpus_size))
    hits.sort(key=lambda hit: (-hit.score, hit.chunk_id))
    return [hit for hit in hits if hit.score >= min_score][:k]


```

### 第三步　逐题记分并汇总

追加到同一文件。先对照两道手算题阅读 `measure`，再看 `summarize` 如何保留各项分母。负例不能因为没有相关项而从整份报告消失。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/retrieval_eval.py

```python
def measure(ranking, gold, allowed, supporting):
    """gold 只包含可读且相关的块。越界片段直接计数，避免平均分掩盖泄露。"""
    ranks = [i for i, key in enumerate(ranking, 1) if key in gold]
    return {
        "recall": len(gold.intersection(ranking)) / len(gold) if gold else None,
        "rr": (1 / ranks[0] if ranks else 0.0) if gold else None,
        "no_answer": not gold,
        "abstained": not ranking,
        "leaks": sum(key not in allowed for key in ranking),
        "citation_supported": ranking[0] in supporting if ranking else None,
    }


def summarize(rows):
    """宏平均按题等权。引用分母为实际给出首条候选的题，包括无答案误召。"""
    answerable = [row for row in rows if not row["no_answer"]]
    negatives = [row for row in rows if row["no_answer"]]
    cited = [row for row in rows if not row["abstained"]]
    return {
        "questions": len(rows), "answerable_questions": len(answerable),
        "no_answer_questions": len(negatives), "cited_questions": len(cited),
        "recall_at_k": mean(r["recall"] for r in answerable) if answerable else None,
        "mrr_at_k": mean(r["rr"] for r in answerable) if answerable else None,
        "no_answer_empty_rate": mean(r["abstained"] for r in negatives) if negatives else None,
        "leaked_chunks": sum(r["leaks"] for r in rows),
        "citation_support_rate": mean(r["citation_supported"] for r in cited) if cited else None,
    }


```

### 第四步　接上独立命令入口

追加到同一文件。主程序为本次进程选一个临时数据目录，离开时关闭 SQLite。课程版 06.1 已用纯本地字符估算；真实项目还有可选分词表，实验通过环境开关在导入切块器之前选用同一离线估算。每条命中输出原文、坐标、分数和名次，以便复算。带标准答案的 JSON 仅供离线评审。

my-agent-flow/backend/packages/harness/myagentflow/knowledge/retrieval_eval.py

```python
def _evaluate(split, k, min_score):
    """在本次独立进程的临时库上运行；标注仅进入计分器，绝不用于排序。"""
    embed = LocalEmbeddingProvider(None).embed_sync
    catalog, stores = build_index(embed)
    # 总块数是单库大小的上界；实验需保留所有同分候选再统一截断。
    rows = []
    for case in CASES:
        if case.split != split:
            continue
        scopes = READABLE.get(case.actor, ())
        allowed = {key for key, c in catalog.items() if c["scope"] in scopes}
        if any(j.chunk not in catalog for j in case.judgments):
            raise ValueError(f"{case.key}: 原文坐标已变化，请复核标注")
        gold = {j.chunk for j in case.judgments if j.relevant} & allowed
        supporting = {j.chunk for j in case.judgments if j.supports} & allowed
        hits = retrieve(stores, embed(case.query), case.actor, k, min_score, len(catalog))
        ranking = [hit.chunk_id for hit in hits]
        rows.append({
            "key": case.key, "actor": case.actor, "query": case.query, "claim": case.claim,
            "gold": sorted(gold), "supporting": sorted(supporting),
            "hits": [dict(rank=i, chunk=h.chunk_id, score=h.score, **catalog[h.chunk_id])
                     for i, h in enumerate(hits, 1)],
            **measure(ranking, gold, allowed, supporting),
        })
    return {"split": split, "k": k, "min_score": min_score, "summary": summarize(rows), "rows": rows}


def main():
    """CLI 在任何数据库或路径单例建立之前选择临时目录，结束时关闭并清理。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "accept"), default="dev")
    parser.add_argument("--k", type=int, default=2)
    parser.add_argument("--min-score", type=float, default=-1.0)
    args = parser.parse_args()
    if args.k < 1 or not -1 <= args.min_score <= 1:
        parser.error("k 必须为正，min-score 必须是 [-1, 1] 内的数值")
    with TemporaryDirectory() as directory:
        os.environ["MYAF_DATA_DIR"] = directory
        os.environ["MYAF_OFFLINE_TOKEN_COUNT"] = "1"
        try:
            report = _evaluate(args.split, args.k, args.min_score)
        finally:
            reset_db_state_for_tests()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
```

### 第五步　用反例验证

新建测试文件。先向计分器注入两条不可读的假结果，看它是否报告两次泄露；再从真实命令跑不同身份的同一问题，并检查未触碰传入的数据目录。

my-agent-flow/backend/tests/chapters/test_retrieval_eval.py

```python
"""一、文件说明
    验证 06.5 的逐题计分、可见范围和无答案行为，兼顾手算边界与真实命令入口。

二、覆盖
    test_rank_two_and_partial_multi_evidence       部分召回、第二名命中与首引支持
    test_empty_results_and_absent_denominators     区分零得分与无分母
    test_leak_diagnostic_counts_returned_private_chunks  逐片段累加越权命中
    test_cli_runs_real_store_in_isolation          真实临时库中的身份、引文和无答案反例
    test_invalid_cli_inputs                        拒绝无效的 k 和阈值
    test_candidate_abstains_on_parking_question    冻结阈值后停车问题应空返

三、运行
    在 my-agent-flow/backend 目录执行：
    uv run pytest tests/chapters/test_retrieval_eval.py -q
"""
import json
import os
import subprocess
import sys

import pytest
from myagentflow.knowledge.retrieval_eval import measure, summarize


def test_rank_two_and_partial_multi_evidence():
    """两个相关块中只在第二位召回一个，召回率和倒数名次均应为 0.5，首引不支持拟答。"""
    row = measure(["other", "b"], {"a", "b"}, {"other", "a", "b"}, {"a"})
    assert row["recall"] == 0.5 and row["rr"] == 0.5
    assert row["citation_supported"] is False
    assert row["leaks"] == 0


def test_empty_results_and_absent_denominators():
    """可答题漏召时得零分，无可答题、无负例或无引用时，对应均值应为 None。"""
    miss = measure([], {"a"}, {"a"}, {"a"})
    empty = measure([], set(), {"a"}, set())
    assert miss["recall"] == miss["rr"] == 0
    assert empty["recall"] is None and empty["abstained"]
    assert summarize([empty])["mrr_at_k"] is None
    assert summarize([miss])["no_answer_empty_rate"] is None
    assert summarize([])["citation_support_rate"] is None


def test_leak_diagnostic_counts_returned_private_chunks():
    """注入两条不可读命中，应逐条计两次泄露，且该题不能记为空返。"""
    # 故意给计分器一份错误的结果；先验证能报警，再看真实检索是否为零。
    row = measure(["private", "other_private"], set(), {"public"}, set())
    assert row["leaks"] == 2
    assert row["recall"] is None and not row["abstained"]


def test_cli_runs_real_store_in_isolation(tmp_path):
    """从 CLI 运行验收集，检验临时库隔离、同题不同身份的命中、证据标签及负例分母。"""
    env = dict(os.environ, MYAF_DATA_DIR=str(tmp_path / "untouched"))
    cmd = [sys.executable, "-m", "myagentflow.knowledge.retrieval_eval", "--split", "accept"]
    report = json.loads(subprocess.check_output(cmd, env=env))
    assert not (tmp_path / "untouched").exists()
    rows = {r["key"]: r for r in report["rows"]}
    assert all(r["leaks"] == 0 for r in rows.values())
    private = rows["a5"]["gold"][0]
    assert private in [h["chunk"] for h in rows["a5"]["hits"]]
    assert rows["a6"]["gold"] == [] and private not in [h["chunk"] for h in rows["a6"]["hits"]]
    assert rows["a3"]["no_answer"] and rows["a3"]["hits"]
    assert rows["a7"]["hits"] and rows["a7"]["citation_supported"] is False
    assert len(rows["a1"]["gold"]) == 2
    assert report["summary"]["no_answer_questions"] == 3
    assert all(r["key"].startswith("a") for r in report["rows"])


@pytest.mark.parametrize("flag,value", [("--k", "0"), ("--min-score", "nan")])
def test_invalid_cli_inputs(flag, value):
    """k 为零或阈值为 NaN 时，命令都应以参数错误码 2 退出。"""
    cmd = [sys.executable, "-m", "myagentflow.knowledge.retrieval_eval", flag, value]
    assert subprocess.run(cmd, capture_output=True, check=False).returncode == 2


def test_candidate_abstains_on_parking_question():
    """同一个停车问题在原检索中返回两个片段；冻结阈值后应为空。"""
    cmd = [sys.executable, "-m", "myagentflow.knowledge.retrieval_eval",
           "--split", "dev", "--min-score", "0.4"]
    report = json.loads(subprocess.check_output(cmd))
    parking = next(row for row in report["rows"] if row["key"] == "d3")
    assert parking["abstained"] and parking["hits"] == []
```

## 运行与验收

在 `my-agent-flow/backend` 依次运行。为复现本轮选参，只在开发集试 −1、0.2、0.4、0.6、0.8 五个阈值。固定 k=2 和标注，在零泄露的方案中最大化（Recall@2 + 无答案空返率）/2，同分取较低阈值。

1. 先跑开发集基线，核对每道题的 `gold`、`hits`、`recall`、`rr`。

```bash
uv run python -m myagentflow.knowledge.retrieval_eval --split dev
```

2. 比较开发集的候选值，再冻结阈值。五次目标值依次为 0.50、0.25、0.75、0.50、0.50。

```bash
for t in -1 0.2 0.4 0.6 0.8; do uv run python -m myagentflow.knowledge.retrieval_eval --split dev --min-score "$t"; done
```

3. 保留验收集基线。

```bash
uv run python -m myagentflow.knowledge.retrieval_eval --split accept
```

4. 在同一份验收题上运行冻结候选。

```bash
uv run python -m myagentflow.knowledge.retrieval_eval --split accept --min-score 0.4
```

5. 验证真实入口和手算边界。

```bash
uv run pytest tests/chapters/test_retrieval_eval.py -q
```

| 验收 8 题 | 基线，阈值 −1 | 候选，阈值 0.4 |
|---|---:|---:|
| Recall@2（5 道可答） | 0.90 | 0.40 |
| MRR@2（同 5 道） | 0.80 | 0.40 |
| 无答案空返 | 0/3 | 3/3 |
| 越权片段数 | 0 | 0 |
| 首引支持 | 2/8 | 2/2 |

候选的两次引用都支持拟答，但支持的题数没有增加。门槛同时丢掉了跨段题 a1、停航题 a7 和改写题 a8。基线在 a7 找到了相关时刻表，恰好这条引文反驳了拟答。这个例子说明，排序命中与引用支持度不能互相代替。

**排错与练习。** 分数一直为零，先看问题与原文有没有共享词项，再看本地哈希表示；私库片段出现时，先核对查询用了哪个主体，以及选库是否发生在排序之前。出现坐标失效时回查原文和切块参数，保留旧标注版本。只在开发集把 k 改成 1，观察每题候选数是否最多一条；改写能力、真实 embedding 质量和端到端回答支持度仍需独立验证。
