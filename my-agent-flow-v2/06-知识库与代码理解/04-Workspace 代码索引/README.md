# 第 06.4 章　Workspace 代码索引

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 06.4](./学习卡-06.4.md)** · 上一章：[06.3 Owned Knowledge 与知识地图](../03-Owned Knowledge 与知识地图/README.md) · 下一章：[06.5 检索标注与离线评估](../05-检索标注与离线评估/README.md)

**一句话**：不读全文，用 ast 把「符号名 → 文件 + 行号」建成索引；函数、类、方法、常量各带种类，方法带所属类。

本章**新建 1 个包 `code_index/`、1 个模块**，收口线从 170 涨到 **172 passed**。

## 0. 前置与目录结构

**前置**：06.3 精确查找的思路；03.3 的目录扫描。

**本章结束后你能**：

- 用 `parse_symbols()` 解析一段源码并说出每个符号的种类
- 用 `CodeIndex(root).build()` 扫描目录并跳过 `.venv`
- 用 `lookup()` 和 `search()` 查符号

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/code_index/
├── ⏩ __init__.py
└── ⏩ python_index.py             Symbol / parse_symbols / CodeIndex / SKIP_DIRS
tests/code_index/
└── ⏩ test_ch06_04_symbols.py     2 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `python_index.py` | ast 解析、目录扫描、符号查询 | `code_index/symbols.py:62 _ast_python_symbols`、`:47 _line_at`、`code_index/store.py:244 index_db_path` |
| 2 | `test_ch06_04_symbols.py` | 2 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| ast 而非正则 | `ast.parse` + `isinstance` 判断节点类型 | 注释、字符串、嵌套同名都不会误报 |
| 只索引顶层 | `tree.body` 一层 + 类体一层 | 局部变量对外没有「定义位置」意义 |
| 跳过目录 | `SKIP_DIRS` | 依赖里的符号不是「你的代码」 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 内存 vs 落库 | 内存 | 重启重扫 | 用 SQLite |
| 多语言 | 仅 Python | TS 等不支持 | 按需加 parser |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `parse_symbols` | 函数/类/方法/常量种类正确 | `code_index/symbols.py:62` |
| 2 | `CodeIndex.build` | 跳过依赖与坏文件 | `code_index/store.py:244` |
| 3 | `lookup/search` | 同名全返回、前缀查 | — |
| 4 | 2 个用例 | 172 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `python_index.py` | [01 符号索引](./01-符号索引.md) | `Symbol`、`parse_symbols`、`CodeIndex`、`SKIP_DIRS` |
| `test_ch06_04_symbols.py` | [02 测试-2个用例](./02-测试-2个用例.md) | 2 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（2 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_parse_symbols_kinds_lines_and_parents` | 种类/行号/所属类错 | 5 个符号；invoke 是 method 且 parent=Registry |
| 2 | `test_code_index_scans_directory_and_skips_deps` | 扫进 .venv 或被坏文件炸 | 6 个符号；build 同名两条 |

**170 + 2 = 172 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（06.4 收口时 172）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `parse_symbols` | ✅ | 函数/类/方法/常量种类正确 |
| 2 `CodeIndex.build` | ✅ | 跳过依赖与坏文件 |
| 3 `lookup/search` | ✅ | 同名全返回、前缀查 |
| 4 2 个用例 | ✅ | 172 passed |

## 5. 完整化与边界

### 5.1 坑：把 `import os` 和小写变量也当符号

测试集合直接多出来。**规则**：只认全大写赋值、def/async def/class；`ast.Assign` 的 target 必须是 `ast.Name`。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 跨文件引用 | 只索引定义 | 按需 |
| 增量更新 | 全量重扫 | 按需 |

### 5.3 下一章依赖

06.5 用标准答案评估检索；本章索引可作为检索的一路。
