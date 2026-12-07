# 目录：public/my-agent-flow-v2/labs/；文件：public/my-agent-flow-v2/labs/lab10.py
"""Combine a scoped scheduled knowledge digest and resumable delivery."""
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from lab01 import run_agent
from lab02 import pack
from lab03 import WorkspaceReader
from lab04 import EventStore
from lab05 import Memory, Preference
from lab06 import Evidence, retrieve, split
from lab07 import Step, execute
from lab08 import Claims
from lab09 import Actor, authorize, run_key, stream


def digest(root: Path, actor: Actor, workspace: str, now: datetime, memory: Memory) -> list[str]:
    authorize(actor, workspace)
    if now.utcoffset() is None:
        raise ValueError("use a timezone-aware timestamp")
    run_id = now.astimezone(UTC).replace(second=0, microsecond=0).isoformat()
    store = EventStore(root / "events.db")
    claims = Claims(root / "claims.db")
    if not claims.claim(json.dumps([workspace, actor.user, "digest"]), now):
        return []

    reader = WorkspaceReader(root, {"release"})
    preference = memory.recall(workspace, actor.user, "style")
    style = preference.value if preference else "plain"

    def search(_: dict[str, object]) -> Evidence | None:
        document = reader.read("release")
        if reader.audit[-1][1] != "allowed":
            return None
        return retrieve("tests", split("release.txt", document))

    def draft(inputs: dict[str, object]) -> str:
        evidence = inputs["search"]
        if not isinstance(evidence, Evidence):
            return "No matching evidence."
        messages = pack(f"Style: {style}", [], "release", limit=100)
        result = run_agent(messages, {"read_note": lambda _: evidence.text})
        return f"{style}: {result.text} [{evidence.source} ¶{evidence.paragraph}]"

    result = execute({"search": Step((), search), "draft": Step(("search",), draft)})
    store.commit(run_key(actor, workspace, run_id), [("answer", str(result["draft"])), ("done", "")])
    return stream(store, actor, workspace, run_id)


if __name__ == "__main__":
    instant = datetime.fromisoformat("2026-11-29T09:00:00+09:00")
    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "release.txt").write_text(
            "Install dependencies.\n\nRun tests before publishing.", encoding="utf-8"
        )
        memory = Memory()
        memory.remember("docs", "lin", "style", Preference("brief", "turn-1"))
        actor = Actor("lin", frozenset({"docs"}))
        frames = digest(root, actor, "docs", instant, memory)
        assert "brief: [c1] Run tests before publishing. [release.txt" in frames[0]
        assert frames[1].startswith("id: 2\nevent: done")
        assert digest(root, actor, "docs", instant, memory) == []
        store = EventStore(root / "events.db")
        assert stream(store, actor, "docs", instant.astimezone(UTC).isoformat(), after=1) == frames[1:]
        (root / "release.txt").unlink()
        missing = digest(root, actor, "docs", instant.replace(minute=1), memory)
        assert "No matching evidence." in missing[0]
        try:
            digest(root, actor, "ops", instant, memory)
        except PermissionError:
            pass
        else:
            raise AssertionError("unauthorized digest must be rejected")
    print("OK 10: cited digest, duplicate slot, replay, missing evidence, access denied")
