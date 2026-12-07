# 目录：public/my-agent-flow-v2/labs/；文件：public/my-agent-flow-v2/labs/lab05.py
"""Remember a confirmed preference inside a named scope."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Preference:
    value: str
    source: str


class Memory:
    def __init__(self):
        self.entries: dict[tuple[str, str, str], Preference] = {}

    def remember(self, workspace: str, user: str, key: str, record: Preference) -> None:
        self.entries[workspace, user, key] = record

    def recall(self, workspace: str, user: str, key: str) -> Preference | None:
        return self.entries.get((workspace, user, key))


if __name__ == "__main__":
    memory = Memory()
    memory.remember("docs", "lin", "style", Preference("brief", "turn-1"))
    assert memory.recall("docs", "lin", "style") == Preference("brief", "turn-1")
    assert memory.recall("docs", "mei", "style") is None
    memory.remember("docs", "lin", "style", Preference("detailed", "turn-2"))
    assert memory.recall("docs", "lin", "style") == Preference("detailed", "turn-2")
    print("OK 05: scoped preference, provenance, replacement")
