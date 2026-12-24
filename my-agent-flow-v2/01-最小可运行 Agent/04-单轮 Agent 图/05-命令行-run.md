# 05 命令行-run

| 项 | 值 |
|---|---|
| 代码路径 | `backend/packages/harness/agentflowbot/cli/main.py`（`run` 子命令） |
| 文件角色 | 新增一个入口，让「走图」能从命令行发生 |
| 被谁调用 | `main()`；`tests/config/test_ch01_04_06_cli.py` |
| 依赖 | `build_graph`、`run_once`、`build_system_prompt` |
| 对应 EvoFlow | `app/gateway` 的 chat 入口（HTTP，不是 CLI） |
| 本章位置 | CLI 在 01.2 已有 `ask`/`history`；本章只加 `run` |

## 1. 它解决什么问题

`ask` 是 01.1 的裸调用：`model.invoke()` 一行。本章有了图，必须有一条**走图**的入口，否则「工具循环」「流式」都只能靠测试验证，命令行永远看不到。

加子命令而不是改 `ask` 的行为：`ask` 的语义已经被 01.1 的用例钉死，改它等于让老用户的行为变。

## 2. 代码（本章只加这几处）

**片段，不是完整文件**：CLI 之后会被 01.5（`tools=`）和 01.6（`stream` 子命令）继续改，完成本章先按以下四步更新 01.2 的文件。完成 01.5 后，01.6 的阶段版本见 [01.6 的《04 命令行-stream》](../06-流式输出、重试与中断/04-命令行-stream.md)。

**① 导入**

```python
from agentflowbot.agents.lead_agent.graph import build_graph, run_once
from agentflowbot.agents.lead_agent.prompt import build_system_prompt
```

**② 解析器里加子命令**（`build_parser()` 内，`history` 之前）

```python
run = sub.add_parser("run", help="走单轮 Agent 图，打印回答（01.4 起）")
run.add_argument("prompt", help="要发给模型的话")
run.add_argument("--model", default=None, help="用哪个模型条目；不填按 primary_model")
run.add_argument("--config", default=None, help="配置文件路径；不填按四级查找")
```

**③ 执行函数**

```python
def run_agent(prompt: str, model_name: str | None, config_path: str | None) -> int:
    """走图跑一轮问答。和 run_ask 的唯一区别：经过 build_graph()，不是裸 invoke。"""
    try:
        config = load_app_config(config_path)
        model = create_chat_model(config=config, name=model_name)
        # 每轮重拼 system（01.3 的约定）；图的节点在调用前临时插进去
        graph = build_graph(model, system_prompt=build_system_prompt())
        answer = run_once(graph, prompt)
    except (FileNotFoundError, RuntimeError, StopIteration, IndexError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    print(answer)
    return 0
```

**④ 分发**

```python
if args.command == "run":
    return run_agent(args.prompt, args.model, args.config)
```

01.5 会在第 ③ 段加一个参数：`build_graph(..., tools=default_registry())`。

保存本章的 CLI 测试到 backend/tests/config/test_ch01_04_06_cli.py；01.6 再扩展此文件。

```python
from pathlib import Path

from agentflowbot.cli.main import main


def _cfg(tmp_path: Path) -> str:
    p = tmp_path / "config.yaml"
    p.write_text("models:\n  - {name: s, model: m, vendor: stub}\n", encoding="utf-8")
    return str(p)


def test_run_goes_through_graph(tmp_path, capsys):
    """run 走图（不是裸 invoke）：stub 回显，退出码 0。"""
    code = main(["run", "你好", "--config", _cfg(tmp_path)])
    assert code == 0
    assert "echo: 你好" in capsys.readouterr().out
```

在 backend/Makefile 末尾追加：

```make
run:
	$(PY) -m agentflowbot run "$(q)" --config $(config) $(if $(model),--model $(model))
```

## 3. 调用关系

```text
main(argv)
  └── build_parser().parse_args()
        └── run_agent(prompt, model, config)
              ├── load_app_config(config)      四级查找 config.yaml
              ├── create_chat_model(...)       stub 或 ChatOpenAI
              ├── build_system_prompt()        01.3：484 字符的四段规则
              ├── build_graph(model, system_prompt=...)   01.4：一个节点
              └── run_once(graph, prompt) → print
```

| 参数 | 来源 | 缺省行为 |
|---|---|---|
| `prompt` | 位置参数 | 必填 |
| `--model` | argparse | 按 `primary_model` |
| `--config` | argparse | 四级查找（参数 → 环境变量 → cwd → 上一级） |

## 4. 知识点

### 4.1 为什么 `run` 不复用 `run_ask`

`run_ask` 里有落库逻辑（`--thread`），而且直接 `model.invoke()`。让 `run` 复用它会变成「一个函数两套语义」。宁可多一个函数，也不要一个函数里两套分支。

### 4.2 错误只捕五类

`FileNotFoundError`（配置路径）、`RuntimeError`（vendor 未知 / 缺 SDK）、`StopIteration`（条目名不存在）、`IndexError`（模型列表为空）、`ValueError`（图没产出 AI 消息）。这五类是使用者能自己修的；其他异常让它抛栈，因为那是 bug。

### 4.3 退出码的约定

0 成功、1 使用者错误、2 argparse 参数错误。脚本靠返回码判断，不靠解析 stdout。

## 5. 自己动手验证

```bash
cd AgentFlowBot/backend
make run q="你好"                                  # echo: 你好
make run q="你好" model=offline                       # 指定条目
.venv/bin/python3.12 -m agentflowbot run "x" --config /nope.yaml; echo "exit=$?"   # exit=1
```

## 6. 常见错误

| 现象 | 原因 | 修法 |
|---|---|---|
| `unrecognized arguments` | 子命令名写错（`ask` vs `run`） | `run` 才是走图 |
| `exit=1` 且 stderr 只有一行 | 正常：五类可修错误之一 | 按提示改配置 |
| `make run` 打出 `echo:` | `primary_model` 是 stub | 正常；换 `--model` 指向真条目 |
| 改了 `run` 导致 `ask` 用例红 | 动了共用代码（parser 结构） | `ask` 的参数别动，只加新子命令 |
