# 第 03.1 章　工具协议与注册

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 03.1](./学习卡-03.1.md)** · 下一章：[03.2 工具分发与中间件](../02-工具分发与中间件/README.md)

**一句话**：模型给的参数不可信：进函数前先按 JSON Schema 子集校验，错误带路径回灌给模型自己改。

本章**新建 1 个校验模块、重写 `ToolRegistry`**，本章新增 7 项定向测试。

## 0. 前置与目录结构

**前置**：01.5 创建、02 篇沿用的 `ToolRegistry.register/invoke`、`ToolSpec`。

**本章结束后你能**：

- 用 `validate_args(schema, args)` 列出缺字段、错类型、错枚举三类错误
- 解释 `bool` 为什么不算 `integer`（Python 里 `bool` 是 `int` 的子类）
- 说出 `invoke` 管线四步：找工具 → 可见性 → 校验 → 函数

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/tools/
├── ⏩ schema.py                   validate_args / format_errors
├── ✏️ registry.py                 ToolRegistry(validate=) / invoke(name, args)
tests/tools/
└── ⏩ test_ch03_01_schema.py      7 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `schema.py` | 最小 JSON Schema 子集校验器：只判对错，不改参数 | `tools/minimal_schema.py`（工具描述）；`tools/arg_coerce.py`（纠偏，本章不做） |
| 02 | `registry.py` | 本章入口按注册、可见性、校验和调用依次工作 | `tools/tool_catalog.py:127 _core_tool_names`（可见集合的来源） |
| 3 | `test_ch03_01_schema.py` | 7 个用例 | 无 |

### 从 02.4 进入本章

继续用自己创建的 AgentFlowBot/backend。02.4 保存记忆边界，工具注册表仍来自 01.5；从 03.1 到 03.2 都保留原有测试。Python 导入模块时会执行顶层 import。即使本次调用没有配置中间件，提前导入尚不存在的模块也会让 pytest 在收集时退出。先建立校验器并在旧入口直接执行，再进入 03.2 学“下一层”怎样接管调用。

先沿 EvoFlow 的工具描述与参数归一化读到调用输入。这里用嵌套路径返回校验错误，是 AgentFlowBot 的教学简化。my-agent-flow 工程在 tools/input_schema.py 用 compile_schema 和 validate_arguments，在 tools/executor.py 的 ToolExecutor.execute 分发。两者共享“验证后才产生副作用”的顺序，异常与返回值契约各自独立。可结合《工具契约与异步执行》理解校验失败为何应保留路径。[EvoFlow 参数归一化](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/tools/arg_coerce.py#L181) · [课程笔记](../../知识进阶/03-工具契约与异步执行.md)（2026-12-28 核对）

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 校验在执行之前 | `invoke` 管线里校验排在 `spec.func` 之前 | 模型给的参数不能直接进函数；错误文本回灌，模型下一轮自己修 |
| bool 不算 integer | `isinstance(v, bool)` 先于 `isinstance(v, int)` | Python 里 `True == 1`，不先排除布尔，`count=true` 会混过去 |
| 错误带路径 | `filters.tags[1]` 这种字段路径 | 嵌套参数出错时，模型要能定位到哪一个元素错了 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 只校验 vs 校验 + 纠偏 | 只校验 | 模型偶尔要重试一次 | EvoFlow `arg_coerce.py` 做了纠偏，需要容错时再加 |
| 完整 JSON Schema vs 子集 | 子集：type/required/properties/items/enum/minLength/minimum/maximum | 复杂 schema 要自己扩 | 需要 `anyOf` 等时扩 `validate_args` |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `schema.py` | `validate_args({'type':'object','required':['a']}, {})` 返回一条缺字段错误 | `tools/minimal_schema.py` |
| 2 | `registry.py` 加 `validate=` 开关 | `invoke('echo', {})` 返回错误文本且函数执行 0 次 | `tools/tool_catalog.py:127` |
| 3 | 接通校验后的工具调用 | 合法参数进入工具一次，非法参数进入零次 | — |
| 4 | 7 个用例 | 定向 7 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `schema.py` | [01 参数校验](./01-参数校验.md) | `validate_args`、`format_errors` |
| `registry.py` | [02 注册表](./02-注册表.md) | `ToolSpec`、`ToolRegistry`、`default_registry` |
| `test_ch03_01_schema.py` | [03 测试-7个用例](./03-测试-7个用例.md) | 7 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（7 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_valid_nested_args_pass` | 正常嵌套参数被误拦 | 返回 `[]` |
| 2 | `test_missing_required_and_bad_enum` | 缺必填、枚举外取值没报 | 两条错误都带字段名 |
| 3 | `test_nested_array_item_type_is_reported_with_path` | 嵌套数组元素错但没有路径 | `filters.tags[1]` |
| 4 | `test_bool_is_not_an_integer` | `True` 混进 integer 字段 | `count=true` 报错 |
| 5 | `test_invalid_args_never_call_the_function` | 不合规参数仍执行了函数 | 执行次数 0 |
| 6 | `test_invalid_nested_args_never_call_the_function` | 嵌套不合规仍执行了函数 | 执行次数 0 |
| 7 | `test_validate_false_restores_old_behaviour` | `validate=False` 时炸掉 | 旧错误行为原样返回 |

前面各章的回归继续保留，本章定向应为 7 passed。

先在本章的 AgentFlowBot/backend 运行定向命令，再运行 §4 的累计测试。

```bash
uv run pytest tests/tools/test_ch03_01_schema.py -q
```

## 4. 验收

```bash
# 工作目录：自己逐章创建的 AgentFlowBot/backend
make test
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `schema.py` | ✅ | `validate_args({'type':'object','required':['a']}, {})` 返回一条缺字段错误 |
| 2 `registry.py` 加 `validate=` 开关 | ✅ | `invoke('echo', {})` 返回错误文本且函数执行 0 次 |
| 3 接通校验后的工具调用 | ✅ | 合法参数进入工具一次，非法参数进入零次 |
| 4 7 个用例 | ✅ | 定向 7 passed |

## 5. 完整化与边界

### 5.1 坑：先 `isinstance(v, int)` 再判 `bool`

第一版把 `integer` 判断写成 `isinstance(value, int)`，测试里 `count=True` 顺利通过——因为 `bool` 是 `int` 的子类。**规则**：判数值类型时，先排除 `bool`，再判 `int`。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 参数纠偏（字符串转数字） | 纠偏会掩盖模型错误 | 按需扩 `schema.py` |
| 完整 JSON Schema | 用不到的关键字不写 | 需要时扩 |
| 按角色分层可见 | 可见集合只有一层 | 09 篇 |

### 5.3 下一章依赖

下一章先创建中间件模块，再按[注册表接线步骤](../02-工具分发与中间件/01-中间件链.md#registry-wiring)给 invoke 加入调用链和可选 call_id。
