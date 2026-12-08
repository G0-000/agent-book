# 第 10.3 章　发布、回归与运维



[章节目录](../README.md#章节) · [agent_learning · 版本、产物与回归](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/03_containerization.md)

**知识点**　构建围绕可追溯版本、依赖和输出。回归报告把关键测试、版本来源与可回滚产物一起记录。

**动手观察**　把本地构建作为演习，记录版本源、制品与校验和应在哪里产生；沿原仓发布说明对照 CI 与更新清单。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

把代码回归、打包验证和运行期排查做成可复现的发布记录。

- 测试通过反映某一提交的覆盖。
- 发版还要验证构建、包启动、数据兼容和回滚。
- 运维需要保留版本、日志和错误阶段。

## 2. 最小调用链

从 EvoFlow RELEASE.md 查版本和构建入口，再读工作流、backend/packaging 和 docker；沿 09.6 连接用量、健康与诊断。

**EvoFlow 阅读顺序**

1. [`RELEASE.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/RELEASE.md)
2. [`.github/workflows`](https://github.com/EvovexAI/EvoFlow/tree/ad05f276b3f6682366c944776e609924ff4ac47c/.github/workflows)
3. [EvoFlow 实现说明](https://github.com/EvovexAI/EvoFlow/tree/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packaging)
4. [`docker`](https://github.com/EvovexAI/EvoFlow/tree/ad05f276b3f6682366c944776e609924ff4ac47c/docker)

| 环节 | 在源码里核对什么 |
|---|---|
| 版本来源 | 桌面版本号从 `evopanel/VERSION` 进入构建准备步骤。[VERSION](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/evopanel/VERSION) |
| 安装包与校验 | Windows 工作流构建安装包，生成 SHA-256 并把制品上传到发行页。[构建与制品步骤](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/.github/workflows/release-windows-public.yml#L155-L196) |
| 客户端更新 | 发布说明描述何时刷新更新清单以及客户端读取顺序。[发版说明](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/RELEASE.md) |

### 本章实现：03-发布、回归与运维 {#implementation}

在 `my-agent-flow/backend/tests/chapters/test_demos.py` 先列出六个离线脚本与输出前缀，并写入隔离的 stub YAML；再用参数化子进程测试检查退出码和首行。运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_demos.py tests/chapters/test_ch13_01_e2e.py -q`，确认模型冒烟输出以 `echo:` 开头，其余五个以 `OK:` 开头。


my-agent-flow/backend/tests/chapters/test_demos.py

```python
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = BACKEND_DIR / "scripts"
CASES = [
    ("ch01_model_smoke.py", "echo:"),
    ("ch01_agent_loop.py", "OK:"),
    ("ch02_context_demo.py", "OK:"),
    ("ch03_tool_demo.py", "OK:"),
    ("ch04_checkpoint_demo.py", "OK:"),
    ("ch05_memory_demo.py", "OK:"),
]
STUB_CONFIG = """\
log_level: info
primary_model: local
models:
  - name: local
    vendor: stub
    use: myagentflow.models.providers.stub:StubChatModel
    model: stub
    temperature: 0.0
checkpointer:
  type: memory
storage:
  backend: sqlite
  sqlite_path: data/app/test.sqlite
"""


def test_demo_script_runs(script_name: str, prefix: str, tmp_path: Path) -> None:
    """子进程运行演示脚本：退出码 0，且首行以约定前缀开头。"""
    config_path = tmp_path / "config.yaml"
    config_path.write_text(STUB_CONFIG, encoding="utf-8")

    env = os.environ.copy()
    env["MYAGENTFLOW_CONFIG_PATH"] = str(config_path)
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / script_name)],
        check=False,
        cwd=BACKEND_DIR,
        env=env,
        input="你好\n",
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    first_line = proc.stdout.splitlines()[0] if proc.stdout.splitlines() else ""
    assert first_line.startswith(prefix), f"首行={first_line!r} 期望前缀={prefix!r}"
```

## 3. 仿写与练习

在临时环境先执行仿写回归，然后执行六个离线演示的测试入口。记录提交、依赖、命令、日志和退出码，另给安装包写一份启动和旧数据回读用例。

仿写代码对照见 [`t:test_demos.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_demos.py)、[`t:test_ch13_01_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch13_01_e2e.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_demos.py tests/chapters/test_ch13_01_e2e.py -q
```

离线测试通过可证明教学基线。发行验收还需要真实构建物的冷启动、升级和回滚结果。

## 5. 完整化

本课程复验仿写代码与演示。EvoFlow 的安装包、桌面自动更新和容器发布由其版本与打包流程追踪。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
