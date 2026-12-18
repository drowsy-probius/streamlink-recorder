"""Per-invocation headers, Streamlink probing and the recording pipe."""

import json
import os
import subprocess
import sys
from pathlib import Path
from threading import Event
from typing import Any

from .providers import headers, stop_process, variables

WORKER = str(Path(__file__).with_name("stream_worker.py"))


class StreamError(Exception):
    pass


def arguments(job: dict[str, Any], probe: bool) -> list[str]:
    args = ["--no-config", "--plugin-dir", "/plugins", "--http-timeout", "15"]
    if job.get("proxy"):
        args += ["--http-proxy", job["proxy"]]
    for key, value in headers(job.get("script"), job.get("language"), variables(job.get("env_file"))).items():
        args += ["--http-header", f"{key}={value}"]
    args += ["--json" if probe else "--stdout", "--", job["url"]]
    if not probe:
        args.append(job["quality"])
    return args


def launch(job: dict[str, Any], probe: bool = False) -> subprocess.Popen[bytes]:
    payload = json.dumps(arguments(job, probe)).encode()
    env = {k: v for k, v in os.environ.items() if k != "DISCORD_WEBHOOK"}
    proc = subprocess.Popen(
        [sys.executable, WORKER],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        start_new_session=True,
    )
    try:
        proc.stdin.write(payload)
        proc.stdin.close()
        proc.stdin = None
        return proc
    except BaseException:
        stop_process(proc)
        proc.stdout.close()
        raise


def inspect_stream(job: dict[str, Any], stop: Event) -> dict[str, Any] | None:
    proc = launch(job, probe=True)
    try:
        for _ in range(30):
            if stop.is_set():
                return None
            try:
                raw, _ = proc.communicate(timeout=1)
                break
            except subprocess.TimeoutExpired:
                continue
        else:
            raise StreamError("방송 확인 시간이 초과됐습니다.")
        try:
            data = json.loads(raw)
        except ValueError:
            raise StreamError("Streamlink에서 방송 정보를 받지 못했습니다.") from None
        error = str(data.get("error") or "")
        if error:
            if "No playable streams" in error or "offline" in error.lower():
                return None
            raise StreamError("방송 정보를 조회하지 못했습니다. URL과 인증 설정을 확인하세요.")
        if not data.get("streams"):
            return None
        info = data.get("metadata") or {}
        return {
            "plugin": str(data.get("plugin") or "live"),
            "id": str(info.get("id") or job["id"]),
            "author": str(info.get("author") or job["name"]),
            "category": str(info.get("category") or ""),
            "title": str(info.get("title") or job["name"]),
            "qualities": list(data["streams"]),
        }
    finally:
        stop_process(proc, 0)
        proc.stdout.close()


def mux(source: subprocess.Popen[bytes], meta: dict[str, Any], base: Path) -> subprocess.Popen[bytes]:
    minutes = int(os.getenv("FFMPEG_SEGMENT_SIZE") or "690")
    args = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostats",
        "-n",
        "-progress",
        "pipe:1",
        "-i",
        "pipe:0",
        "-c",
        "copy",
        "-metadata",
        f"title={meta['title']}",
        "-metadata",
        f"artist={meta['author']}",
        "-metadata",
        f"genre={meta['category']}",
    ]
    if minutes > 0:
        args += [
            "-f",
            "segment",
            "-segment_time",
            str(minutes * 60),
            "-reset_timestamps",
            "1",
            "-segment_start_number",
            "1",
            str(base).replace("%", "%%") + " part%d.ts",
        ]
    else:
        args.append(str(base) + ".ts")
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "HOME", "LANG", "TZ"}}
    return subprocess.Popen(
        args,
        stdin=source.stdout,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        start_new_session=True,
    )
