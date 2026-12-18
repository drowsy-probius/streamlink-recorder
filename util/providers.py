"""Execute dashboard-managed header scripts and return their JSON output."""

import json
import os
import signal
import subprocess
import sys
from typing import Any

from dotenv import dotenv_values


class ProviderError(Exception):
    pass


def stop_process(proc: subprocess.Popen[Any] | None, grace: float = 3) -> None:
    if proc is None:
        return
    if proc.poll() is None:
        try:
            if hasattr(os, "killpg"):
                os.killpg(proc.pid, signal.SIGTERM if grace else signal.SIGKILL)
            elif grace:
                proc.terminate()
            else:
                proc.kill()
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=grace or 2)
        except subprocess.TimeoutExpired:
            try:
                if hasattr(os, "killpg"):
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except ProcessLookupError:
                pass
            proc.wait()


def variables(path: str | None) -> dict[str, str]:
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8-sig") as source:
            parsed = dotenv_values(stream=source, interpolate=False)
    except (OSError, ValueError):
        raise ProviderError("환경변수 파일을 읽을 수 없습니다. 컨테이너 안의 경로를 확인하세요.") from None
    return {key: value for key, value in parsed.items() if value is not None}


def headers(
    script: str | None, language: str | None, variables: dict[str, str], *, diagnostic: bool = False
) -> dict[str, str]:
    if not script:
        if diagnostic:
            raise ProviderError("실행할 스크립트를 입력하세요.")
        return {}
    commands = {"python": [sys.executable, "-I", "-B", "-"], "bash": ["/bin/bash", "-s"]}
    command = commands.get(language or "python")
    if command is None:
        raise ProviderError("지원하지 않는 스크립트 언어입니다.")
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "TEMP",
            "TMP",
            "LANG",
            "SSL_CERT_FILE",
            "SSL_CERT_DIR",
            "NO_PROXY",
        }
    }
    env.setdefault("HOME", "/tmp")
    env.setdefault("LANG", "C.UTF-8")
    env.update(variables)
    proc: subprocess.Popen[bytes] | None = None
    output = errors = b""

    def failure(message: str) -> ProviderError:
        if diagnostic:
            for label, raw in (("stderr", errors), ("stdout", output)):
                if raw:
                    message += f"\n\n{label}\n" + raw.decode("utf-8", errors="replace")
        return ProviderError(message)

    try:
        proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE if diagnostic else subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
        try:
            output, errors = proc.communicate(
                script.encode(), timeout=float(os.getenv("PROVIDER_TIMEOUT", "12"))
            )
        except subprocess.TimeoutExpired as exc:
            output, errors = exc.output or b"", exc.stderr or b""
            stop_process(proc, 0)
            raise failure("스크립트 실행 시간이 초과됐습니다.") from None
        if proc.returncode:
            raise failure(f"스크립트 실행 실패 (종료 코드 {proc.returncode})")
        result = json.loads(output)
        if (
            not isinstance(result, dict)
            or not result
            or any(
                not isinstance(key, str)
                or not key
                or not isinstance(value, str)
                or not value
                or "\r" in key + value
                or "\n" in key + value
                for key, value in result.items()
            )
        ):
            raise ValueError
        return result
    except (ValueError, OSError, TypeError) as exc:
        message = "스크립트가 HTTP 헤더 JSON을 반환하지 않았습니다."
        if diagnostic and str(exc):
            message += f"\n{type(exc).__name__}: {exc}"
        raise failure(message) from None
    finally:
        stop_process(proc)
