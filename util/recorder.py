"""One independent monitor per enabled job and one shared conversion queue."""

import glob
import json
import os
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Self

from . import stream
from .common import notify, recording_path
from .convert import process_queue
from .providers import ProviderError, stop_process
from .store import Store

INTERVAL = max(float(os.getenv("CHECK_INTERVAL") or 15), 1)


def segments(base: Path) -> list[Path]:
    pattern = glob.escape(str(base))
    if int(os.getenv("FFMPEG_SEGMENT_SIZE") or 690) > 0:
        return sorted(
            (Path(s) for s in glob.glob(pattern + " part[0-9]*.ts") if s[len(str(base)) + 5 : -3].isdigit()),
            key=lambda s: s.stat().st_mtime,
        )
    return [Path(str(base) + ".ts")] if Path(str(base) + ".ts").exists() else []


def timestamped(info: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now().astimezone()
    return {k: v for k, v in info.items() if k != "qualities"} | {
        "timestamp": now.strftime("%Y%m%dT%H%M%S%z"),
        "datetime": now.strftime("%Y%m%d_%H%M%S"),
    }


class Recorder(threading.Thread):
    def __init__(self: Self, store: Store, job: dict[str, Any]) -> None:
        super().__init__(daemon=True, name=f"recorder-{job['id']}")
        self.store, self.job = store, job
        self.stop = threading.Event()
        self.status = {"state": "waiting"}
        self.current_id = None

    def report(self: Self, state: str, **options: Any) -> None:
        self.status = {"state": state, **options}

    def run(self: Self) -> None:
        waits = 0
        while not self.stop.is_set():
            try:
                self.report("checking")
                info = stream.inspect_stream(self.job, self.stop)
                if self.stop.is_set():
                    break
                if not info:
                    self.report("waiting")
                    waits = 0
                    self.current_id = None
                elif (
                    "1080" in self.job["quality"]
                    and not any("1080" in q for q in info["qualities"])
                    and waits < 3
                ):
                    waits += 1
                    self.report("waiting", message="1080p 준비 중")
                else:
                    self.record(info)
                    waits = 0
            except (ProviderError, stream.StreamError) as exc:
                self.report("error", message=str(exc))
            except Exception as exc:
                self.report("error", message=f"녹화 오류 ({type(exc).__name__})")
            self.stop.wait(INTERVAL)
        self.report("paused")

    @staticmethod
    def video(path: Path) -> str:
        try:
            raw = subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=width,height,avg_frame_rate,codec_name",
                    "-of",
                    "json",
                    str(path),
                ],
                stderr=subprocess.DEVNULL,
                timeout=4,
            )
            track = json.loads(raw)["streams"][0]
            if not track.get("width") or not track.get("height"):
                return ""
            result = f"{track['width']}×{track['height']} · {track['codec_name']}"
            num, den = map(int, track.get("avg_frame_rate", "0/0").split("/"))
            return result + (f" · {num / den:.2f} fps" if num and den else "")
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError):
            return ""

    def record(self: Self, info: dict[str, Any]) -> None:
        source = sink = reader = base = None
        stack = [timestamped(info)]
        started = time.time()
        video = ""
        elapsed = 0.0
        samples: list[float] = []
        last_time = last_bytes = 0
        next_probe = 0.0

        def metrics(files: list[Path]) -> dict[str, Any]:
            total = sum(p.stat().st_size for p in files)
            return dict(
                title=stack[-1]["title"],
                started=int(started),
                seconds=int(elapsed),
                size=total,
                parts=len(files),
                file=base.name,
                video=video,
                quality=self.job["quality"],
                bitrate=round(total * 8 / elapsed / 1e6, 3) if elapsed else 0,
                samples=samples.copy(),
            )

        def save() -> None:
            sidecar = Path(str(base) + ".json")
            sidecar.write_text(json.dumps(stack, ensure_ascii=False, indent=2), encoding="utf-8")

        def watch() -> None:
            nonlocal elapsed, last_time, last_bytes
            for line in sink.stdout:
                if line.startswith(b"out_time_us="):
                    try:
                        elapsed = max(elapsed, int(line.partition(b"=")[2]) / 1e6)
                        stats = metrics(segments(base))
                        if elapsed - last_time >= 10 and stats["size"] > last_bytes:
                            samples.append(
                                round((stats["size"] - last_bytes) * 8 / (elapsed - last_time) / 1e6, 3)
                            )
                            del samples[:-60]
                            last_time, last_bytes = elapsed, stats["size"]
                        self.report("recording", **stats)
                    except (ValueError, OSError):
                        continue

        try:
            source = stream.launch(self.job)
            base = recording_path(info, self.job["quality"])
            save()
            sink = stream.mux(source, info, base)
            source.stdout.close()
            self.report("recording", title=info["title"], started=started, file=base.name)
            reader = threading.Thread(target=watch, daemon=True)
            reader.start()
            if self.current_id != info["id"]:
                self.current_id = info["id"]
                notify("ON", info)
            next_check = time.monotonic() + INTERVAL
            while sink.poll() is None and not self.stop.wait(0.5):
                if not video and time.monotonic() >= next_probe:
                    next_probe = time.monotonic() + 15
                    files = segments(base)
                    if files and files[0].exists():
                        video = self.video(files[0])
                if time.monotonic() < next_check:
                    continue
                next_check = time.monotonic() + INTERVAL
                try:
                    update = stream.inspect_stream(self.job, self.stop)
                except (ProviderError, stream.StreamError):
                    continue  # transient auth/metadata issues must not interrupt the pipe
                if update and update["id"] == info["id"] and update != info:
                    info = update
                    stack.append(timestamped(info))
                    save()
            if self.stop.is_set():
                stop_process(source)
            try:
                code = sink.wait(timeout=5)
            except subprocess.TimeoutExpired:
                code = -1
            if code != 0:
                raise stream.StreamError("녹화에 실패했습니다. 생성된 TS는 보존합니다.")
            if not segments(base):
                raise stream.StreamError("녹화된 TS 파일이 없습니다.")
            self.report("waiting", message="녹화 종료")
            notify("OFF", info)
        finally:
            if source:
                stop_process(source)
                source.stdout.close()
            if sink:
                stop_process(sink)
                if reader:
                    reader.join(timeout=2)
                sink.stdout.close()
                files = segments(base)
                if files:
                    try:
                        video = video or self.video(files[0])
                        summary = metrics(files)
                        summary["state"] = (
                            "error" if sink.returncode else "paused" if self.stop.is_set() else "done"
                        )
                        self.store.write(
                            "INSERT INTO recordings(name,started,summary) VALUES(?,?,?)",
                            (self.job["name"], int(started), json.dumps(summary, ensure_ascii=False)),
                        )
                    finally:
                        if sink.returncode == 0:
                            for part in files:
                                self.store.enqueue(self.job, part)


class Supervisor:
    def __init__(self: Self, store: Store) -> None:
        self.store = store
        self.workers = {}
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.monitor = threading.Thread(target=self.run, daemon=True)
        self.encoder = threading.Thread(target=process_queue, args=(store, self.stop), daemon=True)

    def start(self: Self) -> None:
        self.encoder.start()
        self.monitor.start()

    def run(self: Self) -> None:
        while not self.stop.is_set():
            enabled = {j["id"]: j for j in self.store.jobs() if j["enabled"]}
            with self.lock:
                for key, worker in list(self.workers.items()):
                    if worker.job != enabled.get(key):
                        worker.stop.set()
                    if not worker.is_alive():
                        del self.workers[key]
                for key, job in enabled.items():
                    if key not in self.workers:
                        worker = self.workers[key] = Recorder(self.store, job)
                        worker.start()
            self.stop.wait(1)

    def statuses(self: Self) -> dict[int, dict[str, Any]]:
        with self.lock:
            return {k: dict(w.status) for k, w in self.workers.items()}

    def close(self: Self) -> None:
        self.stop.set()
        self.monitor.join(timeout=2)
        for worker in self.workers.values():
            worker.stop.set()
        deadline = time.monotonic() + 20
        for worker in [*self.workers.values(), self.encoder]:
            worker.join(timeout=max(0, deadline - time.monotonic()))
