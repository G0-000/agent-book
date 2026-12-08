# 第 09.4 章　身份、组织、ACL 与 Workspace



[章节目录](../README.md#章节) · [agent_learning · 身份与资源作用域](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/04_data_protection.md)

**知识点**　身份回答谁在访问，ACL 根据动作与资源给许可，工作区提供资源边界。相同 run_id 可以存在于不同作用域。

**动手观察**　用 09 篇对比 owner、同工作区另一用户和另一工作区三次读取；解释哪一步检查工作区，哪一步限定事件所有者。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

用两个身份验证工作区和组织范围内的资源可见性。

- 认证确认 principal，授权用 ACL 或角色判断动作与资源的组合。
- owner、workspace 和组织范围参与可见性判定。

## 2. 最小调用链

原仓从工作区路由读可见性检查，再对照 principals、acl_store、workspace_visibility 与 organizations，确认主体、动作和资源如何关联。

**EvoFlow 阅读顺序**

1. [`h:authz/principals.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/authz/principals.py)
2. [`h:authz/acl_store.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/authz/acl_store.py)
3. [`h:authz/workspace_visibility.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/authz/workspace_visibility.py)
4. [`g:routers/workspaces.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/workspaces.py)
5. [`g:routers/organizations.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/organizations.py)

### 本章实现：04-身份、组织、ACL 与 Workspace {#implementation}

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/authz/acl.py` 先定义 `ROLES` 和 `Resource`，再写 `can` 的属主短路与角色权限判断。运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_ch11_01_acl.py -q`，检查属主可删、viewer 不能写、member 能写、无角色不能读。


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

## 3. 仿写与练习

用仿写的 Resource 与 can 构建两个主体，练习 owner 和组角色。给同一次查询分别记录允许和拒绝的判定来源。

仿写代码对照见 [`h:authz/acl.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/authz/acl.py)、[`t:test_ch11_01_acl.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch11_01_acl.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch11_01_acl.py -q
```

组件用例能断言应访问的资源与拒绝访问的资源；产品验收再测列表、详情、下载和跨 workspace 的越权路径。

## 5. 完整化

已有 ACL 组件。仿写真实多用户的 HTTP 全路径、组织管理和工作区隔离仍需逐入口验证。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
