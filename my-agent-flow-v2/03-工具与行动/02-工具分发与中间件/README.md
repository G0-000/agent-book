# 第 03.2 章　工具分发与中间件

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 03.2](./学习卡-03.2.md)** · 上一章：[03.1 工具协议与注册](../01-工具协议与注册/README.md) · 下一章：[03.3 宿主边界与直接执行](../03-宿主边界与直接执行/README.md)

**一句话**：所有工具调用都穿过同一条中间件链：外层先进入、最后退出；任何一层都可以短路，核心函数就不执行。

本章**新建中间件模块，并更新上章的注册表**，新增 3 项定向测试。

## 0. 前置与目录结构

**前置**：03.1 已完成参数校验的 `ToolRegistry.invoke` 入口。

**本章结束后你能**：

- 写出 `invoke_chain([m1, m2], call, core)` 的执行顺序
- 解释审计中间件为什么不记参数和返回正文
- 用 `deny_list_middleware` 让某工具直接短路

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/tools/
├── ✏️ registry.py                 在校验成功后调用本章实现的链
└── ⏩ middleware.py               ToolCall / invoke_chain / AuditLog / deny_list_middleware
tests/tools/
└── ⏩ test_ch03_02_middleware.py  3 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `middleware.py` | 工具调用的横切层：顺序、短路、审计、黑名单 | `agents/middlewares/tool_approval_middleware.py`（审批中间件的接口形状） |
| 01（接线） | `registry.py` | 把合法调用交给中间件与最终函数 | 见文件页的注册表补丁 |
| 02 | `test_ch03_02_middleware.py` | 3 个用例 | 无 |

先在 [01 中间件链](./01-中间件链.md#registry-wiring) 完成两步：创建 middleware.py，按差异更新 03.1 的 registry.py。随后保存 02 测试页的完整文件。

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 外层先入后出 | `_wrap` 递归：第 i 层包住第 i+1 层 | 和洋葱模型一致，日志类中间件能测到整条链的耗时 |
| 短路即不调用 next | `deny_list_middleware` 直接 `return` | 拒绝发生在函数执行前，副作用为零 |
| 审计只记元数据 | `AuditRecord` 无 args/结果字段 | 参数和正文可能含敏感内容，审计日志不应复制它们 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 递归包装 vs 循环依次调用 | 递归包装 | 层数极深时栈更深 | 中间件通常 < 10 层，不需要改 |
| 同步中间件 vs 异步 | 同步 | 真 MCP 调用要在线程里跑 | 09 篇接口层 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `ToolCall` 数据类 | 带 name/args/call_id | `agents/middlewares/tool_approval_middleware.py` |
| 2 | `invoke_chain` 递归包装 | 记录顺序为 `[m1 入, m2 入, core, m2 出, m1 出]` | 同上 |
| 3 | `AuditLog.middleware` | 成功和失败各一条记录，无参数值 | — |
| 4 | `deny_list_middleware` | 黑名单工具返回拒绝文本，核心 0 次 | — |
| 5 | 把注册表中通过校验的调用交给链 | 中间件可以先于工具函数返回 | 见文件页第二步 |
| 6 | 3 个用例 | 定向 3 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `middleware.py` | [01 中间件链](./01-中间件链.md) | `ToolCall`、`ToolMiddleware`、`ToolNext`、`invoke_chain`、`AuditLog`、`AuditRecord`、`deny_list_middleware` |
| `test_ch03_02_middleware.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_order_is_outer_first_in_last_out` | 顺序反了变成内层先入 | 记录顺序精确匹配 |
| 2 | `test_short_circuit_skips_tool` | 短路后仍执行了核心函数 | 核心执行 0 次 |
| 3 | `test_audit_records_success_and_failure_without_values` | 审计把参数值写进去了 | 记录里没有参数值；失败也有记录 |

本章定向应为 3 passed。再回归上章 7 项，确认校验顺序保持。

先在本章的 AgentFlowBot/backend 运行定向命令，再运行 §4 的累计测试。

```bash
uv run pytest tests/tools/test_ch03_02_middleware.py -q
```

## 4. 验收

```bash
# 工作目录：自己逐章创建的 AgentFlowBot/backend
make test
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `ToolCall` 数据类 | ✅ | 带 name/args/call_id |
| 2 `invoke_chain` 递归包装 | ✅ | 记录顺序为 `[m1 入, m2 入, core, m2 出, m1 出]` |
| 3 `AuditLog.middleware` | ✅ | 成功和失败各一条记录，无参数值 |
| 4 `deny_list_middleware` | ✅ | 黑名单工具返回拒绝文本，核心 0 次 |
| 5 3 个用例 | ✅ | 定向 3 passed |

## 5. 完整化与边界

### 5.1 坑：把 `next` 写成立即调用

`invoke_chain` 第一版写成 `for m in middlewares: m(call, core)`，每层都直接调 core，核心函数被调了 N 次。**规则**：中间件拿到的 `next` 是「下一层」，不是「核心」；用递归把下一层包好再传出去。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 异步中间件 | 本章工具全同步 | 09 篇 |
| 中间件配置文件 | 代码传入即可 | 09 篇 |

### 5.3 下一章依赖

03.7 的 `approval_middleware` 实现本章 `ToolMiddleware` 协议，直接塞进 `ToolRegistry(middlewares=[...])`。
