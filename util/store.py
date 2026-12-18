"""Persist configuration and conversion work independently of the HTTP process."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Self

from .migrate import upgrade


class Store:
    def __init__(self: Self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        upgrade(self.path)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("UPDATE conversions SET state='queued',progress=0 WHERE state='converting'")

    @contextmanager
    def connect(self: Self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def read(self: Self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql, args)]

    def write(self: Self, sql: str, args: tuple[Any, ...] = ()) -> int | None:
        with self.connect() as db:
            return db.execute(sql, args).lastrowid

    def jobs(self: Self) -> list[dict[str, Any]]:
        return self.read("""SELECT j.*,p.language,p.script,p.values_json,p.name AS provider_name FROM jobs j
                            LEFT JOIN providers p ON p.id=j.provider_id ORDER BY j.id""")

    def enqueue(self: Self, job: dict[str, Any], path: Path) -> None:
        if job["encoder"] == "off" or not path.is_file() or not path.stat().st_size:
            return
        self.write(
            """INSERT OR IGNORE INTO conversions
                   (job_id,name,path,encoder,options,device,keep_ts,source_size) VALUES(?,?,?,?,?,?,?,?)""",
            (
                job["id"],
                job["name"],
                str(path),
                job["encoder"],
                job["options"],
                job.get("device", ""),
                job["keep_ts"],
                path.stat().st_size,
            ),
        )
