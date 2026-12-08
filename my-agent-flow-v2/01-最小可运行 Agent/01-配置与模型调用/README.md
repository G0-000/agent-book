# 第 01.1 章　配置与模型调用

[章节目录](../README.md#章节) · [agent_learning · 模型请求和 Provider](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_llm/04_api_basics.md)

**知识点**　模型接收 LangChain 消息列表并返回 `AIMessage`，供应商差异放进模型适配器。离线替身让配置和路由可以不连网络地验证。

## 1. 功能与知识点

本章从空目录做一个最小模型工厂：读取配置、选择条目、创建离线 stub；配置成 `openai` 时才加载在线适配器。

1. 配置路径按显式参数、`MYAGENTFLOW_CONFIG_PATH`、当前目录 `config.yaml` 的顺序选择。
2. 模型条目中的 `name` 是项目内名称，`model` 是发给供应商的模型 ID。
3. 运行时 `cfg["model"]` / `cfg["model_name"]` 覆盖全局默认；否则选 `primary_model`，再退到首个模型条目。没有模型就报错。
4. 扁平 `models` 和 `providers` 嵌套写法会变成同一种条目列表；工厂支持 `stub` 和 `openai`，其他 vendor 明确报错。
5. 配置按文件修改时间缓存；文件变化后再次读取会重载。

| 知识点 | 可观察证据 |
|---|---|
| 配置优先级 | 显式路径高于环境变量，环境变量高于 `./config.yaml` |
| 名称与模型 ID 分开 | `primary_model` 指向 `name`，请求参数取 `model` |
| 空值归一 | 空白 `base_url` 转成 `None` |
| 配置缺失 | `NoChatModelConfiguredError`，不把 `None` 传给 Agent |
| 工厂隔离供应商差异 | `stub` 离线回显，未知 vendor 抛错 |

**本章验收**：从空目录创建下方文件，运行整份测试文件，预期 `9 passed`。测试覆盖配置解析、模型选择和离线工厂返回的消息类型；图接线在 01.4 用同一个练习工程验证。

## 2. 最小调用链

```mermaid
flowchart TD
    A[显式路径 / 环境变量 / config.yaml] --> B[AppConfig]
    B --> C[扁平 ModelConfig 列表]
    C --> D[运行时覆盖 / primary / 首条]
    D --> E[create_chat_model]
    E --> F{vendor}
    F -- stub --> G[离线回显]
    F -- openai --> H[ChatOpenAI]
    F -- 其他 --> I[明确报错]
```

### 2.1 路径优先级

`AppConfig.resolve_config_path()` 实现显式参数 → 环境变量 → 当前目录 `config.yaml`。相对路径相对于运行命令时的当前目录展开；环境变量为空白时视为未设置。

### 2.2 模型选择与缺省

选择顺序是运行时覆盖 → `primary_model` → `models[0].name`。最终名称必须在配置列表中找到；缺少名称或条目时抛出清楚的异常，避免延迟到模型调用时才出现 `AttributeError`。

### 2.3 从空目录建立完整闭环 {#implementation}

在一个新练习目录执行以下命令。后续路径均相对这个目录；`PYTHONPATH` 让 Python 找到 `backend/packages/harness` 下的包。

```bash
mkdir -p backend/packages/harness/myagentflow/config backend/packages/harness/myagentflow/models/providers backend/tests/config
touch backend/packages/harness/myagentflow/__init__.py backend/packages/harness/myagentflow/config/__init__.py backend/packages/harness/myagentflow/models/__init__.py backend/packages/harness/myagentflow/models/providers/__init__.py
uv init --bare
uv add pyyaml pytest langchain-core
```

先定义模型条目。`base_url` 的空白值会归一为 `None`。

my-agent-flow/backend/packages/harness/myagentflow/config/model_config.py
```python
from dataclasses import dataclass

@dataclass
class ModelConfig:
    name: str
    model: str
    vendor: str = "openai"
    base_url: str | None = None
    api_key: str | None = None
    temperature: float | None = None
    use: str | None = None
    fixed_output: str | None = None

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        self.model = self.model.strip()
        self.vendor = (self.vendor or "openai").strip().lower()
        self.base_url = self.base_url.strip() or None if self.base_url else None
```

把两种 YAML 写法统一为列表。网关级连接字段作为默认值，模型条目自己的值优先；没有 `vendor` 时按 URL 或模型名猜测。

my-agent-flow/backend/packages/harness/myagentflow/config/models_yaml.py
```python
from typing import Any
from urllib.parse import urlparse


def infer_vendor_from_connection(base_url: str | None, model_name: str) -> str | None:
    host = (urlparse(base_url).hostname or "").lower() if base_url else ""
    for needle, vendor in (("anthropic", "anthropic"), ("deepseek", "deepseek"),
                           ("google", "google"), ("openai", "openai")):
        if needle in host:
            return vendor
    model = model_name.strip().lower()
    return next((vendor for vendor in ("anthropic", "deepseek", "google", "openai")
                 if model.startswith(vendor + "-")), None)


def flatten_providers_dict(providers: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for vendor, section in providers.items():
        if not isinstance(section, dict):
            continue
        shared = {key: value for key, value in section.items() if key != "models"}
        for raw in section.get("models") or []:
            if not isinstance(raw, dict):
                continue
            item = {**shared, **raw}
            inferred = infer_vendor_from_connection(
                item.get("base_url"), str(item.get("name") or item.get("model") or ""))
            item.setdefault("vendor", inferred or vendor)
            out.append(item)
    return out


def normalize_models(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return [dict(item) for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict) and isinstance(raw.get("providers"), dict):
        return flatten_providers_dict(raw["providers"])
    return []
```

根配置负责路径、YAML、环境变量兜底和按修改时间缓存。缺少 YAML 文件本身不是错误；但最终没有模型时，解析阶段会明确失败。

my-agent-flow/backend/packages/harness/myagentflow/config/app_config.py
```python
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from myagentflow.config.model_config import ModelConfig
from myagentflow.config.models_yaml import normalize_models

CONFIG_PATH_ENV = "MYAGENTFLOW_CONFIG_PATH"
MODEL_NAME_ENV = "MYAF_MODEL_NAME"
MODEL_ID_ENV = "MYAF_MODEL_ID"

@dataclass
class AppConfig:
    log_level: str = "info"
    models: list[ModelConfig] = field(default_factory=list)
    primary_model: str | None = None

    @classmethod
    def resolve_config_path(cls, config_path: str | None = None) -> Path:
        if config_path:
            return Path(config_path).expanduser()
        env_path = os.getenv(CONFIG_PATH_ENV, "").strip()
        return Path(env_path).expanduser() if env_path else Path.cwd() / "config.yaml"

    @classmethod
    def load(cls, config_path: str | None = None) -> "AppConfig":
        path = cls.resolve_config_path(config_path)
        data: dict[str, Any] = {}
        if path.exists():
            loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            if isinstance(loaded, dict):
                data = loaded
        models = [ModelConfig(**item) for item in normalize_models(data.get("models"))]
        primary = data.get("primary_model")
        if not models and os.getenv(MODEL_NAME_ENV, "").strip():
            name = os.environ[MODEL_NAME_ENV].strip()
            model_id = os.getenv(MODEL_ID_ENV, "").strip() or name
            models = [ModelConfig(name=name, model=model_id)]
            primary = name
        return cls(log_level=str(data.get("log_level", "info")),
                   models=models, primary_model=primary)

_cache: tuple[Path, int | None, AppConfig] | None = None

def _mtime(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None

def get_app_config() -> AppConfig:
    global _cache
    path = AppConfig.resolve_config_path()
    current_mtime = _mtime(path)
    if _cache is None or _cache[0] != path or _cache[1] != current_mtime:
        cfg = AppConfig.load(str(path))
        _cache = (path, current_mtime, cfg)
    return _cache[2]

def reload_app_config(config_path: str | None = None) -> AppConfig:
    global _cache
    path = AppConfig.resolve_config_path(config_path)
    cfg = AppConfig.load(str(path))
    _cache = (path, _mtime(path), cfg)
    return cfg

def reset_app_config() -> None:
    global _cache
    _cache = None
```

运行时覆盖高于全局默认。`primary_model` 存的是条目名；即使配置有模型，也不应静默接受一个不存在的名称。

my-agent-flow/backend/packages/harness/myagentflow/models/resolver.py
```python
from collections.abc import Mapping
from typing import Any

from myagentflow.config.app_config import AppConfig, get_app_config

class NoChatModelConfiguredError(RuntimeError):
    pass

def resolve_run_model(*, cfg: Mapping[str, Any] | None = None,
                      config: AppConfig | None = None,
                      require_configured: bool = True) -> str:
    name = ""
    if cfg:
        for key in ("model", "model_name"):
            value = cfg.get(key)
            if isinstance(value, str) and value.strip():
                name = value.strip()
                break
    app_config = config or get_app_config()
    name = name or (app_config.primary_model or "").strip()
    name = name or (app_config.models[0].name if app_config.models else "")
    if not name and require_configured:
        raise NoChatModelConfiguredError("未配置任何聊天模型")
    if name and not any(entry.name == name for entry in app_config.models):
        raise KeyError(f"模型条目不存在：{name}")
    return name
```

先做不联网的替身，再让工厂按条目创建对象。`openai` 分支采用延迟导入；只跑本章离线测试不需要安装 provider SDK。要真实创建 OpenAI 适配器时，再在练习目录执行 `uv add langchain-openai`。

my-agent-flow/backend/packages/harness/myagentflow/models/providers/stub.py
```python
from typing import Any

from langchain_core.messages import AIMessage


class StubChatModel:
    def __init__(self, *, prefix: str = "echo: ", fixed_output: str | None = None):
        self.prefix = prefix
        self.fixed_output = fixed_output

    def invoke(self, messages: list[Any]) -> AIMessage:
        if self.fixed_output is not None:
            return AIMessage(content=self.fixed_output)
        last = getattr(messages[-1], "content", messages[-1]) if messages else ""
        return AIMessage(content=f"{self.prefix}{last}")

    def bind_tools(self, tools: list[Any]) -> "StubChatModel":
        return self
```

my-agent-flow/backend/packages/harness/myagentflow/models/factory.py
```python
from importlib import import_module
from typing import Any

from myagentflow.config.app_config import AppConfig, get_app_config
from myagentflow.models.providers.stub import StubChatModel
from myagentflow.models.resolver import resolve_run_model


def _load_use_class(spec: str) -> type:
    if ":" not in spec:
        raise ValueError("use 必须是 package:Class")
    module_name, class_name = spec.split(":", 1)
    cls = getattr(import_module(module_name), class_name, None)
    if not isinstance(cls, type):
        raise ValueError(f"use 指向的类不存在：{spec}")
    return cls


def create_chat_model(*, cfg: dict[str, Any] | None = None,
                      config: AppConfig | None = None) -> Any:
    app_config = config or get_app_config()
    name = resolve_run_model(cfg=cfg, config=app_config)
    entry = next(item for item in app_config.models if item.name == name)
    kwargs: dict[str, Any] = {"model": entry.model, "base_url": entry.base_url,
                              "api_key": entry.api_key}
    if entry.temperature is not None:
        kwargs["temperature"] = entry.temperature

    if entry.vendor == "stub":
        cls = _load_use_class(entry.use) if entry.use else StubChatModel
        if cls is StubChatModel:
            return cls(prefix="echo: ", fixed_output=entry.fixed_output)
        return cls(**kwargs)
    if entry.vendor == "openai":
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as exc:
            raise RuntimeError("在线模型需要先执行 uv add langchain-openai") from exc
        return ChatOpenAI(**kwargs)
    raise RuntimeError(f"暂不支持 vendor={entry.vendor}（已实现 openai、stub）")
```

把以下九个用例保存为测试文件。它从本章刚创建的包导入，覆盖整章配置到工厂的行为。

my-agent-flow/backend/tests/config/test_ch01_01_config.py
```python
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from myagentflow.config.app_config import AppConfig, get_app_config, reset_app_config
from myagentflow.config.model_config import ModelConfig
from myagentflow.config.models_yaml import flatten_providers_dict
from myagentflow.models.factory import create_chat_model
from myagentflow.models.resolver import NoChatModelConfiguredError, resolve_run_model


def test_env_model_becomes_primary(monkeypatch):
    monkeypatch.setenv("MYAF_MODEL_NAME", "local")
    monkeypatch.setenv("MYAF_MODEL_ID", "vendor-id")
    monkeypatch.delenv("MYAGENTFLOW_CONFIG_PATH", raising=False)
    assert AppConfig.load("missing.yaml").primary_model == "local"
    assert AppConfig.load("missing.yaml").models[0].model == "vendor-id"


def test_blank_base_url_is_none():
    assert ModelConfig(name="x", model="y", base_url="  ").base_url is None


def test_no_model_raises(monkeypatch, tmp_path):
    monkeypatch.setenv("MYAGENTFLOW_CONFIG_PATH", str(tmp_path / "empty.yaml"))
    monkeypatch.delenv("MYAF_MODEL_NAME", raising=False)
    reset_app_config()
    with pytest.raises(NoChatModelConfiguredError):
        resolve_run_model()


def test_yaml_config_defines_models(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("log_level: debug\nprimary_model: chat\nmodels:\n  - name: chat\n    model: vendor-id\n    vendor: stub\n", encoding="utf-8")
    cfg = AppConfig.load(str(path))
    assert cfg.log_level == "debug" and cfg.models[0].model == "vendor-id"


def test_config_path_env_override_and_mtime_reload(monkeypatch, tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("models:\n  - name: first\n    model: m1\n    vendor: stub\n", encoding="utf-8")
    monkeypatch.setenv("MYAGENTFLOW_CONFIG_PATH", str(path))
    reset_app_config()
    assert get_app_config().models[0].name == "first"
    path.write_text("models:\n  - name: second\n    model: m2\n    vendor: stub\n", encoding="utf-8")
    os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 1_000_000))
    assert get_app_config().models[0].name == "second"


def test_providers_layout_is_flattened():
    rows = flatten_providers_dict({"openai": {"base_url": "https://api.openai.com/v1", "models": [{"name": "chat", "model": "id"}]}})
    assert rows[0]["name"] == "chat" and rows[0]["vendor"] == "openai"
    assert rows[0]["base_url"] == "https://api.openai.com/v1"


def test_stub_vendor_returns_langchain_ai_message():
    from langchain_core.messages import AIMessage

    cfg = AppConfig(models=[ModelConfig(name="offline", model="offline", vendor="stub")], primary_model="offline")
    reply = create_chat_model(config=cfg).invoke(["你好"])
    assert isinstance(reply, AIMessage)
    assert reply.content == "echo: 你好"


def test_stub_vendor_bad_use():
    cfg = AppConfig(models=[ModelConfig(name="offline", model="offline", vendor="stub", use="bad-spec")], primary_model="offline")
    with pytest.raises(ValueError, match="package:Class"):
        create_chat_model(config=cfg)


def test_unknown_vendor_raises():
    cfg = AppConfig(models=[ModelConfig(name="x", model="x", vendor="azure")], primary_model="x")
    with pytest.raises(RuntimeError, match="暂不支持"):
        create_chat_model(config=cfg)
```

从练习根目录运行；`PYTHONPATH` 与 `uv run` 都使用这一空目录，不会重复进入仓库子目录。

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/config/test_ch01_01_config.py -q
```

预期 `9 passed`。在线分支单独装 `langchain-openai` 后才会创建 `ChatOpenAI`；本章九个测试只使用离线 stub，不发网络请求。

## 3. 模块职责

| 文件 | 职责 |
|---|---|
| `config/model_config.py` | 区分配置名与供应商模型 ID，归一空白 URL |
| `config/models_yaml.py` | 扁平列表和 providers 嵌套输入归一 |
| `config/app_config.py` | 路径优先级、YAML 与环境变量、mtime 缓存 |
| `models/resolver.py` | 运行时覆盖、全局默认、空配置与缺失条目错误 |
| `models/providers/stub.py` | 不联网的确定性回显 |
| `models/factory.py` | 按 vendor 创建 stub 或 OpenAI 适配器 |
| `tests/config/test_ch01_01_config.py` | 九个独立的配置、选择和工厂行为测试 |

`temperature=None` 不传给 provider；stub 的 `fixed_output` 即使为空字符串也优先于回显。后续章节会把模型工厂接到 Agent 图和工具循环，本章先让其输入选择逻辑可独立验证。

## 4. 边界与验收

本章不请求真实供应商、不实现多 vendor、不按 agent 选模型，也不做配置 UI。验收命令就是上方单条测试命令，预期 `9 passed`。若失败，先检查 `MYAGENTFLOW_CONFIG_PATH`、`primary_model` 是否引用条目名、providers 是否写成映射，以及 `use` 是否采用 `package:Class` 格式。

### 下一章依赖

01.2 将沿用相同的环境变量优先级，为消息数据库选择路径；数据库 schema 与本章模型配置相互独立。
