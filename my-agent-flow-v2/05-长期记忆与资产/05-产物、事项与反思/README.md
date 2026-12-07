# 第 05.5 章　产物、事项与反思

[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · 产物、待办和反思记录](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_planning/04_reflection.md)

**知识点**　文件引用用于交付，事项承载可追踪行动，反思记录提炼可复用经验，各自的更新时点和归属键都不同。

**动手观察**　查仿写产物测试的去重键，记录重复提交是否增加产物；从原仓查事项与反思如何从一次运行关联出去。

> 历史状态（未由本轮复跑）：工具产物已进入 ThreadState，事项按传入的 scope 过滤，反思支持解析。
> 当前重编排状态：章内知识/代码描述与下方测试结果属于历史记录，本轮未复跑本章测试；文章拆分和导航不代表本章已验收。当前统计见[覆盖矩阵](../../重编排框架与覆盖矩阵.md#四类进度账本)；本人学习进度待本人确认。
> 所属：第 05 篇　长期记忆与资产

本章 EvoFlow 源码阅读顺序为 [`h:artifacts/chat_artifact.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/artifacts/chat_artifact.py)、[`merge_artifacts`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/thread_state.py#L36)、[`h:items/service.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/items/service.py)、[`h:reflection/resolvers.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/reflection/resolvers.py)。[仿写文件与测试索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md#按章对照源码与仿写证据)

## 1. 功能与知识点

### 功能

Agent 干完活要留下「能接着用的东西」，本章有三类资产：

1. **产物（artifact）**：文件/URL/图片/HTML/文本的统一描述；`normalize_chat_artifact` 归一 + `make_artifact_id` 稳定 id。
2. **事项（item）**：待办/决策/结论，`items/service` 提供 CRUD、过滤、分页。
3. **反思（reflection）**：按字符串路径解析变量/类，供插件式扩展。

三者共同点：**都要有稳定 id**，否则「同一次产出」会被记成两条。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 归一化优于严格 schema | 别名/扩展名/mime 都能推出类型 | `normalize_artifact_type` 的多分支 |
| 稳定 id | path/url 相同必得同一 id | `test_artifact_normalize_and_dedupe` |
| 状态键优先 path | `artifact_state_key` | `test_artifact_state_key_prefers_path` |
| 事项 CRUD 有边界 | 分页 1~200、非法状态拒绝 | `test_items_crud_and_filters` |
| 可见性 fail-closed | 开过滤时无 scope 就返回空集 | `test_items_visibility_scope_filter` |
| 反射要检查基类 | `resolve_class(path, base_class=...)` | `test_resolve_variable_and_class` |

**最小验收**：同一路径的产物两次归一得到同一 id；事项创建/查询/更新/删除走通；非法状态抛 `ValidationError`；`resolve_class` 对不匹配基类抛错。

## 2. 最小调用链

```mermaid
flowchart TD
    A[工具/模型产出] --> B[normalize_chat_artifact]
    B --> C[type/name/id 归一]
    C --> D[artifact_state_key]
    D --> E[写入 ThreadState / 展示]
    F[用户说「记个事」] --> G[items.create_item]
    G --> H[items.list_items 过滤/分页]
    H --> I[update/delete]
    J["module:Class" 字符串] --> K[reflection.resolve_class]
    K --> L{base_class 匹配?}
    L -- 否 --> M[报错]
    L -- 是 --> N[类对象]
```

### 2.1 稳定 id

**EvoFlow 源码摘录：** `/Users/main/EvoFlow/backend/packages/harness/evoflow/artifacts/chat_artifact.py:68-83`。对应 make_artifact_id 的 path/url/content 哈希键；省略上游输入归一化、名称回退和边界处理。

```python
# 目录：backend/packages/harness/myagentflow/artifacts/；文件：backend/packages/harness/myagentflow/artifacts/chat_artifact.py（阅读示意，不作整文件替换）
if path:
    key = f"path:{path.replace(chr(92), '/')}"
elif url:
    key = f"url:{url}"
elif content:
    key = f"content:{type_}:{name}:{sha256(content)[:24]}"
```

同一路径不因展示名变化而变 id：前端追加产物时能「更新」而不是「插一条重复」。

### 2.2 事项过滤

**EvoFlow 源码摘录：** `/Users/main/EvoFlow/backend/packages/harness/evoflow/items/service.py:58-128`。对应 list_items 的过滤过程；课程版只展示 status/done/tag/query，省略可见性、优先级和分页等条件。

```python
# 目录：backend/packages/harness/myagentflow/items/；文件：backend/packages/harness/myagentflow/items/service.py（阅读示意，不作整文件替换）
if status_f and str(item.status) != status_f: continue
if not include_done and item.status == ItemStatus.DONE: continue
if tag_f and tag_f not in (item.tags or []): continue
if query and query not in blob.lower(): continue
```

过滤在内存里做：事项量小（个人待办级），先用 JSON 存储，量大了再换 SQL。

### 2.3 失败点

- `size` 非数字：归一成 `None`，不抛。
- 内容超 200k：直接截断，不报错；调用方不知道被截。
- 事项行损坏：`_parse_item` 抛 `ValidationError`，`list_items` 跳过坏行而不是整页失败。

## 动手复刻

本节的实作步骤已独立成文：[打开独立实作文章](./动手实现.md)。旧的 `#动手复刻` 锚点保留，旧链接仍可到达本入口。
## 3. 代码创建

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `artifacts/chat_artifact.py` | 产物归一与 id | `normalize_chat_artifact`、`make_artifact_id`、`artifact_state_key` |
| 2 | `items/models.py` | 事项模型 | `UserItem`、`ItemStatus` |
| 3 | `items/store.py` | JSON 存储 | `load_doc`、`upsert_raw_item` |
| 4 | `items/service.py` | CRUD 与过滤 | `list_items`、`create_item`、`update_item` |
| 5 | `reflection/resolvers.py` | 反射解析 | `resolve_variable`、`resolve_class` |
| 6 | `tests/chapters/test_ch04_03_assets.py` | 三类资产 | 6 个用例 |

### 3.1 为什么产物不是「文件路径」

模型可能产出 URL、HTML、图片；统一成 `{id,type,name,path/url/content}` 后，前端只需一套渲染逻辑。

### 3.2 取舍：JSON 文件 vs SQLite

事项是低频写、单人读；JSON 文件 + 文件锁足够，也方便用户直接看。代价是并发写要小心，且没有事务。

### 3.3 上游对照

EvoFlow 的资产层还包含：产物上传与预览、事项派发到子 Agent、结果回写、反思结果自动应用、基于 principal 的可见性。本章做「归一 + CRUD + 解析 + scope 级可见性」；principal 体系尚未接入。

## 4. 测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_artifact_normalize_and_dedupe` | 归一、稳定 id、批量去重 |
| 边界 | `test_artifact_state_key_prefers_path` | path 优先于 url |
| 正常 | `test_items_crud_and_filters` | 创建/查询/更新/删除/过滤 |
| 失败 | `test_items_reject_bad_status` | 非法状态拒绝 |
| 权限 | `test_items_visibility_scope_filter` | scope 白名单、admin 放行、无 scope fail-closed |
| 正常 | `test_resolve_variable_and_class` | 变量/类解析 + 基类校验 |

### 4.2 运行

工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch04_03_assets.py tests/chapters/test_ch05_05_artifacts.py -q
```

资产组件和产物图节点测试合计 8 项。

## 5. 完整化

工具节点在得到结果后调用 `artifacts/collect.py`，按契约收集写文件与结构化 URL 产物并合入 ThreadState。`GET /api/sessions/{id}/artifacts` 可从线程状态读出登记项。先验证一条真实工具结果，再检查图状态和会话读取。

事项 CRUD 用显式传入的作用域过滤。真实账号身份、组织派发、事务写入与结果回写等能力，分别沿 07.2 与 09.4 的入口验收。反思解析的输出可以用来设计后续应用测试。

## 6. 边界与验收

运行 §4 命令，确认同一产物按约定 ID 合并、工具产物进入图状态、无关 scope 看不到事项。失败时先查数据目录隔离、工具结果形状和事项状态枚举。产物预览、反思自动应用以及身份集成需各自单独验证。

### 下一章依赖

第 06 篇的代码索引与知识库会产出新的 artifact 类型；`normalize_artifact_type` 的别名表要跟着扩，而不是另起一套。
