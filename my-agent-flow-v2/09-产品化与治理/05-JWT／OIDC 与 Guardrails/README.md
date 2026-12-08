# 第 09.5 章　JWT／OIDC 与 Guardrails

[章节目录](../README.md#章节) · [agent_learning · 鉴权与运行时约束](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/07_guardrails_runtime.md)

**知识点**　JWT/OIDC 建立可验证的身份，运行时防护判断内容或动作是否合规。两处失败的回执需要区分。

**动手观察**　读 JWT 用例对失效凭证的断言，再从原仓追 guardrails 在运行前后的入口，记录各自拒绝时用户看到什么。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**：沿用01.1建立的同一练习工程与环境；本章需要的新模块按本页§2顺序创建。尚未学习的后续章节不作为前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章目录结构**（相对练习根目录；“本章新建/修改”为本页步骤，“本章正文测试”为可保存测试，其余为前文依赖）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── authz/
    │               └── jwt.py ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch11_02_jwt.py ← 本章正文测试
```

> **复现状态**：本章尚未完成逐章空目录复现；具体缺口见逐章审计。

## 1. 功能与知识点

区分凭证验证、资源授权与执行过程中的内容检查。

- JWT 校验签名、发行者、受众与时效。
- OIDC 管登录与身份声明交换。
- Guardrails 在请求或输出的处理阶段执行独立策略。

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
    if not hmac.compare_digest(_b64d(sig_b64), expected):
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

复跑仿写 verify 的篡改用例，再用本地签发的固定时间样本设定过期与受众不符的期望。用普通合成输入检查护栏返回与审计日志。

仿写代码对照见 [`h:authz/jwt.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/authz/jwt.py)、[`t:test_ch11_02_jwt.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch11_02_jwt.py)。

## 3. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch11_02_jwt.py -q
```

篡改 token 拒绝。专项验收分别包含过期、错误发行者、资源无权限与护栏触发。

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

## 4. 验收

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch11_02_jwt.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

仿写仓已有 JWT 验证器和篡改断言。真实 OIDC 登录、角色映射和运行时护栏需要独立集成。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
