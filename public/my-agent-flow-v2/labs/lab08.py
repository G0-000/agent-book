# 目录：public/my-agent-flow-v2/labs/；文件：public/my-agent-flow-v2/labs/lab08.py
"""Atomically claim one UTC minute slot per task."""
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory


class Claims:
    def __init__(self, database: Path):
        self.database = database
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS claims ("
                "task TEXT, slot TEXT, PRIMARY KEY (task, slot))"
            )

    def claim(self, task: str, now: datetime) -> bool:
        if now.utcoffset() is None:
            raise ValueError("use a timezone-aware timestamp")
        slot = now.astimezone(UTC).replace(second=0, microsecond=0).isoformat()
        with closing(sqlite3.connect(self.database)) as connection, connection:
            result = connection.execute("INSERT OR IGNORE INTO claims VALUES (?, ?)", (task, slot))
            return result.rowcount == 1


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        database = Path(directory) / "schedule.db"
        instant = datetime.fromisoformat("2026-11-29T09:00:12+09:00")
        assert Claims(database).claim("digest", instant)
        assert not Claims(database).claim("digest", instant.astimezone(UTC))
        assert Claims(database).claim("digest", instant.replace(minute=1))
    print("OK 08: time zone normalization and durable slot claim")
