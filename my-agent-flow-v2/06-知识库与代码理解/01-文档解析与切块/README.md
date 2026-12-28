# 第 06.1 章　文档解析与切块

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 06.1](./学习卡-06.1.md)** · 上一章：[05.5 产物、事项与反思](../../05-长期记忆与资产/05-产物、事项与反思/README.md) · 下一章：[06.2 Embedding 与向量检索](../02-Embedding 与向量检索/README.md)

**一句话**：长文先切块再检索：边界优先落在空行，超长段落硬切并保留 overlap，每块带着原文位置。

本章**新建 1 个包 `knowledge/`、1 个模块**，收口线从 159 涨到 **162 passed**。

## 0. 前置与目录结构

**前置**：03.3 `Workspace.read()` 读文件；03.1 `ToolSpec`。

**本章结束后你能**：

- 用 `chunk_text()` 切一篇长文并验证每块能切回原文
- 解释为什么优先按段落聚合、什么时候硬切
- 说出 overlap 为什么必须小于 chunk_size

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/knowledge/
├── ⏩ __init__.py
└── ⏩ chunker.py                  chunk_text / _paragraphs / _hard_split
tests/knowledge/
└── ⏩ test_ch06_01_chunker.py     3 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `chunker.py` | 段落识别、聚合、硬切、位置标注 | `knowledge/chunker.py:37 chunk_text`、`:155 _make_chunk` |
| 2 | `test_ch06_01_chunker.py` | 3 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 位置可校验 | `TEXT[c['char_start']:c['char_end']] == c['text']` | 引用可追溯的前提 |
| 段落优先 | 先聚合短段落 | 不在句子中间断开 |
| overlap | `step = chunk_size - overlap` | 关键词正好落在切口时两边都能命中 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 按字符 vs 按 token | 字符 | 中英文 token 比例不同 | 接 tokenizer |
| 标题层级 | 不识别 | 无法按章节切 | 需要时加 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `_paragraphs` | 空行分段，记录起止 | `knowledge/chunker.py:37` |
| 2 | 聚合到 chunk_size | 边界落在空行 | `knowledge/chunker.py:155` |
| 3 | `_hard_split` | overlap 重叠 | — |
| 4 | 去首尾空白并修正位置 | 切片等式成立 | — |
| 5 | 3 个用例 | 162 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `chunker.py` | [01 切块](./01-切块.md) | `chunk_text`、`DEFAULT_CHUNK_SIZE`、`DEFAULT_OVERLAP` |
| `test_ch06_01_chunker.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_every_chunk_maps_back_to_source_text` | 位置和文本对不上 | 切片等式成立；index 连续 |
| 2 | `test_paragraph_boundary_preferred_and_hard_split_has_overlap` | 硬切没有 overlap；短段落被硬切 | 相邻块差 = overlap |
| 3 | `test_edge_cases` | 空文本、非法参数 | 返回 []；ValueError |

**159 + 3 = 162 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（06.1 收口时 162）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `_paragraphs` | ✅ | 空行分段，记录起止 |
| 2 聚合到 chunk_size | ✅ | 边界落在空行 |
| 3 `_hard_split` | ✅ | overlap 重叠 |
| 4 去首尾空白并修正位置 | ✅ | 切片等式成立 |
| 5 3 个用例 | ✅ | 162 passed |

## 5. 完整化与边界

### 5.1 坑：strip 之后没改位置

去掉首尾空白后 `char_start` 没加偏移，切片等式失败。**规则**：改文本必须同步改位置。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| token 计数 | 按字符 | 接 tokenizer |
| Markdown 标题切分 | 空行分段 | 按需 |

### 5.3 下一章依赖

06.2 和 06.6 都把本章的块作为 `doc_id → text` 入索引，`doc_id` 可以用 `文件名#index`。
