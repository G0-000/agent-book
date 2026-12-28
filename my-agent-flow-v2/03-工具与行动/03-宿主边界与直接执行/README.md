# 第 03.3 章　宿主边界与直接执行

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 03.3](./学习卡-03.3.md)** · 上一章：[03.2 工具分发与中间件](../02-工具分发与中间件/README.md) · 下一章：[03.4 后台任务与输出快照](../04-后台任务与输出快照/README.md)

**一句话**：工具只能在 `Workspace` 划定的根目录内读写：先 resolve 再校验越界，任何错误都变成错误文本而不是异常。

本章**新建 1 个模块**，收口线从 111 涨到 **114 passed**。

## 0. 前置与目录结构

**前置**：03.1 的 `ToolSpec` / `ToolRegistry`；01.5 的 `read_note` 工具。

**本章结束后你能**：

- 说清 `resolve()` 为什么用 `resolve()` + `relative_to()` 而不是字符串前缀判断
- 解释符号链接为什么也能越界、怎么被拒
- 把 `make_file_tools(workspace)` 注册进 registry 并调用

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/tools/
└── ⏩ host.py                     Workspace / make_file_tools / MAX_FILE_CHARS
tests/tools/
└── ⏩ test_ch03_03_host.py       3 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `host.py` | 宿主文件系统的唯一出口：路径解析、越界拒绝、读/写/列目录 | `tools/host_direct/workspace_path_guard.py`（路径守卫）；`read_logic.py:94 read_file_content`、`:38 apply_whole_file_read_gate` |
| 2 | `test_ch03_03_host.py` | 3 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 先 resolve 再比较 | `target.resolve().relative_to(root.resolve())` | 字符串前缀判断会被 `../`、`a/../b`、绝对路径骗过 |
| 错误不回显真实路径 | ValueError 文本不含绝对路径 | 绝对路径泄露宿主目录结构 |
| 工具返回错误文本 | `except (OSError, ValueError) as e: return f"错误: {e}"` | 异常会把整张图炸掉；文本能让模型自己修正路径 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 按路径拒绝 vs 沙箱进程 | 按路径 | 同进程仍有其他 I/O 入口 | 真隔离要子进程 + 系统权限 |
| 读文件上限 | 20000 字符 | 大文件读不全 | 02.1 `maybe_persist` 落盘后读信封 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `Workspace.resolve()` | `../x`、符号链接到外部都抛 ValueError | `tools/host_direct/workspace_path_guard.py` |
| 2 | `read` 截断 / `write` / `list_dir` | 超 20000 字符截断并说明 | `read_logic.py:38 apply_whole_file_read_gate` |
| 3 | `make_file_tools` | 三个 ToolSpec 的 schema 正确 | — |
| 4 | 3 个用例 | 114 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `host.py` | [01 工作区与文件工具](./01-工作区与文件工具.md) | `Workspace`、`resolve`、`read`、`write`、`list_dir`、`make_file_tools`、`MAX_FILE_CHARS` |
| `test_ch03_03_host.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_dotdot_and_symlink_escape_are_rejected` | `../` 或符号链接跳出去 | 两种都抛 ValueError，且错误不含真实路径 |
| 2 | `test_read_write_list_inside_workspace` | 工作区内正常读写失败 | 写后读回一致；列目录含该文件 |
| 3 | `test_file_tools_return_error_text_not_exceptions` | 工具把异常直接抛给图 | 返回 `错误:` 开头文本 |

**111 + 3 = 114 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（03.3 收口时 114）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `Workspace.resolve()` | ✅ | `../x`、符号链接到外部都抛 ValueError |
| 2 `read` 截断 / `write` / `list_dir` | ✅ | 超 20000 字符截断并说明 |
| 3 `make_file_tools` | ✅ | 三个 ToolSpec 的 schema 正确 |
| 4 3 个用例 | ✅ | 114 passed |

## 5. 完整化与边界

### 5.1 坑：用 `str(target).startswith(str(root))` 判越界

`/tmp/work` 会放行 `/tmp/work-evil/x`。**规则**：两边都 `resolve()`（顺便展开符号链接），再用 `relative_to()`；抛 ValueError 即越界。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 写文件审批 | 写操作本身在 03.7 审批 | 03.7 |
| 二进制文件 | 只处理文本 | 按需扩 |
| 进程级沙箱 | 需要子进程与系统权限 | 09 篇 |

### 5.3 下一章依赖

03.4 的 `make_task_tools` 和本章 `make_file_tools` 返回同一类 `ToolSpec` 列表；03.7 策略按工具名把 `write_file` 归为写操作。
