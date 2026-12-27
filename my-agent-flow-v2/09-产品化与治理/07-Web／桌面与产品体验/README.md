# 第 09.7 章　Web／桌面与产品体验

[章节目录](../README.md#章节) · [agent_learning · 客户端壳、路由和后端](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/01_deployment_architecture.md)

**知识点**　桌面壳、Web 路由和 Gateway 入口分工不同。追展示和执行时，要把客户端动作对应到后端请求和事件更新。

**动手观察**　找正文中 EvoPanel 聊天页入口，追到一次启动或恢复请求，并标出界面是从哪个运行状态或事件更新。

[本篇导航](../README.md)

下面的设置路由挂载在本地工厂。09.4 的受保护工厂保留独立路由清单；验证它时，已登录用户访问设置页也应收到 404。

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线与已完成的前序章节，在 `my-agent-flow/backend` 同一工程中按本页目录树新建/修改文件。01–02 的 `AgentFlowBot` 代码不是本工程依赖；尚未学习的后续章节不作前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/webui/` 中的 `rpc.py`。
- `app/gateway/routers/` 中的 `settings.py`。
- `app/gateway/` 中的 `main.py`。
- `tests/` 中的 `test_settings_view.py`。
- `tests/chapters/` 中的 `test_ch09_7_entry.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

从 Web 界面追到后端接口，再解释桌面端多出的能力边界。

- 界面状态由前端维护，RPC 约束调用参数和返回。
- Tauri capability 限制窗口可调用的宿主能力，平台打包和语音 sidecar 属于发行边界。

### 原理与调用逻辑：客户端配置不应携带服务端秘密

Rpc封装调用，settings与view构造可展示配置。可见字段采用白名单，后端令牌不因面板需要展示“已配置”就传到浏览器。展示状态与真实连接状态应分开。

**带着问题实现：** 检查页面返回、错误提示和日志均不含秘密；显示连接成功还需要实际调用证据。客户端壳、语音输入和桌面权限需各自环境验证。

跨章节原理见[《接口权限与可观测评估》](../../知识进阶/09-接口权限与可观测评估.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

从 EvoPanel main.js 和 router.js 定位页面入口，经 zcode-rpc 看调用，再从 Tauri lib.rs 和 capabilities/default.json 找宿主命令与权限声明。

### 2.1 本章实现步骤

在 `my-agent-flow/backend/packages/harness/myagentflow/webui/rpc.py` 创建或修改 `call`，按紧接着的代码块完成实现；运行本章“4. 测试”中的离线断言，确认注册的方法能按请求 id 返回结果，未知方法返回错误码而不是成功。

先核对命名参数是否符合已注册方法的签名，再实际调用一次。绑定失败返回 -32602；方法体内部抛出 TypeError 也属于执行故障，返回 -32603。两种响应都保留请求 id。内部异常消息可能带业务数据；响应使用固定文案，日志只记录方法名与异常类型。无法内省签名的可调用对象仍可执行，执行阶段的错误按内部故障报告。

my-agent-flow/backend/packages/harness/myagentflow/webui/rpc.py

```python
"""一、文件说明
    UI 通过方法表提交命名参数，响应沿用请求 id。

二、目录结构
    packages/harness/myagentflow/webui/
    └── rpc.py  ← 本文件

三、关键方法
    Rpc.method 登记处理器；Rpc.call 区分查找、绑定及执行错误。
"""
from __future__ import annotations

import inspect
import logging
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)


class Rpc:
    """极简 RPC：按方法名注册并分发。"""
    def __init__(self) -> None:
        """只登记当前实例显式注册的方法。"""
        self._methods: dict[str, Callable[..., Any]] = {}

    def method(self, name: str):
        """返回按名称登记处理器的装饰器。"""
        def deco(fn: Callable[..., Any]):
            """保留原处理器，使注册后仍能直接调用。"""
            self._methods[name] = fn
            return fn
        return deco

    def call(self, req: dict[str, Any]) -> dict[str, Any]:
        """先检查方法名与参数，再调用；所有响应携带原请求 id。"""
        rid = req.get("id")
        name = req.get("method", "")
        fn = self._methods.get(name)
        if fn is None:
            return {"id": rid, "error": {"code": -32601, "message": f"方法不存在：{name}"}}
        params = req.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return {"id": rid, "error": {"code": -32602, "message": "参数必须是对象"}}
        try:
            signature = inspect.signature(fn)
        except (ValueError, TypeError):
            signature = None  # 部分原生可调用对象没有可读签名。
        if signature is not None:
            try:
                signature.bind(**params)
            except TypeError as exc:
                return {"id": rid, "error": {"code": -32602, "message": str(exc)}}
        try:
            return {"id": rid, "result": fn(**params)}
        except Exception as exc:
            logger.warning("RPC method %s failed: %s", name, type(exc).__name__)
            return {"id": rid, "error": {"code": -32603, "message": "方法执行失败"}}
```

读仿写的静态页面、settings 路由和 Rpc，取一项设置跟踪保存在何处。沿原仓看聊天、设置、任务、知识、资源管理和桌面权限入口。

仿写代码对照见 [`g:main.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/main.py)、[`my-agent-flow/backend/app/webui/static/index.html`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/webui/static/index.html)、[`h:webui/rpc.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/webui/rpc.py)、[`g:routers/settings.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/settings.py)。

### 按顺序保存本章文件

通过 /api/settings 查看当前生效的脱敏字段，通过 /api/settings/view 打开同一数据的只读页面。RPC 断言仍由 §3 执行。

`my-agent-flow/backend/app/gateway/routers/settings.py`

```python
"""返回供学习面板显示的配置字段，模型凭证仅以是否已配置表示。"""
from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from myagentflow.config.app_config import get_app_config

router = APIRouter()


@router.get("/settings")
def settings():
    cfg = get_app_config()
    return {"models": [{"name": entry.name, "provider": entry.provider,
                        "credential_configured": bool(entry.api_key)} for entry in cfg.models],
            "history_limit": cfg.chat.history_limit}


@router.get("/settings/view", response_class=HTMLResponse)
def view():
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
from fastapi.testclient import TestClient
from myagentflow.config.app_config import (
    AppConfig,
    ModelEntry,
    reset_app_config,
    set_app_config,
)

from app.gateway.main import create_app


def test_view_and_settings_hide_credentials():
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

### 按顺序保存本章文件

把下面的断言保存在测试目录，后续章节运行累计测试时也会复验本章入口。§3 保留可直接执行的交互示范。

`my-agent-flow/backend/tests/chapters/test_ch09_7_entry.py`

```python
def test_chapter_entry_point():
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

这里验证 RPC 结果、未知方法和缺参数。Web 与桌面的入口验收另检查设置刷新、权限拒绝、语音和打包启动。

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

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/test_settings_view.py tests/chapters/test_ch09_7_entry.py tests/chapters/test_rpc_dispatch_errors.py -q
```

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

## 5. 完整化与边界

本章把设置路由挂到主应用。浏览器可以通过 /api/settings/view 读取 HTML，/api/settings 返回同一配置的脱敏 JSON。离线测试覆盖这两个入口；Tauri、语音 sidecar 与桌面发行需单独验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
