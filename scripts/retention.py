"""Prune only this repository's Actions artifacts and generated GHCR releases."""

import argparse
import json
import os
import re
import subprocess
from typing import Any

REPO = "drowsy-probius/streamlink-recorder"
ARTIFACTS = f"/repos/{REPO}/actions/artifacts"
VERSIONS = "/users/drowsy-probius/packages/container/streamlink-recorder/versions"
KEEP = 3
BUILD_TAG = re.compile(r"sha-[a-f0-9]{12}-sl[0-9][0-9a-zA-Z._-]*")
VERSION_TAG = re.compile(r"streamlink-[0-9][0-9a-zA-Z._-]*")
ROLE_TAG = re.compile(r"(dashboard|worker)-[a-f0-9]{32}-r[0-9]+-[0-9]+")
Item = dict[str, Any]


def read_pages(endpoint: str) -> list[Item]:
    data = subprocess.check_output(
        ["gh", "api", "--paginate", "--slurp", f"{endpoint}?per_page=100"], text=True
    )
    pages = json.loads(data)
    rows = [r for page in pages for r in (page["artifacts"] if endpoint == ARTIFACTS else page)]
    return list({row["id"]: row for row in rows}.values())


def newest(items: list[Item]) -> list[Item]:
    return sorted(items, key=lambda item: (item["created_at"], item["id"]), reverse=True)


def old_artifacts(items: list[Item]) -> list[Item]:
    return newest([item for item in items if not item["expired"]])[KEEP:]


def tags(version: Item) -> list[str]:
    return version["metadata"]["container"]["tags"]


def is_build(version: Item) -> bool:
    names = tags(version)
    # Exclude custom tags, latest, and untagged manifests (possibly architecture layers).
    if names and all(ROLE_TAG.fullmatch(t) for t in names):
        return True
    return any(BUILD_TAG.fullmatch(t) for t in names) and all(
        BUILD_TAG.fullmatch(t) or VERSION_TAG.fullmatch(t) for t in names
    )


def old_images(versions: list[Item]) -> list[Item]:
    obsolete = []
    for role in ("dashboard", "worker", "latest"):
        if sum(role in tags(v) for v in versions) != 1:
            continue
        prefix = "sha-" if role == "latest" else role + "-"
        builds = [v for v in versions if is_build(v) and any(t.startswith(prefix) for t in tags(v))]
        obsolete.extend(newest(builds)[KEEP - 1 :])
    return obsolete


def prune(apply: bool) -> None:
    artifacts = read_pages(ARTIFACTS)
    images = read_pages(VERSIONS)
    targets = [(ARTIFACTS, old_artifacts(artifacts)), (VERSIONS, old_images(images))]
    print(f"Scanned {len(artifacts)} artifacts and {len(images)} GHCR versions.")
    for endpoint, candidates in targets:
        print(f"{endpoint}: {len(candidates)} eligible for cleanup")
        for item in candidates:
            path = f"{endpoint}/{int(item['id'])}"
            if not apply:
                print(f"Would delete {path}")
                continue
            if endpoint == VERSIONS:
                current = json.loads(subprocess.check_output(["gh", "api", path], text=True))
                if current["name"] != item["name"] or not is_build(current):
                    continue
            subprocess.run(["gh", "api", "--method", "DELETE", path], check=True)
            print(f"Deleted {path}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Delete eligible versions and artifacts")
    args = parser.parse_args()
    if args.apply and (
        os.getenv("GITHUB_REPOSITORY") != REPO or os.getenv("GITHUB_REF") != "refs/heads/main"
    ):
        raise SystemExit("Cleanup can only apply to the recorder repository on main.")
    prune(args.apply)


if __name__ == "__main__":
    main()
