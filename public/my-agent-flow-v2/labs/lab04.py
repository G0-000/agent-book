# 目录：public/my-agent-flow-v2/labs/；文件：public/my-agent-flow-v2/labs/lab04.py
"""Commit terminal events and replay them with a per-run cursor."""
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


class EventStore:
    def __init__(self, database: Path):
        self.database = database
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS events ("
                "run_id TEXT, sequence INTEGER, kind TEXT, body TEXT, "
                "PRIMARY KEY (run_id, sequence))"
            )

    def commit(self, run_id: str, events: list[tuple[str, str]]) -> None:
        rows = [(run_id, sequence, kind, body)
                for sequence, (kind, body) in enumerate(events, start=1)]
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.executemany("INSERT INTO events VALUES (?, ?, ?, ?)", rows)

    def replay(self, run_id: str, after: int = 0) -> list[tuple[int, str, str]]:
        with closing(sqlite3.connect(self.database)) as connection:
            return connection.execute(
                "SELECT sequence, kind, body FROM events "
                "WHERE run_id = ? AND sequence > ? ORDER BY sequence",
                (run_id, after),
            ).fetchall()


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        database = Path(directory) / "events.db"
        EventStore(database).commit("r1", [("answer", "Ready"), ("done", "")])
        restarted = EventStore(database)
        assert restarted.replay("r1", after=1) == [(2, "done", "")]
        assert restarted.replay("r2") == []
    print("OK 04: persisted events, restart, cursor")
