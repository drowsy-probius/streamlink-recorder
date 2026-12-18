import ipaddress
import re
import socket
import subprocess
import threading
import time
from urllib.parse import urlsplit

from util.store import Store


def domain(url: str) -> str:
    try:
        parsed = urlsplit(url if "://" in url else "//" + url)
        host = (parsed.hostname or "").rstrip(".").encode("idna").decode().lower()
    except ValueError:
        return ""
    if parsed.scheme in ("", "http", "https") and re.fullmatch(r"(?:[a-z0-9-]{1,63}\.)+[a-z]{2,63}", host):
        return host
    return ""


def fetch(host: str) -> tuple[bytes, str]:
    # Pin the public address we checked. Never follow redirects or send job credentials.
    try:
        for _, _, _, _, addr in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM):
            ip = ipaddress.ip_address(addr[0])
            if not ip.is_global or ip.is_multicast:
                continue
            address = f"[{ip}]" if ip.version == 6 else str(ip)
            result = subprocess.run(
                [
                    "curl",
                    "-q",
                    "-fsS",
                    "--noproxy",
                    "*",
                    "--max-time",
                    "5",
                    "--max-filesize",
                    "262144",
                    "--resolve",
                    f"{host}:443:{address}",
                    "--",
                    f"https://{host}/favicon.ico",
                ],
                capture_output=True,
                timeout=7,
            )
            if result.returncode:
                continue
            data = result.stdout
            for magic, mime in [
                (b"\0\0\1\0", "image/x-icon"),
                (b"\x89PNG\r\n\x1a\n", "image/png"),
                (b"GIF8", "image/gif"),
                (b"\xff\xd8\xff", "image/jpeg"),
            ]:
                if data.startswith(magic):
                    return data, mime
            if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
                return data, "image/webp"
            break
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return b"", ""


def refresh(store: Store, stop: threading.Event) -> None:
    cached = {
        r["domain"] for r in store.read("SELECT domain FROM favicons WHERE expires>?", (int(time.time()),))
    }
    hosts = {domain(r["url"]) for r in store.read("SELECT DISTINCT url FROM jobs")}
    for host in sorted(hosts - cached - {""}):
        if stop.is_set():
            break
        data, mime = fetch(host)
        expires = int(time.time()) + (604800 if data else 3600)
        store.write(
            """INSERT INTO favicons(domain,image,mime,expires) VALUES(?,?,?,?)
            ON CONFLICT(domain) DO UPDATE SET expires=excluded.expires,
            image=CASE WHEN excluded.mime='' THEN image ELSE excluded.image END,
            mime=CASE WHEN excluded.mime='' THEN mime ELSE excluded.mime END""",
            (host, data, mime, expires),
        )


def worker(store: Store, stop: threading.Event) -> None:
    while not stop.is_set():
        refresh(store, stop)
        stop.wait(5)
