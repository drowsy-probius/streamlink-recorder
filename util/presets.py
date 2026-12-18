import shlex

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
