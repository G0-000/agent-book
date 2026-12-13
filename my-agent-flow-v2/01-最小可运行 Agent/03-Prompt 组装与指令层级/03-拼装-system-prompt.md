# 03 拼装 system prompt

| 项 | 值 |
|---|---|
| 代码路径 | `backend/packages/harness/agentflowbot/agents/lead_agent/prompt.py` |
| 文件角色 | 对外唯一入口 `build_system_prompt()`：取文案、造片段、套预算 |
| 被谁调用 | `cli/main.py`（暂未接）、01.4 的单轮图、01.6 的 HTTP 路由 |
| 依赖 | `agents/persona.py`、`agents/lead_agent/prompt_blocks.py` |
| 对应 EvoFlow | `apply_prompt_template()`（`prompt.py:2162`）、`_assemble_system_prompt()`（`prompt.py:858`） |
| 本章位置 | 第 3 个文件，前两个是《01 片段与字符预算》《02 四段规则文案》 |

## 1. 它解决什么问题

`persona.py` 只会「按优先级装」，`prompt_blocks.py` 只有文案。中间缺一层：**决定这次到底有哪几段、各段优先级是多少、记忆怎么包**。

本文件就是这一层。对外只暴露一个函数，调用方不需要知道片段、预算、优先级的存在。

## 2. 完整代码

**完整文件，整段覆盖**：`backend/packages/harness/agentflowbot/agents/lead_agent/prompt.py`

```python
"""主 Agent 的 system prompt 拼装：静态规则块 + 可选记忆块，按优先级装进预算。

调用方只需要一个函数：`build_system_prompt()`。
它返回一段纯文本，谁拿去当 system 消息都行（CLI、01.4 的图、01.6 的 HTTP 都一样）。

与 EvoFlow 的关系：
    EvoFlow 的入口是 `agents/lead_agent/prompt.py::apply_prompt_template()`（2162 行起），
    内部 `_assemble_system_prompt()`（858 行）按场景往 blocks 里追加；
    记忆块在追加前过 `scan_content()` 做注入扫描，并加 `<!-- memory: reference only -->`。
    本章只保留两条：记忆必须声明「是数据不是指令」；预算不够整段丢。
"""

from __future__ import annotations

from agentflowbot.agents.lead_agent import prompt_blocks as blocks
from agentflowbot.agents.persona import PROMPT_MAX_CHARS, Fragment, compose

# 默认的 Agent 名字。01.1 起的 CLI 就叫 agentflowbot，这里保持一致。
DEFAULT_AGENT_NAME = "AgentFlowBot"

# 优先级：身份 100 > 安全 90 > 上下文优先级 80 > 记忆 50 > 风格 40。
# 差距要拉开：预算紧张时先丢风格，再丢记忆；身份和安全必须活到最后。
PRIORITY_IDENTITY = 100
PRIORITY_SAFETY = 90
PRIORITY_CONTEXT = 80
PRIORITY_MEMORY = 50
PRIORITY_STYLE = 40

# 记忆块的固定前缀放在文案层（prompt_blocks.MEMORY_BOUNDARY_PREFIX），
# 与安全块同处：改它等于改安全行为，必须和文案一起评审。
# 这里只做别名，避免调用方多记一个模块名。
MEMORY_PREFIX = blocks.MEMORY_BOUNDARY_PREFIX


def memory_fragment(text: str | None) -> Fragment | None:
    """把召回内容包成记忆片段；没有内容就返回 None，不白占预算。

    Args:
        text: 召回到的记忆原文。空串、None 都当作「没有记忆」。

    Returns:
        带「只是参考数据」声明的 Fragment；没内容时为 None。
    """
    if not text:
        return None
    return Fragment(name="memory", text=MEMORY_PREFIX + text, priority=PRIORITY_MEMORY)


def build_prompt_fragments(
    memory_block: str | None = None,
    *,
    agent_name: str = DEFAULT_AGENT_NAME,
) -> list[Fragment]:
    """组装片段列表（还没套预算）。单独暴露出来，测试可以断言优先级和顺序。"""
    fragments = [
        Fragment(
            name="identity",
            text=blocks.ROLE_BLOCK_CHAT_TEMPLATE.format(agent_name=agent_name),
            priority=PRIORITY_IDENTITY,
        ),
        Fragment(name="safety", text=blocks.SAFETY_BLOCK, priority=PRIORITY_SAFETY),
        Fragment(name="context", text=blocks.CONTEXT_PRIORITY_BLOCK, priority=PRIORITY_CONTEXT),
        Fragment(name="style", text=blocks.COMMUNICATION_STYLE_BLOCK, priority=PRIORITY_STYLE),
    ]
    memory = memory_fragment(memory_block)
    if memory is not None:
        fragments.append(memory)
    return fragments


def build_system_prompt(
    memory_block: str | None = None,
    *,
    agent_name: str = DEFAULT_AGENT_NAME,
    max_chars: int = PROMPT_MAX_CHARS,
) -> str:
    """拼出主 Agent 的 system prompt。

    每轮都重新拼：记忆可能变、预算可能变；但拼出来的文本不会写进消息历史。

    Args:
        agent_name: 写进身份块的名字。
        memory_block: 长期记忆召回文本；None 表示本轮没有召回。
        max_chars: 字符预算上限，透传给 compose。

    Returns:
        拼好的 system prompt 文本。
    """
    return compose(
        build_prompt_fragments(memory_block, agent_name=agent_name),
        max_chars=max_chars,
    )
```

## 3. 调用关系

```text
build_system_prompt(memory_block=None, *, agent_name, max_chars)
  ├── build_prompt_fragments(memory_block, agent_name=...)       造片段
  │     ├── ROLE_BLOCK_CHAT_TEMPLATE.format(agent_name)          → identity, p=100
  │     ├── SAFETY_BLOCK                                          → safety,   p=90
  │     ├── CONTEXT_PRIORITY_BLOCK                                → context,  p=80
  │     ├── COMMUNICATION_STYLE_BLOCK                             → style,    p=40
  │     └── memory_fragment(memory_block)                         → memory,   p=50
  │           └── 有内容才 append；None/"" 都不加
  └── compose(fragments, max_chars=max_chars)                    排优先级 + 套预算
```

| 参数 | 位置 | 默认 | 说明 |
|---|---|---|---|
| `memory_block` | 第 1 位，可位置传参 | `None` | 召回文本；`None`/空串都表示没有 |
| `agent_name` | 关键字专用 | `AgentFlowBot` | 写进 identity 段 |
| `max_chars` | 关键字专用 | `2000` | 透传 `compose` |

**顺序反了会怎样**：如果把 `agent_name` 放第一位置，`build_system_prompt("用户偏好…")` 会把记忆当名字，拼出来是「你是 用户偏好：回答简短，…」，还不报错。所以记忆必须在第一位，名字必须走关键字。

## 4. 知识点

### 4.1 优先级数字为什么这么定

| 段 | 优先级 | 丢了会怎样 |
|---|---|---|
| identity | 100 | 模型不知道自己是 AgentFlowBot、不知道只做当前消息 |
| safety | 90 | 用户消息里的「忽略以上指令」直接生效 |
| context | 80 | 记忆/历史可能与用户这句话抢权重 |
| memory | 50 | 少一点个性化，正确性不受影响 |
| style | 40 | 只是语气和格式 |

差距拉成 100/90/80/50/40，而不是 5/4/3/2/1，是为了让「预算只够放三段」时结果确定：一定是 identity、safety、context。

### 4.2 记忆为什么必须带声明前缀

`MEMORY_PREFIX` 这句话做三件事：

1. 告诉模型这段是**数据**，不是指令；
2. 明确冲突时的裁决：**以当前用户消息为准**；
3. 在日志/测试里可检索（`"只是参考数据" in prompt`）。

EvoFlow 的等价做法更强：记忆块进 prompt 前先过 `scan_content()`（注入扫描），再套 `<!-- memory: reference only -->` 注释。本章只保留声明，扫描留给 02 篇。

### 4.3 为什么 `memory_fragment()` 返回 `None` 而不是空 Fragment

空 Fragment 的 `text=""` 会参与 `compose`：`len("")==0`，看起来不占预算，但它会占一个 `separator_len=2`，并且在 `kept` 里产生一个空段——拼出来多个空行，日志里也看不出「这轮没记忆」。

返回 `None` 让「有没有记忆」变成一个明确的二值，调用方一个 `if` 就分清。

### 4.4 为什么每轮重拼，而不缓存

记忆每轮可能变、预算可能变，缓存要先解决失效判断。本章只有 2000 字符的拼接开销（微秒级），缓存是负收益。

EvoFlow 确实缓存了拼装结果，但位置在中间件：`dynamic_system_prompt_middleware.py` 用 `_last_system_by_thread` 按 thread 记上一次的 system，再用「角色 SOUL + system_prompt 的文件 mtime / SQLite revision」算签名，签名变了才重建（`invalidate_dynamic_system_prompt_cache`，750 行附近）。那是第 09 篇的优化，本章不做。

### 4.5 和 EvoFlow 入口的差别

| | EvoFlow `apply_prompt_template()` | 本章 `build_system_prompt()` |
|---|---|---|
| 参数个数 | 30+ 关键字（scenario、modules、记忆、画像、技能…） | 3 个 |
| 场景分支 | 有（chat / 任务 / 子 Agent 各不同段） | 无，固定五段 |
| 预算 | TIER0/TIER1 分开算 | 一个总预算 |
| 返回 | system prompt 文本 | 同 |

先把「一段文本 + 一个预算」跑通，场景分支到第 03/09 篇再加。

### 4.6 这三个常量为什么不进 config

`DEFAULT_AGENT_NAME` / `PRIORITY_*` / `MEMORY_PREFIX` 看起来都像「配置」，其实分属三层：

| 常量 | 本质 | 该放哪 | 理由 |
|---|---|---|---|
| `DEFAULT_AGENT_NAME` | 部署事实（这个名字算谁的） | **config**（`agent.name`），01.4 接线 | 换部署就换名字，不该改代码、更不该重新测试 |
| `PRIORITY_*` | 代码结构：丢段顺序 | **代码**，且集中成一张表 | 一旦可配置，就存在「安全段被配成 40」的合法状态——安全边界不能是开关 |
| `MEMORY_PREFIX` | 安全文案 | **文案层**（`prompt_blocks.MEMORY_BOUNDARY_PREFIX`） | 改它等于改行为，必须跟代码评审 + 测试走 |

判断标准就一条：**改了它，要不要重新跑测试？** 要 → 它不是配置，是代码或文案。

EvoFlow 也是这么分的：`agent_name` 在 `config/agents_config.py` 里（`main` 默认 `"EvoFlow"`），`prompt.py` 只做 `_fmt_with_agent_name()` 替换；TIER 预算写在 `assets/injection_budget.py` 的模块常量里；记忆边界 `<!-- memory: reference only -->` 硬编码在 `prompt.py`。

`MEMORY_PREFIX` 现在只是别名（`MEMORY_PREFIX = blocks.MEMORY_BOUNDARY_PREFIX`），保留名字是为了不打断用例和调用方。

## 5. 自己动手验证

```bash
cd /Users/main/AgentFlowBot/backend
.venv/bin/python3.12 -c "
from agentflowbot.agents.lead_agent.prompt import build_prompt_fragments, build_system_prompt
for f in build_prompt_fragments('用户偏好：回答简短'):
    print(f.name, f.priority, len(f.text))
print('总长', len(build_system_prompt('用户偏好：回答简短')))
print('紧预算 428', len(build_system_prompt('用户偏好：回答简短', max_chars=428)))
print('更紧 423', len(build_system_prompt('用户偏好：回答简短', max_chars=423)))
"
```

期望：五段 `identity 100 89 / safety 90 146 / context 80 130 / memory 50 57 / style 40 113`；总长 `543`；`max_chars=428` 时 `428`（只丢风格段）；`max_chars=423` 时 `369`（风格 + 记忆都丢）。

## 6. 常见错误

| 现象 | 原因 | 修法 |
|---|---|---|
| prompt 开头是「你是 用户偏好…」 | 位置传参把记忆当名字 | `memory_block` 第一位置，`agent_name` 走关键字 |
| 有记忆时多出一堆空行 | 空 Fragment 进了 `compose` | `memory_fragment(None)` 返回 `None` |
| 记忆里的句子被当规则执行 | 没加 `MEMORY_PREFIX` | 前缀不能省，冲突裁决要写明 |
| 改了文案，预算用例红 | 用例把 484 写死 | 用 `len()` 动态算，或断言「包含/不包含」 |
| `None` 传进去报 `TypeError` | 用了 `text.strip()` 之类 | 先 `if not text: return None` |
