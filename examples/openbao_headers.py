"""Print dynamic HTTP headers for the recorder. Mount a read-only OpenBao token file."""

import json
import os
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests


def read_headers() -> dict[str, str]:
    addr = os.environ["BAO_ADDR"].rstrip("/")
    parsed = urlsplit(addr)
    if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError
    if parsed.scheme != "https" and not (parsed.scheme == "http" and os.getenv("BAO_ALLOW_HTTP") == "1"):
        raise ValueError
    version = os.getenv("BAO_KV_VERSION", "2")
    if version not in {"1", "2"}:
        raise ValueError
    mount = os.getenv("BAO_KV_MOUNT", "secret").strip("/")
    path = os.environ["BAO_KV_PATH"].strip("/")
    parts = mount.split("/") + (["data"] if version == "2" else []) + path.split("/")
    if any(p in {"", ".", ".."} for p in parts):
        raise ValueError
    url = addr + "/v1/" + "/".join(quote(p, safe="") for p in parts)
    token = Path(os.getenv("BAO_TOKEN_FILE", "/run/secrets/bao_token")).read_text().strip()
    if not token:
        raise ValueError
    headers = {"X-Vault-Token": token}
    if os.getenv("BAO_NAMESPACE"):
        headers["X-Vault-Namespace"] = os.environ["BAO_NAMESPACE"]
    with requests.Session() as client:
        # Recorder proxies and .netrc must not handle the OpenBao token.
        client.trust_env = False
        response = client.get(
            url,
            headers=headers,
            timeout=(3, 5),
            allow_redirects=False,
            verify=os.getenv("BAO_CACERT") or True,
        )
        if response.status_code != 200:
            raise ValueError
        data = response.json()["data"]
    if version == "2":
        data = data["data"]
    value = data[os.getenv("BAO_KV_FIELD", "chzzk_cookie")]
    if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
        raise ValueError
    return {os.getenv("BAO_HEADER", "Cookie"): value.strip()}


if __name__ == "__main__":
    try:
        print(json.dumps(read_headers()))
    except Exception:
        sys.exit("OpenBao header lookup failed")
