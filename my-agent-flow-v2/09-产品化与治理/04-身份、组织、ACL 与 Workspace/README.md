# 第 09.4 章　身份、组织、ACL 与 Workspace

[章节目录](../README.md#章节) · [agent_learning · 身份与资源作用域](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/04_data_protection.md)

**知识点**　身份回答谁在访问，ACL 根据动作与资源给许可，工作区提供资源边界。相同 run_id 可以存在于不同作用域。

**动手观察**　用 09 篇对比 owner、同工作区另一用户和另一工作区三次读取；解释哪一步检查工作区，哪一步限定事件所有者。

[本篇导航](../README.md)

## 0. 前置与目录结构

**前置**：沿用03篇阶段基线与已完成的前序章节，在 `my-agent-flow/backend` 同一工程中按本页目录树新建/修改文件。01–02 的 `AgentFlowBot` 代码不是本工程依赖；尚未学习的后续章节不作前置。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/authz/` 中的 `acl.py`。
- `tests/chapters/` 中的 `test_ch11_01_acl.py`。

> **复现起点**　先完成上一章。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

用两个身份验证工作区和组织范围内的资源可见性。

- 认证确认 principal，授权用 ACL 或角色判断动作与资源的组合。
- owner、workspace 和组织范围参与可见性判定。

### 身份从可信入口传递

principal 由认证入口建立，再用于资源查询与写入的授权。请求体中的 owner、workspace 或 namespace 不能自行授予访问权；即便资源 ID 已知，也必须逐请求核对归属。本章组件用两个身份演示可见性，真实 HTTP 装配仍需同样的正反用例，不能用字符串命名空间替代认证。

### 原理与调用逻辑：资源授权应遍布所有入口

can根据可信主体、角色、资源和动作决策。所有者匹配之外还要考虑workspace，读取、写入、分享、导出应分别检查。来自请求参数的身份不能直接当作可信主体。

**带着问题实现：** 不仅测can函数，还要检查HTTP、分享链接、渠道和后台任务的调用位置。正文若仅提供授权函数，即标为局部实现，避免宣称全站多租户隔离已完成。

跨章节原理见[《接口权限与可观测评估》](../../知识进阶/09-接口权限与可观测评估.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

原仓从工作区路由读可见性检查，再对照 principals、acl_store、workspace_visibility 与 organizations，确认主体、动作和资源如何关联。

### 2.1 本章实现步骤

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/authz/acl.py` 先定义 `ROLES` 和 `Resource`，再写 `can` 的属主短路与角色权限判断。运行 `uv run pytest tests/chapters/test_ch11_01_acl.py -q`，检查属主可删、viewer 不能写、member 能写、无角色不能读。

my-agent-flow/backend/packages/harness/myagentflow/authz/acl.py

```python
from __future__ import annotations

from dataclasses import dataclass

ROLES: dict[str, set[str]] = {
    "owner": {"read", "write", "delete", "share"},
    "member": {"read", "write"},
    "viewer": {"read"},
}

@dataclass(frozen=True)
class Resource:
    kind: str
    id: str
    owner: str

def can(principal: str, roles: dict[str, str], resource: Resource, action: str) -> bool:
    """判断某人能否对资源执行动作：属主直接放行，否则查角色权限表。"""
    if resource.owner == principal:
        return True                      # owner 永远有权
    role = roles.get(principal, "")
    return action in ROLES.get(role, set())
```

用仿写的 Resource 与 can 构建两个主体，练习 owner 和组角色。给同一次查询分别记录允许和拒绝的判定来源。

仿写代码对照见 [`h:authz/acl.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/authz/acl.py)、[`t:test_ch11_01_acl.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch11_01_acl.py)。

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch11_01_acl.py -q
```

组件用例能断言应访问的资源与拒绝访问的资源；产品验收再测列表、详情、下载和跨 workspace 的越权路径。

### 3.1 完整测试文件（可直接保存后运行）

`my-agent-flow/backend/tests/chapters/test_ch11_01_acl.py`

```python
"""一、文件说明
    11/01 ACL：属主与角色权限。

二、覆盖
    test_acl()  属主可删；viewer 不能写；member 能写；无角色连读都不行。

三、运行
    uv run pytest tests/chapters/test_ch11_01_acl.py -q
"""

from __future__ import annotations

def test_acl():
    """属主可删；viewer 不能写；member 能写；无角色连读都不行。"""
    from myagentflow.authz.acl import Resource, can

    r = Resource("workspace", "w1", "alice")
    assert can("alice", {}, r, "delete") is True
    assert can("bob", {"bob": "viewer"}, r, "write") is False
    assert can("bob", {"bob": "member"}, r, "write") is True
    assert can("carol", {}, r, "read") is False
```

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/chapters/test_ch11_01_acl.py -q
```

按 §3 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 4.1 空目录验收命令

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/chapters/test_ch11_01_acl.py -q
```

预期：全部通过。失败先看 §3 的断言对应 §2 哪一行。

## 5. 完整化与边界

已有 ACL 组件。仿写真实多用户的 HTTP 全路径、组织管理和工作区隔离仍需逐入口验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
