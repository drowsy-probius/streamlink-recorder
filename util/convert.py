"""Serial FFmpeg queue. Publish a verified MP4 before removing its TS."""

import errno
import json
import os
import shlex
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .providers import stop_process
from .store import Store

ENCODERS = {
    "off": "",
    "libx264": "-preset veryfast -crf 23 -b:a 128k",
    "libx265": "-preset fast -crf 26 -b:a 128k",
    "h264_vaapi": "-qp 24 -b:a 128k",
    "hevc_vaapi": "-global_quality 22 -b:v 80% -c:a copy",
    "h264_qsv": "-global_quality 23 -preset medium -b:a 128k",
    "hevc_qsv": "-global_quality 26 -preset medium -b:a 128k",
    "h264_nvenc": "-preset p4 -cq 23 -b:a 128k",
    "hevc_nvenc": "-preset p4 -cq 26 -b:a 128k",
    "copy": "",
}
# Output tuning only. The recorder owns input/output locations, codec and filter graph.
TUNING = {
    "-c:a",
    "-preset",
    "-crf",
    "-cq",
    "-qp",
    "-global_quality",
    "-b:v",
    "-maxrate",
    "-bufsize",
    "-b:a",
    "-ac",
    "-ar",
    "-r",
    "-g",
    "-profile:v",
    "-level:v",
    "-tune",
    "-threads",
    "-bf",
}


def tuning(options: str) -> list[str]:
    parts = shlex.split(options)
    if len(parts) % 2 or any(
        k not in TUNING or v.startswith("-") for k, v in zip(parts[::2], parts[1::2], strict=True)
    ):
        raise ValueError("FFmpeg 출력 옵션을 확인하세요.")

    for key, value in zip(parts[::2], parts[1::2], strict=True):
        if key == "-c:a" and value not in {"aac", "copy"}:
            raise ValueError("오디오 코덱은 aac 또는 copy만 지원합니다.")
        if "%" in value and (
            key != "-b:v"
            or not value.endswith("%")
            or not value[:-1].isdecimal()
            or not 1 <= int(value[:-1]) <= 100
        ):
            raise ValueError("목표 비트레이트는 1%~100%로 지정하세요.")
    return parts


def hardware_args(encoder: str, device: str) -> tuple[list[str], list[str]]:
    if encoder.endswith("_vaapi"):
        return ["-vaapi_device", device], ["-vf", "format=nv12,hwupload"]
    if encoder.endswith("_qsv"):
        return [
            "-init_hw_device",
            f"vaapi=va:{device}",
            "-init_hw_device",
            "qsv=hw@va",
            "-filter_hw_device",
            "hw",
        ], ["-vf", "format=nv12,hwupload=extra_hw_frames=64"]
    if encoder.endswith("_nvenc"):
        return [], ["-gpu", device or "any"]
    return [], []


def candidates(encoder: str, dri: Path = Path("/dev/dri"), drm: Path = Path("/sys/class/drm")) -> list[str]:
    if encoder.endswith("_nvenc"):
        return ["any"]
    devices: list[tuple[int, str]] = []
    for node in dri.glob("renderD*"):
        info = drm / node.name / "device"
        try:
            vendor = (info / "vendor").read_text().strip()
        except OSError:
            vendor = ""
        if encoder.endswith("_qsv") and vendor and vendor != "0x8086":
            continue
        try:
            model = (info / "device").read_text().strip()
        except OSError:
            model = ""
        # Prefer Arc A380, then other Intel devices. Probe unknown devices too.
        rank = 0 if (vendor, model) == ("0x8086", "0x56a5") else 1 if vendor == "0x8086" else 2
        devices.append((rank, str(node)))
    return [path for _, path in sorted(devices)]


def supports(encoder: str, device: str) -> bool:
    before, after = hardware_args(encoder, device)
    try:
        result = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                *before,
                "-f",
                "lavfi",
                "-i",
                "color=size=320x240:rate=25",
                "-frames:v",
                "1",
                "-c:v",
                encoder,
                *after,
                "-f",
                "null",
                "-",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=8,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def select_device(encoder: str, device: str) -> str:
    if not encoder.endswith(("_vaapi", "_qsv", "_nvenc")):
        return ""
    if device.strip():
        return device.strip()
    for candidate in candidates(encoder):
        if supports(encoder, candidate):
            return candidate
    raise RuntimeError(
        f"{encoder} 자동 선택 실패. 컨테이너에서 사용할 수 있는 GPU가 없습니다. TS를 유지합니다."
    )


def ffmpeg_command(
    src: Path, temp: Path, encoder: str, options: str, device: str = "", source_rate: int = 0
) -> list[str]:
    command = ["ffmpeg", "-nostdin", "-n", "-loglevel", "error", "-nostats", "-xerror", "-progress", "pipe:1"]
    before, after = hardware_args(encoder, device)
    command += before
    if encoder.endswith("_vaapi"):
        command += ["-hwaccel", "vaapi"]
    command += ["-i", str(src), "-map", "0:v:0?", "-map", "0:a?"]
    if encoder == "copy":
        command += ["-c", "copy"]
    else:
        args = tuning(options)
        if "-c:a" not in args[::2]:
            args += ["-c:a", "aac"]
        for i in range(1, len(args), 2):
            if args[i].endswith("%"):
                args[i] = str(max(1, (source_rate or 6000000) * int(args[i][:-1]) // 100000)) + "k"
        command += ["-c:v", encoder, *after]
        if encoder.startswith(("hevc", "libx265")):
            command += ["-tag:v", "hvc1"]
        command += args
    return command + ["-movflags", "+faststart", str(temp)]


def media_info(path: Path) -> tuple[float, int, int, int]:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,bit_rate:stream=codec_type",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        timeout=45,
        check=True,
    )
    info = json.loads(result.stdout)
    tracks = [s["codec_type"] for s in info["streams"]]
    rate = str(info["format"].get("bit_rate", ""))
    return (
        float(info["format"]["duration"]),
        tracks.count("video"),
        tracks.count("audio"),
        int(rate) if rate.isdecimal() else 0,
    )


def probe(path: Path) -> tuple[float, int, int]:
    return media_info(path)[:3]


def publish(temp: Path, dst: Path) -> None:
    try:
        os.link(temp, dst)
    except OSError as exc:
        if exc.errno not in {errno.EOPNOTSUPP, errno.ENOSYS, errno.EPERM}:
            raise
        # Some network mounts support rename but cannot create hard links.
        with dst.open("xb") as reserved:
            try:
                os.replace(temp, dst)
            except OSError:
                if dst.exists() and os.path.samestat(dst.stat(), os.fstat(reserved.fileno())):
                    dst.unlink()
                raise
    else:
        temp.unlink()


def convert(
    row: dict[str, Any], stop: threading.Event, progress: Callable[[float], None]
) -> tuple[str, str, int]:
    src = Path(row["path"])
    dst = src.with_suffix(".mp4")
    temp = dst.with_name(f".{dst.name}.{row['id']}.partial.mp4")
    if dst.exists():
        return "error", "같은 이름의 MP4가 있어 TS를 유지했습니다.", 0
    before = src.stat()
    if src.is_symlink() or before.st_size != row["source_size"]:
        return "error", "대기 중 원본 파일이 변경됐습니다.", 0
    duration, video, audio, rate = media_info(src)
    if duration <= 0 or not (audio or video):
        raise ValueError("empty recording")
    try:
        device = select_device(row["encoder"], row.get("device", ""))
    except RuntimeError as exc:
        return "error", str(exc), 0
    cmd = ffmpeg_command(src, temp, row["encoder"], row["options"], device, rate)
    temp.unlink(missing_ok=True)  # interrupted partial for this queue item
    proc = None
    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True, text=True
        )
        last = 0

        def report() -> None:
            nonlocal last
            for line in proc.stdout:
                if line.startswith("out_time_us=") and time.monotonic() - last > 1:
                    try:
                        progress(min(99, max(0, int(line.partition("=")[2]) * 0.0001 / duration)))
                        last = time.monotonic()
                    except ValueError:
                        pass

        reader = threading.Thread(target=report, daemon=True)
        reader.start()
        while proc.poll() is None and not stop.wait(0.25):
            pass
        if stop.is_set():
            stop_process(proc)
        reader.join()
        if stop.is_set():
            return "queued", "", 0
        if proc.returncode:
            return "error", f"FFmpeg 실패 ({proc.returncode}). 장치와 옵션을 확인하세요.", 0
        length, out_video, out_audio = probe(temp)
        if (
            (out_video, out_audio) != (video, audio)
            or length <= 0
            or abs(length - duration) > max(1, duration * 0.005)
        ):
            return "error", "MP4 재생 시간 또는 트랙 불일치", 0
        if stop.is_set():
            return "queued", "", 0
        with temp.open("rb") as f:
            os.fsync(f.fileno())
        publish(temp, dst)
        size = dst.stat().st_size
        if not row["keep_ts"]:
            parent = os.open(dst.parent, os.O_DIRECTORY)
            try:
                os.fsync(parent)
            finally:
                os.close(parent)
            # FFmpeg and ffprobe legitimately advance the input access time.
            after = src.lstat()
            if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (
                before.st_dev,
                before.st_ino,
                before.st_size,
                before.st_mtime_ns,
                before.st_ctime_ns,
            ) or not size:
                return "error", "원본이 변경되어 TS를 유지했습니다.", size
            src.unlink()
        return "done", "원본 보존" if row["keep_ts"] else "원본 삭제", size
    finally:
        if proc:
            stop_process(proc)
            proc.stdout.close()
        temp.unlink(missing_ok=True)


def process_queue(store: Store, stop: threading.Event) -> None:
    while not stop.is_set():
        entries = store.read("SELECT * FROM conversions WHERE state='queued' ORDER BY id LIMIT 1")
        if not entries:
            stop.wait(1)
            continue
        row = entries[0]
        key = row["id"]
        store.write("UPDATE conversions SET state='converting',progress=0,message='' WHERE id=?", (key,))
        try:

            def report_progress(percent: float, item_id: int = key) -> None:
                store.write("UPDATE conversions SET progress=? WHERE id=?", (percent, item_id))

            state, message, size = convert(row, stop, report_progress)
        except Exception:
            state, message, size = "error", "파일 또는 변환 오류. 원본과 디스크 공간을 확인하세요.", 0
        store.write(
            "UPDATE conversions SET state=?,message=?,progress=?,output_size=? WHERE id=?",
            (state, message, 100 if state == "done" else 0, size, key),
        )
