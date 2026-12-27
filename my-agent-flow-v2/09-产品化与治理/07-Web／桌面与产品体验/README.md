# 第 09.7 章　Web／桌面与产品体验

[章节目录](../README.md#章节) · [agent_learning · 客户端壳、路由和后端](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/01_deployment_architecture.md)

同一项“读取主题”操作可以是一次 Python 函数调用，也可以来自一段需要解析和回复的文本。本章分别实现两种入口，给同一个方法加调用计数，观察消息在哪一步被拒绝。设置页另走 HTTP 路由。

[本篇导航](../README.md)

## 0. 前置与目录结构

从 03 篇工程基线顺序做到 09.6，所有文件沿用同一份 `my-agent-flow/backend`。先通过上章的累计测试，确认本地阶段记录能按 run_id 回读。以下 RPC 检查用独立的业务调用计数；RPC 请求 id 和诊断 run_id 各有用途。读本章需要知道三件事：装饰器把函数存进方法表；`*args` 和 `**kwargs` 分别按位置和名字传参；JSON 文本解码后可能是列表、数字或空值。Python 的字典类型注解不会在调用时检查这些形状。

| backend 下的目录 | 本章操作 |
|---|---|
| `packages/harness/myagentflow/webui/` | 创建 `rpc.py`，先写方法表和本地入口，再追加文本入口。已有旧版时先替换全文。 |
| `app/gateway/routers/`、`app/gateway/` | 创建阶段练习的 `settings.py`，将两行路由变更应用到现有 `main.py`。 |
| `tests/` | 创建 `test_settings_view.py`，核对可见配置。 |
| `tests/chapters/` | 保存 `test_ch09_7_entry.py`、`test_rpc_dispatch_errors.py` 和 `test_rpc_boundary.py`。 |

完成后应能说明：绑定失败时业务方法执行零次；方法体或编码失败时方法可能已执行一次；合法通知可能产生业务结果，调用方仍收不到回执。

## 1. 功能与知识点

### 先追一条真实的桌面请求

下面路径按 2026-12-28 核对的 EvoFlow 提交 `400459d13` 固定。先看客户端如何区分请求和通知，再打开 Python 分派器看它实际读取哪些字段。

| EvoFlow 源文件与入口 | 对应的课程代码和可观察差异 |
|---|---|
| [evopanel/src/main.js · 注册 /chat 与 /settings](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/evopanel/src/main.js#L664) | 界面切换由前端路由负责。阶段工程的 `app/gateway/routers/settings.py` 提供只读设置页面和脱敏数据。 |
| [evopanel/src/lib/app-server-client.js · appServerRequest / appServerNotify](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/evopanel/src/lib/app-server-client.js#L148) | 桌面客户端先确保子服务可用，再调用同名宿主命令。练习直接把文本交给 `Rpc.call_json`，用返回的字符串或 `None` 观察差异。 |
| [evopanel/src-tauri/src/commands/app_server.rs · app_server_notify / app_server_request](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/evopanel/src-tauri/src/commands/app_server.rs#L596) | Rust 请求分配 ID 并登记等待者；通知只写方法和可选参数。写出的示例信封没有 `jsonrpc` 字段。仿写保留旧的 `Rpc.call` 用法，另给文本入口加明确的版本检查。 |
| [backend/packages/harness/evoflow/app_server/stdio_rpc.py · _dispatch_line](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/app_server/stdio_rpc.py#L592) | 上游读取一行后解码，解析失败与顶层非对象分别回复两种错误。仿写的 `webui/rpc.py` 接收一条完整字符串。 |
| [同文件 · StdioAppServer.handle_message](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/app_server/stdio_rpc.py#L85) | 上游按方法分支，只取对象参数，以 `get("id")` 处理无 ID 分支；`server/ping` 写回结果。练习使用登记表，明确区分无 ID 与显式空 ID。 |

沿真实请求可从宿主发出的 ID 追到 Python 写回的 ID。另一个 `zcode-rpc` 通道使用消息头和通道名分派，二者有各自的消息格式。[channelServer.ts · onPromise](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/evopanel/src/zcode-rpc/channelServer.ts#L100)

### 从旧行为确定校验顺序

旧的 `Rpc.call(None)` 和 `Rpc.call([])` 在取字段时抛出 `AttributeError`；方法字段为列表或对象时，查方法表又会抛出 `TypeError`。在仿写项目基线中只有测试导入这个类，HTTP 工厂没有注册 RPC 路由。这四个反例说明的是进程内教学入口缺少运行期检查。

| 调用方给什么 | 本地 `call` | 文本 `call_json` |
|---|---|---|
| 版本、参数 | 直接传字典；对象参数按名称绑定；省略和显式 `None` 均表示无参数 | `jsonrpc` 必须是字符串 `"2.0"`。省略参数表示无参数，对象按名、数组按位置绑定。显式标量或空值破坏请求形状 |
| 无 ID / ID 为 null | 都有字典响应，响应 ID 为 `None` | 有效无 ID 请求是通知，返回 Python `None`（零个响应文本）。显式 null 仍返回带 `"id":null` 的 JSON |
| 有效 ID | 两个入口都接受字符串、可编码整数、有限浮点数和空值。布尔值与容器无效，错误响应 ID 为 null | 可用 ID 随响应返回。实际使用推荐字符串或整数；小数按 Python 浮点精度处理 |
| 成功值 | 保留方法原本返回的 Python 对象 | 使用标准 JSON 编码器；响应含版本、ID 和 `result` 或 `error` 其中一个 |

规范第 4、5 节定义请求、通知和响应，第 6 节单独定义批量处理。此练习只处理单条消息；任何顶层数组整体拒绝，数组里的方法执行零次。规范保留 `rpc.` 前缀；教学入口额外拒绝空白方法名和超出 Python 可表示范围的数值。解析失败为 -32700；已解析但信封形状或版本不对为 -32600；有可用 ID 时保留，无可用 ID 时返回 null。[JSON-RPC 2.0 规范，核对于 2026-12-28](https://www.jsonrpc.org/specification)

对应阅读为 agent_learning 22.1「三种架构模式对比」中的单体和微服务两节。先在单进程中把输入、执行和响应分别验清楚，能把协议错误与进程启动、连接、超时的问题分开定位。[22.1 Agent 应用的部署架构](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/01_deployment_architecture.md)

设置页走独立的 HTML 和 JSON 路由，只展示允许的配置字段。09.4 的受保护工厂另有路由清单，已登录访问设置页仍应为 404。[接口权限与可观测评估](../../知识进阶/09-接口权限与可观测评估.md)

## 2. 最小实现 {#implementation}

### 2.1 先实现 Python 方法分派

在下面路径新建文件，已有旧版时整文件替换。先读 `_request_error`，再读 `call → _invoke`。顺序很重要：先拿到可安全返回的 ID，保证方法名可查表，再绑定参数，最后调用业务方法一次。签名绑定失败为 -32602；已经进入方法才抛出的异常为 -32603。后者的日志只保留方法名与异常类型。

`my-agent-flow/backend/packages/harness/myagentflow/webui/rpc.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/webui/rpc.py
"""一、文件说明
    对显式登记的同步方法提供本地命名参数调用和单请求 JSON 文本入口。

二、目录结构
    packages/harness/myagentflow/webui/
    ├── __init__.py
    └── rpc.py  ← 本文件：校验消息、绑定参数、执行并返回结果

三、关键方法
    Rpc.method 登记处理器；Rpc.call 返回 Python 字典。
    Rpc.call_json 解析一条消息并编码响应；合法通知返回 None。
"""
from __future__ import annotations

import inspect
import json
import logging
import math
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)


def _error(rid, code: int, message: str) -> dict:
    """两个入口共享错误字段，文本入口在编码时加版本。"""
    return {"id": rid, "error": {"code": code, "message": message}}


def _request_error(req: object, *, wire: bool = False) -> dict | None:
    """先确定能否安全带回 ID，再检查方法以及文本信封的附加字段。"""
    if not isinstance(req, dict):
        return _error(None, -32600, "请求必须是对象")
    rid = req.get("id")
    # bool 是 Python 的 int 子类，在 JSON 中却是独立类型。
    if rid is not None and type(rid) not in (str, int, float):
        return _error(None, -32600, "请求 id 无效")
    if type(rid) in (int, float):
        try:
            json.dumps(rid, allow_nan=False)
        except ValueError:
            return _error(None, -32600, "请求 id 无法编码")

    name = req.get("method")
    if type(name) is not str or not name.strip():
        return _error(rid, -32600, "方法名必须是非空字符串")
    if wire:
        if req.get("jsonrpc") != "2.0" or name.startswith("rpc."):
            return _error(rid, -32600, "版本无效或方法名保留")
        if "params" in req and not isinstance(req["params"], (dict, list)):
            return _error(rid, -32600, "params 必须是对象或数组")
    return None


def _finite_float(token: str) -> float:
    """拒绝非 JSON 常量，以及超出本入口浮点表示范围的数值。"""
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("数值必须有限")
    return value


class Rpc:
    """在一个实例中保存本地方法表，两种消息入口共享查找和调用过程。"""

    def __init__(self) -> None:
        """创建空的方法表。"""
        self._methods: dict[str, Callable[..., Any]] = {}

    def method(self, name: str):
        """返回按名称登记处理器的装饰器。"""
        def deco(fn: Callable[..., Any]):
            """保留原处理器，使注册后仍能直接调用。"""
            self._methods[name] = fn
            return fn
        return deco

    def call(self, req: Any) -> dict:
        """接收 Python 对象；无 ID 也有响应，省略或显式 None 均按无参数处理。"""
        error = _request_error(req)
        if error is not None:
            return error
        rid = req.get("id")
        params = req.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict) or not all(isinstance(key, str) for key in params):
            return _error(rid, -32602, "参数必须是对象")
        return self._invoke(rid, req["method"], params, require_signature=False)

    def _invoke(self, rid, name: str, params: dict | list, *, require_signature: bool) -> dict:
        """先查表和绑定，只有成功后才调用；旧本地接口仍允许无法内省的处理器。"""
        fn = self._methods.get(name)
        if fn is None:
            return _error(rid, -32601, f"方法不存在：{name}")
        args = params if isinstance(params, list) else []
        kwargs = params if isinstance(params, dict) else {}
        try:
            signature = inspect.signature(fn)
        except (ValueError, TypeError):
            if require_signature:
                return _error(rid, -32603, "方法签名不可用")
        else:
            try:
                signature.bind(*args, **kwargs)
            except TypeError:
                return _error(rid, -32602, "参数与方法签名不匹配")
        try:
            return {"id": rid, "result": fn(*args, **kwargs)}
        except Exception as exc:
            logger.warning("RPC method %s failed: %s", name, type(exc).__name__)
            return _error(rid, -32603, "方法执行失败")
```

在 `my-agent-flow/backend` 运行以下检查。零输出且退出码为 0，表示旧反例已能稳定返回错误。

```bash
uv run python -c 'from myagentflow.webui.rpc import Rpc; r = Rpc(); assert all(r.call(v)["error"]["code"] == -32600 for v in (None, [], {"method": []}, {"method": {}}))'
```

### 2.2 追加单请求 JSON 文本入口

追加到同一文件的 `Rpc` 类末尾，保留四个空格的缩进。先解析和验信封，再分派。只有信封成立时，缺少 ID 才代表通知。通知遇到未知方法、参数绑定失败或方法内部故障都没有响应；无 ID 的坏信封仍会产生错误响应。业务方法返回以后才编码；编码失败换成固定错误，重调方法可能重复写入。

`my-agent-flow/backend/packages/harness/myagentflow/webui/rpc.py`

```python

    def call_json(self, text: str) -> str | None:
        """接收一份 JSON 文本；信封正确且缺少 ID 时执行分派并静默。"""
        try:
            if not isinstance(text, str):
                raise TypeError("入口需要文本")
            req = json.loads(text, parse_float=_finite_float, parse_constant=_finite_float)
        except (ValueError, TypeError, RecursionError):
            response = _error(None, -32700, "无法解析 JSON 文本")
        else:
            response = _request_error(req, wire=True)
            if response is None:
                response = self._invoke(req.get("id"), req["method"], req.get("params", {}),
                                        require_signature=True)
                # 字段缺席才表示通知；显式 null 仍需要带回 id 的响应。
                if "id" not in req:
                    return None

        try:
            return json.dumps({"jsonrpc": "2.0", **response}, allow_nan=False)
        except (TypeError, ValueError, OverflowError, RecursionError) as exc:
            # 执行可能已有副作用，编码失败只替换响应，绝不重调处理器。
            logger.warning("RPC response encoding failed: %s", type(exc).__name__)
            fallback = _error(response["id"], -32603, "结果无法编码")
            return json.dumps({"jsonrpc": "2.0", **fallback}, allow_nan=False)
```

位置数组直接展开成 `*args`，命名对象展开成 `**kwargs`，二者使用同一套签名规则。对于没有可内省签名的可调用对象，旧的本地入口仍可执行；文本入口在业务调用前返回 -32603，便于接入方修正处理器。通知收到这一情况时保持静默。

### 2.3 装配课程设置页

通过 /api/settings 查看当前生效的脱敏字段，通过 /api/settings/view 打开同一数据的只读页面。RPC 断言仍由 §3 执行。

`my-agent-flow/backend/app/gateway/routers/settings.py`

```python
"""一、文件说明
    只返回允许展示的设置，模型凭证仅以是否配置表示。
二、目录结构
    app/gateway/routers/settings.py  ← 本文件；main.py 注册路由。
三、关键方法
    settings 生成脱敏数据；view 提供读取同一数据的 HTML。
"""
from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from myagentflow.config.app_config import get_app_config

router = APIRouter()


@router.get("/settings")
def settings():
    """从当前配置提取模型名称、供应商、凭证状态与历史窗口。"""
    cfg = get_app_config()
    return {"models": [{"name": entry.name, "provider": entry.provider,
                        "credential_configured": bool(entry.api_key)} for entry in cfg.models],
            "history_limit": cfg.chat.history_limit}


@router.get("/settings/view", response_class=HTMLResponse)
def view():
    """返回只读页面，由浏览器读取同目录下的设置数据。"""
    return """<!doctype html><html lang="zh"><meta charset="utf-8">
    <title>运行设置</title><h1>运行设置</h1><pre id="settings"></pre>
    <script>fetch('./../settings').then(r => r.json()).then(data => {
      document.getElementById('settings').textContent = JSON.stringify(data, null, 2);
    })</script></html>"""
```

在已有应用工厂的对应行之后各追加一行，沿用第五篇注册的 FastAPI lifespan。

`my-agent-flow/backend/app/gateway/main.py`

```diff
--- a/app/gateway/main.py
+++ b/app/gateway/main.py
@@ -10,6 +10,7 @@
 from app.gateway.routers.compat import router as compat_router
 from app.gateway.routers.cua import router as cua_router
 from app.gateway.routers.sessions import router as sessions_router
+from app.gateway.routers.settings import router as settings_router
 from app.gateway.routers.shares import router as shares_router


@@ -43,6 +44,7 @@
     app.include_router(approvals_router, prefix="/api")
     app.include_router(compat_router)
     app.include_router(channels_router, prefix="/api")
+    app.include_router(settings_router, prefix="/api")
     app.include_router(chat_router, prefix="/api")
     app.include_router(sessions_router, prefix="/api")
     app.include_router(shares_router, prefix="/api")
```

`my-agent-flow/backend/tests/test_settings_view.py`

```python
"""一、文件说明
    09.7 用本地 HTTP 工厂读取设置页与脱敏数据。
二、覆盖
    test_view_and_settings_hide_credentials 验证页面、数据及凭证可见性。
三、运行
    uv run pytest tests/test_settings_view.py -q
"""
from fastapi.testclient import TestClient
from myagentflow.config.app_config import (
    AppConfig,
    ModelEntry,
    reset_app_config,
    set_app_config,
)

from app.gateway.main import create_app


def test_view_and_settings_hide_credentials():
    """同一配置经 HTML 和数据路由访问时均不暴露示例凭证。"""
    set_app_config(AppConfig(models=[ModelEntry(api_key="example-secret")]))
    try:
        with TestClient(create_app()) as c:
            html = c.get("/api/settings/view")
            data = c.get("/api/settings")
        assert html.status_code == data.status_code == 200
        assert "textContent" in html.text
        assert "example-secret" not in data.text
        assert data.json()["models"][0]["credential_configured"] is True
    finally:
        reset_app_config()
```

### 2.4 保存本地入口的兼容断言

把下面的断言保存在测试目录，后续章节运行累计测试时也会复验本章入口。§3 保留可直接执行的交互示范。

`my-agent-flow/backend/tests/chapters/test_ch09_7_entry.py`

```python
"""一、文件说明
    09.7 验证原有 Python 字典调用的响应约定。
二、覆盖
    test_chapter_entry_point 检查成功、未知方法及必填参数缺失。
三、运行
    uv run pytest tests/chapters/test_ch09_7_entry.py -q
"""
def test_chapter_entry_point():
    """合法字典调用保留 ID，两个失败分支沿用原错误码。"""
    from myagentflow.webui.rpc import Rpc

    rpc = Rpc()

    @rpc.method("read_setting")
    def read_setting(key):
        """返回已绑定的设置名。"""
        return {"key": key}

    assert rpc.call({"id": 1, "method": "read_setting", "params": {"key": "theme"}}) == {
        "id": 1, "result": {"key": "theme"},
    }
    assert rpc.call({"id": 2, "method": "unknown"})["error"]["code"] == -32601
    assert rpc.call({"id": 3, "method": "read_setting"})["error"]["code"] == -32602
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 本节命令：3. 内嵌测试。
uv run python - <<'PYTHON'
from myagentflow.webui.rpc import Rpc

rpc = Rpc()

@rpc.method("read_setting")
def read_setting(key):
    return {"key": key}

assert rpc.call({"id": 1, "method": "read_setting", "params": {"key": "theme"}}) == {
    "id": 1, "result": {"key": "theme"},
}
assert rpc.call({"id": 2, "method": "unknown"})["error"]["code"] == -32601
assert rpc.call({"id": 3, "method": "read_setting"})["error"]["code"] == -32602
PYTHON
```

这里验证本地 RPC 的成功响应、未知方法和缺少必填参数。

### 用一次参数绑定失败和一次方法体错误，核对实际调用次数和返回码

创建独立回归测试。

`my-agent-flow/backend/tests/chapters/test_rpc_dispatch_errors.py`

```python
"""一、文件说明
    区分 RPC 参数绑定与已进入方法后的业务异常。
二、覆盖
    test_binding_and_handler_type_errors  检查错误码、请求 ID 和实际调用次数。
    test_internal_error_redacts_handler_data  内部错误对调用方和日志的可见性。
三、运行
    uv run pytest tests/chapters/test_rpc_dispatch_errors.py -q
"""
from myagentflow.webui.rpc import Rpc


def test_binding_and_handler_type_errors():
    """无效参数不得调用方法，方法内部的 TypeError 属于服务端故障。"""
    calls = []
    rpc = Rpc()

    @rpc.method("lookup")
    def lookup(key):
        """记录已成功绑定的值，模拟方法执行中失败。"""
        calls.append(key)
        raise TypeError("internal fault")

    missing = rpc.call({"id": 1, "method": "lookup"})
    assert (missing["id"], missing["error"]["code"], calls) == (1, -32602, [])
    internal = rpc.call({"id": 2, "method": "lookup", "params": {"key": "theme"}})
    assert (internal["id"], internal["error"]["code"], calls) == (2, -32603, ["theme"])


def test_internal_error_redacts_handler_data(caplog):
    """处理器异常内容可能含请求数据，响应与日志均只给定位所需信息。"""
    rpc = Rpc()

    @rpc.method("lookup")
    def lookup():
        """抛出包含示例私有内容的内部错误。"""
        raise RuntimeError("private sample")

    response = rpc.call({"id": 3, "method": "lookup"})
    assert response["id"] == 3 and response["error"]["code"] == -32603
    assert "private sample" not in str(response) and "private sample" not in caplog.text
    assert "lookup" in caplog.text and "RuntimeError" in caplog.text
```

在 `my-agent-flow/backend` 运行。

```bash
uv run pytest tests/chapters/test_rpc_dispatch_errors.py -q
```

### 核实无效输入是否真的在调用业务方法之前停止

创建下面的测试文件。夹具登记一个带默认参数的方法；观察错误码的同时也观察 `calls`。数组与对象分别覆盖位置和名称，大小写错误和多余参数都必须在调用前被拒绝。把正确消息的 `"id":null` 删除，运行通知用例，观察响应从 JSON 文本变为 `None`。

`my-agent-flow/backend/tests/chapters/test_rpc_boundary.py`

```python
# my-agent-flow/backend/tests/chapters/test_rpc_boundary.py
"""一、文件说明
    09.7 从 Python 对象和 JSON 文本两个入口检查响应及业务调用次数。
二、覆盖
    test_local_invalid 请求字段出错时零调用，错误可编码。
    test_local_compatibility 保留命名参数、空参数以及原生对象的调用约定。
    test_wire_invalid 无法解析或无法构成单请求时直接拒绝。
    test_wire_dispatch 缺参、错名或未知方法在执行前结束。
    test_wire_arguments 两种参数形状与显式空 ID 都可往返。
    test_parameter_kinds 区分位置专用与关键字专用参数。
    test_notifications 通知成功、绑定失败、未知方法及内部故障的静默行为。
    test_response_failure 已执行的方法或结果编码出错时保留 ID、隐藏私有内容。
三、运行
    uv run pytest tests/chapters/test_rpc_boundary.py -q
"""
import json

import pytest
from myagentflow.webui.rpc import Rpc


@pytest.fixture
def recorder():
    """登记一个带默认参数的方法，并允许测试读取实际执行记录。"""
    rpc, calls = Rpc(), []

    @rpc.method("read")
    def read(key="theme"):
        """记录已经绑定的参数，返回本次读取的值。"""
        calls.append(key)
        return key

    return rpc, calls


@pytest.mark.parametrize(("request_value", "rid", "code"), [
    (None, None, -32600), ([], None, -32600), (42, None, -32600),
    ({}, None, -32600), ({"id": 1, "method": []}, 1, -32600),
    ({"id": 2, "method": {}}, 2, -32600), ({"method": "  "}, None, -32600),
    ({"method": "", "id": "r"}, "r", -32600),
    *[({"method": "read", "id": invalid}, None, -32600)
      for invalid in (False, [], {}, float("inf"), float("nan"), object())],
    *[({"method": "read", "id": 0, "params": invalid}, 0, -32602)
      for invalid in ([], 1, "key", False, {3: "bad"}, {"Key": 1})],
])
def test_local_invalid(recorder, request_value, rid, code):
    """原样调用本地入口，严格 JSON 往返后仍可读错误且无业务调用。"""
    rpc, calls = recorder
    result = rpc.call(request_value)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert (set(result), result["id"], result["error"]["code"], calls) == (
        {"id", "error"}, rid, code, [],
    )


def test_local_compatibility(recorder):
    """保留本地无 ID 响应、空参数及不透明可调用对象的有效用法。"""
    rpc, calls = recorder
    for params in ({}, None):
        assert rpc.call({"method": "read", "params": params}) == {"id": None, "result": "theme"}
    assert rpc.call({"id": 1.25, "method": "read", "params": {"key": "mode"}}) == {
        "id": 1.25, "result": "mode",
    }
    assert calls == ["theme", "theme", "mode"]
    # dict 没有可内省的签名，旧的命名参数调用仍应成功。
    rpc.method("mapping")(dict)
    assert rpc.call({"method": "mapping", "params": {"key": "value"}})["result"] == {"key": "value"}


@pytest.mark.parametrize(("text", "rid", "code"), [
    ("{", None, -32700), ('{}{}', None, -32700), (b"{}", None, -32700),
    ('{"jsonrpc":"2.0","method":"read","params":[NaN]}', None, -32700),
    ('{"jsonrpc":"2.0","method":"read","params":[1e999]}', None, -32700),
    ("[]", None, -32600), ('[{"jsonrpc":"2.0","method":"read","id":1}]', None, -32600),
    ("null", None, -32600), ('{"method":"read","id":9}', 9, -32600),
    ('{"jsonrpc":2,"method":"read"}', None, -32600),
    ('{"jsonrpc":"2.0","method":" "}', None, -32600),
    ('{"jsonrpc":"2.0","method":[]}', None, -32600),
    ('{"jsonrpc":"2.0","method":"rpc.read","id":0}', 0, -32600),
    ('{"jsonrpc":"2.0","method":"read","id":true}', None, -32600),
    ('{"jsonrpc":"2.0","method":"read","id":{}}', None, -32600),
    ('{"jsonrpc":"2.0","method":"read","params":null}', None, -32600),
    ('{"jsonrpc":"2.0","method":"read","params":"theme","id":"x"}', "x", -32600),
])
def test_wire_invalid(recorder, text, rid, code):
    """坏信封即使没有 ID 也要收到一个错误，整批拒绝时不处理成员。"""
    rpc, calls = recorder
    result = json.loads(rpc.call_json(text))
    assert set(result) == {"jsonrpc", "id", "error"}
    assert (result["jsonrpc"], result["id"], result["error"]["code"], calls) == ("2.0", rid, code, [])


@pytest.mark.parametrize(("name", "params", "code"), [
    ("other", {}, -32601), ("read", {"Key": "x"}, -32602), ("read", [1, 2], -32602),
    ("opaque", [], -32603),
])
def test_wire_dispatch(recorder, name, params, code):
    """合法信封内的未知方法、绑定不匹配和无法预绑定的处理器分别报错。"""
    rpc, calls = recorder
    @rpc.method("opaque")
    def opaque():
        """记录意外调用，模拟无可用签名的扩展方法。"""
        calls.append("opaque")

    opaque.__signature__ = "unavailable"
    text = json.dumps({"jsonrpc": "2.0", "id": "req", "method": name, "params": params})
    result = json.loads(rpc.call_json(text))
    assert (result["id"], result["error"]["code"], calls) == ("req", code, [])


@pytest.mark.parametrize(("params", "rid", "expected"), [
    (["dark"], None, "dark"), ({"key": "dark"}, "主题", "dark"), ([], 0, "theme"),
    ({}, 1.25, "theme"),
])
def test_wire_arguments(recorder, params, rid, expected):
    """位置和命名绑定得到同样业务语义，显式 null ID 依然收到响应。"""
    rpc, calls = recorder
    text = json.dumps({"jsonrpc": "2.0", "method": "read", "params": params, "id": rid})
    assert json.loads(rpc.call_json(text)) == {"jsonrpc": "2.0", "id": rid, "result": expected}
    assert calls == [expected]


def test_parameter_kinds(recorder):
    """位置专用只能经数组传入，关键字专用只能经同名对象字段传入。"""
    rpc, calls = recorder

    @rpc.method("position")
    def position(value, /):
        """仅接受一个位置参数并留下记录。"""
        calls.append(value)

    @rpc.method("named")
    def named(*, value):
        """仅接受名为 value 的关键字参数并留下记录。"""
        calls.append(value)

    def send(name, params):
        """从文本边界调用指定方法并读取响应。"""
        return json.loads(rpc.call_json(json.dumps(
            {"jsonrpc": "2.0", "id": 0, "method": name, "params": params}
        )))

    for name, ok, bad in [("position", [1], {"value": 1}), ("named", {"value": 2}, [2])]:
        assert send(name, bad)["error"]["code"] == -32602
        assert send(name, ok)["result"] is None
    assert calls == [1, 2]


def test_notifications(recorder, caplog):
    """合法无 ID 消息不返回任何文本，成功和方法内部失败都只执行一次。"""
    rpc, calls = recorder

    @rpc.method("fail")
    def fail():
        """记下已进入方法，再抛出带私有信息的异常。"""
        calls.append("entered")
        raise TypeError("private sample")

    for name, params in [("read", ["dark"]), ("read", {"extra": 1}), ("other", []), ("fail", [])]:
        text = json.dumps({"jsonrpc": "2.0", "method": name, "params": params})
        assert rpc.call_json(text) is None
    assert calls == ["dark", "entered"]
    assert "TypeError" in caplog.text and "private sample" not in caplog.text


@pytest.mark.parametrize("failure", ["handler", "set", "cycle", "nan"])
def test_response_failure(recorder, failure, caplog):
    """方法已执行时保留一次副作用，异常或编码失败均返回可解析的固定错误。"""
    rpc, calls = recorder

    @rpc.method("compute")
    def compute():
        """模拟执行后抛错、非 JSON 类型、循环容器和非有限数。"""
        calls.append(1)
        if failure == "handler":
            raise TypeError("private sample")
        if failure == "cycle":
            cycle = []
            cycle.append(cycle)
            return cycle
        if failure == "nan":
            return float("nan")
        return {"private sample"}

    response = rpc.call_json('{"jsonrpc":"2.0","method":"compute","id":12}')
    result = json.loads(response)
    assert set(result) == {"id", "jsonrpc", "error"}
    assert (result["id"], result["error"]["code"], calls) == (12, -32603, [1])
    assert "private sample" not in response + caplog.text
```

## 4. 验收与排错

在 `my-agent-flow/backend` 运行本章全部测试。

```bash
uv run pytest tests/test_settings_view.py tests/chapters/test_ch09_7_entry.py tests/chapters/test_rpc_dispatch_errors.py tests/chapters/test_rpc_boundary.py -q
```

| 实测现象 | 定位位置与预期 |
|---|---|
| 给无 ID 的正常消息收到文本 `"null"` | 查看 `call_json` 中检查 ID 成员的位置。通知应返回 Python `None`，不编码响应。 |
| 错写参数名，计数增加了 | 检查签名绑定是否在业务调用之前；代码应为 -32602，计数应为 0。 |
| 处理器内部抛 TypeError，或返回集合、循环容器、NaN | 应收到 -32603，计数为 1。错误内不得出现方法的私有数据，编码故障不重试。 |
| 批量消息中的方法被执行 | 在任何方法查找前检查顶层对象；本章将整个数组判为无效请求。 |

## 5. 完整化与边界

这两条 Python 入口与设置页分别验收。课程设置页通过本地 FastAPI 工厂提供 HTML 和脱敏 JSON；RPC 文本入口在进程内调用。完整 JSON-RPC 批处理、HTTP／stdio 传输、鉴权、桌面打包和语音 sidecar 均留给有真实接线的后续验证。方法声明和参数绑定只检查调用形状；字段的业务含义仍由各方法负责。
