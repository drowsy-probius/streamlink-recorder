"""Compare each image's runtime inputs with its currently published GHCR tag."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROLES = ("dashboard", "worker")


def fingerprint(role: str) -> str:
    base, sections = Path("Dockerfile").read_text().split("# dashboard\n")
    dashboard, worker = sections.split("# worker\n")
    recipe = base + {"dashboard": dashboard, "worker": worker}[role]
    digest = hashlib.sha256(recipe.encode())
    inputs = {Path(".dockerignore")}
    for line in recipe.splitlines():
        if line.startswith("COPY ") and not line.startswith(("COPY --from", "COPY pyproject.toml")):
            for source in line.split()[1:-1]:
                path = Path(source)
                if path.is_dir():
                    inputs.update(p for p in path.rglob("*") if p.suffix in {".py", ".ts", ".html", ".css"})
                else:
                    inputs.add(path)
    for path in sorted(inputs):
        digest.update(str(path).encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    digest.update(
        subprocess.check_output(
            [
                "uv",
                "export",
                "--locked",
                "--no-default-groups",
                "--group",
                role,
                "--no-header",
                "--no-annotate",
                "--no-emit-project",
            ]
        )
    )
    return digest.hexdigest()[:32]


def published(role: str, key: str, versions: list[dict[str, Any]]) -> bool:
    for version in versions:
        tags = version["metadata"]["container"]["tags"]
        if role in tags:
            return any(tag.startswith(f"{role}-{key}-r") for tag in tags)
    return False


def main() -> None:
    versions = json.load(sys.stdin)
    for role in ROLES:
        key = fingerprint(role)
        print(f"{role}_key={key}")
        print(f"{role}={str(not published(role, key, versions)).lower()}")


if __name__ == "__main__":
    main()
