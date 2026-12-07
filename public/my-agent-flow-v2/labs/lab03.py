# 目录：public/my-agent-flow-v2/labs/；文件：public/my-agent-flow-v2/labs/lab03.py
"""Validate a tool input, apply a policy, and record the decision."""
from pathlib import Path
from tempfile import TemporaryDirectory


class WorkspaceReader:
    def __init__(self, root: Path, allowed_notes: set[str]):
        self.root = root.resolve()
        self.allowed_notes = allowed_notes
        self.audit: list[tuple[str, str]] = []

    def read(self, note: str) -> str:
        if note not in self.allowed_notes:
            self.audit.append((note, "denied"))
            return "ERROR: denied"
        path = (self.root / f"{note}.txt").resolve()
        if not path.is_relative_to(self.root):
            self.audit.append((note, "denied"))
            return "ERROR: denied"
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            self.audit.append((note, "unavailable"))
            return "ERROR: unavailable"
        self.audit.append((note, "allowed"))
        return content


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "release.txt").write_text("Run tests before publishing", encoding="utf-8")
        reader = WorkspaceReader(root, {"release", "missing"})
        assert reader.read("release") == "Run tests before publishing"
        assert reader.read("draft") == "ERROR: denied"
        assert reader.read("missing") == "ERROR: unavailable"
        assert reader.audit == [("release", "allowed"), ("draft", "denied"), ("missing", "unavailable")]
    print("OK 03: tool policy and audit")
