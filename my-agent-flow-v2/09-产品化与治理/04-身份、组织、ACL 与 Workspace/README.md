# 第 09.4 章　身份、组织、ACL 与 Workspace

[章节目录](../README.md#章节) · [agent_learning · 身份与资源作用域](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/04_data_protection.md)

**知识点**　身份回答谁在访问，ACL 根据动作与资源给许可，工作区提供资源边界。相同 run_id 可以存在于不同作用域。

**动手观察**　用 09 篇对比 owner、同工作区另一用户和另一工作区三次读取；解释哪一步检查工作区，哪一步限定事件所有者。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 04.4 章建好 `backend/packages/harness/myagentflow/automation/notify.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：完成本章最小实现，并通过 §4 的测试。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── authz/
    │               └── acl.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch11_01_acl.py    ← 本章测试
```

> **复现状态**：本章尚未按空目录验证（见过程记录中的缺口审计）。若 §3 的代码依赖未在本章出现的模块，请先切到 `my-agent-flow` 仓库对照，或回到前置章节补齐。

## 1. 功能与知识点

用两个身份验证工作区和组织范围内的资源可见性。

- 认证确认 principal，授权用 ACL 或角色判断动作与资源的组合。
- owner、workspace 和组织范围参与可见性判定。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:authz/principals.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/authz/principals.py) → [`h:authz/acl_store.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/authz/acl_store.py) → [`h:authz/workspace_visibility.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/authz/workspace_visibility.py) → [`g:routers/workspaces.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/workspaces.py) → [`g:routers/organizations.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/organizations.py)

先修知识与实验：[agent_learning · 身份与资源作用域](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/04_data_protection.md) · [篇级代码](../../09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86/README.md#章节)

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

原仓从工作区路由读可见性检查，再对照 principals、acl_store、workspace_visibility 与 organizations，确认主体、动作和资源如何关联。

**EvoFlow 阅读顺序**

1. [`h:authz/principals.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/authz/principals.py)
2. [`h:authz/acl_store.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/authz/acl_store.py)
3. [`h:authz/workspace_visibility.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/authz/workspace_visibility.py)
4. [`g:routers/workspaces.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/workspaces.py)
5. [`g:routers/organizations.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/organizations.py)

### 3.1 本章实现步骤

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

## 4. 内嵌测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch11_01_acl.py -q
```

组件用例能断言应访问的资源与拒绝访问的资源；产品验收再测列表、详情、下载和跨 workspace 的越权路径。

### 4.1 完整测试文件（可直接保存后运行）

`backend/tests/chapters/test_ch11_01_acl.py`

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

## 5. 验收

按 §4 的测试全部通过即算验收；再对照 §1 的「最小验收」逐条勾选。

### 5.1 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/chapters/test_ch11_01_acl.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

已有 ACL 组件。仿写真实多用户的 HTTP 全路径、组织管理和工作区隔离仍需逐入口验证。

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
