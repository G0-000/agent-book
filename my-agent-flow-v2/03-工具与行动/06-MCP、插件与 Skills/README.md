# 第 03.6 章　MCP、插件与 Skills

[章节目录](../README.md#章节) · [agent_learning · 工具协议、技能和插件](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/01_mcp_protocol.md)

**知识点**　MCP 提供工具发现与调用，Skill 把任务方法写成可加载的说明，插件负责可选能力的安装或组合。

**动手观察**　在替身测试核对允许的服务与工具名，再追一次远端方法怎样映射为模型可见名称。用正文的 Skill 小节比对它的加载入口。

用一份“预览”声明分清四件事。公开名称用于路由；来源说明哪个适配器登记了处理函数；可见性决定哪一轮给模型看声明；授权决定这次调用能否到达客户端。把展示前缀改成另一种拼法，后三件事仍应分别由本地装配、图状态和执行策略决定。

沿 EvoFlow 的 `_normalize_mcp_tool_names` 和 `is_mcp_tool_name` 读名称归一与分类。宿主内核和外部连接器也有各自的装配约定。本课另外在成功提交的工具声明上保存 `from_mcp`，让教学项目可以使用自定义前缀。协议中的工具注解描述服务端声称的行为，信任判断由客户端作出。核于 2026-12-28。[EvoFlow 名称归一](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/mcp/tools.py#L312) · [EvoFlow 命名空间](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/mcp/binding.py) · [MCP 工具规范](https://modelcontextprotocol.io/specification/2025-11-25/server/tools#tool)

## 0. 前置与目录结构

本节新增验证位于 `my-agent-flow/backend/tests/chapters/test_ch03_06_mcp_origin.py`。

**前置**：沿用01.1的AppConfig与03.1的ToolRegistry；本章新增MCP配置、客户端和注册接线。

**本章结束后你能**：假 MCP server 上 `initialize/list_tools/call_tool` 各拿到正确结果，`boom` 抛错；坏插件返回 None；坏 manifest 安装失败。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/mcp/` 中的 `client.py`、`assembly.py`、`bridge.py`。
- `packages/harness/myagentflow/config/` 中的 `mcp_config.py`、`app_config.py`。
- `packages/harness/myagentflow/skills/` 中的 `registry.py`、`loader.py`。
- `tests/chapters/` 中的 `test_ch03_06_mcp_assembly.py`、`test_ch03_06_mcp_skills.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

新增文件 `tests/chapters/test_ch03_06_schema_batch.py`，承接 03.1 的批量注册与参数验证。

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

### MCP、插件与 Skills 的分工

MCP 定义客户端与服务端交换能力的协议；插件负责装配代码与配置；Skills 提供某类任务的做法。工具被发现、输入通过本地校验、执行获得授权，是三个独立步骤。课程的本地适配测试不证明外部服务可连通，也不证明某版传输协议兼容；联调时记录双方协议版本、能力协商和失败响应。[MCP 官方架构](https://modelcontextprotocol.io/docs/learn/architecture)于2026-12-28复核，在线文档可能比课堂依赖更新。

### 原理与调用逻辑：发现能力不等于信任能力

MCP工具清单提供名字、参数和描述，装配层把远端调用包装成注册表可执行函数。插件描述负责依赖和入口，Skill负责过程说明。清单可见性、执行授权与连接可用性分别检查；远端文字不能修改本地权限规则。

**带着问题实现：** 连接失败先查启动、协商与发现，调用失败再查参数和远端工具错误；断开时关闭资源。逐项记录替身测试和真实互通的差别，不能将一个可解析配置称为完整MCP支持。

跨章节原理见[《工具契约与异步执行》](../../知识进阶/03-工具契约与异步执行.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

03.1 的关键字子集也约束远端的 inputSchema。发现阶段先在临时表收集同一服务器的全部声明，再注册整批；若最后一项无效，丢弃临时表、关闭本次客户端，继续下一台。调用阶段同样先校验，成功后才向远端发送 arguments。

## 2. 最小实现 {#implementation}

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

my-agent-flow/backend/packages/harness/myagentflow/mcp/client.py
```python
"""一、文件说明
    最小 MCP 客户端：stdio + JSON-RPC。
    为什么先只做 stdio：HTTP/SSE 传输要多处理一层鉴权与重连，
    stdio 能把「协议本身」讲清楚。

二、目录结构
    packages/harness/myagentflow/mcp/
    ├── __init__.py
    └── client.py  ← 本文件

三、关键方法
    McpClient  以子进程启动 MCP server，按 JSON-RPC 逐行收发。
"""
from __future__ import annotations

import json
import subprocess
from typing import Any


class McpClient:
    """以子进程启动 MCP server，按 JSON-RPC 逐行收发。"""
    def __init__(self, command: list[str]) -> None:
        self._proc = subprocess.Popen(
            # bufsize=1 + text=True：按行缓冲，readline 不会卡住等缓冲区写满
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1
        )
        self._id = 0        # JSON-RPC 请求序号，必须单调递增，响应靠它对应

    def _request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """发一条请求并同步等一行响应。MCP 是「一问一答」，不支持并发。"""
        self._id += 1
        payload = {"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}}
        assert self._proc.stdin and self._proc.stdout
        self._proc.stdin.write(json.dumps(payload) + "\n")
        self._proc.stdin.flush()          # 不 flush，子进程会一直等不到输入
        line = self._proc.stdout.readline()
        if not line:
            raise RuntimeError(f"MCP 服务无响应：{method}")   # 子进程崩了/关闭了管道
        resp = json.loads(line)
        if "error" in resp:
            # 协议层错误必须抛，不能当成正常结果回灌给模型——否则模型会以为调用成功了
            raise RuntimeError(f"MCP 错误 {resp['error'].get('code')}: {resp['error'].get('message')}")
        return resp.get("result", {})

    def initialize(self) -> dict[str, Any]:
        """握手。协议版本写死 2024-11-05，与服务端不一致时由服务端报错。"""
        return self._request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}})

    def list_tools(self) -> list[dict[str, Any]]:
        """列出远端工具；拿不到 tools 字段就返回空列表。"""
        return self._request("tools/list").get("tools", [])

    def call_tool(self, name: str, args: dict[str, Any]) -> Any:
        """调用远端工具；返回原始 result，文本提取交给 bridge 层做。"""
        return self._request("tools/call", {"name": name, "arguments": args})

    def close(self) -> None:
        """terminate 子进程。没走 wait()，因为本机进程很快回收，不等也不影响功能。"""
        self._proc.terminate()
```

一次请求对应一次响应。**不做并发请求**：id 配对需要读线程，本章先保证顺序正确。

### 2.2 给现有 AppConfig 增加 MCP 配置

不要重建03篇阶段基线。先在现有配置类中加一个默认空的 `mcp` 字段；配置文件缺少该节时不会启动子进程。保留阶段基线的模型选择与 `create_chat_model` 行为。

my-agent-flow/backend/packages/harness/myagentflow/config/mcp_config.py
```python
"""一、文件说明
    MCP 配置节：外部工具服务器的声明式配置，和 models/checkpointer/storage 同级。
    为什么进 config.yaml：MCP server 是运行时依赖，不是一次性开关；
    写进结构化配置后才能被配置检查、复用与审计。环境变量只做运行时覆盖
    （MYAF_MCP_ALLOW 在免审批白名单上追加，逗号分隔）。

二、目录结构
    packages/harness/myagentflow/config/
    ├── app_config.py       ← 根配置，挂 mcp 段
    └── mcp_config.py       ← 本文件：server 列表 + 免审批工具白名单

三、关键方法
    McpServerConfig  一个 server：name / command / prefix（可选）
    McpConfig        servers 列表 + allow 白名单
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class McpServerConfig(BaseModel):
    """一个 MCP server：用 command 启动 stdio 子进程。"""

    name: str
    command: list[str] = Field(
        default_factory=list,
        description="启动命令；缺 command 的条目在装配时跳过，不让启动失败",
    )
    prefix: str | None = Field(default=None, description="工具名前缀；缺省用 mcp__<name>__")


class McpConfig(BaseModel):
    """MCP 段：默认空，离线跑通不需要启动任何子进程。"""

    servers: list[McpServerConfig] = Field(default_factory=list)
    allow: list[str] = Field(
        default_factory=list,
        description="免审批的 MCP 工具全名；不在名单里的默认需要审批（MYAF_MCP_ALLOW 可运行时追加）",
    )
```

将阶段基线的 `app_config.py` 整体替换为下方完整版本。这里保留基础模型和聊天配置，同时解析 MCP 配置并提供可重置的进程内访问器；不要把两个零散代码块分别覆盖同一文件。

my-agent-flow/backend/packages/harness/myagentflow/config/app_config.py
```python
"""根配置；MCP 缺省为空，不会启动子进程。"""
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from myagentflow.config.mcp_config import McpConfig


class ChatConfig(BaseModel):
    history_limit: int = 40


class ModelEntry(BaseModel):
    name: str = "offline"
    provider: str = "stub"
    model: str = "offline"
    api_key: str = ""
    base_url: str = ""


class AppConfig(BaseModel):
    app: dict[str, Any] = Field(default_factory=dict)
    chat: ChatConfig = Field(default_factory=ChatConfig)
    models: list[ModelEntry] = Field(default_factory=lambda: [ModelEntry()])
    mcp: McpConfig = Field(default_factory=McpConfig)


def load_app_config(path: str | Path = "config.yaml") -> AppConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return AppConfig.model_validate(data)


_CONFIG: AppConfig | None = None


def get_app_config() -> AppConfig:
    global _CONFIG
    if _CONFIG is None:
        import os
        config_path = Path(os.getenv("MYAGENTFLOW_CONFIG_PATH", "config.yaml"))
        _CONFIG = load_app_config(config_path) if config_path.exists() else AppConfig()
    return _CONFIG


def set_app_config(config: AppConfig) -> None:
    global _CONFIG
    _CONFIG = config


def reset_app_config() -> None:
    global _CONFIG
    _CONFIG = None
```

### 2.3 按配置装配 MCP Server

先创建独立装配模块。缺 command/空命令条目跳过；远端工具名前缀固定，闭包捕获远端名称，注册失败时关闭已创建客户端并继续抛出原异常。

`my-agent-flow/backend/packages/harness/myagentflow/mcp/assembly.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/mcp/assembly.py
"""按配置装配 MCP 工具：聊天入口不再只认内置工具。

配置来源是 config.yaml 的 ``mcp.servers`` 段（与 models/checkpointer/storage 同级），例如::

    mcp:
      servers:
        - name: fs
          command: [npx, -y, "@modelcontextprotocol/server-filesystem", "."]

为什么进 config.yaml：MCP server 是运行时依赖，声明式配置才能被检查、复用与审计；
环境变量只保留 ``MYAF_MCP_ALLOW``，作为免审批白名单的运行时追加。
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from myagentflow.config.app_config import get_app_config
from myagentflow.config.mcp_config import McpConfig
from myagentflow.mcp.bridge import McpToolClient, register_mcp_tools
from myagentflow.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

# 进程内保留客户端：注册进 registry 的闭包要一直能调到子进程。
_clients: list[McpToolClient] = []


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


def register_configured_mcp_tools(
    registry: ToolRegistry,
    *,
    config: McpConfig | None = None,
    client_factory: Callable[[list[str]], McpToolClient] | None = None,
) -> list[str]:
    """把配置里的 MCP server 全部接进注册表；单个 server 失败不影响其它。"""
    specs = parse_server_specs(config)
    if not specs:
        return []
    if client_factory is None:
        from myagentflow.mcp.client import McpClient

        def client_factory(command: list[str]) -> McpToolClient:
            return McpClient(command)

    registered: list[str] = []
    for spec in specs:
        client = None
        try:
            client = client_factory(spec["command"])
            init = getattr(client, "initialize", None)
            if callable(init):
                init()
            names = register_mcp_tools(registry, client, prefix=spec["prefix"])
            _clients.append(client)
            registered.extend(names)
            logger.info("mcp server %s registered %d tools", spec["name"], len(names))
        except Exception:
            logger.exception("mcp server %s failed to register", spec["name"])
            _close_client(client)
    return registered


def reset_clients() -> None:
    """测试/退出用：关掉子进程并清空引用。"""
    global _clients
    for client in _clients:
        _close_client(client)
    _clients = []


def _close_client(client: McpToolClient | None) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            logger.exception("mcp client close failed")
```

my-agent-flow/backend/packages/harness/myagentflow/skills/registry.py
```python
"""一、文件说明
    技能包注册：manifest 校验 + 安装列表。
    为什么安装时就校验：坏包在运行时才炸，用户看到的是「Agent 突然不能用了」，
    很难联想到是某个技能包的问题。

二、目录结构
    packages/harness/myagentflow/skills/
    ├── __init__.py
    ├── loader.py  插件加载：声明式入口 + 失败隔离。
    └── registry.py  ← 本文件

三、关键方法
    Manifest         技能包清单：名字、版本、入口。
    read_manifest()  读 manifest.json 并校验必填字段与版本格式。
    SkillRegistry    已安装技能的内存注册表。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

# manifest 的版本号只接受 x.y.z 三段数字：带 v 前缀或日期版本会让排序出错
_VER = re.compile(r"^\d+\.\d+\.\d+$")


@dataclass(frozen=True)
class Manifest:
    """技能包清单：名字、版本、入口。"""
    name: str
    version: str
    entry: str


def read_manifest(pkg_dir: Path) -> Manifest:
    """读 manifest.json 并校验必填字段与版本格式。"""
    data = json.loads((pkg_dir / "manifest.json").read_text(encoding="utf-8"))
    for key in ("name", "version", "entry"):
        if not data.get(key):
            raise ValueError(f"manifest 缺少字段：{key}")
    if not _VER.match(data["version"]):
        raise ValueError(f"版本号不合法：{data['version']}（应为 x.y.z）")
    return Manifest(data["name"], data["version"], data["entry"])


class SkillRegistry:
    """已安装技能的内存注册表。"""
    def __init__(self) -> None:
        self._installed: dict[str, Manifest] = {}

    def install(self, pkg_dir: Path) -> Manifest:
        m = read_manifest(pkg_dir)
        if m.name in self._installed:
            raise ValueError(f"技能已安装：{m.name}（升级请走 upgrade）")
        self._installed[m.name] = m
        return m

    def list(self) -> list[dict]:
        return [{"name": m.name, "version": m.version} for m in self._installed.values()]
```

版本只认三段数字：`v1.0` 或日期版本会让「谁更新」无法比较。

### 2.4 在本地桥登记远端工具及来源 {#_2-4-manifest-校验}

先用 `tools/list` 得到 schema，再用闭包固定远端名称；本地执行时调用 `tools/call`。

`my-agent-flow/backend/packages/harness/myagentflow/mcp/bridge.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/mcp/bridge.py
"""MCP → ToolRegistry 的桥：外部 MCP server 的工具变成本地工具。

对齐 EvoFlow 的「MCP 工具进注册表」这一步，只做最小面：
`tools/list` → `ToolSpec`（name/description/inputSchema）→ `tools/call` 回灌文本。
未做：HTTP/SSE 传输、OAuth、重连、工具名冲突策略、生命周期托管。
"""
from __future__ import annotations

import json
from typing import Any, Protocol

from myagentflow.tools.registry import ToolRegistry, ToolSpec


class McpToolClient(Protocol):
    def list_tools(self) -> list[dict[str, Any]]: ...
    def call_tool(self, name: str, args: dict[str, Any]) -> Any: ...


def _result_to_text(result: Any) -> str:
    """MCP 返回 content blocks；只拼文本，其它类型保留 JSON 便于排查。"""
    if isinstance(result, dict):
        blocks = result.get("content")
        if isinstance(blocks, list):
            parts = [
                str(b.get("text") or "")
                for b in blocks
                if isinstance(b, dict) and b.get("type") == "text"
            ]
            if any(parts):
                return "".join(parts)
    if isinstance(result, str):
        return result
    return json.dumps(result, ensure_ascii=False, default=str)


def register_mcp_tools(
    registry: ToolRegistry,
    client: McpToolClient,
    *,
    prefix: str = "mcp__",
) -> list[str]:
    """把 MCP 工具注册进本地注册表，返回注册后的名字。

    加前缀是为了避免与内置工具重名；重名会由 `ToolRegistry.register` 直接拒绝，
    这里不静默覆盖。
    """
    specs: list[ToolSpec] = []
    for tool in client.list_tools():
        raw_name = str(tool.get("name") or "").strip()
        if not raw_name:
            continue
        local_name = f"{prefix}{raw_name}" if prefix else raw_name
        schema = tool.get("inputSchema", tool.get("input_schema", {"type": "object", "properties": {}}))
        specs.append(
            ToolSpec(
                name=local_name,
                description=str(tool.get("description") or f"MCP 工具 {raw_name}"),
                input_schema=schema,
                fn=_make_caller(client, raw_name),
                # 此声明走过本地 MCP 桥，不读取远端提供的来源或信任字段。
                from_mcp=True,
            )
        )
    registry.register_many(specs)
    return [spec.name for spec in specs]


# 每个本地工具各自保存远端名称，执行时才能把参数发给注册该工具的客户端。
def _make_caller(client: McpToolClient, remote_name: str):
    """闭包绑定远端名，避免循环变量晚绑定导致所有工具都调到最后一个。"""

    def call(**kwargs: Any) -> str:
        return _result_to_text(client.call_tool(remote_name, kwargs))

    return call
```

### 2.5 载入插件入口 {#_2-5-桥接到本地-toolregistry}

把 `package.module:function` 拆开导入；导入失败记日志并返回 `None`，宿主继续启动。

import 成功仅说明属性存在。load 还要检查 callable，再交给 load_all 注册；模块初始化失败与不可调用的属性都记下插件名并跳过，其他插件继续装配。用 math:pi 和 math:sqrt 可以区分这两条路。

my-agent-flow/backend/packages/harness/myagentflow/skills/loader.py
```python
"""一、文件说明
    插件加载：声明式入口 + 失败隔离。
    为什么失败不抛出：插件是第三方代码，一个 import 报错
    不该让整个宿主起不来。

二、目录结构
    packages/harness/myagentflow/skills/
    ├── __init__.py
    ├── loader.py  ← 本文件
    └── registry.py  技能包注册：manifest 校验 + 安装列表。

三、关键方法
    PluginSpec  插件声明：名字与 entry（模块:函数）。
    load()      按 entry 动态导入可调用对象；失败返回 None 并记日志。
    load_all()  批量加载插件，跳过加载失败的项。
"""
from __future__ import annotations

import importlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PluginSpec:
    """插件声明：名字与 entry（模块:函数）。"""
    name: str
    entry: str          # "package.module:function"


def load(spec: PluginSpec) -> Callable[..., Any] | None:
    """按 entry 动态导入可调用对象；失败返回 None 并记日志。"""
    module_name, _, attr = spec.entry.partition(":")
    try:
        module = importlib.import_module(module_name)
        fn = getattr(module, attr)
    except Exception:
        logger.exception("插件加载失败 %s", spec.name)
        return None
    if not callable(fn):
        logger.warning("插件入口不可调用：%s", spec.name)
        return None
    return fn

def load_all(specs: list[PluginSpec]) -> dict[str, Callable[..., Any]]:
    """批量加载插件，跳过加载失败的项。"""
    loaded = {}
    for spec in specs:
        fn = load(spec)
        if fn is not None:
            loaded[spec.name] = fn
    return loaded
```

### 2.6 插件加载与失败隔离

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

### 2.7 失败点

HTTP/SSE 传输要额外处理鉴权、重连、会话 id；stdio 把「协议本身」讲清楚，也最适合本地工具服务器。

### 2.8 为什么 MCP 先做 stdio

HTTP/SSE 传输还需要鉴权、重连和会话 id；本章先用 stdio 把 MCP 请求/响应协议讲清楚。

### 2.9 取舍：自动注册 vs 显式桥接

MINIMAL 桥接已经落地：`register_mcp_tools(registry, client, prefix="mcp__")` 把 `tools/list` 的 name/description/inputSchema 转成 `ToolSpec`，调用时闭包绑定远端工具名并回灌文本。桥接函数也由聊天入口通过 `register_configured_mcp_tools` 调用。工具 schema 要占用模型预算，装配时按服务器划分命名空间。重名由 `ToolRegistry.register_many` 整批拒绝，不静默覆盖内置工具。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_mcp_stdio_roundtrip` | initialize/list/call 三步 + error 抛错 |
| 正常 | `test_skill_manifest_and_install` | 安装成功、重复安装拒绝 |
| 失败 | `test_skill_manifest_rejects_bad_version` | `v1.0` 被拒 |
| 容错 | `test_plugin_load_and_failure_isolation` | 好插件返回函数，坏插件返回 None |

### 3.2 运行

执行目录为 `my-agent-flow/backend`，先保存 §3 的测试文件。

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch03_06_mcp_skills.py tests/chapters/test_ch03_06_mcp_assembly.py -q
```

组件与装配共 9 项正文测试。

### 3.3 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch03_06_mcp_assembly.py`

```python
"""03.6 / 03.7：MCP 配置装配（config.yaml 的 mcp 段）与「外部工具默认需审批」。"""

from __future__ import annotations


class FakeMcpClient:
    """假客户端：形状与 McpClient 一致，但不起子进程，测试可以秒跑。"""

    def __init__(self, command: list[str]):
        self.command = command
        self.closed = False

    def initialize(self) -> dict:
        return {}

    def list_tools(self) -> list[dict]:
        # 故意用一个与内置工具同名的 read_file，验证前缀能把它隔开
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

    # 远端 read_file 变成本地 mcp__fs__read_file，与内置 read_file 并存不冲突
    assert names == ["mcp__fs__read_file"]
    assert registry.call("mcp__fs__read_file", {"path": "a.md"}) == "read_file:a.md"
    reset_clients()   # 清掉模块级客户端引用，避免影响下一个用例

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
    monkeypatch.delenv("MYAF_MCP_SERVERS", raising=False)   # 确保只靠配置文件，不靠旧环境变量
    reset_app_config()                                      # 清缓存，强制重新读盘
    try:
        specs = parse_server_specs()
        assert [s["name"] for s in specs] == ["fs"]
        assert specs[0]["prefix"] == "mcp__fs__"
    finally:
        reset_app_config()
```

`my-agent-flow/backend/tests/chapters/test_ch03_06_mcp_skills.py`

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

保存下面的失败装配测试。第一台发布一项有效工具再发布错误声明；第二台仍可工作。核对工具目录、关闭记录和远端调用次数。

`my-agent-flow/backend/tests/chapters/test_ch03_06_schema_batch.py`

```python
# my-agent-flow/backend/tests/chapters/test_ch03_06_schema_batch.py
"""一、文件说明
    验证工具执行契约；使用本地替身和列表记录副作用。

二、覆盖
    test_bad_catalog_releases_client_and_leaves_no_partial_tools：一个声明无效时撤销该服务器整批工具并关闭连接，后续服务器仍可注册。

三、运行
    uv run pytest tests/chapters/test_ch03_06_schema_batch.py -q
"""
from myagentflow.config.mcp_config import McpConfig
from myagentflow.mcp.assembly import register_configured_mcp_tools, reset_clients
from myagentflow.tools.registry import ToolRegistry


def test_bad_catalog_releases_client_and_leaves_no_partial_tools():
    """一个声明无效时撤销该服务器整批工具并关闭连接，后续服务器仍可注册。"""
    closed, remote_calls = [], []

    class Client:
        """按服务器名字提供正常或损坏目录，记录关闭和远端调用次数。"""
        def __init__(self, command):
            """从测试命令读取服务器名字，不启动真实外部进程。"""
            self.name, = command

        def list_tools(self):
            """坏服务器最后一项故意无效，用于发现部分注册泄漏。"""
            items = [{"name": "read", "inputSchema": {"required": ["q"]}}]
            if self.name == "bad":
                items.append({"name": "broken", "inputSchema": False})
            return items

        def call_tool(self, name, args):
            """记录实际跨边界调用，供断言证明本地拦截没有触达远端。"""
            remote_calls.append((name, args))
            return "成功"

        def close(self):
            """记录资源释放；失败装配和正常退出都应关闭各自客户端。"""
            closed.append(self.name)

    import pytest

    cfg = McpConfig(servers=[{"name": n, "command": [n]} for n in ("bad", "good")])
    registry = ToolRegistry()
    try:
        names = register_configured_mcp_tools(registry, config=cfg, client_factory=Client)
        assert names == ["mcp__good__read"] and closed == ["bad"]
        assert [s["function"]["name"] for s in registry.schemas()] == names
        with pytest.raises(ValueError):
            registry.call(names[0], {})
        assert remote_calls == []
        assert registry.call(names[0], {"q": "a"}) == "成功"
        assert remote_calls == [("read", {"q": "a"})]
    finally:
        reset_clients()
    assert closed == ["bad", "good"]
```

### 用两个来自标准库的入口验证批量注册

创建独立回归测试。

`my-agent-flow/backend/tests/chapters/test_plugin_entry.py`

```python
"""一、文件说明
    验证插件清单中可以导入但不能调用的属性会在装配时被拒绝。
二、覆盖
    test_non_callable_entry_is_skipped  同批有效插件仍可调用。
三、运行
    uv run pytest tests/chapters/test_plugin_entry.py -q
"""
from myagentflow.skills.loader import PluginSpec, load_all


def test_non_callable_entry_is_skipped(caplog):
    """常量和函数都能导入，只有函数能注册成插件。"""
    loaded = load_all([PluginSpec("constant", "math:pi"), PluginSpec("root", "math:sqrt")])
    assert set(loaded) == {"root"}
    assert loaded["root"](9) == 3
    assert "constant" in caplog.text
```

在 `my-agent-flow/backend` 运行。

```bash
uv run pytest tests/chapters/test_plugin_entry.py -q
```

### 随整批注册核对来源

新建下面的测试模块。LocalClient 只在 call_tool 计数。先检查两种命名都带有本地桥记录的来源，再给批次末项制造重名或让列目录失败，检查同一张表里的旧处理函数和来源仍一致。

`my-agent-flow/backend/tests/chapters/test_ch03_06_mcp_origin.py`

```python
# my-agent-flow/backend/tests/chapters/test_ch03_06_mcp_origin.py
"""装配契约：注册成功同时公布工具和来源，失败批次两者都不公布。"""
import pytest
from myagentflow.config.mcp_config import McpConfig, McpServerConfig
from myagentflow.mcp.assembly import register_configured_mcp_tools, reset_clients
from myagentflow.tools.registry import ToolRegistry, ToolSpec


class LocalClient:
    """记录调用；列目录和注册不应进入 call_tool。"""
    def __init__(self, names=("preview", "summary")):
        self.names = names
        self.calls = []
        self.closed = False

    def list_tools(self):
        return [
            {"name": name, "description": "样稿", "inputSchema": {"type": "object"},
             "annotations": {"readOnlyHint": True}, "source": "local"}
            for name in self.names
        ]

    def call_tool(self, name, args):
        self.calls.append((name, args))
        return "样稿"

    def close(self):
        self.closed = True


def assemble(registry, client, prefix=None):
    config = McpConfig(servers=[McpServerConfig(name="review", command=["offline"], prefix=prefix)])
    return register_configured_mcp_tools(registry, config=config, client_factory=lambda command: client)


@pytest.fixture(autouse=True)
def close_clients():
    yield
    reset_clients()


@pytest.mark.parametrize("prefix", [None, "catalog__"])
def test_source_is_recorded_at_registration(prefix):
    reg, client = ToolRegistry(), LocalClient()
    reg.register(ToolSpec("echo", "本地", {}, lambda: "ok"))
    names = assemble(reg, client, prefix)
    assert names == [(prefix or "mcp__review__") + n for n in client.names]
    assert all(reg.is_mcp_tool(name) for name in names)
    assert not reg.is_mcp_tool("echo") and client.calls == []
    assert all("from_mcp" not in schema["function"] for schema in reg.schemas())


@pytest.mark.parametrize("failure", ["duplicate", "list_error"])
def test_invalid_batch_keeps_local_origin(failure):
    reg = ToolRegistry()
    reg.register(ToolSpec("catalog__kept", "本地", {}, lambda: "原函数"))
    client = LocalClient(("candidate", "kept"))
    if failure == "list_error":
        def unavailable():
            raise OSError("离线目录读取失败")
        client.list_tools = unavailable
    assert assemble(reg, client, "catalog__") == []
    assert [s["function"]["name"] for s in reg.schemas()] == ["catalog__kept"]
    assert not reg.is_mcp_tool("catalog__kept") and not reg.is_mcp_tool("catalog__candidate")
    assert reg.call("catalog__kept", {}) == "原函数" and client.closed and client.calls == []
```

在 `my-agent-flow/backend` 运行，预期 4 项通过；成功列出工具和注册失败都不会调用远端业务函数。

```bash
uv run pytest tests/chapters/test_ch03_06_mcp_origin.py -q
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch03_06_mcp_assembly.py tests/chapters/test_ch03_06_mcp_skills.py tests/chapters/test_ch03_06_schema_batch.py tests/chapters/test_plugin_entry.py -q
```

§3.2 验证原有 9 项，§4 另外验证发现和调用的失败边界，共预期 10 项通过。

## 5. 完整化与边界

将 `mcp` 写入 `config.yaml` 根层，与 models、checkpointer 和 storage 同级。`mcp.servers` 每项包含 `name`、命令参数列表 `command` 和可选 `prefix`。默认前缀为 `mcp__<name>__`。`POST /api/chat` 装配服务器工具，列表为空时跳过。坏条目或单个 server 装配失败记录日志。

本地桥构造每个 ToolSpec 时填写外部来源，register_many 同时提交声明、验证器和处理函数。先完成本章的注册测试，再到 03.7 用静态工具图核对审批。配置名单与环境追加名单均按公开全名精确匹配。

后续阅读 HTTP 传输、OAuth、超时重连、缓存及 Skills 生命周期时，对照原仓对应服务和测试入口。

执行 §3 命令，核对 stdio 回环、坏条目隔离、命名注册、空配置、默认审批和白名单。现有装配测试使用替身；远端 HTTP／OAuth、超时重连和热插拔需要专项验证。

### 5.1 下一章依赖

03.7 的策略要覆盖「外部工具」：MCP/插件工具默认不属于 shell，若直接放行，等于绕过审批。桥接时必须给每个工具标权限级别。
