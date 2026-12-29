# 第 03.7 章　权限、沙箱与审批

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 03.7](./学习卡-03.7.md)** · 上一章：[03.6 MCP、插件与 Skills](../06-MCP、插件与%20Skills/README.md) · 下一章：[03.8 工具搜索与按轮绑定](../08-工具搜索与按轮绑定/README.md)

**一句话**：策略先判 ALLOW / ASK / DENY；ASK 生成审批单，批准后同 call_id 重放才真正执行，且批准单只能消费一次。

本章**新建 1 个模块**，收口线从 125 涨到 **130 passed**。

## 0. 前置与目录结构

**前置**：03.2 `ToolMiddleware` / `ToolCall`；03.2 接线后的 `invoke(name, args, call_id=)`。

**本章结束后你能**：

- 说出默认策略：只读放行、写入审批、其余拒绝
- 走一遍：被拦 → 出票 → 批准 → 重放 → 执行一次
- 解释 `replay` 字典为什么保存引用、为什么 `take_approved` 只能成功一次

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/tools/
└── ⏩ policy.py                   Rule / PolicyEngine / ApprovalStore / approval_middleware / approved_replay
tests/tools/
└── ⏩ test_ch03_07_policy.py     5 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `policy.py` | 工具调用的权限层：规则、审批单、审批中间件、重放表 | `execution_security/{approval,config,permission_preset,runner}.py`；`agents/tool_approval_resume.py` |
| 2 | `test_ch03_07_policy.py` | 5 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 默认拒绝 | `PolicyEngine()` 无规则时只放行只读 | 新加的写工具忘了配规则，应当被拦而不是被放行 |
| call_id 是重放钥匙 | 审批单绑定 `call_id` | 批准的是「这一次调用」，不是「这个工具」 |
| 批准单消费一次 | 状态 consumed 后再取返回 None | 防止一次批准被反复重放 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 内存审批单 vs 落库 | 内存 | 进程重启审批丢失 | 04 篇后落库 |
| 参数级规则 | `arg_equals` 只支持相等 | 无法表达范围 | 按需扩规则 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `Rule` + `PolicyEngine.decide` | 默认策略保守 | `execution_security/permission_preset.py` |
| 2 | `ApprovalStore` | pending → approved / rejected / expired → consumed | `execution_security/approval.py` |
| 3 | `approval_middleware` | 未批准返回「等待审批」文本 | `agents/middlewares/tool_approval_middleware.py` |
| 4 | `approved_replay` + 重放 | 同 call_id 再调执行一次 | `agents/tool_approval_resume.py` |
| 5 | 5 个用例 | 130 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `policy.py` | [01 策略与审批](./01-策略与审批.md) | `ALLOW`、`ASK`、`DENY`、`Rule`、`PolicyEngine.decide`、`ApprovalStore`、`ApprovalTicket`、`approval_middleware`、`approved_replay` |
| `test_ch03_07_policy.py` | [02 测试-5个用例](./02-测试-5个用例.md) | 5 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（5 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_unapproved_call_is_blocked_and_ticket_created` | 未批准就执行了 | 核心 0 次；pending 1 张 |
| 2 | `test_arg_rule_denies_without_ticket` | 参数规则命中仍出票 | 直接 DENY，无票 |
| 3 | `test_approved_replay_runs_exactly_once` | 批准后没执行 / 执行两次 | 第一次执行 1 次；再调 0 次 |
| 4 | `test_expired_ticket_cannot_be_approved` | 过期票仍可批准 | `decide` 返回 None |
| 5 | `test_default_policy_is_conservative` | 默认放行了写操作 | 写 → ASK，未知 → DENY |

**125 + 5 = 130 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（03.7 收口时 130）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `Rule` + `PolicyEngine.decide` | ✅ | 默认策略保守 |
| 2 `ApprovalStore` | ✅ | pending → approved / rejected / expired → consumed |
| 3 `approval_middleware` | ✅ | 未批准返回「等待审批」文本 |
| 4 `approved_replay` + 重放 | ✅ | 同 call_id 再调执行一次 |
| 5 5 个用例 | ✅ | 130 passed |

## 5. 完整化与边界

### 5.1 坑：`replay` 保存了字典拷贝

第一版 `approval_middleware(policy, store, replay=dict(replay))`，调用方批准后 `replay.update(...)` 改的是自己的字典，中间件看的是拷贝，批准永远不生效。**规则**：`replay` 保存调用方传入字典的引用，不拷贝。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 审批单落库 | 内存够演示 | 04 篇 |
| 跨进程恢复 | 需要持久化 | 04 篇后 |
| 沙箱进程 | 系统层隔离 | 09 篇 |

### 5.3 下一章依赖

03.8 的 `PermissionError` 回灌和本章共用：不可见 / 未批准都不炸图，而是变成文本让模型知道下一步。
