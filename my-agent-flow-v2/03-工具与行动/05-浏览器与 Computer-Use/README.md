# 第 03.5 章　浏览器与 Computer-Use

[章节目录](../README.md#章节) · [agent_learning · 观察、动作、再观察](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_25_multimodal/05_computer_use_agent.md)

**知识点**　浏览器元素引用和桌面观察来自不同执行环境。动作回执用于确认页面或应用状态是否真的改变。

**动手观察**　在章内替身用例记录观察、动作、结果的顺序，解释为何一次回执只证明当前那个动作完成。

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线的工程环境；本章创建CUA会话与路由，并复用03.3桥接令牌校验。

**本章结束后你能**：建会话 → click 后驱动收到 `(10,20)`、返回 `frame-1`；第 3 步超 2 步上限被拒；无 token 时建会话 401。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/cua/` 中的 `session.py`。
- `app/gateway/routers/` 中的 `cua.py`。
- `app/gateway/` 中的 `main.py`。
- `tests/chapters/` 中的 `test_ch03_05_cua.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

### 功能

Computer-Use 的核心是「感知 → 行动 → 再感知」的循环，本章先做协议与会话，不做真实桌面：

1. **会话**：`CuaRegistry.create(driver, thread_id, max_steps)` → `session_id`。
2. **动作协议**：`screenshot` / `click(x,y)` / `type(text)` / `key(name)`，非法动作不消耗步数。
3. **观察结果**：每个动作后调 `driver.capture()`，返回 `frame` + `step` + `remaining`。
4. **上限**：`max_steps` 到顶拒绝，防止模型无限点。
5. **鉴权**：所有 `/api/cua/*` 要求 `x-bridge-token`，`MYAF_BRIDGE_TOKEN` 未配则一律 401。

当前驱动只有 `NullDriver`（记录动作、返回 `null-frame:N`）：协议能跑通，真实截图/点击没有。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 驱动与协议分离 | `CuaDriver` Protocol，会话层不 import 平台库 | 换平台只换 driver |
| 动作先校验后执行 | 非法 click 抛错且 `steps` 不变 | `test_invalid_action_does_not_consume_step` |
| 动作必须留日志 | `session.log` 逐条记 `type/step/frame` | `act()` 内 append |
| 步数上限是硬约束 | `steps >= max_steps` 抛 `CuaError` | `test_step_limit_and_close` |
| 高危接口必须鉴权 | `verify_bridge_token` 前置 | 无 token 401 |
| 没配 token 不等于开放 | `expected` 为空直接 False | API 测试第一步 |

**最小验收**：建会话 → click 后驱动收到 `(10,20)`、返回 `frame-1`；第 3 步超 2 步上限被拒；无 token 时建会话 401。

### 原理与调用逻辑：观察信息为什么会过期

CUA会话将驱动、步数和动作关联起来。一次观察生成的坐标或元素引用依赖当时页面；导航、弹窗和布局变化后需要重新观察。动作响应是传输成功还是业务完成，应在接口契约中区分。

**带着问题实现：** 按创建会话→动作→新观察核对frame变化，再测步数耗尽和无授权。替身驱动证明协议转发与预算，没有证明真实浏览器、桌面权限或登录状态已经可用。

跨章节原理见[《工具契约与异步执行》](../../知识进阶/03-工具契约与异步执行.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[POST /api/cua/sessions] --> B{token 有效?}
    B -- 否 --> C[401]
    B -- 是 --> D[CuaRegistry.create]
    D --> E[session_id]
    E --> F[POST /sessions/id/act]
    F --> G[校验 type/x/y/text/key]
    G -- 非法 --> H[CuaError 400]
    G -- 合法 --> I[driver 动作]
    I --> J[driver.capture]
    J --> K[log + 返回 frame/step/remaining]
```

### 2.1 会话层

阶段基线已声明 FastAPI 和 HTTPX。在 `my-agent-flow/backend` 检查环境，再创建完整的动作协议与会话表。先校验动作，再执行并计步，因此非法坐标不会消耗步数。

```bash
uv run python -c "import fastapi, httpx"
```

my-agent-flow/backend/packages/harness/myagentflow/cua/session.py
```python
"""一、文件说明
    Computer-Use 的会话层：动作协议、步数上限、动作日志。
    为什么把驱动抽出来：截图/点击依赖具体平台（macOS、Windows、浏览器），
    会话层只负责“动作合法性 + 状态”，换平台只换驱动，不动协议。

二、目录结构
    packages/harness/myagentflow/cua/
    ├── __init__.py
    └── session.py  ← 本文件

三、关键方法
    CuaDriver  驱动协议：capture/click/type_text/press_key
    CuaSession.act()  校验动作 → 计数 → 调驱动 → 返回观察结果
    CuaRegistry       会话注册：create/get/close，按 thread 绑定
"""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

ACTION_TYPES = {"screenshot", "click", "type", "key"}   # 白名单：不在集合里的动作一律拒绝


class CuaDriver(Protocol):
    """平台驱动契约；实现方只关心“怎么做”，不关心协议。"""

    name: str

    def capture(self) -> str: ...          # 截一张图，返回帧标识（base64/路径/占位符都可以）

    def click(self, x: int, y: int) -> None: ...

    def type_text(self, text: str) -> None: ...

    def press_key(self, key: str) -> None: ...


class CuaError(RuntimeError):
    """动作非法、步数超限、会话不存在，都走同一个错误类型。"""


@dataclass
class CuaSession:
    """一次 Computer-Use 会话：驱动 + 步数 + 动作日志。"""

    session_id: str
    thread_id: str                          # 归属会话，用于多用户隔离
    driver: CuaDriver
    max_steps: int = 20                     # 步数上限：防止模型无限点击
    steps: int = 0
    closed: bool = False
    log: list[dict[str, Any]] = field(default_factory=list)   # 每步一条：动作类型、步号、帧

    def _check_open(self) -> None:
        """执行任何动作前的两道门：会话没关、步数没用完。"""
        if self.closed:
            raise CuaError("会话已关闭")
        if self.steps >= self.max_steps:
            raise CuaError(f"超过步数上限 {self.max_steps}")

    def act(self, action: dict[str, Any]) -> dict[str, Any]:
        """执行一个动作；先校验再执行，非法动作不消耗步数。"""
        self._check_open()
        kind = str(action.get("type") or "").strip().lower()
        if kind not in ACTION_TYPES:
            raise CuaError(f"未知动作：{kind}")

        # 每种动作各自的参数校验：校验通过才调驱动，避免「点了一半才发现参数错」
        if kind == "click":
            x, y = action.get("x"), action.get("y")
            if not isinstance(x, int) or not isinstance(y, int):   # bool 也是 int 的子类，但这里影响不大
                raise CuaError("click 需要整数 x/y")
            self.driver.click(x, y)
        elif kind == "type":
            text = action.get("text")
            if not isinstance(text, str) or not text:               # 空串输入没有意义，直接拒
                raise CuaError("type 需要非空 text")
            self.driver.type_text(text)
        elif kind == "key":
            key = action.get("key")
            if not isinstance(key, str) or not key:
                raise CuaError("key 需要非空 key")
            self.driver.press_key(key)
        # screenshot 不调动作接口，统一在下面取观察结果

        self.steps += 1                          # 只有真正执行了动作才计步
        frame = self.driver.capture()            # 每步都回一张截图：模型靠它判断下一步
        record = {"type": kind, "step": self.steps, "frame": frame}
        self.log.append(record)
        # remaining 让模型心里有数：快没步数时它会倾向于收敛而不是继续试探
        return {"ok": True, "step": self.steps, "remaining": self.max_steps - self.steps, "frame": frame}

    def screen(self) -> dict[str, Any]:
        """只看不点：返回当前画面，不计步。"""
        self._check_open()
        return {"session_id": self.session_id, "step": self.steps, "frame": self.driver.capture()}

    def close(self) -> None:
        """标记关闭；之后再调 act/screen 都会抛 CuaError。"""
        self.closed = True


class CuaRegistry:
    """进程内会话注册；跨进程要换成持久化 + 驱动租约。"""

    def __init__(self) -> None:
        self._sessions: dict[str, CuaSession] = {}
        self._lock = threading.Lock()            # 注册表是全局单例，多线程增删必须加锁

    def create(
        self,
        driver: CuaDriver,
        *,
        thread_id: str = "",
        max_steps: int = 20,
    ) -> CuaSession:
        """新建会话并返回。id 用 12 位十六进制，够用且短。"""
        sid = f"cua-{uuid.uuid4().hex[:12]}"
        session = CuaSession(
            session_id=sid,
            thread_id=thread_id,
            driver=driver,
            max_steps=max(1, int(max_steps)),    # 0 或负数会让会话一开始就超限，兜到 1
        )
        with self._lock:
            self._sessions[sid] = session
        return session

    def get(self, session_id: str) -> CuaSession:
        """取会话；不存在抛 CuaError（不是 KeyError，便于网关统一翻译成 400/404）。"""
        with self._lock:
            session = self._sessions.get(session_id)
        if session is None:
            raise CuaError(f"会话不存在：{session_id}")
        return session

    def close(self, session_id: str) -> None:
        """先标记关闭，再从注册表移除；两步顺序不能反（get 要先拿得到才能关）。"""
        session = self.get(session_id)
        session.close()
        with self._lock:
            self._sessions.pop(session_id, None)

    def count(self) -> int:
        """当前活跃会话数，用于监控和测试。"""
        with self._lock:
            return len(self._sessions)


_REGISTRY = CuaRegistry()      # 模块级单例：一个进程一套会话


def get_cua_registry() -> CuaRegistry:
    """获取全局注册表；测试里需要隔离时可以自行 new 一个 CuaRegistry。"""
    return _REGISTRY
```

### 2.2 HTTP 路由与最小应用

`NullDriver` 只返回占位画面，不操作真实桌面。路由的每个入口都检查 bridge token。这里的 `main.py` 是本练习的最小应用；后续章节在同一应用上增加其他路由。

my-agent-flow/backend/app/gateway/routers/cua.py
```python
"""Computer-Use API：建会话、执行动作、取当前画面。

鉴权：所有 CUA 路由都要 `x-bridge-token`，且环境变量 `MYAF_BRIDGE_TOKEN` 必须配置。
当前只接 NullDriver（记录动作、返回占位画面）；真实截图/点击驱动按平台另接。
"""
from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

router = APIRouter()


class NullDriver:
    """占位驱动：不碰真实桌面，只记录动作并返回固定画面标记。"""

    name = "null"

    def __init__(self) -> None:
        self.actions: list[tuple[str, object]] = []   # 记录所有动作，测试用来断言「点到了哪」

    def capture(self) -> str:
        # 帧内容带动作数量，能反推「这是第几步之后的画面」，无需真截图
        return f"null-frame:{len(self.actions)}"

    def click(self, x: int, y: int) -> None:
        self.actions.append(("click", (x, y)))

    def type_text(self, text: str) -> None:
        self.actions.append(("type", text))

    def press_key(self, key: str) -> None:
        self.actions.append(("key", key))


class SessionIn(BaseModel):
    """建会话请求体。max_steps 不传就是 20。"""
    thread_id: str = ""
    max_steps: int = 20


class ActionIn(BaseModel):
    """执行动作请求体：只放四种动作可能用到的字段，多余的由 model_dump 过滤。"""
    type: str
    x: int | None = None
    y: int | None = None
    text: str | None = None
    key: str | None = None


def _auth(token: str | None) -> None:
    """统一鉴权：token 无效直接 401。放在每个路由的第一行，避免漏鉴权。"""
    from myagentflow.tools.host_direct.bridge_auth import verify_bridge_token

    if not verify_bridge_token(token):
        raise HTTPException(status_code=401, detail="CUA 需要有效 bridge token")


def _registry():
    """延迟导入：避免 gateway 启动时就依赖 harness 全部模块。"""
    from myagentflow.cua.session import get_cua_registry

    return get_cua_registry()


@router.post("/cua/sessions")
def create_session(body: SessionIn, x_bridge_token: str | None = Header(default=None)) -> dict:
    """建会话。Header(default=None) 把 HTTP 头 x-bridge-token 映射成函数参数。"""
    _auth(x_bridge_token)
    session = _registry().create(NullDriver(), thread_id=body.thread_id, max_steps=body.max_steps)
    return {"session_id": session.session_id, "max_steps": session.max_steps}


@router.post("/cua/sessions/{session_id}/act")
def act(session_id: str, body: ActionIn, x_bridge_token: str | None = Header(default=None)) -> dict:
    """执行动作。exclude_none=True 只传有值的字段，避免 x/y/text 全被塞进动作字典。"""
    _auth(x_bridge_token)
    from myagentflow.cua.session import CuaError

    try:
        return _registry().get(session_id).act(body.model_dump(exclude_none=True))
    except CuaError as exc:
        # 会话不存在、动作非法、超步数 —— 统统 400，detail 带原因供模型自我纠正
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/cua/sessions/{session_id}/screen")
def screen(session_id: str, x_bridge_token: str | None = Header(default=None)) -> dict:
    """只取画面，不计步。"""
    _auth(x_bridge_token)
    from myagentflow.cua.session import CuaError

    try:
        return _registry().get(session_id).screen()
    except CuaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/cua/sessions/{session_id}")
def close(session_id: str, x_bridge_token: str | None = Header(default=None)) -> dict:
    """关会话。这里用 404 而不是 400：资源不存在是语义上的「找不到」。"""
    _auth(x_bridge_token)
    from myagentflow.cua.session import CuaError

    try:
        _registry().close(session_id)
    except CuaError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True}
```

my-agent-flow/backend/app/gateway/main.py
```python
"""课程 Gateway，集中装配已学路由。"""
from fastapi import FastAPI

from app.gateway.routers.cua import router as cua_router


def create_app() -> FastAPI:
    app = FastAPI(title="my-agent-flow")
    app.get("/health")(lambda: {"ok": True})
    app.include_router(cua_router, prefix="/api")
    return app


app = create_app()
```

### 2.3 复现步骤

把以上三个文件保存到同一 `my-agent-flow` 工程，在 `my-agent-flow/backend` 运行内嵌用例。它同时走会话层和 HTTP 路由，不会访问真实桌面。

```bash
uv run pytest tests/chapters/test_ch03_05_cua.py -q
```

### 2.4 失败点

- `NullDriver` 不产生真实画面：前端拿到 `null-frame:N` 只能验证协议，不能验证视觉。
- 会话表是进程内内存：服务重启后 session_id 全部失效。
- 多客户端共用一个 token：当前没有按 thread 隔离权限，谁拿到 token 都能操作任何 session。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `cua/session.py` | 协议、会话、注册表 | `CuaDriver`、`CuaSession.act`、`CuaRegistry` |
| 2 | `app/gateway/routers/cua.py` | HTTP 接口 + 鉴权 + `NullDriver` | `create_session`、`act`、`screen` |
| 3 | `app/gateway/main.py` | 本练习的最小应用 | `create_app` |
| 4 | `tests/chapters/test_ch03_05_cua.py` | 协议与鉴权 | 4 个用例 |

### 2.5 为什么先做 NullDriver

真实 CUA 需要平台授权（macOS 辅助功能、屏幕录制），在 CI 里不可用。先把「鉴权 → 会话 → 动作 → 观察」这条链用 NullDriver 跑通，再换驱动时只需要实现四个方法。

### 2.6 取舍：白名单动作 vs 自由脚本

- 白名单动作：可控、可审计，但表达力有限（复杂拖拽要加动作）。
- 自由脚本：表达力强，但等于给模型执行任意代码，风险高于 shell。

当前选白名单，拖拽/滚动列进完整化。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_actions_reach_driver` | click/type/key 调到驱动，frame 递增 |
| 边界 | `test_invalid_action_does_not_consume_step` | 非法坐标/未知动作不消耗步数 |
| 边界 | `test_step_limit_and_close` | 超步数拒绝，关闭后不可读屏 |
| 安全 | `test_api_requires_token_and_works` | 无 token 401，配了能建会话/执行/关闭 |

### 3.2 运行

在 `my-agent-flow/backend` 运行：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch03_05_cua.py -q
```

预期：`4 passed`。

### 3.3 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch03_05_cua.py`

```python
"""第 03.5 章：Computer-Use 会话层与鉴权的最小行为测试。

覆盖：
- 动作协议：click/type/key 调到驱动，screenshot 只取画面
- 非法动作不消耗步数；超过 max_steps 拒绝
- 会话关闭后不可再操作
- API：无 token 401，配置 token 后可建会话并执行动作
"""

from __future__ import annotations

import pytest


class FakeDriver:
    name = "fake"

    def __init__(self) -> None:
        self.clicks: list[tuple[int, int]] = []
        self.typed: list[str] = []
        self.keys: list[str] = []
        self.frames = 0

    def capture(self) -> str:
        self.frames += 1
        return f"frame-{self.frames}"

    def click(self, x: int, y: int) -> None:
        self.clicks.append((x, y))

    def type_text(self, text: str) -> None:
        self.typed.append(text)

    def press_key(self, key: str) -> None:
        self.keys.append(key)

def test_actions_reach_driver():
    from myagentflow.cua.session import CuaSession

    drv = FakeDriver()
    s = CuaSession(session_id="s1", thread_id="t1", driver=drv)

    out = s.act({"type": "click", "x": 10, "y": 20})
    assert drv.clicks == [(10, 20)]
    assert out["step"] == 1 and out["frame"] == "frame-1"

    s.act({"type": "type", "text": "hello"})
    s.act({"type": "key", "key": "ENTER"})
    assert drv.typed == ["hello"] and drv.keys == ["ENTER"]

def test_invalid_action_does_not_consume_step():
    from myagentflow.cua.session import CuaError, CuaSession

    s = CuaSession(session_id="s2", thread_id="", driver=FakeDriver())
    with pytest.raises(CuaError):
        s.act({"type": "click", "x": "10", "y": 20})
    assert s.steps == 0

    with pytest.raises(CuaError):
        s.act({"type": "teleport"})

def test_step_limit_and_close():
    from myagentflow.cua.session import CuaError, CuaSession

    s = CuaSession(session_id="s3", thread_id="", driver=FakeDriver(), max_steps=2)
    s.act({"type": "screenshot"})
    s.act({"type": "screenshot"})
    with pytest.raises(CuaError):
        s.act({"type": "screenshot"})

    s.close()
    with pytest.raises(CuaError):
        s.screen()

def test_api_requires_token_and_works(monkeypatch):
    monkeypatch.delenv("MYAF_BRIDGE_TOKEN", raising=False)

    from fastapi.testclient import TestClient

    from app.gateway.main import create_app

    client = TestClient(create_app())
    assert client.post("/api/cua/sessions", json={}).status_code == 401

    monkeypatch.setenv("MYAF_BRIDGE_TOKEN", "t0ken")
    headers = {"x-bridge-token": "t0ken"}
    created = client.post("/api/cua/sessions", json={"max_steps": 3}, headers=headers)
    assert created.status_code == 200
    sid = created.json()["session_id"]

    acted = client.post(
        f"/api/cua/sessions/{sid}/act",
        json={"type": "click", "x": 1, "y": 2},
        headers=headers,
    )
    assert acted.status_code == 200 and acted.json()["step"] == 1

    bad = client.post(f"/api/cua/sessions/{sid}/act", json={"type": "nope"}, headers=headers)
    assert bad.status_code == 400

    assert client.get(f"/api/cua/sessions/{sid}/screen", headers=headers).status_code == 200
    assert client.delete(f"/api/cua/sessions/{sid}", headers=headers).status_code == 200
    assert client.get("/api/cua/sessions/missing/screen", headers=headers).status_code == 400
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch03_05_cua.py -q
```

从统一练习根目录运行 §3.2 命令，预期 4 passed；本章通过 NullDriver 验证动作校验、步数限制和令牌鉴权，不执行真实桌面操作。

## 5. 完整化与边界

1. **真实驱动**：Playwright（浏览器）与平台原生（桌面）各实现一份 `CuaDriver`。
2. **视觉定位**：截图 + 模型/OCR 输出坐标，替代「模型猜坐标」。
3. **截图治理**：压缩、限制频率、必要时落盘后给引用，避免 base64 撑爆上下文。
4. **失败重试**：点击没生效要能检测（前后截图差异）并重试一次。
5. **会话隔离**：token → 用户 → thread，一个 session 只允许创建者操作。
6. **录制回放**：动作日志可回放，便于复现 bug 与做评测。
7. **超时与回收**：空闲会话自动关闭，防止驱动进程泄漏。

每项都要有独立测试；当前只完成协议层。

### 5.1 本章不做什么

- 不做真实截图/点击，不接 Playwright 或平台驱动。
- 不做视觉定位、不做 OCR。
- 不做会话持久化、不做按用户隔离。
- 不做拖拽/滚动/组合键等动作。

### 5.2 下一章依赖

03.6 的 MCP 工具与 Skills 会成为新的工具来源；CUA 不走普通工具表（它需要会话，不是一次性调用），两者不能混在同一执行器里。
