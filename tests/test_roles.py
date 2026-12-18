from pathlib import Path
from unittest.mock import patch

import pytest

from entrypoint import create_app
from scripts import retention, targets
from util.store import Store


def test_dashboard_restart(tmp_path: Path) -> None:
    path = tmp_path / "recorder.db"
    store = Store(path)
    web = create_app(Store(path)).test_client()
    assert not web.get("/api/state").get_json()["worker_online"]
    key = web.post("/api/jobs", json={"url": "https://example.org/live"}).get_json()["id"]
    store.heartbeat("8.6.3", {key: {"state": "recording", "seconds": 50}})
    state = create_app(Store(path)).test_client().get("/api/state").get_json()
    assert state["worker_online"] and state["jobs"][0]["status"]["seconds"] == 50
    store.write("UPDATE worker_status SET updated=0")
    assert not web.get("/api/state").get_json()["worker_online"]


@pytest.mark.parametrize(
    ("filename", "roles"),
    [
        ("web/app.ts", ["dashboard"]),
        ("entrypoint.py", ["dashboard"]),
        ("util/convert.py", ["worker"]),
        ("worker.py", ["worker"]),
        ("util/store.py", list(targets.ROLES)),
        ("tests/test_recorder.py", []),
    ],
)
def test_changed_inputs(filename: str, roles: list[str]) -> None:
    original = Path.read_bytes

    def changed(path: Path) -> bytes:
        return original(path) + (b"change" if str(path) == filename else b"")

    with patch.object(targets.subprocess, "check_output", return_value=b"dependencies"):
        before = {r: targets.fingerprint(r) for r in targets.ROLES}
        with patch.object(Path, "read_bytes", changed):
            assert [r for r in targets.ROLES if targets.fingerprint(r) != before[r]] == roles


def test_role_retention() -> None:
    rows = []
    for role in targets.ROLES:
        for i in range(4):
            tags = [f"{role}-{'a' * 32}-r{i}-1"]
            if i == 3:
                tags.append(role)
            rows.append(
                {
                    "name": role,
                    "id": len(rows),
                    "created_at": str(i),
                    "metadata": {"container": {"tags": tags}},
                }
            )
        assert targets.published(role, "a" * 32, rows)
        assert not targets.published(role, "b" * 32, rows)
    assert [r["id"] for r in retention.old_images(rows)] == [0, 4]


def test_worker_disk(tmp_path: Path) -> None:
    from worker import disk_usage

    assert disk_usage(str(tmp_path / "absent")) is None
    usage = disk_usage(str(tmp_path))
    assert usage and usage["total"] >= usage["used"] + usage["free"]
    store = Store(tmp_path / "test.db")
    store.heartbeat("8.6.3", {}, usage)
    web = create_app(store).test_client()
    assert web.get("/api/state").get_json()["disk"] == usage
    store.write("UPDATE worker_status SET updated=0")
    assert web.get("/api/state").get_json()["disk"] is None
