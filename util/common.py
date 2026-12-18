import glob
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

DEFAULT_TEMPLATE = "{plugin}/{author}/%Y-%m/[%Y%m%d_%H%M%S][{category}] {title} ({id})"


def clean_component(value: str) -> str:
    value = re.sub(r'[/\\:*?"<>|\x00-\x1f]', "_", value).strip(" .")
    return value.encode("utf8")[:210].decode("utf8", "ignore") or "_"


def recording_path(meta: dict[str, Any], quality: str) -> Path:
    root = Path(os.getenv("DATA_DIR", "/data")).resolve()
    fields = dict(meta, stream=quality)
    template = os.getenv("FILEPATH_TEMPLATE") or DEFAULT_TEMPLATE
    components = []
    now = datetime.now()
    for component in template.split("/"):
        # Apply time formats before inserting untrusted titles, e.g. "100% live".
        rendered = re.sub(r"\{(\w+)\}", lambda m: str(fields.get(m[1], "")), now.strftime(component))
        components.append(clean_component(rendered))
    path = root.joinpath(*components)
    if not path.resolve().is_relative_to(root):
        raise ValueError("Invalid recording path")
    path.parent.mkdir(parents=True, exist_ok=True)
    candidate = path
    index = 1
    while True:
        try:
            # Never pick up another recording's orphaned segments for conversion or deletion.
            prefix = glob.escape(str(candidate))
            if any(
                glob.glob(prefix + pattern)
                for pattern in (".ts", ".mp4", " part[0-9]*.ts", " part[0-9]*.mp4")
            ):
                raise FileExistsError
            Path(str(candidate) + ".json").touch(exist_ok=False)
            return candidate
        except FileExistsError:
            index += 1
            candidate = path.with_name(f"{path.name}-{index}")


def notify(event: str, meta: dict[str, Any]) -> None:
    webhook = os.getenv("DISCORD_WEBHOOK")
    if webhook:
        text = f"[{event}][{meta['plugin']}][{meta['author']}][{meta['category']}] {meta['title']} ({meta['id']})"
        try:
            requests.post(
                webhook, json={"content": text[:2000], "allowed_mentions": {"parse": []}}, timeout=5
            )
        except requests.RequestException:
            pass
