"""Trusted, operator-supplied header programs. No shell or credentials in command arguments."""

import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

PROVIDER_DIR = Path(os.getenv("PROVIDER_DIR", "/providers"))
OPENBAO = Path(__file__).resolve().parents[1] / "examples" / "openbao_headers.py"


class ProviderError(Exception):
    pass


def available() -> dict[str, list[str]]:
    programs = {"openbao": [sys.executable, str(OPENBAO)]}
    for path in sorted(PROVIDER_DIR.glob("*")):
        if path.name.startswith(".") or not path.is_file():
            continue
        if path.suffix == ".py":
            command = [sys.executable, str(path)]
        elif path.suffix == ".sh":
            command = ["/bin/bash", str(path)]
        elif os.access(path, os.X_OK):
            command = [str(path)]
        else:
            continue
        programs["local/" + path.name] = command
    return programs


def stop_process(proc: subprocess.Popen[Any] | None, grace: float = 3) -> None:
    if proc is None:
        return
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM if grace else signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=grace or 2)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()


def headers(program: str | None) -> dict[str, str]:
    if not program:
        return {}
    command = available().get(program)
    if not command:
        raise ProviderError("등록한 스크립트 파일을 찾을 수 없습니다.")
    try:
        with subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        ) as proc:
            try:
                output, _ = proc.communicate(timeout=float(os.getenv("PROVIDER_TIMEOUT", "12")))
            except subprocess.TimeoutExpired:
                stop_process(proc, 0)
                raise ProviderError("스크립트 실행 시간이 초과됐습니다.") from None
            if proc.returncode:
                raise ProviderError(f"스크립트 실행 실패 (종료 코드 {proc.returncode})")
        result = json.loads(output)
        if (
            not isinstance(result, dict)
            or not result
            or any(
                not key
                or not isinstance(value, str)
                or not value
                or "\r" in key + value
                or "\n" in key + value
                for key, value in result.items()
            )
        ):
            raise ValueError
        return result
    except (ValueError, OSError, TypeError):
        raise ProviderError("스크립트가 HTTP 헤더 JSON을 반환하지 않았습니다.") from None
