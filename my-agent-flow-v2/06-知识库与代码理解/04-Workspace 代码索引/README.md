# 第 06.4 章　Workspace 代码索引

[篇章目录](../README.md#_1-功能与知识点) · [学习卡 06.4](./学习卡-06.4.md) · 上一章 [06.3 Owned Knowledge 与知识地图](../03-Owned%20Knowledge%20与知识地图/README.md) · 下一章 [06.5 检索标注与离线评估](../05-检索标注与离线评估/README.md)

查到 `sample.py` 第 1 行有个函数，能断定现在打开文件还能看到它吗？这取决于最后一次构建和最后一次编辑的先后顺序。学完本章，你能用两个名字、五次查询结果说明何时需要重建。

## 0. 前置与目录结构

沿用 06.3 的第一工程和 03.3 的目录概念。以下路径从 `AgentFlowBot/backend/` 算起。先建两个 `code_index/` 目录，分别放入空的 `__init__.py`，已有文件就保留。

```text
packages/harness/agentflowbot/code_index/
├── __init__.py
└── python_index.py                 提取、构建和查询
tests/code_index/
├── __init__.py
├── test_ch06_04_symbols.py         原两项
└── test_ch06_04_freshness.py       当前正文补充一项
```

**版本提示**　[第六篇固定版](../README.md#本篇对应的代码)保留原两项。使用固定版时，可以直接跑[五时点练习](./01-符号索引.md#freshness)。要跟当前正文一起验收，在自己的练习副本中加上补充测试即可。实现只更新了注释和文档字符串。

## 1. 功能与知识点

### 顺着一次查询读 EvoFlow {#source}

2026-12-30 对照本地 EvoFlow `c09c3b8c`。从“这个定义在哪”反查行号从哪里来。

1. [get_host_direct_tools](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/tools/host_direct/__init__.py#L15) 把 [search_code_index_hd](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/tools/host_direct/search_code_index.py#L357) 放入工具列表。跟进 `_search_code_index_wallclock` 和 [`_run_search_index_lookup`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/tools/host_direct/search_code_index.py#L94)，找到 `search_index`。
2. [search_index](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/code_index/store.py#L4786) 进入 `_search_index_impl`。只看[符号查询](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/code_index/store.py#L5067)这一路，`_search_symbols` 从 SQLite 取出路径、名字、种类和行号。工具拿到结果后还可能[跟读文件](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/tools/host_direct/search_code_index.py#L298)。
3. 反查 [build_index 的全量写入](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/code_index/store.py#L3978-L3997)。读取文件后，[extract_symbols](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/code_index/symbols.py#L158) 按配置选择解析器，Python 回退路径可走 [`_ast_python_symbols`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/code_index/symbols.py#L62)，随后写入符号表。EvoFlow 另有 [index_file 单文件入口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/code_index/store.py#L2863)。

### 缩小到一份内存快照

本章只实现 Python 定义定位。**构建**时，`build()` 清空旧表，扫描目录，读入源码并解析，保存定义位置。**查询**时，`lookup()` 按名查表，`search()` 按前缀找名字，均无需重读源码。多次查询可以共用结果，编辑和删除却不会自动刷新它。想看到新位置就要手动重建，哪怕只改一行也会重扫全部候选文件。

## 2. 最小实现 {#implementation}

1. 保存 [01 符号索引](./01-符号索引.md) 的 `python_index.py`。顺着 `parse_symbols → _symbols_in` 看函数、类、方法和大写赋值怎样变成 `Symbol`。
2. 在[五时点练习](./01-符号索引.md#freshness)里预测第 2、4 步。只改变临时文件，观察同一个对象中哪些位置会保留。
3. 打开 [02 原两项与补充测试](./02-测试-2个用例.md)，分别保存两个文件。原文件已有就跳到[补充一项](./02-测试-2个用例.md#freshness-test)。

## 3. 内嵌测试

| 用例 | 应当看到什么 |
|---|---|
| `test_parse_symbols_kinds_lines_and_parents` | 五个符号，`invoke` 属于 `Registry`，位于第 11 行 |
| `test_code_index_scans_directory_and_skips_deps` | 过滤依赖和坏文件后有六个符号，两处 `build` 顺序稳定 |
| `test_snapshot_changes_only_after_build` | 改写后重建才从旧名第 1 行切到新名第 3 行，删除后重建才清空 |

## 4. 验收 {#acceptance}

在自己的 `AgentFlowBot/backend/` 执行。定向命令只查本章，累计命令运行当前目录里已写完的所有测试。

**步骤 1 · 合跑原两项和补充一项**

```bash
uv run pytest -q tests/code_index
```

**步骤 2 · 回归当前工程**

```bash
make test
```

**步骤 3 · 检查代码风格**

```bash
make lint
```

固定版从 234 到 236 项，只补本章快照测试为 237 项。按当前正文从 06.3 的 303 项接续，写到这里应有 306 项。若已检出完整第六篇，按[篇末口径](../README.md#_2-运行与验收)核对。代码风格检查应显示 `All checks passed!`。

## 5. 完整化与边界

`import os`、普通小写赋值和函数内部的定义都不在本章收录范围内。`parse_symbols` 遇到语法错误会抛出异常，`build` 捕获后跳过这个文件。重建后找不到旧名也可能是文件解析失败，先查源码再判断是否已经删除。

这里没有跨文件引用分析、持久化或自动监听。下一章 [06.5](../05-检索标注与离线评估/README.md) 先给已知排名评分，再从这里的定义位置切回原文，验证实际检索结果。
