# 第 09.5 章　JWT／OIDC 与 Guardrails

[学习卡 09.5](%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.5.md)

[章节目录](../README.md#章节) · [agent_learning · 鉴权与运行时约束](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/07_guardrails_runtime.md)

**知识点**　JWT/OIDC 建立可验证的身份，运行时防护判断内容或动作是否合规。两处失败的回执需要区分。

**动手观察**　读 JWT 用例对失效凭证的断言，再追踪图中工具前的两条路径。让策略停在等待点，分别让调用方取消和策略预算到期，核对回执、清理事件和实际写入次数。

[本篇导航](../README.md)

承接[09.4 会话入口授权](../04-身份、组织、ACL%20与%20Workspace/README.md)，受保护网关已经用 PyJWT 校验令牌，本章单独拆解声明和 Guardrails。保留下方字段练习作为组件对照，网关继续使用 09.4 的验证库。

## 从身份、资源到工具动作

先从本地令牌提取通过验证的主体，再由 09.4 的资源策略判断该主体能否操作指定会话。记录身份校验拒绝和业务权限拒绝的不同位置。要演示远端 OIDC 还需要发行方及其发现和密钥服务，本地夹具只提供当前测试所需声明。

## 0. 前置与目录结构

**前置**：保留第二工程 `my-agent-flow/backend` 在 09.4 结束时的所有文件与测试。在同一目录按本页步骤累加。

**本章要观察的结果**　有效凭证得到 u1；签名失配和过期分别走拒绝分支。再观察同一条工具请求。允许时写一次，拒绝或策略故障时写零次，等待策略时取消也写零次。所有策略和凭证都在本地构造。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/authz/` 中的 `jwt.py`。
- `tests/chapters/` 中的 `helpers_jwt.py`、`test_ch11_02_jwt.py`。
- [同步决策](./01-工具调用前的策略.md) 先建护栏包和图测试，在渠道显式装配名单。
- [原生异步决策](./02-等待异步策略与取消.md) 从同步边界实验出发，再扩展同一中间件模块、执行器与图节点，最后增加异步测试。
- [策略等待预算](./03-给策略判断设置等待预算.md) 为每条异步判定设置独立期限，新增 `tests/chapters/test_guardrail_budget.py`。

> **复现起点**　从 09.4 的 278 项继续。先保存本页的三个 JWT 文件，验证凭证，再按下列三步扩展工具策略。每步只测已经保存的文件，累计回归始终在同一个 `my-agent-flow/backend` 运行。

## 1. 功能与知识点

区分凭证验证、资源授权与执行前的工具名单判断。

- JWT 校验签名、发行者、受众与时效。
- OIDC 管登录与身份声明交换。
- 本章 Guardrails 在 ToolExecutor 调用注册工具前执行独立策略。

### 原理与调用逻辑：令牌字段与运行时权限

签发者和受众界定令牌用途，有效期界定时间范围，验证后仍需映射主体并检查资源权限。教学函数 `verify` 用于理解验证职责，不代表完整OIDC提供方、会话管理或密钥轮换。

**带着问题实现：** 入口只使用经过验证的身份；工具名单决定该渠道可用的动作，会话访问先由资源授权层判断。生产接入采用成熟库并验证功能与互通，避免把教学令牌函数作为完整身份基础设施。

跨章节原理见[《接口权限与可观测评估》](../../知识进阶/09-接口权限与可观测评估.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

从 Gateway auth 读 HTTP 身份边界，再查 webui/oidc.py 和 guardrails/middleware.py，定位登录、校验和内容处置的入口。

### 2.1 JWT 验签实作

在 `packages/harness/myagentflow/authz/jwt.py` 中先添加下方 imports 与 `_b64d`，再实现 `verify`。正常签名应返回 claims。函数还检查 audience 和 issuer，本节测试实际断言的是主体、签名篡改和过期。

新建 `my-agent-flow/backend/packages/harness/myagentflow/authz/jwt.py`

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

接下来先保存签发夹具和测试文件。用同一份样本对比签名有效与被改动的情况，再签发一份已过期的样本，分别检查拒绝位置。

仿写代码对照见 [`h:authz/jwt.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/authz/jwt.py)、[`t:test_ch11_02_jwt.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch11_02_jwt.py)。

### 按顺序保存本章文件

测试夹具只为本地校验生成临时示例 token，生产凭证由部署环境提供。

新建 `my-agent-flow/backend/tests/chapters/helpers_jwt.py`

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

先保存完整测试文件，再在 `my-agent-flow/backend` 执行下方命令。

### 3.1 完整测试文件（可直接保存后运行）

新建 `my-agent-flow/backend/tests/chapters/test_ch11_02_jwt.py`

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

### 3.2 验证凭证 {#jwt-check}

```bash
uv run pytest tests/chapters/test_ch11_02_jwt.py -q
```

先确认有效凭证得到 `u1`、篡改与过期抛出 `ValueError`。远端发行方发现与登录仍需独立验证。

### 3.3 工具前决策实作

对照 EvoFlow 的 [awrap_tool_call](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/guardrails/middleware.py#L82)，先找等待提供方判定的位置，再找等待下游执行的位置。上游按 `fail_closed` 处理提供方异常。这里固定遇错阻止，先验证等待判定时能否安全停止，再为每条判定单独设置期限。

1. 按[工具调用前的策略](./01-工具调用前的策略.md)新建同步策略、修改图节点、装配渠道执行器并跑通同步图和异步图调用同步策略的实验。
2. 继续[等待异步策略与取消](./02-等待异步策略与取消.md)。先在同步入口观察协程为何没有运行，再实现异步策略与执行器，最后从真实图里取消等待。保留第一步所有断言。按[第二步定向](./02-等待异步策略与取消.md#async-check)验证 33 项，还原实验后做[第二步累计回归](./02-等待异步策略与取消.md#async-regression)，应有 312 项通过。
3. 完成[策略等待预算](./03-给策略判断设置等待预算.md)。先重现等待，再只给提供方判定计时，最后让审批和工具各自慢一次。写齐四段预算测试并还原实验后，再做下方章末验收。

## 4. 第三步完成后验收全章 {#acceptance}

如果只完成了第二步，请先做[第二步累计回归](./02-等待异步策略与取消.md#async-regression)，再进入[第三步](./03-给策略判断设置等待预算.md)。下面的命令需要第三步才新建的 `tests/chapters/test_guardrail_budget.py`。

在 `my-agent-flow/backend` 运行四个文件，预期 60 项通过。JWT 1 项、同步图 13 项、异步策略 20 项、预算 26 项。对照[学习卡](./学习卡-09.5.md)核对分支与副作用。

```bash
uv run pytest tests/chapters/test_ch11_02_jwt.py tests/chapters/test_guardrail_graph.py tests/chapters/test_async_guardrail.py tests/chapters/test_guardrail_budget.py -v -W error::RuntimeWarning
```

### 章末累计回归 {#chapter-regression}

仍在 `my-agent-flow/backend`，保留第二步的 312 项及新增的 26 项预算测试。

```bash
uv run pytest -q
```

累计应有 338 项通过。定向中的 JWT 和两组工具策略已计入第二步累计。重点核对等待中取消时调用方收到取消、策略任务已退出、工具零次，以及混合批每条回执仍能对上自己的调用号。预算实验要区分 `policy_timeout` 与提供方主动报错的 `policy_error`。

保留全部文件进入 [09.6 Trace、Eval 与成本](../06-Trace、Eval%20与成本/README.md)。用调用号串起判定与工具回执，诊断中只保留必要标识和结果类别。

## 5. 完整化与边界

本地已覆盖 JWT 夹具、渠道的同步名单，以及由 `build_graph` 显式装配的异步工具名策略。只有显式传入新执行器的异步图使用新路径。外部 OIDC 登录、发行方密钥轮换、远端策略和真实人审仍需独立联调。已提交的外部动作需要下游提供幂等或补偿机制。
