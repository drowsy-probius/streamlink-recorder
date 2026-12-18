import ast
import json
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Self

import pytest

from entrypoint import create_app
from util import providers, stream
from util.convert import convert, ffmpeg_command, probe
from util.recorder import Supervisor
from util.store import Store


def test_signatures() -> None:
    root = Path(__file__).resolve().parents[1]
    for folder in [root, root / "util", root / "tests", root / "examples", root / "scripts"]:
        for file in folder.glob("*.py"):
            tree = ast.parse(file.read_text())
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    args = node.args
                    for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.kwarg, args.vararg]:
                        assert not arg or arg.annotation is not None, (file, node.name, arg)
                    assert node.returns is not None, (file, node.name)


def make_ts(path: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=160x96:r=10",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=800:sample_rate=48000",
            "-t",
            "2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            "-f",
            "mpegts",
            str(path),
        ],
        check=True,
    )


def test_dashboard_persists_and_hides_headers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = tmp_path / "config.sqlite3"
    monkeypatch.setattr(providers, "PROVIDER_DIR", tmp_path)
    monkeypatch.setenv("TARGET_URL", "must-not-be-imported")
    script = tmp_path / "token.sh"
    script.write_text("""echo '{"Cookie":"private-canary"}'""")
    store = Store(db)
    api = create_app(store, Supervisor(store)).test_client()
    assert api.get("/").status_code == 200
    assert api.get("/api/state").json["jobs"] == []
    program = "local/token.sh"
    saved = api.post("/api/providers", json={"name": "test", "program": program}).json
    result = api.post("/api/test", json={"program": program})
    assert result.json == {"headers": ["Cookie"]}
    assert b"private-canary" not in result.data
    assert providers.headers(program)["Cookie"] == "private-canary"
    script.write_text("""echo '{"Cookie":"changed"}'""")
    assert providers.headers(program)["Cookie"] == "changed"
    job = api.post(
        "/api/jobs", json={"name": "one", "provider_id": saved["id"], "url": "https://example.org"}
    ).json
    assert api.delete("/api/providers/1").status_code == 409
    api.post(f"/api/jobs/{job['id']}/enabled", json={"enabled": False})
    assert Store(db).jobs()[0]["enabled"] == 0
    assert Store(db).jobs()[0]["keep_ts"] == 0
    script.write_text("echo private-canary >&2; exit 1")
    failed = api.post("/api/test", json={"program": program})
    assert failed.status_code == 422 and b"private-canary" not in failed.data
    with pytest.raises(providers.ProviderError):
        stream.launch(store.jobs()[0])
    assert b"private-canary" not in db.read_bytes()
    assert api.delete("/api/jobs/1").status_code == 200
    assert api.delete("/api/providers/1").status_code == 200


def test_two_simultaneous_jobs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sample = tmp_path / "fixture.ts"
    make_ts(sample)
    media = sample.read_bytes()
    requests: list[str] = []
    ready = threading.Barrier(2, timeout=15)

    class Server(BaseHTTPRequestHandler):
        def log_message(self: Self, format: str, *args: object) -> None:
            pass

        def do_GET(self: Self) -> None:
            if self.path == "/v1/secret/data/test":
                assert self.headers["X-Vault-Token"] == "local-only"
                cookie = f"private-canary={len(requests)}"
                requests.append(cookie)
                body = json.dumps({"data": {"data": {"chzzk_cookie": cookie}}}).encode()
            elif self.path.endswith(".ts"):
                assert self.headers.get("Cookie") in requests
                ready.wait()
                body = media
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    address = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    token = tmp_path / "token"
    token.write_text("local-only")
    out = tmp_path / "output"
    for k, v in {
        "BAO_ADDR": address,
        "BAO_ALLOW_HTTP": "1",
        "BAO_KV_PATH": "test",
        "BAO_TOKEN_FILE": str(token),
        "DATA_DIR": str(out),
        "FILEPATH_TEMPLATE": "{author}/live [100%%]",
        "NO_PROXY": "127.0.0.1",
    }.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("DISCORD_WEBHOOK", raising=False)
    store = Store(tmp_path / "db.sqlite3")
    sup = Supervisor(store)
    client = create_app(store, sup).test_client()
    assert client.post("/api/test", json={"program": "openbao"}).json == {"headers": ["Cookie"]}
    client.post("/api/providers", json={"name": "bao", "program": "openbao"})
    for i in range(2):
        r = client.post(
            "/api/jobs",
            json={
                "name": f"live{i}",
                "provider_id": 1,
                "url": f"httpstream://{address}/{i}.ts",
                "keep_ts": bool(i),
            },
        )
        assert r.status_code == 200
    sup.start()
    try:
        for _ in range(200):
            state = client.get("/api/state")
            assert b"private-canary" not in state.data
            items = state.json["conversions"]
            if len(items) == 2 and all(item["state"] == "done" for item in items):
                break
            time.sleep(0.1)
        else:
            pytest.fail(str(state.json["jobs"]) + str(items))
        assert len(requests) >= 5  # test and a fresh header for every probe and capture
        assert len(list(out.rglob("*.mp4"))) == 2
        assert len(list(out.rglob("*.ts"))) == 1
        assert next(out.rglob("*.ts")).parent.name == "live1"
        for p in out.rglob("*.mp4"):
            assert probe(p)[1:] == (1, 1)
            assert p.name == "live [100%] part1.mp4"
        for p in out.rglob("*.json"):
            assert b"private-canary" not in p.read_bytes()
    finally:
        sup.close()
        server.shutdown()
        server.server_close()


def test_conversion_fails_closed(tmp_path: Path) -> None:
    src = tmp_path / "recording.ts"
    make_ts(src)
    dst = src.with_suffix(".mp4")
    row: dict[str, Any] = {
        "id": 1,
        "encoder": "libx264",
        "options": "-preset notapreset",
        "keep_ts": 0,
        "path": str(src),
        "source_size": src.stat().st_size,
    }

    def report(_progress: float) -> None:
        pass

    assert convert(row, threading.Event(), report)[0] == "error"
    assert src.exists() and not dst.exists()
    dst.write_bytes(b"existing")
    assert convert(row, threading.Event(), report)[0] == "error"
    assert src.exists() and dst.read_bytes() == b"existing"
    dst.unlink()
    stopped = threading.Event()
    stopped.set()
    row["options"] = "-preset ultrafast"
    assert convert(row, stopped, report)[0] == "queued"
    assert src.exists() and not dst.exists()
    assert not list(tmp_path.glob("*.partial.mp4"))
    for codec in ["h264_vaapi", "hevc_qsv", "h264_nvenc"]:
        cmd = ffmpeg_command(src, dst, codec, "-b:v 3M")
        assert codec in cmd and cmd[-1] == str(dst)


def test_interrupted_queue_recovers(tmp_path: Path) -> None:
    db = tmp_path / "queue.sqlite3"
    store = Store(db)
    ts = tmp_path / "one.ts"
    ts.write_bytes(b"test")
    store.enqueue({"name": "test", "id": 1, "encoder": "libx264", "options": "", "keep_ts": 0}, ts)
    store.write("UPDATE conversions SET state='converting'")
    assert Store(db).read("SELECT state FROM conversions") == [{"state": "queued"}]


def test_unrelated_segments_are_untouched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from util.common import recording_path

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("FILEPATH_TEMPLATE", "{author}")
    original = tmp_path / "channel part3.ts"
    original.write_bytes(b"unrelated")
    base = recording_path({"author": "channel"}, "best")
    assert base.name == "channel-2"
    assert original.read_bytes() == b"unrelated"


def test_segment_enumeration(tmp_path: Path) -> None:
    from util.recorder import segments

    base = tmp_path / "[live] abc"
    for name in [" part1.ts", " part2.ts", " part101.ts", " part3.other.ts"]:
        Path(str(base) + name).touch()
    assert sorted(p.name for p in segments(base)) == [
        "[live] abc part1.ts",
        "[live] abc part101.ts",
        "[live] abc part2.ts",
    ]


def test_header_timeout_and_non_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(providers, "PROVIDER_DIR", tmp_path)
    monkeypatch.setenv("PROVIDER_TIMEOUT", "0.2")
    script = tmp_path / "fail.sh"
    script.write_text("sleep 15")
    with pytest.raises(providers.ProviderError, match="초과"):
        providers.headers("local/fail.sh")
    script.write_text("echo invalid")
    with pytest.raises(providers.ProviderError, match="JSON"):
        providers.headers("local/fail.sh")
