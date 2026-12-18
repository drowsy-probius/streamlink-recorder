from unittest.mock import patch

from scripts import retention as r


def image(key: int, *tags: str) -> r.Item:
    return {
        "id": key,
        "name": f"sha256:{key}",
        "created_at": f"2026-01-{key:02}T12:00:00Z",
        "metadata": {"container": {"tags": list(tags)}},
    }


def test_keep_latest_two_rollbacks_and_unrelated_tags() -> None:
    build = "sha-123456789abc-sl8.6.3"
    rows = [
        image(1, "latest", build),
        image(7, build + "-r77-1", "streamlink-8.6.3"),
        image(4, build + "-r44-1"),
        image(3, build),
        image(2, "pin", build),
        image(8),
        image(6, "custom"),
        image(5, build + "-r55-2"),
    ]
    assert [v["id"] for v in r.old_images(rows)] == [4, 3]
    assert not r.old_images(rows[1:])
    assert not r.old_images(rows[:3])


def test_artifact_cap_excludes_expired() -> None:
    rows = [{"id": i, "created_at": "2026-02-10T00:00:00Z", "expired": i == 6} for i in range(1, 7)]
    assert [row["id"] for row in r.old_artifacts(rows)] == [2, 1]


def test_new_latest_protected_before_delete() -> None:
    build = "sha-123456789abc-sl8.6.3"
    rows = [image(1, build), image(2, build), image(3, build), image(4, "latest")]
    with (
        patch.object(r, "read_pages", side_effect=[[], rows]),
        patch.object(
            r.subprocess,
            "check_output",
            return_value='{"name":"sha256:1","metadata":{"container":{"tags":["latest"]}}}',
        ),
        patch.object(r.subprocess, "run") as run,
    ):
        r.prune(True)
        run.assert_not_called()


def test_only_old_ids_can_be_deleted() -> None:
    import json

    build = "sha-123456789abc-sl8.6.3"
    rows = [image(1, build), image(2, build), image(3, build), image(4, "latest")]
    artifacts = [{"id": i, "created_at": "2026-02-10T00:00:00Z", "expired": False} for i in range(1, 5)]
    with (
        patch.object(r, "read_pages", side_effect=[artifacts, rows, artifacts, rows]),
        patch.object(r.subprocess, "check_output", return_value=json.dumps(rows[0])),
        patch.object(r.subprocess, "run") as run,
    ):
        r.prune(False)
        run.assert_not_called()
        r.prune(True)
        assert [call.args[0] for call in run.call_args_list] == [
            ["gh", "api", "--method", "DELETE", f"{r.ARTIFACTS}/1"],
            ["gh", "api", "--method", "DELETE", f"{r.VERSIONS}/1"],
        ]
