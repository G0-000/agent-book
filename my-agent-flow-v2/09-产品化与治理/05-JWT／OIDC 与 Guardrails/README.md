# 第 09.5 章　JWT／OIDC 与 Guardrails



[章节目录](../README.md#章节) · [agent_learning · 鉴权与运行时约束](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/07_guardrails_runtime.md)

**知识点**　JWT/OIDC 建立可验证的身份，运行时防护判断内容或动作是否合规。两处失败的回执需要区分。

**动手观察**　读 JWT 用例对失效凭证的断言，再从原仓追 guardrails 在运行前后的入口，记录各自拒绝时用户看到什么。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

区分凭证验证、资源授权与执行过程中的内容检查。

- JWT 校验签名、发行者、受众与时效。
- OIDC 管登录与身份声明交换。
- Guardrails 在请求或输出的处理阶段执行独立策略。

## 2. 最小调用链

从 Gateway auth 读 HTTP 身份边界，再查 webui/oidc.py 和 guardrails/middleware.py，定位登录、校验和内容处置的入口。

**EvoFlow 阅读顺序**

1. [`g:auth.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/auth.py)
2. [`h:webui/oidc.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/webui/oidc.py)
3. [`h:guardrails/middleware.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/guardrails/middleware.py)
4. [`g:routers/security_settings.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/security_settings.py)

### JWT 验签实作 {#implementation}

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

## 3. 仿写与练习

复跑仿写 verify 的篡改用例，再用本地签发的固定时间样本设定过期与受众不符的期望。用普通合成输入检查护栏返回与审计日志。

仿写代码对照见 [`h:authz/jwt.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/authz/jwt.py)、[`t:test_ch11_02_jwt.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch11_02_jwt.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch11_02_jwt.py -q
```

篡改 token 拒绝。专项验收分别包含过期、错误发行者、资源无权限与护栏触发。

## 5. 完整化

仿写仓已有 JWT 验证器和篡改断言。真实 OIDC 登录、角色映射和运行时护栏需要独立集成。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
