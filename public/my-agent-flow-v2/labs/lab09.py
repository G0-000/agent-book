# 目录：public/my-agent-flow-v2/labs/；文件：public/my-agent-flow-v2/labs/lab09.py
"""Check scoped access before encoding durable events for SSE."""
import json
from dataclasses import dataclass

from lab04 import EventStore


@dataclass(frozen=True)
class Actor:
    user: str
    workspaces: frozenset[str]


def authorize(actor: Actor, workspace: str) -> None:
    if workspace not in actor.workspaces:
        raise PermissionError("workspace access denied")


def run_key(actor: Actor, workspace: str, run_id: str) -> str:
    return json.dumps([workspace, actor.user, run_id])


def stream(
    store: EventStore, actor: Actor, workspace: str, run_id: str, after: int = 0
) -> list[str]:
    authorize(actor, workspace)
    rows = store.replay(run_key(actor, workspace, run_id), after)
    return [f"id: {sequence}\nevent: {kind}\ndata: {json.dumps(body)}\n\n"
            for sequence, kind, body in rows]


if __name__ == "__main__":
    from pathlib import Path
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as directory:
        store = EventStore(Path(directory) / "events.db")
        reader = Actor("lin", frozenset({"docs"}))
        store.commit(run_key(reader, "docs", "r1"), [("answer", "line\nnext"), ("done", "")])
        peer = Actor("mei", frozenset({"docs"}))
        assert stream(store, peer, "docs", "r1") == []
        assert stream(store, reader, "docs", "r1") == [
            'id: 1\nevent: answer\ndata: "line\\nnext"\n\n',
            'id: 2\nevent: done\ndata: ""\n\n',
        ]
        assert stream(store, reader, "docs", "r1", after=1)[0].startswith("id: 2\n")
        try:
            stream(store, reader, "ops", "r1")
        except PermissionError:
            pass
        else:
            raise AssertionError("cross-workspace reads must fail")
    print("OK 09: authorization, SSE framing, replay")
