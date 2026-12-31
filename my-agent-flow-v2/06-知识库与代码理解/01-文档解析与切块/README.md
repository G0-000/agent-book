# 第 06.1 章　文档解析与切块

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 06.1](./学习卡-06.1.md)** · 上一章：[05.5 产物、事项与反思](../../05-长期记忆与资产/05-产物、事项与反思/README.md) · 下一章：[06.2 Embedding 与向量检索](../02-Embedding%20与向量检索/README.md)

以原文区间作为检索块的身份。在 Python 字符串中，`[start, end)` 左闭右开，长度正好是 `end-start`。两段各四字符，加上两个换行一共十字符。预算八时，先收下含空行的六字符，再取余下四字符。保存原文和版本后，才能用这些坐标回读引用。

## 0. 前置与目录结构

沿用第一工程 05.5 结束时的目录及测试。03.3 提供文件内容；给切块器传解码后的原字符串。需要保留 CRLF 时，读取文件用 `open(path, encoding='utf-8', newline='')`，避免读取时先改掉换行。 在自己的 `AgentFlowBot/backend/` 目录下依次创建以下文件。

```text
packages/harness/agentflowbot/knowledge/limits.py
packages/harness/agentflowbot/knowledge/chunker.py
tests/knowledge/test_ch06_01_chunker.py
tests/knowledge/test_chunk_contract.py
```

## 1. 功能与知识点

`chunk_size` 以 Python Unicode 码点计数。中文按字符计，CRLF 占两个位置，组合音标与带连接符的 emoji 可能跨块。模型的 token 预算要用对应分词器另算。原文为空或全是空白返回空列表；其余原文的前后空白、段间空行也参与预算和覆盖。没有文本归一化步骤。

窗口先取至 `start + chunk_size`。预算内若有超过上次已覆盖末端的空行，选最远一个，下一块接在该位置；否则硬切，下一块退回 `overlap` 个字符。`0 ≤ overlap < chunk_size` 保证硬切至少前进一步。对于 overlap 为零的块序列，直接拼接得到输入；有重叠时只拼尚未覆盖的后缀。长度、切片和覆盖三项要分别断言。

## 2. 最小实现 {#implementation}

按顺序打开文件页，同一路径的追加块接在上一块末尾。包目录中按前章约定保留空 `__init__.py`。

- [00-参数契约](./00-%E5%8F%82%E6%95%B0%E5%A5%91%E7%BA%A6.md) → `AgentFlowBot/backend/packages/harness/agentflowbot/knowledge/limits.py`
- [01-切块](./01-%E5%88%87%E5%9D%97.md) → `AgentFlowBot/backend/packages/harness/agentflowbot/knowledge/chunker.py`
- [02-测试-3个用例](./02-%E6%B5%8B%E8%AF%95-3%E4%B8%AA%E7%94%A8%E4%BE%8B.md) → `AgentFlowBot/backend/tests/knowledge/test_ch06_01_chunker.py`
- [03-检验边界与回归](./03-%E6%A3%80%E9%AA%8C%E8%BE%B9%E7%95%8C%E4%B8%8E%E5%9B%9E%E5%BD%92.md) → `AgentFlowBot/backend/tests/knowledge/test_chunk_contract.py`

## 3. 内嵌测试

发现丢字时，逐行打印相邻区间，查下一起点是否大于已覆盖末端。单块能切回原文仍可能漏掉整段。出现超长块时用 `end-start` 计入分隔符。旧调用若只将 size 调到 50 或更小，应同时给出更小的 overlap，默认 overlap 为 50。

先做学习卡中的手算，再检查原测试与新增契约测试。

**步骤 1 · 运行本章定向用例**

```bash
uv run pytest -q tests/knowledge/test_ch06_01_chunker.py tests/knowledge/test_chunk_contract.py
```

**步骤 2 · 回归当前工程的所有用例**

```bash
make test
```

**步骤 3 · 检查代码风格**

```bash
make lint
```

定向 7 项，固定版累计从 213 到 220 项。按当前正文累建从 269 到 276 项。

## 4. 源码与阅读

2026-12-28 对照本地固定版本及对应官方源码。只读对照 EvoFlow 的分段、token 预算与片段元数据。本章将字符预算、空白覆盖及半开坐标单独作为可测的教学约定。[EvoFlow chunk_text](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/chunker.py#L37)

旧笔记的“文本分割策略”解释固定窗口和重叠，本章把取舍落实为预算八的反例及带 CRLF 的回读。[文档加载与分割](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/02_document_loading.md#文本分割策略)
