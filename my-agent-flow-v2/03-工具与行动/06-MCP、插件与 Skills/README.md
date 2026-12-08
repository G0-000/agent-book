# 第 03.6 章　MCP、插件与 Skills

[章节目录](../README.md#章节) · [agent_learning · 工具协议、技能和插件](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/01_mcp_protocol.md)

**知识点**　MCP 提供工具发现与调用，Skill 把任务方法写成可加载的说明，插件负责可选能力的安装或组合。

**动手观察**　在替身测试核对允许的服务与工具名，再追一次远端方法怎样映射为模型可见名称。用正文的 Skill 小节比对它的加载入口。

## 0. 前置与目录结构

**前置**：沿用01.1的项目环境与03.1的ToolRegistry；本章用本地fake MCP server验证协议，不依赖流事件模块。

**本章结束后你能**：假 MCP server 上 `initialize/list_tools/call_tool` 各拿到正确结果，`boom` 抛错；坏插件返回 None；坏 manifest 安装失败。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── mcp/
    │               └── client.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            ├── test_ch03_06_mcp_assembly.py    ← 本章测试
            └── test_ch03_06_mcp_skills.py    ← 本章测试
```

> **复现状态**：本章完整闭环尚未在独立目录复现；本页仍有依赖或接线缺口，见[逐章复现缺口审计](../../00-%E6%80%BB%E8%A7%88/%E8%BF%87%E7%A8%8B%E8%AE%B0%E5%BD%95/%E9%80%90%E7%AB%A0%E5%A4%8D%E7%8E%B0%E7%BC%BA%E5%8F%A3%E5%AE%A1%E8%AE%A1-20261208.md)。本章后续测试命令引用仓库用例时，不代表正文代码已闭环。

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

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:mcp/config_io.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/mcp/config_io.py) → [`h:mcp/client.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/mcp/client.py) → [`h:mcp/tools.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/mcp/tools.py) → [`g:routers/plugins.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/plugins.py) → [`g:routers/skills.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/skills.py)

先修知识与实验：[agent_learning · 工具协议、技能和插件](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/01_mcp_protocol.md) · [篇级代码](../../03-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8/README.md#章节)

**与 EvoFlow 的差异**：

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

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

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

### 3.1 JSON-RPC 收发

my-agent-flow/backend/packages/harness/myagentflow/mcp/client.py
```python
payload = {"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}}
self._proc.stdin.write(json.dumps(payload) + "\n")
self._proc.stdin.flush()
line = self._proc.stdout.readline()
if not line:
    raise RuntimeError(f"MCP 服务无响应：{method}")
```

一次请求对应一次响应。**不做并发请求**：id 配对需要读线程，本章先保证顺序正确。

### 3.2 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/mcp/assembly.py` 创建或修改 `parse_server_specs`，将紧接着的代码写入该模块；从 `my-agent-flow/backend` 目录运行 `uv run pytest tests/chapters/test_ch03_06_mcp_skills.py tests/chapters/test_ch03_06_mcp_assembly.py -q`，确认一个有效 fs 配置得到前缀 mcp__fs__；空列表得到空结果。

my-agent-flow/backend/packages/harness/myagentflow/mcp/assembly.py

```python
def parse_server_specs(config: McpConfig | None = None) -> list[dict[str, Any]]:
    """把 mcp.servers 摊平成装配项；缺 command 的条目跳过，不让启动失败。"""
    if config is None:
        config = get_app_config().mcp
    specs: list[dict[str, Any]] = []
    for item in config.servers:
        if not item.command:
            logger.warning("skip MCP server without command: %r", item.name)
            continue
        specs.append(
            {
                "name": item.name,
                "command": list(item.command),
                "prefix": item.prefix or f"mcp__{item.name}__",
            }
        )
    return specs
```

### 3.3 manifest 校验

my-agent-flow/backend/packages/harness/myagentflow/skills/registry.py
```python
_VER = re.compile(r"^\d+\.\d+\.\d+$")
for key in ("name", "version", "entry"):
    if not data.get(key):
        raise ValueError(f"manifest 缺少字段：{key}")
if not _VER.match(data["version"]):
    raise ValueError(f"版本号不合法：{data['version']}")
```

版本只认三段数字：`v1.0` 或日期版本会让「谁更新」无法比较。

### 3.4 失败点

- MCP server 写了日志到 stdout：会污染 JSON 行，必须要求它只输出协议行（真实 server 通常写 stderr）。
- 子进程卡死：`readline()` 会永久阻塞；本章没有超时。
- 插件 entry 指向不存在模块：返回 None，调用方要自己判空。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `mcp/client.py` | stdio JSON-RPC | `McpClient` |
| 2 | `mcp/bridge.py` | MCP 工具进本地注册表 | `register_mcp_tools` |
| 3 | `skills/loader.py` | 插件动态导入 | `PluginSpec`、`load`、`load_all` |
| 4 | `skills/registry.py` | manifest 校验与安装 | `Manifest`、`read_manifest`、`SkillRegistry` |
| 5 | `tests/chapters/test_ch03_06_mcp_skills.py` | 四条链路（含 MCP→ToolRegistry） | 6 个用例 |

### 3.5 为什么 MCP 先做 stdio

HTTP/SSE 传输要额外处理鉴权、重连、会话 id；stdio 把「协议本身」讲清楚，也最适合本地工具服务器。

### 3.6 取舍：自动注册 vs 显式桥接

MINIMAL 桥接已经落地：`register_mcp_tools(registry, client, prefix="mcp__")` 把 `tools/list` 的 name/description/inputSchema 转成 `ToolSpec`，调用时闭包绑定远端工具名并回灌文本。桥接函数也由聊天入口通过 `register_configured_mcp_tools` 调用。工具 schema 要占用模型预算，装配时按服务器划分命名空间。重名由 `ToolRegistry.register` 直接拒绝，不静默覆盖内置工具。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_mcp_stdio_roundtrip` | initialize/list/call 三步 + error 抛错 |
| 正常 | `test_skill_manifest_and_install` | 安装成功、重复安装拒绝 |
| 失败 | `test_skill_manifest_rejects_bad_version` | `v1.0` 被拒 |
| 容错 | `test_plugin_load_and_failure_isolation` | 好插件返回函数，坏插件返回 None |

### 4.2 运行

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch03_06_mcp_skills.py tests/chapters/test_ch03_06_mcp_assembly.py -q
```

组件用例与装配用例合计 11 项。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch03_06_mcp_assembly.py`

```python
"""03.6 / 03.7：MCP 配置装配（config.yaml 的 mcp 段）与「外部工具默认需审批」。"""

from __future__ import annotations

import pytest

class FakeMcpClient:
    def __init__(self, command: list[str]):
        self.command = command
        self.closed = False

    def initialize(self) -> dict:
        return {}

    def list_tools(self) -> list[dict]:
        return [
            {
                "name": "read_file",
                "description": "读文件",
                "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}},
            }
        ]

    def call_tool(self, name: str, args: dict) -> dict:
        return {"content": [{"type": "text", "text": f"{name}:{args.get('path')}"}]}

    def close(self) -> None:
        self.closed = True

def test_parse_specs_skips_bad_entries():
    from myagentflow.config.mcp_config import McpConfig
    from myagentflow.mcp.assembly import parse_server_specs

    # 缺 command 的条目直接跳过，不让启动失败；前缀缺省 mcp__<name>__
    specs = parse_server_specs(
        McpConfig(servers=[{"name": "fs", "command": ["echo"]}, {"name": "bad"}])
    )
    assert len(specs) == 1
    assert specs[0]["prefix"] == "mcp__fs__"

    # 没配 mcp.servers → 空列表，不启动任何子进程
    assert parse_server_specs(McpConfig()) == []

def test_register_configured_tools():
    from myagentflow.config.mcp_config import McpConfig
    from myagentflow.mcp.assembly import register_configured_mcp_tools, reset_clients
    from myagentflow.tools.registry import ToolRegistry

    config = McpConfig(servers=[{"name": "fs", "command": ["fake"]}])
    registry = ToolRegistry()
    names = register_configured_mcp_tools(
        registry, config=config, client_factory=FakeMcpClient
    )

    assert names == ["mcp__fs__read_file"]
    assert registry.call("mcp__fs__read_file", {"path": "a.md"}) == "read_file:a.md"
    reset_clients()

def test_mcp_tool_requires_approval_by_default():
    from myagentflow.agents.middlewares.policy import ApprovalRequired, PolicyMiddleware
    from myagentflow.sandbox.approvals import ApprovalStore
    from myagentflow.tools.executor import ToolCallRequest

    store = ApprovalStore()
    middleware = PolicyMiddleware(store)
    request = ToolCallRequest(
        tool_call={"name": "mcp__fs__read_file", "args": {"path": "a.md"}, "id": "c1"},
        run_id="run-1",
    )

    with pytest.raises(ApprovalRequired) as exc:
        middleware.wrap_tool_call(request, lambda r: "ok")

    approval_id = exc.value.approval_id
    store.resolve(approval_id, "approved")
    request.metadata = {"approval_id": approval_id}
    assert middleware.wrap_tool_call(request, lambda r: "ok") == "ok"

def test_mcp_tool_allow_via_config_or_env(monkeypatch):
    from myagentflow.agents.middlewares.policy import PolicyMiddleware
    from myagentflow.config.app_config import (
        AppConfig,
        reset_app_config,
        set_app_config,
    )
    from myagentflow.config.mcp_config import McpConfig
    from myagentflow.sandbox.approvals import ApprovalStore
    from myagentflow.tools.executor import ToolCallRequest

    request = ToolCallRequest(tool_call={"name": "mcp__fs__read_file", "args": {}, "id": "c1"})

    # 环境变量 MYAF_MCP_ALLOW：运行时覆盖仍然有效
    monkeypatch.setenv("MYAF_MCP_ALLOW", "mcp__fs__read_file")
    assert PolicyMiddleware(ApprovalStore()).wrap_tool_call(request, lambda r: "ok") == "ok"

    # config.yaml 的 mcp.allow：结构化配置同样放行（此时不带环境变量）
    monkeypatch.delenv("MYAF_MCP_ALLOW", raising=False)
    set_app_config(AppConfig(mcp=McpConfig(allow=["mcp__fs__read_file"])))
    try:
        assert PolicyMiddleware(ApprovalStore()).wrap_tool_call(request, lambda r: "ok") == "ok"
    finally:
        reset_app_config()  # 还原「未加载」状态，避免污染其它测试

def test_parse_specs_defaults_to_app_config(monkeypatch, tmp_path):
    """不设环境变量、只写 config.yaml 的 mcp 段也能装配（缺省走 get_app_config）。"""
    from myagentflow.config.app_config import reset_app_config
    from myagentflow.mcp.assembly import parse_server_specs

    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        "mcp:\n"
        "  servers:\n"
        "    - name: fs\n"
        "      command: [echo]\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("MYAGENTFLOW_CONFIG_PATH", str(config_file))
    monkeypatch.delenv("MYAF_MCP_SERVERS", raising=False)
    reset_app_config()
    try:
        specs = parse_server_specs()
        assert [s["name"] for s in specs] == ["fs"]
        assert specs[0]["prefix"] == "mcp__fs__"
    finally:
        reset_app_config()
```

`backend/tests/chapters/test_ch03_06_mcp_skills.py`

```python
"""第 03.6 章：MCP 客户端与 Skills 注册的最小行为测试。

覆盖：
- MCP：stdio 子进程按 JSON-RPC 应答 initialize / tools/list / tools/call
- MCP 错误：服务返回 error 时抛 RuntimeError，不把 error 当结果
- Skills：manifest 校验、重复安装拒绝、版本号格式
- 插件加载：entry 可导入时返回函数；导入失败返回 None 且不抛
"""

from __future__ import annotations

import json
import sys
import textwrap

import pytest

_SERVER = textwrap.dedent(
    """
    import json, sys

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        method = req.get("method")
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05", "serverInfo": {"name": "fake"}}
        elif method == "tools/list":
            result = {"tools": [{"name": "echo", "description": "echo text"}]}
        elif method == "tools/call":
            args = (req.get("params") or {}).get("arguments") or {}
            result = {"content": [{"type": "text", "text": str(args.get("text", ""))}]}
        elif method == "boom":
            print(json.dumps({"jsonrpc": "2.0", "id": req.get("id"),
                              "error": {"code": -32000, "message": "boom"}}), flush=True)
            continue
        else:
            result = {}
        print(json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": result}), flush=True)
    """
)

def test_mcp_stdio_roundtrip(tmp_path):
    from myagentflow.mcp.client import McpClient

    script = tmp_path / "fake_mcp.py"
    script.write_text(_SERVER, encoding="utf-8")

    client = McpClient([sys.executable, str(script)])
    try:
        init = client.initialize()
        assert init["serverInfo"]["name"] == "fake"

        tools = client.list_tools()
        assert tools[0]["name"] == "echo"

        out = client.call_tool("echo", {"text": "hi"})
        assert out["content"][0]["text"] == "hi"

        with pytest.raises(RuntimeError, match="MCP 错误"):
            client._request("boom")
    finally:
        client.close()

def _pkg(tmp_path, name="demo", version="1.0.0", entry="json:dumps"):
    pkg = tmp_path / f"{name}-{version}"
    pkg.mkdir(exist_ok=True)
    (pkg / "manifest.json").write_text(
        json.dumps({"name": name, "version": version, "entry": entry}), encoding="utf-8"
    )
    return pkg

def test_skill_manifest_and_install(tmp_path):
    from myagentflow.skills.registry import SkillRegistry

    reg = SkillRegistry()
    m = reg.install(_pkg(tmp_path))
    assert m.name == "demo"
    assert reg.list() == [{"name": "demo", "version": "1.0.0"}]

    with pytest.raises(ValueError, match="已安装"):
        reg.install(_pkg(tmp_path, name="demo"))

def test_skill_manifest_rejects_bad_version(tmp_path):
    from myagentflow.skills.registry import read_manifest

    with pytest.raises(ValueError, match="版本号不合法"):
        read_manifest(_pkg(tmp_path, version="v1.0"))

def test_plugin_load_and_failure_isolation():
    from myagentflow.skills.loader import PluginSpec, load

    assert load(PluginSpec(name="ok", entry="json:dumps")) is not None
    assert load(PluginSpec(name="bad", entry="no_such_module:fn")) is None

class _FakeMcp:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def list_tools(self):
        return [
            {"name": "search", "description": "搜", "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}}},
            {"name": "no_schema", "description": ""},
        ]

    def call_tool(self, name, args):
        self.calls.append((name, args))
        return {"content": [{"type": "text", "text": f"{name}:{args.get('q', '')}"}]}

def test_mcp_bridge_registers_tools_and_calls_remote():
    from myagentflow.mcp.bridge import register_mcp_tools
    from myagentflow.tools.registry import ToolRegistry

    fake = _FakeMcp()
    reg = ToolRegistry()
    names = register_mcp_tools(reg, fake)
    assert names == ["mcp__search", "mcp__no_schema"]
    assert [s["function"]["name"] for s in reg.schemas()] == names
    assert reg.call("mcp__search", {"q": "x"}) == "search:x"
    assert fake.calls == [("search", {"q": "x"})]

def test_mcp_bridge_does_not_overwrite_builtin():
    from myagentflow.mcp.bridge import register_mcp_tools
    from myagentflow.tools.registry import ToolRegistry, ToolSpec

    reg = ToolRegistry()
    reg.register(ToolSpec("mcp__search", "内置", {"type": "object"}, lambda **_: "local"))
    with pytest.raises(ValueError, match="工具重名"):
        register_mcp_tools(reg, _FakeMcp())
```

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch03_06_mcp_assembly.py backend/tests/chapters/test_ch03_06_mcp_skills.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

将 `mcp` 写入 `config.yaml` 根层，与 models、checkpointer 和 storage 同级。`mcp.servers` 每项包含 `name`、命令参数列表 `command` 和可选 `prefix`。默认前缀为 `mcp__<name>__`。`POST /api/chat` 装配服务器工具，列表为空时跳过。坏条目或单个 server 装配失败记录日志。

默认命名空间内的外部工具先进入审批。免审批名单由 `mcp.allow` 和运行时追加的 `MYAF_MCP_ALLOW` 取并集，匹配工具全名。保留默认命名空间可进入这条按 `mcp__` 匹配的策略。自定义前缀需另行验证是否满足所需审批策略。

后续阅读 HTTP 传输、OAuth、超时重连、缓存及 Skills 生命周期时，对照原仓对应服务和测试入口。

执行 §4 命令，核对 stdio 回环、坏条目隔离、命名注册、空配置、默认审批和白名单。现有装配测试使用替身；远端 HTTP／OAuth、超时重连和热插拔需要专项验证。

### 6.1 下一章依赖

03.7 的策略要覆盖「外部工具」：MCP/插件工具默认不属于 shell，若直接放行，等于绕过审批。桥接时必须给每个工具标权限级别。
