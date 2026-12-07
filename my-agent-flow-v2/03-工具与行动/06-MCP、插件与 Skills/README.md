# 第 03.6 章　MCP、插件与 Skills

[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · 工具协议、技能和插件](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/01_mcp_protocol.md)

**知识点**　MCP 提供工具发现与调用，Skill 把任务方法写成可加载的说明，插件负责可选能力的安装或组合。

**动手观察**　在替身测试核对允许的服务与工具名，再追一次远端方法怎样映射为模型可见名称。用正文的 Skill 小节比对它的加载入口。

> 历史状态（未由本轮复跑）：stdio MCP、技能与插件组件已有测试。聊天入口已按配置装配 MCP，策略层负责外部工具审批。
> 当前重编排状态：章内知识/代码描述与下方测试结果属于历史记录，本轮未复跑本章测试；文章拆分和导航不代表本章已验收。当前统计见[覆盖矩阵](../../重编排框架与覆盖矩阵.md#四类进度账本)；本人学习进度待本人确认。
> 所属：第 03 篇　工具与行动

本章 EvoFlow 源码阅读顺序为 [`h:mcp/config_io.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/mcp/config_io.py)、[`h:mcp/client.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/mcp/client.py)、[`h:mcp/tools.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/mcp/tools.py)、[`g:routers/plugins.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/plugins.py)、[`g:routers/skills.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/skills.py)。[仿写文件与测试索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md#按章对照源码与仿写证据)

## 1. 功能与知识点

### 功能

工具不必都内置，三种外部来源各自一套机制：

1. **MCP（stdio）**：`McpClient` 启动子进程，按 JSON-RPC 逐行收发 `initialize` / `tools/list` / `tools/call`。
2. **插件**：`PluginSpec(name, entry="module:function")`，`load()` 动态导入；失败返回 `None` 并记日志，不拖垮宿主。
3. **Skills**：`manifest.json`（`name/version/entry`）+ `SkillRegistry.install()`；版本必须 `x.y.z`，重名拒绝。

三者共同点：**外部代码不可信**，加载失败必须隔离，不能让一个坏包导致服务起不来。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 协议逐行 | `_request()` 写一行 JSON、读一行 JSON | 多请求顺序不乱 |
| 错误不是结果 | 响应带 `error` 时抛 `RuntimeError` | `test_mcp_stdio_roundtrip` 的 boom |
| 加载失败隔离 | `load()` catch 后返回 None | `test_plugin_load_and_failure_isolation` |
| manifest 安装时校验 | 缺字段/版本不合法直接抛 | `test_skill_manifest_rejects_bad_version` |
| 重名不覆盖 | `install()` 抛「技能已安装」 | `test_skill_manifest_and_install` |
| 空响应要报错 | `readline()` 空 → `RuntimeError` | 防止进程死了还等 |

**最小验收**：假 MCP server 上 `initialize/list_tools/call_tool` 各拿到正确结果，`boom` 抛错；坏插件返回 None；坏 manifest 安装失败。

## 2. 最小调用链

```mermaid
flowchart TD
    A[McpClient(command)] --> B[Popen stdio]
    B --> C[initialize]
    C --> D[tools/list]
    D --> E[tools/call]
    E --> F[结果回给调用方]
    G[PluginSpec] --> H[importlib.import_module]
    H --> I{成功?}
    I -- 否 --> J[log + None]
    I -- 是 --> K[可调用对象]
    L[技能包目录] --> M[read_manifest 校验]
    M --> N[SkillRegistry.install]
```

### 2.1 JSON-RPC 收发

**仿写/教学示例（非 EvoFlow 源码）：** 此代码手写 stdio JSON-RPC 请求；EvoFlow MCP client 采用 MultiServerMCPClient 配置/生命周期，不是该原始传输客户端。

**仿写/功能对照（非 EvoFlow 源码；对照位置：** `/Users/main/EvoFlow/backend/packages/harness/evoflow/mcp/client.py`**）：** 此代码手写 stdio JSON-RPC 请求；EvoFlow MCP client 使用 MultiServerMCPClient 配置和生命周期，不是该原始传输客户端。

```python
# 目录：backend/packages/harness/myagentflow/mcp/；文件：backend/packages/harness/myagentflow/mcp/client.py（阅读示意，不作整文件替换）
payload = {"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}}
self._proc.stdin.write(json.dumps(payload) + "\n")
self._proc.stdin.flush()
line = self._proc.stdout.readline()
if not line:
    raise RuntimeError(f"MCP 服务无响应：{method}")
```

一次请求对应一次响应。**不做并发请求**：id 配对需要读线程，本章先保证顺序正确。

### 2.2 manifest 校验

```python
# 目录：backend/packages/harness/myagentflow/skills/；文件：backend/packages/harness/myagentflow/skills/registry.py（阅读示意，不作整文件替换）
_VER = re.compile(r"^\d+\.\d+\.\d+$")
for key in ("name", "version", "entry"):
    if not data.get(key):
        raise ValueError(f"manifest 缺少字段：{key}")
if not _VER.match(data["version"]):
    raise ValueError(f"版本号不合法：{data['version']}")
```

版本只认三段数字：`v1.0` 或日期版本会让「谁更新」无法比较。

### 2.3 失败点

- MCP server 写了日志到 stdout：会污染 JSON 行，必须要求它只输出协议行（真实 server 通常写 stderr）。
- 子进程卡死：`readline()` 会永久阻塞；本章没有超时。
- 插件 entry 指向不存在模块：返回 None，调用方要自己判空。

## 动手复刻

本节的实作步骤已独立成文：[打开独立实作文章](./动手实现.md)。旧的 `#动手复刻` 锚点保留，旧链接仍可到达本入口。
## 3. 代码创建

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `mcp/client.py` | stdio JSON-RPC | `McpClient` |
| 2 | `mcp/bridge.py` | MCP 工具进本地注册表 | `register_mcp_tools` |
| 3 | `skills/loader.py` | 插件动态导入 | `PluginSpec`、`load`、`load_all` |
| 4 | `skills/registry.py` | manifest 校验与安装 | `Manifest`、`read_manifest`、`SkillRegistry` |
| 5 | `tests/chapters/test_ch03_06_mcp_skills.py` | 四条链路（含 MCP→ToolRegistry） | 6 个用例 |

### 3.1 为什么 MCP 先做 stdio

HTTP/SSE 传输要额外处理鉴权、重连、会话 id；stdio 把「协议本身」讲清楚，也最适合本地工具服务器。

### 3.2 取舍：自动注册 vs 显式桥接

MINIMAL 桥接已经落地：`register_mcp_tools(registry, client, prefix="mcp__")` 把 `tools/list` 的 name/description/inputSchema 转成 `ToolSpec`，调用时闭包绑定远端工具名并回灌文本。桥接函数也由聊天入口通过 `register_configured_mcp_tools` 调用。工具 schema 要占用模型预算，装配时按服务器划分命名空间。重名由 `ToolRegistry.register` 直接拒绝，不静默覆盖内置工具。

### 3.3 Harbor404 架构建议与 EvoFlow 两条真实调用链

Harbor404 的《[MCP 中台 Tool 数量治理成熟架构方案](https://harbor404.fushenlin.com/notes/mcp-tool-governance-architecture/)》建议按业务域拆 Server、用 Scope 做确定性授权过滤、运行时检索/rerank 以缩小候选，并通过离线相似度与 LLM 初筛、人工复核治理重复工具。它提醒我们工具数量会增加 schema 上下文成本、选择混淆和权限维护难度；语义相近不应直接自动合并或删除。这些是架构建议，不是 EvoFlow 实现证明。

以下源码结论均对应固定提交 [`ad05f276`](https://github.com/EvovexAI/EvoFlow/tree/ad05f276b3f6682366c944776e609924ff4ac47c)。**外部 MCP 客户端接入**（本章现有 `config_io.py → client.py → tools.py`）与 EvoFlow 自带的 **MCP 服务端**是两条方向相反的链，不要混为同一条调用链。

#### 3.3.1 MCP 服务端：请求进入 CapabilityRegistry

```text
FastAPI POST /mcp
  → mcp_post：校验 bearer token、构造 remote CallerCtx、解析 JSON-RPC
  → handle_mcp_request
  → tools/list：CapabilityRegistry.tool_specs(Surface.Remote)
  → tools/call：CapabilityRegistry.dispatch(name, args, caller_ctx)
  → 权限决策 → 参数模型校验/handler → MCP 文本结果
```

- 入口 [`app/gateway/routers/mcp_server.py` 的 `mcp_post`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/mcp_server.py#L145) 从 Authorization bearer token 解析调用者；`_build_caller_ctx` 固定设置 `remote=True` 并携带 identity id（[`L112`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/mcp_server.py#L112)）。无效凭证在进入 JSON-RPC 路由前失败；坏 JSON 返回 400。
- [`mcp/server.py` 的 `_handle_tools_list` 与 `_handle_tools_call`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/mcp/server.py#L149) 分别列出 Remote surface 可见工具、把调用交给 registry。未知方法名、拒绝、需要确认和参数校验错误有逻辑错误结果；成功时运行 handler 并回 MCP text content。确认需求/逻辑错误与传输层 HTTP/JSON-RPC 失败应区分。
- [`capability/registry.py` 的 `tool_specs`/`dispatch`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/capability/registry.py#L270)：列表会隐藏在该 surface 被硬拒绝的能力；调用前按 `CallerCtx.surface()` 与 danger 元数据决策，Deny 返回 error，Confirm 返回 `needs_confirmation`，Allow 才进入 handler。handler 包装器通过 [`Capability.from_model`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/capability/registry.py#L166) 用 Pydantic 校验参数，校验失败返回结构化错误；重复注册会抛 `ValueError`（[`register`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/capability/registry.py#L253)）。HTTP 入口调用者与注册/策略实现共同构成这条链；不可把它缩写成“按业务域自动拆分与发现”。

#### 3.3.2 Agent 运行时发现：按需披露 schema，不是向量检索

`make_lead_agent` 在 `tool_search` 配置开启时建立 deferred registry，并装配 `DeferredToolFilterMiddleware`；模型调用前 `_filter_tools` 隐藏尚未加载的 schema，已显式装配的 MCP 工具保持可见。模型调用 `tool_search` 后，`DeferredToolRegistry.search` 用精确名称、关键词/正则匹配描述，候选最多 10 个；随后 middleware 把命中的确切工具名写入状态供后续调用。入口可从 [`lead_agent/agent.py` 的 `_build_middlewares`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L794) 追到 [`DeferredToolFilterMiddleware._filter_tools`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/middlewares/deferred_tool_filter_middleware.py#L113)、[`DeferredToolRegistry.search`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/builtins/tool_search.py#L65) 和 [`tool_search`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/builtins/tool_search.py#L263)。这是运行时渐进披露；已读实现使用名称/文本匹配，不等同于 Harbor404 建议的 BM25/向量检索与 rerank。

本次核对确认了 surface/danger 权限门、Remote 工具列表、受控 dispatch 和渐进 schema 发现。**业务域 Server 分区、离线相似度 + LLM 判重 + 人工复核**在本次检查的调用链中没有实现证据，暂列知识扩展/待核实；这不是对整个仓库的全局缺失结论。仿写章仍是本地 stdio MCP、插件与 Skills 生命周期教学，不据此新增上游没有证据的功能。

## 4. 测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_mcp_stdio_roundtrip` | initialize/list/call 三步 + error 抛错 |
| 正常 | `test_skill_manifest_and_install` | 安装成功、重复安装拒绝 |
| 失败 | `test_skill_manifest_rejects_bad_version` | `v1.0` 被拒 |
| 容错 | `test_plugin_load_and_failure_isolation` | 好插件返回函数，坏插件返回 None |

### 4.2 运行

工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch03_06_mcp_skills.py tests/chapters/test_ch03_06_mcp_assembly.py -q
```

组件用例与装配用例合计 11 项。

## 5. 完整化

将 `mcp` 写入 `config.yaml` 根层，与 models、checkpointer 和 storage 同级。`mcp.servers` 每项包含 `name`、命令参数列表 `command` 和可选 `prefix`。默认前缀为 `mcp__<name>__`。`POST /api/chat` 装配服务器工具，列表为空时跳过。坏条目或单个 server 装配失败记录日志。

默认命名空间内的外部工具先进入审批。免审批名单由 `mcp.allow` 和运行时追加的 `MYAF_MCP_ALLOW` 取并集，匹配工具全名。保留默认命名空间可进入这条按 `mcp__` 匹配的策略。自定义前缀需另行验证是否满足所需审批策略。

后续阅读 HTTP 传输、OAuth、超时重连、缓存及 Skills 生命周期时，对照原仓对应服务和测试入口。

## 6. 边界与验收

执行 §4 命令，核对 stdio 回环、坏条目隔离、命名注册、空配置、默认审批和白名单。现有装配测试使用替身；远端 HTTP／OAuth、超时重连和热插拔需要专项验证。

### 下一章依赖

03.7 的策略要覆盖「外部工具」：MCP/插件工具默认不属于 shell，若直接放行，等于绕过审批。桥接时必须给每个工具标权限级别。
