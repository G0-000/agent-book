# 第 03 篇　工具与行动

[上一篇](../02-上下文与短期记忆/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../04-运行状态与持久化/README.md)

## 本篇对应的代码

[分支 篇03-工具与行动](https://github.com/G0-000/AgentFlowBot/tree/%E7%AF%8703-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8) 保存 03.1–03.8 全部 8 章完成后的累计代码。[固定正文](https://github.com/G0-000/agent-book/tree/b288eb2c05de61b8f05e8b69d647acf33194da90/my-agent-flow-v2/03-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8) · [固定代码 563e9d6c](https://github.com/G0-000/AgentFlowBot/tree/563e9d6cd5f7550b7f18b2e674191f32718a9d50) · [各篇版本总表](../按篇检出代码.md)。

1. 在 AgentFlowBot 仓库切到本篇。

```sh
git switch 篇03-工具与行动
```

2. 进入该分支的 `backend` 目录，运行全部离线回归。本次 143 项通过。

```sh
uv run --locked pytest -q
```

**一句话**：注册表是唯一入口：参数先按声明校验再进函数，调用要穿过中间件链，宿主文件只能在工作区内读写，外部工具默认不接，写操作默认要审批。

本篇在 `AgentFlowBot` 新建 **1 个包 `tools/` 的 8 个模块**（`schema` / `middleware` / `host` / `background` / `browser` / `mcp` / `policy` / `discovery`），重写 `tools/registry.py`，改 `agents/lead_agent/graph.py`，收口线从 109 项增至 **143 项**。

## 0. 前置与目录结构

**前置**：02 篇全部（`build_graph` / `run_once` / `default_registry` / `maybe_persist`）。

**本篇结束后你能**：

- 说清 `validate_args` 为什么在函数执行前拦住嵌套参数，错误路径怎么定位到 `filters.tags[1]`
- 画出 `invoke_chain` 的「外层先入后出」顺序，并解释短路时核心函数为什么不会执行
- 用 `Workspace.resolve()` 拒掉 `../` 和符号链接两种越界
- 解释 MCP 工具名为什么是 `mcp__server__tool`、`allow=None` 为什么等于一个都不接
- 跑通一次「未批准被拦 → 批准 → 同 call_id 重放 → 只执行一次」
- 让模型先 `search_tools`，下一轮才看到目标工具的 schema

**本篇目录结构**（相对 `AgentFlowBot/`；⏩ 本篇新建，✏️ 本篇修改，✅ 已有）

```text
AgentFlowBot/backend/
├── packages/harness/agentflowbot/
│   ├── ⏩ tools/
│   │   ├── schema.py                      03.1 参数校验
│   │   ├── registry.py（重写）            03.1 先校验与检查可见性，03.2 接入中间件
│   │   ├── middleware.py                   03.2 中间件链 / 审计 / 黑名单
│   │   ├── host.py                         03.3 工作区与文件工具
│   │   ├── background.py                   03.4 后台任务与快照
│   │   ├── browser.py                      03.5 浏览器会话
│   │   ├── mcp.py                          03.6 MCP 装配 / 插件 / Skills
│   │   ├── policy.py                       03.7 策略 / 审批单 / 审批中间件
│   │   └── discovery.py                    03.8 工具搜索与按轮绑定
│   └── ✏️ agents/lead_agent/graph.py       03.8 discovery / call_id / PermissionError 回灌
└── tests/tools/                            本篇各章的定向用例
```

## 1. 功能与知识点

| 章 | 功能 | 一句话知识点 |
|---|---|---|
| [03.1 工具协议与注册](./01-工具协议与注册/README.md) | `validate_args` 在函数执行前拦住不合规参数；`ToolRegistry.invoke` 成唯一入口 | 错误带路径；默认校验在嵌套参数不合规时阻止执行；显式关闭后由调用方承担校验 |
| [03.2 工具分发与中间件](./02-工具分发与中间件/README.md) | `invoke_chain` 包住核心函数；审计只记元数据 | 外层先入后出；短路时核心函数执行 0 次 |
| [03.3 宿主边界与直接执行](./03-宿主边界与直接执行/README.md) | `Workspace` 限死根目录，文件工具只返回错误文本 | `../` 与符号链接越界都被拒 |
| [03.4 后台任务与输出快照](./04-后台任务与输出快照/README.md) | `BackgroundTasks.submit` 返回 task_id，输出按行收集可快照 | 合作取消检查点、收据清理与线程退出，快照取尾部切片 |
| [03.5 浏览器与 Computer-Use](./05-浏览器与%20Computer-Use/README.md) | 先 observe 得到元素 id，再 act；每个 action 先落事件再改状态 | 无效 action 状态不变但事件有记录 |
| [03.6 MCP、插件与 Skills](./06-MCP、插件与%20Skills/README.md) | `assemble_mcp_tools` 按白名单装配；插件声明与实际注册必须一致 | `allow=None` 一个都不接；远端 schema 本地照样校验 |
| [03.7 权限、沙箱与审批](./07-权限、沙箱与审批/README.md) | `PolicyEngine.decide` → `ApprovalStore` 出票 → 批准后同 call_id 重放执行 | 未批准被拦；批准单只能消费一次 |
| [03.8 工具搜索与按轮绑定](./08-工具搜索与按轮绑定/README.md) | `ToolDiscovery.search` 命中后 `reveal`，`schemas_for_turn()` 下一轮才绑定 | 猜名调不可见工具 → PermissionError 回灌；处理函数执行 0 次 |

## 2. 运行与验收

在 `AgentFlowBot/backend/`，完成 03.8 后运行下列两步。

1. 运行当前阶段的累计测试，预期 143 项通过。

```bash
make test
```

2. 检查代码风格。

```bash
make lint
```

| 章 | 验收看到什么 | 状态 |
|---|---|---|
| 03.1 | 返回 `[]`；两条错误都带字段名 | ✅ 116 passed |
| 03.2 | 记录顺序精确匹配；核心执行 0 次 | ✅ 119 passed |
| 03.3 | 两种都抛 ValueError，且错误不含真实路径；写后读回一致；列目录含该文件 | ✅ 122 passed |
| 03.4 | 取消后可回读空收据或一行写入；异常保留错误；join 后线程已退出 | ✅ 128 passed |
| 03.5 | click link 后当前页面 url 变化；状态不变；events 有一条 failed | ✅ 131 passed |
| 03.6 | `server_of(qualified_tool_name(s, t)) == s`；allow=None → 0；allow=['a'] → 只装 a | ✅ 136 passed |
| 03.7 | 核心 0 次；pending 1 张；直接 DENY，无票 | ✅ 141 passed |
| 03.8 | `schemas_for_turn()` 第一次不含、第二次含；处理函数 0 次；回灌含「search_tools」 | ✅ 143 passed |

## 3. 与 EvoFlow 的差异（记账）

| 项 | EvoFlow（v1.3.70 / 1.4.0） | 本篇 | 何时补 |
|---|---|---|---|
| 参数校验器 | `tools/minimal_schema.py` + `arg_coerce.py`（会尝试纠偏） | `schema.py` 只校验不纠偏，不合规直接回错误文本 | 需要容错时再加 coerce 层 |
| 工具目录 | `tools/tool_catalog.py:127 _core_tool_names` 分层 | `registry.set_visible()` 一层可见集合 | 09 篇按角色分层 |
| 审批 | `execution_security/` 四模块 + `agents/tool_approval_resume.py` 跨进程恢复 | `policy.py` 内存审批单 + 同进程重放 | 04 篇后把审批单落库 |
| MCP 客户端 | `mcp/client.py:11 build_server_params` 真连 stdio/HTTP | `FakeMcpClient` 假客户端 | 接真 MCP 时换 client，装配逻辑不变 |
| 浏览器 | Playwright / Computer-Use 真驱动 | `BrowserSession` 内存假页面 | 08 篇接真浏览器 |
