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
| `AppConfig` + `load_app_config` | `AppConfig` + YAML 加载 | YAML → dataclass 列表 | 砍掉环境变量路径、单例缓存 |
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

`backend/packages/harness/myagentflow/config/model_config.py`

```python
# 文件：myagentflow/config/model_config.py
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

`backend/packages/harness/myagentflow/config/app_config.py`

```python
# 文件：myagentflow/config/app_config.py
# 作用：整个应用的配置对象 AppConfig，以及「从 YAML 读成 AppConfig」的 load_app_config()。
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from myagentflow.config.model_config import ModelConfig


@dataclass
class AppConfig:
    """应用配置。本章只有两项：日志级别、模型清单。"""
    log_level: str = "info"
    models: list[ModelConfig] = field(default_factory=list)   # 用 field 是为了避免可变默认值共享
    primary_model: str | None = None      # 默认用哪个条目；None 表示用 models[0]

    def model(self, name: str) -> ModelConfig:
        """按条目名查找；找不到时 next() 会抛 StopIteration（本章不做友好报错）。"""
        return next(m for m in self.models if m.name == name)


def load_app_config(path: str | Path) -> AppConfig:
    """读取 YAML 并转成 AppConfig。

    流程：读文件 -> yaml.safe_load 成 dict -> models 下每一项拆成 ModelConfig。
    文件为空时 safe_load 返回 None，所以用 `or {}` 兜底。
    """
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return AppConfig(
        log_level=data.get("log_level", "info"),
        models=[ModelConfig(**item) for item in data.get("models", [])],   # 每项的 key 必须和字段名一致
        primary_model=data.get("primary_model"),
    )
```

### 3.3 替身与工厂

`backend/packages/harness/myagentflow/models/factory.py`

```python
# 文件：myagentflow/models/factory.py
# 作用：提供离线替身 StubChatModel，以及「按配置造模型对象」的工厂 create_chat_model()。
# 上层代码只认工厂返回的对象（能 invoke、能 bind_tools），不关心背后是真是假。
from typing import Any

from langchain_core.messages import AIMessage

from myagentflow.config.app_config import AppConfig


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
    entry = config.model(name) if name else config.models[0]   # 先定位要用的条目
    if entry.vendor == "stub":
        return StubChatModel(fixed_output=None)                # 离线：不花 token，不连网
    if entry.vendor == "openai":
        try:
            from langchain_openai import ChatOpenAI            # 延迟导入：没装 SDK 也能跑 stub 路径
        except ImportError as exc:
            raise RuntimeError("在线模型需要先执行 uv add langchain-openai") from exc
        return ChatOpenAI(model=entry.model, base_url=entry.base_url, api_key=entry.api_key)
    raise RuntimeError(f"暂不支持 vendor={entry.vendor}")      # 未知供应商：明确报错而不是静默回退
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

`backend/tests/test_ch01_01_config.py`

```python
# 文件：backend/tests/test_ch01_01_config.py
# 验证点：YAML 能读成 AppConfig；vendor=stub 时工厂返回替身且能 invoke；固定输出；未知 vendor 报错。
import pytest
from langchain_core.messages import AIMessage, HumanMessage

from myagentflow.config.app_config import load_app_config
from myagentflow.models.factory import StubChatModel, create_chat_model


def _write(tmp_path, text):
    """把一段 YAML 写进临时目录并返回路径；每个测试用独立的 tmp_path，互不干扰。"""
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_yaml(tmp_path):
    cfg = load_app_config(_write(tmp_path, "models:\n  - name: offline\n    model: offline\n    vendor: stub\n"))
    assert cfg.models[0].name == "offline"          # YAML 字段 → ModelConfig.name


def test_stub_route_and_invoke(tmp_path):
    cfg = load_app_config(_write(tmp_path, "models:\n  - {name: a, model: m, vendor: stub}\n"))
    model = create_chat_model(config=cfg)
    assert isinstance(model, StubChatModel)          # vendor=stub → 替身
    assert isinstance(model.invoke([HumanMessage("hi")]), AIMessage)   # 返回类型与真实模型一致


def test_fixed_output():
    assert StubChatModel(fixed_output="ok").invoke([]).content == "ok"   # 固定输出优先于回显


def test_unknown_vendor(tmp_path):
    cfg = load_app_config(_write(tmp_path, "models:\n  - {name: a, model: m, vendor: xxx}\n"))
    with pytest.raises(RuntimeError):
        create_chat_model(config=cfg)                # 未知 vendor 必须抛错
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
