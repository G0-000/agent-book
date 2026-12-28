"""核对第二工程各章的路线、实际执行日志、传入 pytest 的测试范围和源码。

用法：python3 scripts/check_course_routes.py <本次复验的 reader 目录> <输出 JSON>
输入由逐章复建产生。不会运行项目末态来推算过去章节的结果。
"""
import argparse
import csv
import hashlib
import json
import re
import shlex
import xml.etree.ElementTree as ET
from pathlib import Path

BOOK = Path(__file__).resolve().parents[1] / "my-agent-flow-v2"
INDEX_DIR = BOOK / "00-总览/过程记录"
BASH = re.compile(r"^\x60{3}bash\n(.*?)^\x60{3}$", re.MULTILINE | re.DOTALL)
STAGE = re.compile(r"^## (\d{2}\.\d+) (.+?) \{#(stage-[\d-]+)\}$", re.MULTILINE)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked_run(reader, label, command):
    log = reader / f"{label}.log"
    text = log.read_text()
    require("$ " + shlex.join(command) + "\n" in text, f"{log}: 命令有差异")
    require(text.rstrip().endswith("exit=0"), f"{log}: 执行失败")
    counts = re.findall(r"\b(\d+) passed\b", text)
    require(counts, f"{log}: 缺少实跑结果")
    xml = reader / "cases" / f"{label}.xml"
    cases = ET.parse(xml).findall(".//testcase")
    ids = {(case.attrib["classname"], case.attrib["name"]) for case in cases}
    require(len(ids) == len(cases) == int(counts[-1]), f"{xml}: 实跑项与日志有差异")
    require(all(not list(case) for case in cases), f"{xml}: 含跳过或失败项")
    return ids, {"command": shlex.join(command), "passed": len(ids), "exit": 0,
                 "log": log.name, "log_sha256": digest(log), "cases_sha256": digest(xml)}


def stage_key(stage):
    return tuple(map(int, stage.split(".")))


def validate(reader):
    reader = reader.resolve()
    pages = {f"{p.parents[1].name[:2]}.{int(p.parent.name[:2])}": p
             for p in BOOK.glob("[0-9][0-9]-*/[0-9][0-9]-*/README.md")
             if 7 <= int(p.parents[1].name[:2]) <= 10}
    stages = sorted(pages, key=stage_key)
    history = [json.loads(line) for line in (reader / "test-history.jsonl").read_text().splitlines()]
    require([item["stage"] for item in history] == ["base", *stages], "逐章复建顺序有差异")
    require(all(not item["removed"] for item in history), "先前测试或断言在后章缺失")
    index = (INDEX_DIR / "逐章验证入口.md").read_text()
    headings = list(STAGE.finditer(index))
    require([h[1] for h in headings] == stages, "验证入口的章节缺失、重复或乱序")
    [cumulative] = BASH.findall(index[:headings[0].start()])
    require(cumulative.strip() == "uv run pytest -q", "累计命令必须运行当章全集")
    route = (INDEX_DIR / "工程路线与知识依赖.md").read_text()
    found_rows = re.findall(r"^\| \[((?:07|08|09|10)\.\d+) .+$", route, re.MULTILINE)
    require(found_rows == stages, "路线表缺行、重复或乱序")
    with (reader / "mapping.csv").open() as f:
        mapping = list(csv.DictReader(f))
    for row in mapping:
        md = BOOK / row["page"]
        require(digest(md) == row["page_sha256"], f"{md}: 建课来源变化")
        lines = md.read_text().splitlines(keepends=True)
        pos = int(row["line"]) - 1
        fence = re.match(r"^(\x60{3,})", lines[pos])[1]
        end = next(i for i in range(pos + 1, len(lines)) if lines[i].strip() == fence)
        block = hashlib.sha256("".join(lines[pos + 1:end]).encode()).hexdigest()
        require(block == row["block_sha256"], f"{md}:{pos+1}: 代码块有差异")

    state = {row["target"]: row["after"] for row in mapping if row["stage"] == "base"}
    results = []
    for i, heading in enumerate(headings):
        stage, title, anchor = heading.groups()
        end = headings[i+1].start() if i+1 < len(headings) else index.index("\n## 学完")
        section = index[heading.end():end]
        page = pages[stage]
        card = page.with_name(f"学习卡-{stage}.md")
        target, selection = BASH.findall(section)
        require(BASH.findall(card.read_text()) == [selection], f"{stage}: 卡片原命令有差异")
        [row] = [s for s in route.splitlines() if s.startswith(f"| [{stage} ")]
        paths = [token for token in shlex.split(target) if token.startswith("tests/")]
        require(paths and [Path(p).stem for p in paths] == re.findall(r"\x60(test_\w+)\x60", row),
                f"{stage}: 路线表和定向文件有差异")
        require(f"逐章验证入口.md#{anchor}" in row, f"{stage}: 锚点有差异")
        stage_rows = [r for r in mapping if r["stage"] == stage]
        for entry in stage_rows:
            path = entry["target"]
            require(state.get(path, "") == entry["before"], f"{stage}: 文件前序摘要有差异 {path}")
            state[path] = entry["after"]
        snapshot = json.loads((reader / "states" / f"{stage}.json").read_text())
        require(state == snapshot, f"{stage}: 文件写入映射与当章实际文件有差异")
        impl = re.search(r"\*\*仿写入口\*\*　\x60([^\x60]+)\x60", section)[1]
        require(all(p in state for p in [impl, *paths]), f"{stage}: 入口文件尚未创建")
        card_log = re.search(r"\x60([\d.]+-card-\d+)\.log\x60", section)[1]
        runs = [(stage + "-target", shlex.split(target)),
                (card_log, ["bash", "-eu", "-o", "pipefail", "-c", selection]),
                (stage + "-all", shlex.split(cumulative))]
        reports = [checked_run(reader, label, args) for label, args in runs]
        (focused, _), (selected, _), (all_cases, _) = reports
        require(selected <= focused <= all_cases, f"{stage}: 卡片、定向、累计用例集合不包含")
        require(("覆盖同一组用例" in section) == (selected == focused), f"{stage}: 选例范围有差异")
        expected_route = re.search(r"定向 (\d+) 项，卡片 (\d+) 项，累计 (\d+) 项", row)
        actual = [len(cases) for cases, _ in reports]
        require(expected_route and list(map(int, expected_route.groups())) == actual,
                f"{stage}: 路线通过数有差异，实跑 {actual}")
        require([int(n) for n in re.findall(r"预期 (\d+) 项", section)] == actual,
                f"{stage}: 入口通过数有差异，实跑 {actual}")
        for label, _ in runs:
            require(f"\x60{label}.log\x60" in section, f"{stage}: 缺少日志 {label}")
        results.append({"stage": stage, "topic": title, "chapter": str(page.relative_to(BOOK)),
                        "chapter_sha256": digest(page), "card_sha256": digest(card),
                        "implementation": impl, "implementation_sha256": snapshot[impl],
                        "test_files": {p: snapshot[p] for p in paths},
                        "same_selection": focused == selected, "runs": [info for _, info in reports]})
    # 最后一次快照还要对照实际文件，防止后续手改脱离逐章记录。
    backend = reader / "my-agent-flow/backend"
    for target, checksum in state.items():
        require(digest(backend / target) == checksum, f"末章文件与写入记录有差异: {target}")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reader", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    results = validate(args.reader)
    args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    print(f"{len(results)} 章的验证入口、执行日志、用例范围与源码摘要一致。")
