# 第 01.1 章　配置与模型调用

[章节目录](../README.md#章节) · [agent_learning · 模型请求和 Provider](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_llm/04_api_basics.md)

**知识点**　模型接收 LangChain 消息列表并返回 `AIMessage`，供应商差异放进模型适配器。离线替身让配置和路由可以不连网络地验证。

## 0. 前置与目录结构

**前置**：无。本章是全书起点。在空的 AgentFlowBot 目录完成下列步骤；后续章节沿用同一目录。

**本章结束后你能**：从 `config.yaml` 读出一个模型条目，用 `create_chat_model()` 得到一个能 `invoke()` 的模型对象；离线时得到替身，不花 token 就能跑通后面所有章节。

**本章目录结构**（相对练习根目录；“本章新建/修改”为本页步骤，“本章正文测试”为可保存测试，其余为前文依赖）：

```text
├── backend/
│   ├── packages/
│   │   └── harness/
│   │       └── agentflowbot/
│   │           ├── config/
│   │           │   ├── __init__.py ← 本章新建/修改
│   │           │   ├── app_config.py ← 本章新建/修改
│   │           │   └── model_config.py ← 本章新建/修改
│   │           ├── models/
│   │           │   ├── __init__.py ← 本章新建/修改
│   │           │   └── factory.py ← 本章新建/修改
│   │           └── __init__.py ← 本章新建/修改
│   └── tests/
│       ├── config/test_ch01_01_cli.py
│       └── config/test_ch01_01_config.py ← 本章正文测试
└── config.yaml ← 本章新建/修改
```

> **配套**：[环境搭建与自检](./环境搭建与自检.md) —— 以 EvoFlow 工程骨架为基准，逐项对照工程现状、补齐清单、配置全文与验收命令。
>
> **施工卡**：[学习卡 01.1](./学习卡-01.1.md) —— 90 分钟六步：读哪几行源码、写哪三个文件、测哪几条、差异记哪几行。

## 1. 功能与知识点

**最小验收**：`AppConfig` 能从 YAML 读出 `models`；`vendor=stub` 时 `create_chat_model(config=...)` 返回 `StubChatModel`，`invoke([HumanMessage("hi")])` 返回 `AIMessage`；未知 `vendor` 给出明确报错。

| 知识点 | 一句话解释 | 在本章的位置 |
|---|---|---|
| dataclass 配置对象 | 用类型声明配置结构，默认值即缺省行为 | `ModelConfig` / `AppConfig` |
| 配置与代码分离 | 模型名、密钥放 YAML，代码只认字段 | `load_app_config()` |
| Provider 适配器 | 把「换供应商」收敛到一个工厂函数 | `create_chat_model()` |
| 离线替身（Test Double） | 不连网也能验证调用链 | `StubChatModel` |

## 2. 最小实现 {#implementation}

### 2.1 建目录与配置文件

```bash
# 创建或准备本节目录与文件，然后再写入实现。
mkdir -p backend/packages/harness/agentflowbot/{cli,config,models} backend/tests/config
touch backend/tests/{,config/}__init__.py backend/packages/harness/agentflowbot/cli/__init__.py backend/packages/harness/agentflowbot/__init__.py backend/packages/harness/agentflowbot/config/__init__.py backend/packages/harness/agentflowbot/models/__init__.py
```

`config.yaml`（放在练习根目录）：

```yaml
# 配置说明：声明本章要读取的模型与默认参数。
log_level: info
models:
  - name: offline
    model: offline
    vendor: stub
```

在以下两个位置保存工作区配置，按 §2.6 写完包文件后，进入 backend 执行 uv sync --python 3.12 --dev。以下各章出现新的 Python 包目录时，在其中建立空的 __init__.py；测试子包也按此处理。

backend/.python-version

```text
3.12
```

backend/pyproject.toml

```toml
[project]
name = "agent-flow-bot"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["agentflowbot-harness"]

[dependency-groups]
dev = ["pytest>=8", "ruff>=0.14"]

[tool.uv.workspace]
members = ["packages/harness"]

[tool.uv.sources]
agentflowbot-harness = { workspace = true }

[tool.pytest.ini_options]
testpaths = ["tests"]
```

backend/packages/harness/pyproject.toml

```toml
[project]
name = "agentflowbot-harness"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["langchain-core>=1,<2", "langgraph>=1.0.6,<1.0.10", "pyyaml>=6"]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
include = ["agentflowbot*"]

[project.scripts]
agentflowbot = "agentflowbot.cli.main:main"
```

把[环境搭建与自检 §3](./环境搭建与自检.md) 中的 ruff.toml 和 Makefile 分别保存到 backend/。

### 2.2 两个配置类

`AgentFlowBot/backend/packages/harness/agentflowbot/config/model_config.py`

```python
# 文件：agentflowbot/config/model_config.py
# 作用：一个「模型条目」的数据结构。config.yaml 里 models 下的每一项都会变成一个 ModelConfig。
from dataclasses import dataclass


@dataclass
class ModelConfig:
    """一个模型条目：叫什么、用哪个供应商、模型名是什么、怎么连。"""
    name: str                         # 条目名，供 AppConfig.model(name) 查找
    model: str                        # 供应商侧的模型名，例如 gpt-4o-mini
    vendor: str = "openai"            # 供应商：openai 走真实 SDK，stub 走离线替身
    base_url: str | None = None       # 自定义网关地址；None 表示用 SDK 默认地址
    api_key: str | None = None        # 密钥；练习里可留空
```

`AgentFlowBot/backend/packages/harness/agentflowbot/config/app_config.py`

```python
# 文件：agentflowbot/config/app_config.py
# 作用：整个应用的配置对象 AppConfig，以及「从 YAML 读成 AppConfig」的 load_app_config()。
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from agentflowbot.config.model_config import ModelConfig


@dataclass
class AppConfig:
    """应用配置：日志级别、模型清单，以及默认模型条目名。"""
    log_level: str = "info"
    models: list[ModelConfig] = field(default_factory=list)   # 用 field 是为了避免可变默认值共享
    primary_model: str | None = None      # 默认用哪个条目；None 表示用 models[0]

    def model(self, name: str) -> ModelConfig:
        """按条目名查找；找不到时 next() 会抛 StopIteration（本章不做友好报错）。"""
        return next(m for m in self.models if m.name == name)


def resolve_config_path(path: str | Path | None = None) -> Path:
    explicit = path or os.getenv("AGENTFLOWBOT_CONFIG_PATH")
    candidates = [Path(explicit)] if explicit else [Path("config.yaml"), Path("../config.yaml")]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"配置不存在：{candidates}")


def load_app_config(path: str | Path | None = None) -> AppConfig:
    """读取 YAML 并转成 AppConfig。

    流程：读文件 -> yaml.safe_load 成 dict -> models 下每一项拆成 ModelConfig。
    文件为空时 safe_load 返回 None，所以用 `or {}` 兜底。
    """
    data = yaml.safe_load(resolve_config_path(path).read_text(encoding="utf-8")) or {}
    return AppConfig(
        log_level=data.get("log_level", "info"),
        models=[ModelConfig(**item) for item in data.get("models", [])],   # 每项的 key 必须和字段名一致
        primary_model=data.get("primary_model"),
    )
```

### 2.3 替身与工厂

`AgentFlowBot/backend/packages/harness/agentflowbot/models/factory.py`

```python
# 文件：agentflowbot/models/factory.py
# 作用：提供离线替身 StubChatModel，以及「按配置造模型对象」的工厂 create_chat_model()。
# 上层代码只认工厂返回的对象（能 invoke、能 bind_tools），不关心背后是真是假。
from typing import Any

from langchain_core.messages import AIMessage

from agentflowbot.config.app_config import AppConfig


class StubChatModel:
    """离线替身：回显最后一条消息；bind_tools 返回自身，供后续章节复用。"""

    def __init__(self, *, fixed_output: str | None = None):
        self.fixed_output = fixed_output          # 给了就固定返回它，便于写确定性测试

    def invoke(self, messages: list[Any]) -> AIMessage:
        """与真实模型同签名：收消息列表，返回一条 AIMessage。"""
        if self.fixed_output is not None:
            return AIMessage(content=self.fixed_output)
        last = messages[-1] if messages else ""   # 没有消息时回显空串
        return AIMessage(content=f"echo: {getattr(last, 'content', last)}")   # 兼容 Message 对象和纯字符串

    def bind_tools(self, tools: list[Any]) -> "StubChatModel":
        """真实模型绑定工具后会返回新对象；替身直接返回自身即可。"""
        return self


def create_chat_model(*, config: AppConfig, name: str | None = None) -> Any:
    """工厂：按 vendor 决定造哪种模型。

    选择顺序：显式传入的 name > 配置里的 primary_model > models[0]。
    """
    selected = name or config.primary_model
    entry = config.model(selected) if selected else config.models[0]
    if entry.vendor == "stub":
        return StubChatModel(fixed_output=None)                # 离线：不花 token，不连网
    if entry.vendor == "openai":
        try:
            from langchain_openai import ChatOpenAI  # 延迟导入：没装 SDK 也能跑 stub 路径
        except ImportError as exc:
            raise RuntimeError("在线模型需要先执行 uv add langchain-openai") from exc
        return ChatOpenAI(model=entry.model, base_url=entry.base_url, api_key=entry.api_key)
    raise RuntimeError(f"暂不支持 vendor={entry.vendor}")      # 未知供应商：明确报错而不是静默回退
```

### 2.5 CLI 入口（完整文件）

`AgentFlowBot/backend/packages/harness/agentflowbot/cli/main.py`

```python
"""命令行入口：把「读配置 → 造模型 → 问一句 → 打印答案」连成一条命令。

这是 01.1 的主入口。之前只能跑测试文件，看到的是断言全部通过；
从这里开始，你能像用一个真程序那样给它一句话，看它回什么。

用法：
    agentflowbot ask "你好"                          # 装好脚本后
    python -m agentflowbot ask "你好"                # 不装脚本也能跑
    agentflowbot ask "你好" --model gpt-4o-mini      # 指定条目
    agentflowbot ask "你好" --config ../config.yaml  # 指定配置文件

设计上刻意只做一件事：一次一问一答，不保存历史、不流式、不带工具。
历史是 01.2 的事，流式是 01.6 的事。
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from langchain_core.messages import HumanMessage

from agentflowbot.config.app_config import load_app_config
from agentflowbot.models.factory import create_chat_model


def build_parser() -> argparse.ArgumentParser:
    """构造参数解析器。

    只注册一个子命令 ask。以后每加一个能力（01.2 会话、01.6 流式、03 工具）
    就往这里加一个子命令，而不是改 ask 的语义。
    """
    parser = argparse.ArgumentParser(
        prog="agentflowbot",
        description="AgentFlowBot 最小可运行 Agent（按章节逐章长成）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ask = sub.add_parser("ask", help="问一句，打印一条回答")
    ask.add_argument("prompt", help="要发给模型的话")
    ask.add_argument(
        "--model",
        default=None,
        help="用哪个模型条目；不填按 config.yaml 的 primary_model",
    )
    ask.add_argument(
        "--config",
        default=None,
        help="配置文件路径；不填按四级查找（参数 → 环境变量 → cwd → 上一级）",
    )
    return parser


def run_ask(prompt: str, model_name: str | None, config_path: str | None) -> int:
    """执行一次问答，把结果打到 stdout。

    返回码约定：
        0  成功
        1  配置或调用出错（错误信息进 stderr，不抛栈）
    """
    try:
        config = load_app_config(config_path)
        model = create_chat_model(config=config, name=model_name)
        reply = model.invoke([HumanMessage(content=prompt)])
    except (FileNotFoundError, RuntimeError, StopIteration, IndexError) as exc:
        # 这四类是使用者能自己修的错（路径、vendor、条目名、空清单），
        # 所以打一行中文提示就退出，不把调用栈糊到屏幕上。
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    # reply.content 可能是 str，也可能是分块列表（多模态模型会这样）。
    # 本章只处理 str，其余情况退回 str(reply.content)。
    content = reply.content if isinstance(reply.content, str) else str(reply.content)
    print(content)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI 总入口。argv 传 None 时读 sys.argv，测试里可以直接传列表。"""
    args = build_parser().parse_args(argv)
    if args.command == "ask":
        return run_ask(args.prompt, args.model, args.config)
    return 2  # argparse 的 required=True 已经挡住这种情况，留着兜底
```

### 2.6 模块入口（完整文件）

`AgentFlowBot/backend/packages/harness/agentflowbot/__main__.py`

```python
"""让 `python -m agentflowbot` 能直接跑：把 CLI 的 main() 交给解释器当退出码。"""

from agentflowbot.cli.main import main

if __name__ == "__main__":
    raise SystemExit(main())
```

## 3. 内嵌测试

### 3.1 覆盖矩阵

| 场景 | 断言 |
|---|---|
| YAML 读入 | `models[0].name == "offline"` |
| stub 路由 | 返回 `StubChatModel`，`invoke` 得到 `AIMessage` |
| 固定输出 | `fixed_output` 原样返回 |
| 未知 vendor | 抛 `RuntimeError` |

### 3.2 配置与模型工厂测试（完整文件）

`AgentFlowBot/backend/tests/config/test_ch01_01_config.py`

```python
"""01.1 配置与模型调用的验收测试。

六个用例只守两件事：
1. yaml 能不能稳稳读成 AppConfig（含空文件这种边角）
2. 工厂能不能按 vendor 分派到对的对象，出错时会不会明确报错

全部用 tmp_path 造临时 yaml，不碰仓库里那份 config.yaml，
所以任何人在任何机器上跑，结果都一样。
"""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from agentflowbot.config.app_config import load_app_config
from agentflowbot.models.factory import StubChatModel, create_chat_model


def _write(tmp_path: Path, text: str) -> str:
    """把一段 yaml 文本写进临时目录，返回路径字符串。

    load_app_config 接受 str | Path | None，这里给 str，
    是为了顺带覆盖「显式传参」这一级查找。
    """
    p = tmp_path / "config.yaml"
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_load_yaml(tmp_path):
    """正常 yaml → AppConfig，条目名读对。"""
    cfg = load_app_config(_write(tmp_path, "models:\n  - name: offline\n    model: offline\n    vendor: stub\n"))
    assert cfg.models[0].name == "offline"


def test_stub_route(tmp_path):
    """vendor=stub 时分派到替身，且替身能真的 invoke 出 AIMessage。"""
    cfg = load_app_config(_write(tmp_path, "models:\n  - {name: a, model: m, vendor: stub}\n"))
    model = create_chat_model(config=cfg)
    # 断言类型：确保工厂没走成真 SDK（也就不会偷偷要密钥）。
    assert isinstance(model, StubChatModel)
    # 断言行为：签名与真模型一致，返回 AIMessage 而不是 str。
    assert isinstance(model.invoke([HumanMessage(content="hi")]), AIMessage)


def test_fixed_output(tmp_path):
    """fixed_output 给了就原样返回；空消息列表也不能崩。"""
    assert StubChatModel(fixed_output="pong").invoke([]).content == "pong"


def test_unknown_vendor(tmp_path):
    """vendor 写错要明确报错，不许静默回退到 stub。"""
    cfg = load_app_config(_write(tmp_path, "models:\n  - {name: a, model: m, vendor: xxx}\n"))
    with pytest.raises(RuntimeError):
        create_chat_model(config=cfg)


def test_empty_file(tmp_path):
    """空 yaml（safe_load 返回 None）走 or {} 兜底，得到空清单而不是崩溃。"""
    assert load_app_config(_write(tmp_path, "")).models == []


def test_primary_not_found(tmp_path):
    """primary_model 指向不存在的条目时抛 StopIteration。

    这一条是刻意的：本章不包装成友好报错，
    让「配置写错」在测试里长得和「调用失败」明显不同。
    """
    text = "primary_model: nope\nmodels:\n  - {name: a, model: m, vendor: stub}\n"
    cfg = load_app_config(_write(tmp_path, text))
    with pytest.raises(StopIteration):
        create_chat_model(config=cfg)
```

### 3.3 CLI 测试（完整文件）

`AgentFlowBot/backend/tests/config/test_ch01_01_cli.py`

```python
"""01.1 主入口的验收测试。

测试文件只能证明「函数返回对」；这一组证明「从命令行进来也对」：
参数解析、退出码、stdout/stderr 归属，都是使用者真正会碰到的行为。
"""

from pathlib import Path

import pytest

from agentflowbot.cli.main import main


def _write(tmp_path: Path, text: str) -> str:
    p = tmp_path / "config.yaml"
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_ask_stub_prints_echo(tmp_path, capsys):
    """stub 条目下一问一答：退出码 0，stdout 是回显内容。"""
    cfg = _write(tmp_path, "models:\n  - {name: s, model: m, vendor: stub}\n")
    code = main(["ask", "你好", "--config", cfg])
    out = capsys.readouterr().out
    assert code == 0
    assert "echo: 你好" in out


def test_ask_with_model_flag(tmp_path, capsys):
    """--model 指定条目时，工厂走的是那个条目，不是 primary_model。"""
    text = "primary_model: a\nmodels:\n  - {name: a, model: m, vendor: xxx}\n  - {name: b, model: m, vendor: stub}\n"
    cfg = _write(tmp_path, text)
    code = main(["ask", "hi", "--model", "b", "--config", cfg])
    assert code == 0
    assert "echo: hi" in capsys.readouterr().out


def test_ask_bad_vendor_returns_1(tmp_path, capsys):
    """vendor 写错：退出码 1，错误进 stderr，不抛栈。"""
    cfg = _write(tmp_path, "models:\n  - {name: a, model: m, vendor: xxx}\n")
    code = main(["ask", "hi", "--config", cfg])
    err = capsys.readouterr().err
    assert code == 1
    assert "错误" in err


def test_ask_missing_config_returns_1(tmp_path, capsys):
    """配置文件不存在：退出码 1，提示路径，不抛栈。"""
    code = main(["ask", "hi", "--config", str(tmp_path / "nope.yaml")])
    err = capsys.readouterr().err
    assert code == 1
    assert "配置" in err


def test_no_subcommand_exits_nonzero(capsys):
    """不给子命令时 argparse 直接报错退出，返回码 2。"""
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2
```

## 4. 验收

### 4.1 本章验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
cd AgentFlowBot/backend
make test
make lint
```

预期：本章收口时 `make test` 为 11 passed（配置/工厂 6 项 + CLI 5 项）。

## 5. 完整化与边界

### 5.1 本章不做什么

- 环境变量可指定配置路径。配置单例与缓存留给第 09 篇。
- 不做多供应商路由；`openai` 分支只是占位，需要时 `uv add langchain-openai`。
- 不做 token 计量（02.1）。

### 5.2 下一章依赖

01.2 起只依赖本章三样东西：`ModelConfig`、`AppConfig(models=[...])`、`create_chat_model(config=...)`。
