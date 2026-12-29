# 第 03.6 章　MCP、插件与 Skills

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 03.6](./学习卡-03.6.md)** · 上一章：[03.5 浏览器与 Computer-Use](../05-浏览器与%20Computer-Use/README.md) · 下一章：[03.7 权限、沙箱与审批](../07-权限、沙箱与审批/README.md)

**一句话**：外部工具统一命名 `mcp__server__tool`、按白名单装配、远端 schema 本地照样校验；插件声明的工具必须和实际注册一致。

本章**新建 1 个模块**，收口线从 120 涨到 **125 passed**。

## 0. 前置与目录结构

**前置**：03.1 `ToolRegistry` / `validate_args`。

**本章结束后你能**：

- 解释 `qualified_tool_name` / `server_of` 的往返
- 说出 `assemble_mcp_tools(allow=None)` 为什么默认拒绝
- 用 `load_plugin` 发现声明与实际不一致
- 解析一个带 frontmatter 的 Skill 文本

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/tools/
└── ⏩ mcp.py                     qualified_tool_name / FakeMcpClient / assemble_mcp_tools / load_plugin / load_skill
tests/tools/
└── ⏩ test_ch03_06_mcp_skills.py 5 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `mcp.py` | 把 MCP server 的工具装进 registry；校验插件声明；解析 Skill 文本 | `mcp/client.py:11 build_server_params`；`mcp/binding.py:61 qualified_mcp_tool_name`、`:55 allowed_mcp_server_ids`；`skills/frontmatter.py`、`skills/loader.py`；`plugins/` |
| 2 | `test_ch03_06_mcp_skills.py` | 5 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 默认拒绝 | `allow=None` 一个都不装 | 外部 server 可能暴露危险工具，没明确允许就不该出现在模型面前 |
| 命名空间前缀 | `mcp__<server>__<tool>` | 两个 server 同名工具不冲突，`server_of` 能反查来源 |
| 声明 = 实际 | `load_plugin` 比对声明列表和注册结果 | 插件说装了 A、B，却只装了 A，是插件 bug，启动时就该失败 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 真 MCP 客户端 vs 假客户端 | `FakeMcpClient` | 不连真实进程 | 09 篇换 client，装配不变 |
| Skills 全文注入 vs 按需 | 全文段落 | Skills 多了会占 system | 按任务匹配后再注入 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | 命名 | `qualified_tool_name('s','t') == 'mcp__s__t'` 往返 | `mcp/binding.py:61` |
| 2 | `FakeMcpClient` | `list_tools/call_tool` 记录调用 | `mcp/client.py:11` |
| 3 | `assemble_mcp_tools` | allow=None → 0 个；远端 schema 本地校验 | `mcp/binding.py:55` |
| 4 | `load_plugin` | 声明 2 个实际 1 个 → ValueError | `plugins/` |
| 5 | Skill 解析 | frontmatter + 正文 + 格式化 | `skills/frontmatter.py` |
| 6 | 5 个用例 | 125 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `mcp.py` | [01 MCP 装配、插件与 Skills](./01-MCP%20装配、插件与%20Skills.md) | `qualified_tool_name`、`server_of`、`McpToolInfo`、`FakeMcpClient`、`assemble_mcp_tools`、`load_plugin`、`parse_frontmatter`、`load_skill`、`format_skill_section` |
| `test_ch03_06_mcp_skills.py` | [02 测试-5个用例](./02-测试-5个用例.md) | 5 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（5 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_qualified_name_round_trip` | 命名反查不回原值 | `server_of(qualified_tool_name(s, t)) == s` |
| 2 | `test_allowlist_decides_what_gets_assembled` | 白名单外工具被装进来 | allow=None → 0；allow=['a'] → 只装 a |
| 3 | `test_remote_schema_is_validated_locally` | 远端工具参数没校验 | 不合规 → 错误文本，client 0 次调用 |
| 4 | `test_plugin_declared_must_match_actual` | 插件声明和实际不符却通过 | 抛 ValueError |
| 5 | `test_skill_frontmatter_and_section` | frontmatter 解析失败 | name/description 读出；段落含正文 |

**120 + 5 = 125 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（03.6 收口时 125）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 命名 | ✅ | `qualified_tool_name('s','t') == 'mcp__s__t'` 往返 |
| 2 `FakeMcpClient` | ✅ | `list_tools/call_tool` 记录调用 |
| 3 `assemble_mcp_tools` | ✅ | allow=None → 0 个；远端 schema 本地校验 |
| 4 `load_plugin` | ✅ | 声明 2 个实际 1 个 → ValueError |
| 5 Skill 解析 | ✅ | frontmatter + 正文 + 格式化 |
| 6 5 个用例 | ✅ | 125 passed |

## 5. 完整化与边界

### 5.1 坑：白名单语义写反

第一版把 `allow=None` 理解成「不限制，全装」。测试 `test_allowlist_decides_what_gets_assembled` 直接抓出来。**规则**：`None` = 没人授权 = 一个都不装；要全装得显式传名字列表。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 真 MCP 传输 | stdio/HTTP 连接 | 09 篇 |
| Skills 自动匹配 | 全部注入 | 按需检索后做 |
| 插件热加载 | 启动时加载一次 | 09 篇 |

### 5.3 下一章依赖

03.7 对装配进来的 MCP 工具同样走 `PolicyEngine.decide()`；`mcp__` 前缀可以作为按 server 授权的依据。
