# 第 09.5 章　JWT／OIDC 与 Guardrails

[学习卡 09.5](%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.5.md)

[章节目录](../README.md#章节) · [agent_learning · 鉴权与运行时约束](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/07_guardrails_runtime.md)

**知识点**　JWT/OIDC 建立可验证的身份，运行时防护判断内容或动作是否合规。两处失败的回执需要区分。

**动手观察**　读 JWT 用例对失效凭证的断言，再追踪实际图的工具前策略，记录各自拒绝时用户看到什么。

[本篇导航](../README.md)

承接[09.4 会话入口授权](../04-身份、组织、ACL%20与%20Workspace/README.md)，受保护网关已经用 PyJWT 校验令牌，本章单独拆解声明和 Guardrails。保留下方字段练习作为组件对照，网关继续使用 09.4 的验证库。

## 从身份、资源到工具动作

先从本地令牌提取通过验证的主体，再由 09.4 的资源策略判断该主体能否操作指定会话。记录身份校验拒绝和业务权限拒绝的不同位置。要演示远端 OIDC 还需要发行方及其发现和密钥服务，本地夹具只提供当前测试所需声明。

## 0. 前置与目录结构

**前置**：保留第二工程 `my-agent-flow/backend` 在 09.4 结束时的所有文件与测试。在同一目录按本页步骤累加。

**本章要观察的结果**　有效凭证得到 u1；签名失配和过期分别走拒绝分支。此练习使用本地签发和校验。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/authz/` 中的 `jwt.py`。
- `tests/chapters/` 中的 `helpers_jwt.py`、`test_ch11_02_jwt.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

区分凭证验证、资源授权与执行前的工具名单判断。

- JWT 校验签名、发行者、受众与时效。
- OIDC 管登录与身份声明交换。
- 本章 Guardrails 在 ToolExecutor 调用注册工具前执行独立策略。

### 原理与调用逻辑：令牌字段与运行时权限

签发者和受众界定令牌用途，有效期界定时间范围，验证后仍需映射主体并检查资源权限。教学verify用于理解验证职责，不代表完整OIDC提供方、会话管理或密钥轮换。

**带着问题实现：** 入口只使用经过验证的身份；工具名单决定该渠道可用的动作，会话访问先由资源授权层判断。生产接入采用成熟库并验证功能与互通，避免把教学令牌函数作为完整身份基础设施。

跨章节原理见[《接口权限与可观测评估》](../../知识进阶/09-接口权限与可观测评估.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

从 Gateway auth 读 HTTP 身份边界，再查 webui/oidc.py 和 guardrails/middleware.py，定位登录、校验和内容处置的入口。

### 2.1 JWT 验签实作

在 `authz/jwt.py` 中先添加下方 imports 与 `_b64d`，再实现 `verify`。运行本章 JWT 用例；正常签名应返回 claims，篡改签名、过期、audience 或 issuer 不匹配都应以 `ValueError` 拒绝。

my-agent-flow/backend/packages/harness/myagentflow/authz/jwt.py

```python
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time


def _b64d(part: str) -> bytes:
    padding = "=" * (-len(part) % 4)
    return base64.urlsafe_b64decode(part + padding)

def verify(token: str, secret: str, audience: str, issuer: str,
           now: float | None = None) -> dict:
    """校验 HS256 JWT 的签名、受众、签发者与过期时间，返回 payload。"""
    try:
        head_b64, body_b64, sig_b64 = token.split(".")
    except ValueError as exc:
        raise ValueError("token 结构不合法") from exc

    expected = hmac.new(secret.encode(), f"{head_b64}.{body_b64}".encode(), hashlib.sha256).digest()
    expected_segment = base64.urlsafe_b64encode(expected).rstrip(b"=")
    if not hmac.compare_digest(sig_b64.encode("utf-8"), expected_segment):
        raise ValueError("签名不匹配")

    claims = json.loads(_b64d(body_b64))
    now = now or time.time()
    if claims.get("exp") and now > claims["exp"]:
        raise ValueError("token 已过期")
    if claims.get("aud") != audience:
        raise ValueError("audience 不匹配")
    if claims.get("iss") != issuer:
        raise ValueError("issuer 不匹配")
    return claims
```

签发夹具输出无填充的 Base64URL；验签时也把期望签名编码成相同格式，再用标准库做常量时间比较。

复跑仿写 verify 的篡改用例，再用本地签发的固定时间样本设定过期与受众不符的期望。完成下方 JWT 测试文件后，继续完成[工具调用前的策略](./01-工具调用前的策略.md)的实现和图测试。

仿写代码对照见 [`h:authz/jwt.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/authz/jwt.py)、[`t:test_ch11_02_jwt.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch11_02_jwt.py)。

### 按顺序保存本章文件

测试夹具只为本地校验生成临时示例 token，生产凭证由部署环境提供。

`my-agent-flow/backend/tests/chapters/helpers_jwt.py`

```python
"""测试用 HS256 token 生成器，只服务测试，不参与运行时。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

SECRET = "k"          # 与测试里 verify(..., "k", ...) 保持一致


def _b64(obj: dict) -> str:
    """JSON 紧凑序列化后做无填充 base64url，符合 JWT 段格式。"""
    raw = json.dumps(obj, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")   # JWT 用无填充 base64


def make_token(sub: str = "u1", exp_offset: float = 60,
               aud: str = "myaf", iss: str = "myaf",
               secret: str = SECRET) -> str:
    """exp_offset 是相对现在的秒数：正数=未来过期，负数=已过期。"""
    header = _b64({"alg": "HS256", "typ": "JWT"})
    body = _b64({"sub": sub, "aud": aud, "iss": iss, "exp": time.time() + exp_offset})
    sig = base64.urlsafe_b64encode(
        hmac.new(secret.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest()
    ).decode().rstrip("=")
    return f"{header}.{body}.{sig}"
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch11_02_jwt.py -q
```

篡改 token 拒绝。本章定向结果以 §3 原测试的断言为准；生产发行方、远端发现需另验。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch11_02_jwt.py`

```python
"""一、文件说明
    11/02 JWT：验签、篡改与过期。

二、覆盖
    test_tamper_detected()  正常 token 通过；改签名与过期 token 都抛 ValueError。

三、运行
    uv run pytest tests/chapters/test_ch11_02_jwt.py -q
"""

from __future__ import annotations

import pytest


def test_tamper_detected():
    """正常 token 通过；改签名与过期 token 都抛 ValueError。"""
    from myagentflow.authz.jwt import verify

    from tests.chapters.helpers_jwt import make_token

    good = make_token(sub="u1", exp_offset=60)
    claims = verify(good, "k", "myaf", "myaf")
    assert claims["sub"] == "u1"

    bad = good[:-2] + ("aa" if good[-2:] != "aa" else "bb")
    with pytest.raises(ValueError):
        verify(bad, "k", "myaf", "myaf")

    with pytest.raises(ValueError):
        verify(make_token(sub="u1", exp_offset=-10), "k", "myaf", "myaf")
```

## 3.2 工具前决策实作

按[工具调用前的策略](./01-工具调用前的策略.md)依次新建策略、修改图节点、装配渠道执行器，并保存可计数工具的图测试。先预测哪些分支产生回执，哪些会把控制权交回运行器。

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch11_02_jwt.py tests/chapters/test_guardrail_graph.py -v
```

用 [学习卡 09.5](./学习卡-09.5.md) 的单章实验对照实际回执，再运行累计测试。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch11_02_jwt.py tests/chapters/test_guardrail_graph.py -v
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

本地已覆盖 JWT 夹具和渠道工具名前置策略；外部 OIDC 登录、发行方密钥轮换及远端策略服务仍需独立联调。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
