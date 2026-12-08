# 第 01.1 章　配置与模型调用

[章节目录](../README.md#章节) · [agent_learning · 模型请求和 Provider](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_llm/04_api_basics.md)

**知识点**　模型接收 LangChain 消息列表并返回 `AIMessage`，供应商差异放进模型适配器。离线替身让配置和路由可以不连网络地验证。

## 0. 前置与目录结构

**前置**：无。本章是全书起点。先按[从空目录开始](../../00-总览.md#从空目录开始)初始化练习目录，再回来。

**本章结束后你能**：从 `config.yaml` 读出一个模型条目，用 `create_chat_model()` 得到一个能 `invoke()` 的模型对象；离线时得到替身，不花 token 就能跑通后面所有章节。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/harness/myagentflow/
    │   ├── config/
    │   │   ├── model_config.py    ← 本章新建：ModelConfig
    │   │   └── app_config.py      ← 本章新建：AppConfig + load_app_config
    │   └── models/
    │       └── factory.py         ← 本章新建：StubChatModel + create_chat_model
├── config.yaml                    ← 本章新建：模型清单
└── tests/
    └── test_ch01_01_config.py     ← 本章测试
```

## 1. 功能与知识点

**最小验收**：`AppConfig` 能从 YAML 读出 `models`；`vendor=stub` 时 `create_chat_model(config=...)` 返回 `StubChatModel`，`invoke([HumanMessage("hi")])` 返回 `AIMessage`；未知 `vendor` 给出明确报错。

| 知识点 | 一句话解释 | 在本章的位置 |
|---|---|---|
| dataclass 配置对象 | 用类型声明配置结构，默认值即缺省行为 | `ModelConfig` / `AppConfig` |
| 配置与代码分离 | 模型名、密钥放 YAML，代码只认字段 | `load_app_config()` |
| Provider 适配器 | 把「换供应商」收敛到一个工厂函数 | `create_chat_model()` |
| 离线替身（Test Double） | 不连网也能验证调用链 | `StubChatModel` |

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

- [`h:config/app_config.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/config/app_config.py) → [`h:config/models_yaml.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/config/models_yaml.py) → [`h:models/factory.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/models/factory.py)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| `ModelConfig` | `ModelConfig`（app_config.py） | 字段 name/model/vendor/base_url/api_key | 砍掉 `use`、网关级默认值合并 |
| `AppConfig` + `load_app_config` | `AppConfig` + YAML 加载 | YAML → dataclass 列表，并可选指定 `primary_model` | 砍掉环境变量路径、单例缓存 |
| `create_chat_model` | `create_chat_model`（factory.py） | 按 vendor 分发 | 砍掉 `resolve_run_model` 路由、多供应商分支 |
| `StubChatModel` | 无（EvoFlow 用真实 provider） | 离线替身 | — |

## 3. 最小实现 {#implementation}

### 3.1 建目录与配置文件

```bash
mkdir -p backend/packages/harness/myagentflow/{config,models} backend/tests
touch backend/packages/harness/myagentflow/__init__.py backend/packages/harness/myagentflow/config/__init__.py backend/packages/harness/myagentflow/models/__init__.py
```

`config.yaml`（放在练习根目录）：

```yaml
log_level: info
models:
  - name: offline
    model: offline
    vendor: stub
```

### 3.2 两个配置类

`my-agent-flow/backend/packages/harness/myagentflow/config/model_config.py`

```python
from dataclasses import dataclass


@dataclass
class ModelConfig:
    name: str
    model: str
    vendor: str = "openai"
    base_url: str | None = None
    api_key: str | None = None
```

`my-agent-flow/backend/packages/harness/myagentflow/config/app_config.py`

```python
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from myagentflow.config.model_config import ModelConfig


@dataclass
class AppConfig:
    log_level: str = "info"
    models: list[ModelConfig] = field(default_factory=list)
    primary_model: str | None = None

    def model(self, name: str) -> ModelConfig:
        return next(m for m in self.models if m.name == name)


def load_app_config(path: str | Path) -> AppConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return AppConfig(
        log_level=data.get("log_level", "info"),
        models=[ModelConfig(**item) for item in data.get("models", [])],
        primary_model=data.get("primary_model"),
    )
```

### 3.3 替身与工厂

`my-agent-flow/backend/packages/harness/myagentflow/models/factory.py`

```python
from typing import Any

from langchain_core.messages import AIMessage

from myagentflow.config.app_config import AppConfig


class StubChatModel:
    """离线替身：回显最后一条消息；bind_tools 返回自身，供后续章节复用。"""

    def __init__(self, *, fixed_output: str | None = None):
        self.fixed_output = fixed_output

    def invoke(self, messages: list[Any]) -> AIMessage:
        if self.fixed_output is not None:
            return AIMessage(content=self.fixed_output)
        last = messages[-1] if messages else ""
        return AIMessage(content=f"echo: {getattr(last, 'content', last)}")

    def bind_tools(self, tools: list[Any]) -> "StubChatModel":
        return self


def create_chat_model(*, config: AppConfig, name: str | None = None) -> Any:
    selected = name or config.primary_model
    entry = config.model(selected) if selected else config.models[0]
    if entry.vendor == "stub":
        return StubChatModel(fixed_output=None)
    if entry.vendor == "openai":
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as exc:
            raise RuntimeError("在线模型需要先执行 uv add langchain-openai") from exc
        return ChatOpenAI(model=entry.model, base_url=entry.base_url, api_key=entry.api_key)
    raise RuntimeError(f"暂不支持 vendor={entry.vendor}")
```

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 场景 | 断言 |
|---|---|
| YAML 读入 | `models[0].name == "offline"` |
| stub 路由 | 返回 `StubChatModel`，`invoke` 得到 `AIMessage` |
| 固定输出 | `fixed_output` 原样返回 |
| 未知 vendor | 抛 `RuntimeError` |

### 4.2 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/test_ch01_01_config.py`

```python
import pytest
from langchain_core.messages import AIMessage, HumanMessage

from myagentflow.config.app_config import load_app_config
from myagentflow.models.factory import StubChatModel, create_chat_model


def _write(tmp_path, text):
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_yaml(tmp_path):
    cfg = load_app_config(_write(tmp_path, "models:\n  - name: offline\n    model: offline\n    vendor: stub\n"))
    assert cfg.models[0].name == "offline"


def test_stub_route_and_invoke(tmp_path):
    cfg = load_app_config(_write(tmp_path, "models:\n  - {name: a, model: m, vendor: stub}\n"))
    model = create_chat_model(config=cfg)
    assert isinstance(model, StubChatModel)
    assert isinstance(model.invoke([HumanMessage("hi")]), AIMessage)


def test_fixed_output():
    assert StubChatModel(fixed_output="ok").invoke([]).content == "ok"


def test_unknown_vendor(tmp_path):
    cfg = load_app_config(_write(tmp_path, "models:\n  - {name: a, model: m, vendor: xxx}\n"))
    with pytest.raises(RuntimeError):
        create_chat_model(config=cfg)
```

## 5. 验收

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/test_ch01_01_config.py -q
```

预期：`4 passed`。

## 6. 完整化与边界

### 6.1 本章不做什么

- 不做环境变量覆盖、不做配置单例与缓存（第 09 篇治理再补）。
- 不做多供应商路由；`openai` 分支只是占位，需要时 `uv add langchain-openai`。
- 不做 token 计量（02.1）。

### 6.2 下一章依赖

01.2 起只依赖本章三样东西：`ModelConfig`、`AppConfig(models=[...])`、`create_chat_model(config=...)`。
