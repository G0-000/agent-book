# 第 03.5 章　浏览器与 Computer-Use

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 03.5](./学习卡-03.5.md)** · 上一章：[03.4 后台任务与输出快照](../04-后台任务与输出快照/README.md) · 下一章：[03.6 MCP、插件与 Skills](../06-MCP、插件与%20Skills/README.md)

**一句话**：先 observe 拿到元素 id，再 act；每个动作先落事件再改页面状态，无效动作状态不变但事件可追溯。

本章**新建 1 个模块**，收口线从 117 涨到 **120 passed**。

## 0. 前置与目录结构

**前置**：03.1 `ToolSpec`；03.2 中间件。

**本章结束后你能**：

- 描述 observe → act → observe 的循环
- 解释 `ActionEvent` 为什么在状态变更前写入
- 说出 `BrowserSession` 是假页面，真驱动在 08 篇接

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/tools/
└── ⏩ browser.py                 Element / ActionEvent / Page / BrowserSession / make_browser_tools
tests/tools/
└── ⏩ test_ch03_05_browser.py    3 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `browser.py` | 内存假浏览器：元素、页面、事件、动作与两个工具 | `tools/builtins/browser_contract.py:30 ErrorCode`、`:77 SnapshotElement` |
| 2 | `test_ch03_05_browser.py` | 3 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 元素 id 是句柄 | `Element.element_id` | 模型不直接碰坐标或 CSS 选择器，只认 observe 给的 id |
| 事件先于状态 | `events.append` 在 `_apply` 之前 | 动作失败也要留痕，否则无法审计模型做了什么 |
| 错误码而非异常 | `ErrorCode` 风格文本 | 同 03.3：错误文本回灌，不炸图 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 假页面 vs Playwright | 内存假页面 | 无真实渲染 | 08 篇换驱动，接口不变 |
| 坐标 vs 元素 id | 元素 id | 无法点击无 id 区域 | 需要时加坐标动作 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `Element` / `Page` | 页面持有元素字典 | `browser_contract.py:77` |
| 2 | `observe()` | 返回元素列表文本 | — |
| 3 | `act()` + 事件 | 未知动作记录事件、状态不变 | `browser_contract.py:30` |
| 4 | `make_browser_tools` | 两个工具 schema | — |
| 5 | 3 个用例 | 120 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `browser.py` | [01 浏览器会话](./01-浏览器会话.md) | `Element`、`ActionEvent`、`Page`、`BrowserSession`、`make_browser_tools` |
| `test_ch03_05_browser.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_observe_act_observe_loop` | act 后 observe 看不到变化 | click link 后当前页面 url 变化 |
| 2 | `test_invalid_action_keeps_state_and_logs_event` | 无效动作改了状态或没留痕 | 状态不变；events 有一条 failed |
| 3 | `test_unknown_url_and_tools` | goto 不存在的 url | 返回错误文本 |

**117 + 3 = 120 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（03.5 收口时 120）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `Element` / `Page` | ✅ | 页面持有元素字典 |
| 2 `observe()` | ✅ | 返回元素列表文本 |
| 3 `act()` + 事件 | ✅ | 未知动作记录事件、状态不变 |
| 4 `make_browser_tools` | ✅ | 两个工具 schema |
| 5 3 个用例 | ✅ | 120 passed |

## 5. 完整化与边界

### 5.1 坑：让模型直接输出 CSS 选择器

模型猜选择器的成功率很低且不可控。**规则**：observe 给什么 id，act 就只接受什么 id；找不到就回错误文本让模型重新 observe。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 真浏览器驱动 | 需要 Playwright 依赖 | 08 篇 |
| 截图 | 假页面没有像素 | 08 篇 |

### 5.3 下一章依赖

03.7 把 `browser_act` 这类有副作用的动作归入需要审批的工具集。
