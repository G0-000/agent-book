# 01 MCP 装配、插件与 Skills

[章节目录](./README.md) · [学习卡](./学习卡-03.6.md)

| 项 | 值 |
|---|---|
| 代码路径 | `backend/packages/harness/agentflowbot/tools/mcp.py` |
| 文件角色 | 把 MCP server 的工具装进 registry；校验插件声明；解析 Skill 文本 |
| 被谁调用 | `assemble_mcp_tools(registry, client, allow=...)`；`load_plugin(registry, entry, name)`；`format_skill_section()` 给 01.3 的 system prompt |
| 依赖 | `re`、03.1 `ToolSpec` / `validate_args` |
| 对应 EvoFlow | `mcp/client.py:11 build_server_params`；`mcp/binding.py:61 qualified_mcp_tool_name`、`:55 allowed_mcp_server_ids`；`skills/frontmatter.py`、`skills/loader.py`；`plugins/` |
| 本章位置 | 第 1 个文件；后面所有模块都从它拿数 |

## 1. 它解决什么问题

外部工具统一命名 `mcp__server__tool`、按白名单装配、远端 schema 本地照样校验；插件声明的工具必须和实际注册一致。 本页是 `mcp.py`，关键符号：`qualified_tool_name`、`server_of`、`McpToolInfo`、`FakeMcpClient`、`assemble_mcp_tools`、`load_plugin`、`parse_frontmatter`、`load_skill`、`format_skill_section`。

## 2. 完整代码

**完整文件，整段覆盖**：`backend/packages/harness/agentflowbot/tools/mcp.py`

```python
"""MCP 装配、插件入口与 Skills：把「外面的能力」接进工具表（03.6）。

三样东西，一个共同问题：能力不是我们自己写的，怎么安全地接进来？

┌──────────────┬────────────────────────────┬──────────────────────────────┐
│ 东西          │ 是什么                     │ 接进来后变成什么             │
├──────────────┼────────────────────────────┼──────────────────────────────┤
│ MCP server   │ 一个外部进程，按 MCP 协议   │ 它的每个工具变成我们表里的   │
│              │ 暴露 list_tools/call_tool   │ 一个 ToolSpec（名字带前缀）   │
│ 插件         │ 一段配置 + 一个入口函数     │ 入口被调用，往表里 register  │
│ Skill        │ 一个目录 + SKILL.md 说明    │ 不是工具！是给模型看的说明书 │
└──────────────┴────────────────────────────┴──────────────────────────────┘

两条铁律：
    1. 名字加前缀：外部工具叫 `read`，接进来叫 `mcp__notes__read`。
       不加前缀，两个 server 都有 `read` 就撞名；模型也分不清是谁的。
    2. 白名单：默认一个外部工具都不接。配置里写明要哪几个，才装配哪几个。
       「server 提供了什么」和「我们允许用什么」是两件事。

与 EvoFlow 的关系：
    `mcp/client.py:11 build_server_params` 把配置变成启动参数；
    `mcp/binding.py:61 qualified_mcp_tool_name` 生成 `mcp__<server>__<tool>` 这种限定名；
    `skills/frontmatter.py` / `loader.py` 解析并加载 SKILL.md；
    `plugins/` 包负责插件入口。本章用一个**假 MCP 客户端**（不启动子进程）练装配流程，
    协议细节（initialize、JSON-RPC、transport）留到接真服务时再看。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from agentflowbot.tools.registry import ToolRegistry, ToolSpec

MCP_PREFIX = "mcp"
"""外部工具名前缀。完整形如 mcp__notes__read。"""


def qualified_tool_name(server: str, tool: str) -> str:
    """把 server 名和工具名拼成限定名：mcp__notes__read。

    用双下划线分隔：单下划线会与工具名本身的下划线混在一起，拆不回去。
    """
    return f"{MCP_PREFIX}__{server}__{tool}"


def server_of(tool_name: str) -> str | None:
    """从限定名里拆出 server 名；不是 MCP 工具就返回 None。"""
    parts = tool_name.split("__")
    if len(parts) == 3 and parts[0] == MCP_PREFIX:
        return parts[1]
    return None


@dataclass(frozen=True)
class McpToolInfo:
    """远端报告的一个工具：名字、说明、参数 schema。"""

    name: str
    description: str
    input_schema: dict[str, Any]


class FakeMcpClient:
    """假 MCP 客户端：模仿「连接一个 server」需要的一切，但不启动进程。

    真实客户端要有 initialize 握手、超时、重连；这里把接口缩到两个方法，
    因为装配逻辑只依赖这两个方法：list_tools() 和 call_tool()。
    """

    def __init__(self, server: str, tools: list[McpToolInfo], handler: Callable[[str, dict[str, Any]], str]) -> None:
        """Args:
            server: server 名。
            tools: 它对外报告的工具列表。
            handler: 本地替身：收到 (工具名, 参数) 返回字符串，模拟远端执行。
        """
        self.server = server
        self._tools = {t.name: t for t in tools}
        self._handler = handler
        self.calls: list[tuple[str, dict[str, Any]]] = []  # 调用记录，测试用来断言「远端被调了几次」

    def list_tools(self) -> list[McpToolInfo]:
        return list(self._tools.values())

    def call_tool(self, name: str, args: dict[str, Any]) -> str:
        self.calls.append((name, dict(args)))
        if name not in self._tools:
            return f"错误：server {self.server} 没有工具 {name}"
        return self._handler(name, dict(args))


def assemble_mcp_tools(
    registry: ToolRegistry,
    client: FakeMcpClient,
    *,
    allow: set[str] | None = None,
) -> list[str]:
    """把一个 server 的工具装进工具表，返回实际装进去的限定名。

    Args:
        registry: 目标工具表。
        client: 已连接的（假）客户端。
        allow: 允许接入的**原始工具名**白名单（原始名，不带 mcp__ 前缀）。
            None 表示一个都不接——默认拒绝。

    Returns:
        装配成功的限定名列表（按 server 报告的顺序）。
    """
    assembled: list[str] = []
    for info in client.list_tools():
        if allow is None or info.name not in allow:
            # server 有，但我们没放行：不进表，模型看不见也调不到。
            # 想全部放行要显式传 allow={...全部名字...}，没有「默认全开」的捷径。
            continue
        qualified = qualified_tool_name(client.server, info.name)

        def _remote(args: dict[str, Any], _info: McpToolInfo = info) -> str:
            # 本地函数只做「转发」：参数原样交给远端，结果原样返回。
            # 用默认参数固定 _info，避免循环变量晚绑定。
            return client.call_tool(_info.name, dict(args))

        registry.register(
            ToolSpec(
                name=qualified,
                description=f"[{client.server}] {info.description}",
                parameters=info.input_schema,
                func=_remote,
            )
        )
        assembled.append(qualified)
    return assembled


def load_plugin(registry: ToolRegistry, entry: Callable[[ToolRegistry], list[str]], name: str) -> list[str]:
    """调用一个插件入口，让它往表里注册工具。返回它声明已注册的名字。

    插件和 MCP 的区别：插件是**进程内**的 Python 代码，直接拿到 registry；
    MCP 是进程外的服务，只能通过协议调用。所以插件必须比 MCP 更严格地审查来源。
    """
    before = set(registry.all_names())
    declared = entry(registry)
    added = set(registry.all_names()) - before
    # 入口说注册了 A，实际注册了 B，这是不可信插件的典型行为：直接报错，不静默接受。
    undeclared = added - set(declared)
    missing = set(declared) - added
    if undeclared or missing:
        raise RuntimeError(f"插件 {name} 声明与实际不符：多注册 {sorted(undeclared)}，少注册 {sorted(missing)}")
    return list(declared)


def parse_frontmatter(text: str) -> dict[str, str]:
    """解析 Markdown 顶部的 YAML 风格 frontmatter（--- 之间的 key: value）。

    只认最简单的 `key: value` 行；复杂 YAML（列表、嵌套）这里不支持，需要时再引 PyYAML。
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    meta: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return meta
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return meta


def load_skill(text: str) -> tuple[dict[str, str], str]:
    """把一份 SKILL.md 拆成 (元数据, 正文)。"""
    meta = parse_frontmatter(text)
    body = text.split("---", 2)[2].strip() if meta else text.strip()
    return meta, body


def format_skill_section(skills: Mapping[str, str]) -> str:
    """把若干 Skill 的「名字 + 说明」拼成给模型看的一小段清单。

    Skill 的正文**不**塞进 prompt（太长），只给名字和说明；
    模型判断需要某个 Skill 时，再用读文件工具去看它的正文。
    """
    if not skills:
        return ""
    lines = ["你可以按需查阅以下技能说明（用 read_file 读取对应 SKILL.md）："]
    lines += [f"- {name}: {desc}" for name, desc in skills.items()]
    return "\n".join(lines)
```

## 3. 调用关系

```text
packages/harness/agentflowbot/tools/
└── ⏩ mcp.py                     qualified_tool_name / FakeMcpClient / assemble_mcp_tools / load_plugin / load_skill
tests/tools/
└── ⏩ test_ch03_06_mcp_skills.py 5 个用例
```

调用入口见上表「被谁调用」；参数含义见文件内注释。

## 4. 知识点

- **默认拒绝**：`allow=None` 一个都不装。外部 server 可能暴露危险工具，没明确允许就不该出现在模型面前。
- **命名空间前缀**：`mcp__<server>__<tool>`。两个 server 同名工具不冲突，`server_of` 能反查来源。
- **声明 = 实际**：`load_plugin` 比对声明列表和注册结果。插件说装了 A、B，却只装了 A，是插件 bug，启动时就该失败。

## 5. 自己动手验证

```bash
cd /Users/main/AgentFlowBot/backend
.venv/bin/python3.12 -c "
from agentflowbot.tools.mcp import qualified_tool_name, server_of, parse_frontmatter, load_skill
n = qualified_tool_name('fs', 'read'); print(n, server_of(n))
print(parse_frontmatter('---\nname: demo\ndescription: 演示\n---\n正文'))
"
```

## 6. 常见错误

| 现象 | 原因 | 修法 |
|---|---|---|
| MCP 工具一个都没装 | `allow=None` | 传白名单列表 |
| 插件加载报 ValueError | 声明与实际注册不一致 | 修插件 entry 的返回值 |
| frontmatter 解析为空 | 缺 `---` 结束行 | 补齐分隔线 |
