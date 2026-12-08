# 第 01.1 章　配置与模型调用

[章节目录](../README.md#章节) · [agent_learning · 模型请求和 Provider](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_llm/04_api_basics.md)

**知识点**　应用固定消息与回复契约，把供应商差异放进模型适配器。替身能够确定地返回固定结果，便于复现配置或路由错误。

**动手观察**　从模型工厂追选用的模型名，运行配置测试并找出无效配置、默认选择和替身返回的断言。


## 1. 功能与知识点

### 功能

把「一个模型」从配置变成可调用的 chat model，并且在没有模型时明确失败：

1. **配置来源**：环境变量 `MYAGENTFLOW_CONFIG_PATH` → 当前目录 `config.yaml`；没有 YAML 时用环境变量拼出一条模型。
2. **两种 models 写法**：扁平列表，或 `providers: {网关: {..., models: [...]}}` 嵌套写法，解析时摊平成同一种列表。
3. **模型解析**：运行时覆盖 `cfg["model"]` → `primary_model` → `models[0].name`，都没有就抛 `NoChatModelConfiguredError`。
4. **模型工厂**：按条目名找到配置，按 `vendor` 实例化 provider；实现 `openai` 与 `stub` 两种（stub 是离线开发/测试替身，仅用于本地跑通 demo 与测试，不进生产），其它 vendor 明确报错。

入口是 `/api/chat` 里的 `create_chat_model()`；它不传参数，走解析规则。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 配置分层 | 显式参数 > 环境变量 `MYAGENTFLOW_CONFIG_PATH` > `./config.yaml` | 改 `MYAGENTFLOW_CONFIG_PATH` 后解析结果跟着变 |
| 条目名 ≠ 模型 ID | `ModelConfig.name` 是条目名，`ModelConfig.model` 才是发给厂商的 ID | 请求体里用 `entry.model`，`primary_model` 引用 `name` |
| 空值要归一 | 空字符串 `base_url` 转成 `None`，不把请求打到空地址 | `test_blank_base_url_is_none` |
| 缺模型必须显式失败 | 一个模型都没配时抛 `NoChatModelConfiguredError` | `test_no_model_raises` |
| 配置改了自动重读 | 按文件 mtime 判断缓存，不重启也能生效 | `get_app_config()` 里的 mtime 比较 |
| 不支持的 vendor 不静默降级 | `raise RuntimeError(...)`，不造一个假模型 | 工厂末尾的分支 |
| 离线开发要可预测 | `vendor: stub` 返回内置 `StubChatModel`，`invoke()` 默认回显 `echo: ` 加列表末项的 `content`，不筛角色，也不联网 | `test_stub_vendor` |

**最小验收**：只配环境变量也能建出模型；一个都没配时报错而不是空跑；`vendor: stub` 能离线回显跑通 demo。

## 2. 最小调用链

```mermaid
flowchart TD
    A[环境变量 / config.yaml] --> B[AppConfig]
    B --> C[models: list ModelConfig]
    C --> D[resolve_run_model]
    D --> E[_entry_by_name]
    E --> F{vendor?}
    F -- openai --> G[ChatOpenAI 实例]
    F -- stub --> S[StubChatModel 离线替身]
    F -- 其它 --> H[RuntimeError: 暂不支持]
```

### 2.1 路径优先级

my-agent-flow/backend/packages/harness/myagentflow/config/app_config.py
```python
import os
from pathlib import Path

CONFIG_PATH_ENV = "MYAGENTFLOW_CONFIG_PATH"

class AppConfig:
    @classmethod
    def resolve_config_path(cls, config_path: str | None = None) -> Path:
        if config_path:
            return Path(config_path).expanduser()
        env_path = os.getenv(CONFIG_PATH_ENV, "").strip()
        if env_path:
            return Path(env_path).expanduser()
        return Path.cwd() / "config.yaml"
```

显式参数只给测试和 CLI 用；线上靠环境变量，避免「配置在哪」靠猜。

### 2.2 没有模型时的行为

my-agent-flow/backend/packages/harness/myagentflow/models/resolver.py
```python
if require_configured and not name:
    raise NoChatModelConfiguredError("没有配置任何聊天模型")
```

这里刻意不返回 `None`：空模型一路传到图里，报错会变成 `AttributeError`，定位成本高得多。

### 2.3 从配置到模型名：最小闭环 {#implementation}

从空目录做本章练习时，只创建这三个模块和一个测试文件；本练习只解析模型名，不发网络请求。先在临时目录初始化环境并安装 YAML 读取依赖：

```bash
mkdir -p backend/packages/harness/myagentflow/{config,models} backend/tests/config
touch backend/packages/harness/myagentflow/__init__.py backend/packages/harness/myagentflow/config/__init__.py backend/packages/harness/myagentflow/models/__init__.py
uv init --bare
uv add pyyaml pytest
```

在 `config/model_config.py` 定义条目名与厂商模型 ID；这两个字段不能互换：

my-agent-flow/backend/packages/harness/myagentflow/config/model_config.py
```python
from dataclasses import dataclass

@dataclass
class ModelConfig:
    name: str
    model: str
    vendor: str = "openai"
```

在 `config/app_config.py` 建立 YAML 读取和路径优先级。显式参数用于测试，环境变量覆盖当前目录默认文件；空 `models` 时才尝试环境变量模型：

my-agent-flow/backend/packages/harness/myagentflow/config/app_config.py
```python
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from myagentflow.config.model_config import ModelConfig

CONFIG_PATH_ENV = "MYAGENTFLOW_CONFIG_PATH"

@dataclass
class AppConfig:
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
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {} if path.exists() else {}
        models = [ModelConfig(**item) for item in data.get("models", [])]
        primary = data.get("primary_model")
        if not models and os.getenv("MYAF_MODEL_NAME", "").strip():
            name = os.environ["MYAF_MODEL_NAME"].strip()
            models = [ModelConfig(name=name, model=os.getenv("MYAF_MODEL_ID", name).strip() or name)]
            primary = name
        return cls(models=models, primary_model=primary)
```

再在 `models/resolver.py` 把运行时覆盖、全局默认和空配置失败顺序写全。文件不存在或两处模型名都为空时，由 `NoChatModelConfiguredError` 明确失败：

my-agent-flow/backend/packages/harness/myagentflow/models/resolver.py
```python
from collections.abc import Mapping
from typing import Any

from myagentflow.config.app_config import AppConfig

class NoChatModelConfiguredError(RuntimeError):
    pass

def _runtime_override(cfg: Mapping[str, Any] | None) -> str:
    for key in ("model", "model_name"):
        value = cfg.get(key) if cfg else None
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""

def _global_default_model(config_path: str | None = None) -> str:
    cfg = AppConfig.load(config_path)
    if cfg.primary_model:
        return cfg.primary_model.strip()
    return cfg.models[0].name.strip() if cfg.models else ""

def resolve_run_model(*, cfg: Mapping[str, Any] | None = None,
                      config_path: str | None = None,
                      require_configured: bool = True) -> str:
    name = _runtime_override(cfg) or _global_default_model(config_path)
    if not name and require_configured:
        raise NoChatModelConfiguredError("未配置任何聊天模型")
    return name
```

在临时目录新建 `config.yaml`，并把这个测试追加到 `tests/config/test_ch01_01_config.py`。测试从同一空目录导入刚创建的包，不依赖既有项目：

my-agent-flow/backend/tests/config/test_ch01_01_config.py
```python
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from myagentflow.config.app_config import AppConfig
from myagentflow.models.resolver import NoChatModelConfiguredError, resolve_run_model

class ResolverTest(unittest.TestCase):
    def test_priority_and_empty_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.yaml"
            config.write_text("primary_model: chat\nmodels:\n  - name: chat\n    model: vendor-id\n", encoding="utf-8")
            with patch.dict(os.environ, {"MYAGENTFLOW_CONFIG_PATH": str(config)}):
                self.assertEqual(AppConfig.resolve_config_path("explicit.yaml"), Path("explicit.yaml"))
                self.assertEqual(AppConfig.resolve_config_path(), config)
                self.assertEqual(resolve_run_model(cfg={"model": "runtime"}), "runtime")
                self.assertEqual(resolve_run_model(), "chat")
            with patch.dict(os.environ, {}, clear=True), patch("pathlib.Path.cwd", return_value=Path(tmp)):
                self.assertEqual(AppConfig.resolve_config_path(), Path(tmp) / "config.yaml")
            config.write_text("models:\n  - name: first\n    model: vendor-id\n", encoding="utf-8")
            with patch.dict(os.environ, {"MYAGENTFLOW_CONFIG_PATH": str(config)}):
                self.assertEqual(resolve_run_model(), "first")
            config.write_text("models: []\n", encoding="utf-8")
            with patch.dict(os.environ, {"MYAGENTFLOW_CONFIG_PATH": str(config)}, clear=False):
                os.environ.pop("MYAF_MODEL_NAME", None)
                with self.assertRaises(NoChatModelConfiguredError):
                    resolve_run_model()

if __name__ == "__main__":
    unittest.main()
```

从练习根目录运行：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/config/test_ch01_01_config.py -q
```

在临时练习根目录执行上面的命令。预期 `1 passed`；这条用例同时核对显式路径优先、环境变量路径、当前目录默认、运行时覆盖、全局 primary/首模型回退及无模型时报错。

### 2.4 失败点

- 本节空目录练习使用 `PyYAML` 读取配置，开始前执行 `uv add pyyaml`；未安装时应先安装依赖，不会静默降级。
- `vendor` 写了 `azure`/`anthropic`：工厂直接报「暂不支持（已实现 openai, stub）」，不猜参数。
- `stub` 条目的 `use` 写错（不是 `package:Class` 形式）：工厂报错，不静默回退。

## 3. 代码创建

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `config/app_config.py` | 根配置 + mtime 缓存 | `AppConfig`、`get_app_config`、`reload_app_config` |
| 2 | `config/model_config.py` | 单条模型配置 | `ModelConfig`、`resolve_model_max_output_tokens` |
| 3 | `config/models_yaml.py` | providers 嵌套摊平、vendor 推断 | `flatten_providers_dict`、`infer_vendor_from_connection` |
| 4 | `models/resolver.py` | 选「这一轮用哪个模型」 | `resolve_run_model`、`NoChatModelConfiguredError` |
| 5 | `models/factory.py` | 条目名 → 实例 | `create_chat_model` |
| 6 | `tests/config/test_ch01_01_config.py` | 配置行为 | 9 个用例 |

### 3.1 models 两种写法摊平

my-agent-flow/backend/packages/harness/myagentflow/config/models_yaml.py
```python
def flatten_providers_dict(providers: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for gateway, section in providers.items():
        for m in section.get("models") or []:
            entry = dict(m)
            entry.setdefault("base_url", section.get("base_url"))
            entry.setdefault("api_key", section.get("api_key"))
            out.append(entry)
    return out
```

网关级的 `base_url`/`api_key` 下发到每个模型条目：写一次网关配置，不用每条模型重复填。

### 3.2 工厂只做实例化

my-agent-flow/backend/packages/harness/myagentflow/models/factory.py
```python
if entry.vendor == "stub":
    # 离线开发/测试替身：不联网、不装第三方 SDK
    UseClass = _load_use_class(entry.use) if entry.use else None
    if UseClass is None:
        from myagentflow.models.providers.stub import StubChatModel as UseClass
    return UseClass(**kwargs)

if entry.vendor == "openai":
    model_kwargs = {
        "model": entry.model,
        "base_url": entry.base_url,
        "api_key": entry.api_key,
    }
    if entry.temperature is not None:
        model_kwargs["temperature"] = entry.temperature
    return ChatOpenAI(**model_kwargs)
```

`temperature=None` 时不传：显式传 `None` 会被部分 provider 拒绝。同理 `timeout`、`max_retries` 都只在配了才传。

stub 分支的 `use` 可省略，工厂内置 `StubChatModel`；替身 `invoke()` 取 `messages[-1].content`，不筛角色：末项是助手消息时，回显助手文本；空列表或末项没有 `content` 属性时，只返回前缀（默认 `echo: `）。若 `fixed_output` 不为 `None`，直接返回该值，包括空字符串。只有 00 的 `reply()` 会向前找最近的用户消息。`bind_tools()` 返回自身以打通工具链路。

### 3.3 上游对照

EvoFlow 的模型层还包含：多 vendor（openai/anthropic/google）、thinking 开关、按 agent 与任务类型选模型、`max_tokens` 归一。本章只复刻「openai + 离线 stub、两层次序 + 归一」的最小链，其余在 01.6 与第 09 篇展开。

## 4. 测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_env_model_becomes_primary` | 只配环境变量也能建模型，第一个即 primary |
| 边界 | `test_blank_base_url_is_none` | 空字符串归一成 `None` |
| 失败 | `test_no_model_raises` | 无模型抛 `NoChatModelConfiguredError` |
| 正常 | `test_yaml_config_defines_models` | YAML 的 log_level/primary_model/模型条目都被读到 |
| 接线 | `test_config_path_env_override` | 改环境变量后解析结果跟着变，没有旧缓存 |
| 正常 | `test_providers_layout_is_flattened` | providers 嵌套被摊平且顺序保持 |
| 正常 | `test_stub_vendor` | vendor=stub 工厂返回 StubChatModel，invoke 回显 `echo:` |
| 失败 | `test_stub_vendor_bad_use` | use 不是 `package:Class` 形式时明确报错，不静默回退 |
| 失败 | `test_unknown_vendor_raises` | 未实现 vendor 报错，错误信息列出已实现项（openai、stub） |

### 4.2 运行

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/config/test_ch01_01_config.py -q
```

历史测试结果（未由本轮复跑）：`9 passed`。

## 5. 完整化

1. **多 vendor**：anthropic/google/azure 各自一个分支，参数映射写成表，不写 if 堆。
2. **thinking 开关**：`thinking_enabled` 现在只占位；接 provider 的 reasoning 参数后再打开。
3. **按 agent/任务选模型**：`resolve_run_model(agent_code=...)` 已留参数，但还没有 agent 维度配置。
4. **真实 provider 行为测试**：现在只测配置与解析，不发 HTTP；补一个 mock transport 验证请求体字段。
5. **模型回退**：primary 不可用时按 `fallback_models` 顺序试，失败原因进审计。
6. **配置热更新事件**：reload 后发事件，前端能提示「模型已切换」，而不是静默换模型。

每项都要有独立测试；没有测试的扩展不算完成。

## 6. 边界与验收

### 本章不做什么

- 不发任何真实模型请求；「能建实例」不等于「能调通」。
- 不做多 vendor、thinking、按 agent 选模型。
- 不做配置校验 UI；配置错只能在启动/调用时暴露。
- `max_tokens` 归一函数存在，但本章不负责把它传进请求（在 01.6 接）。
- stub 替身不做并发、流式与真实错误语义，只保证 demo 与测试离线可跑。

### 验收

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/config/test_ch01_01_config.py -q
```

预期：`9 passed`。失败时先查：`MYAGENTFLOW_CONFIG_PATH` 是否指向旧文件、`primary_model` 是否写成了模型 ID 而不是条目名、`models` 是否被 `providers` 写法漏掉、stub 条目的 `use` 是否写成 `package:Class` 形式。

### 下一章依赖

01.2 要把消息与会话落库；它复用本章的「环境变量覆盖配置」思路，但库是另一套（`MYAF_DB_PATH`）。
