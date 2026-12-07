# 目录：public/my-agent-flow-v2/labs/；文件：public/my-agent-flow-v2/labs/lab06.py
"""Split paragraph fixtures and retrieve evidence with source references."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Evidence:
    source: str
    paragraph: int
    text: str


def split(source: str, text: str) -> list[Evidence]:
    return [Evidence(source, number, paragraph.strip())
            for number, paragraph in enumerate(text.split("\n\n"), start=1)
            if paragraph.strip()]


def terms(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold()))


def retrieve(question: str, entries: list[Evidence]) -> Evidence | None:
    query = terms(question)
    if not entries:
        return None
    hit = max(entries, key=lambda entry: len(query & terms(entry.text)))
    return hit if query & terms(hit.text) else None


if __name__ == "__main__":
    entries = split("release.md", "Install dependencies.\n\nRun tests before publishing.")
    assert retrieve("tests", entries) == Evidence(
        "release.md", 2, "Run tests before publishing."
    )
    assert retrieve("vacation", entries) is None
    print("OK 06: evidence citation and no-match case")
