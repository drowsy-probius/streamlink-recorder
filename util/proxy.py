"""Test a job's saved HTTP proxy against a fixed public endpoint."""

import json
import os
import subprocess
from typing import Any


class ProxyError(Exception):
    pass


def check(address: str) -> dict[str, str]:
    if not address:
        raise ProxyError("이 작업에는 HTTP 프록시가 설정되지 않았습니다.")
    env = {
        key: value
        for key, value in os.environ.items()
        if key in {"PATH", "LANG", "SSL_CERT_FILE", "SSL_CERT_DIR"}
    }
    try:
        result = subprocess.run(
            [
                "curl",
                "--silent",
                "--show-error",
                "--fail",
                "--max-time",
                "15",
                "--proxy",
                address,
                "https://ifconfig.co/json",
            ],
            capture_output=True,
            check=True,
            timeout=20,
            env=env,
        )
        payload: Any = json.loads(result.stdout)
        if not isinstance(payload, dict) or not isinstance(payload.get("ip"), str):
            raise ValueError
        return {key: str(payload[key]) for key in ("ip", "country", "city") if payload.get(key) is not None}
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ProxyError("프록시 연결에 실패했습니다. 주소와 프록시 상태를 확인하세요.") from None
