"""Persist configuration and conversion work independently of the HTTP process."""

import fcntl
import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Self

from .migrate import upgrade


class Store:
    def __init__(self: Self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.with_suffix(self.path.suffix + ".migrate.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            upgrade(self.path)
            with self.connect() as db:
                db.execute("PRAGMA journal_mode=WAL")

    def recover_queue(self: Self) -> None:
        self.write("UPDATE conversions SET state='queued',progress=0 WHERE state='converting'")

    def heartbeat(
        self: Self,
        version: str,
        statuses: dict[int, dict[str, Any]],
        disk: dict[str, int | str] | None = None,
    ) -> None:
        payload = {str(key): value for key, value in statuses.items()}
        payload["_disk"] = disk
        self.write(
            "INSERT OR REPLACE INTO worker_status(id,updated,version,statuses) VALUES(1,?,?,?)",
            (int(time.time()), version, json.dumps(payload, ensure_ascii=False)),
        )

    def snapshot(self: Self) -> tuple[str, dict[str, Any]]:
        rows = self.read(
            "SELECT version,statuses FROM worker_status WHERE id=1 AND updated>=?", (int(time.time()) - 12,)
        )
        if not rows:
            return "", {}
        return rows[0]["version"], json.loads(rows[0]["statuses"])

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
        return self.read("""SELECT j.*,p.language,p.script,p.env_file,p.name AS provider_name FROM jobs j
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
