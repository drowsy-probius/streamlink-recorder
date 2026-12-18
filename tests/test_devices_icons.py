import threading
from pathlib import Path
from unittest.mock import patch

import pytest

from entrypoint import create_app
from util import convert, icons
from util.recorder import Supervisor
from util.store import Store


def test_gpu_order(tmp_path: Path) -> None:
    drm = tmp_path / "sys"
    for index, vendor, model in [
        (128, "0x10de", "0x2d04"),
        (129, "0x8086", "0x1234"),
        (130, "0x8086", "0x56a5"),
    ]:
        name = f"renderD{index}"
        (tmp_path / name).touch()
        info = drm / name / "device"
        info.mkdir(parents=True)
        (info / "vendor").write_text(vendor)
        (info / "device").write_text(model)
    paths = [str(tmp_path / f"renderD{i}") for i in (130, 129, 128)]
    assert convert.candidates("hevc_vaapi", tmp_path, drm) == paths
    assert convert.candidates("h264_qsv", tmp_path, drm) == paths[:2]
    with (
        patch.object(convert, "candidates", return_value=paths),
        patch.object(convert, "supports", side_effect=[False, True]) as probe,
    ):
        assert convert.select_device("hevc_vaapi", " /dev/dri/custom ") == "/dev/dri/custom"
        assert convert.select_device("hevc_nvenc", "0") == "0"
        assert convert.select_device("libx264", "") == ""
        probe.assert_not_called()
        assert convert.select_device("hevc_vaapi", "") == paths[1]
    with patch.object(convert, "supports", return_value=False):
        with pytest.raises(RuntimeError, match="TS"):
            convert.select_device("hevc_nvenc", "")
    assert convert.hardware_args("hevc_nvenc", "1")[1] == ["-gpu", "1"]


def test_mp4_preset(tmp_path: Path) -> None:
    cmd = convert.ffmpeg_command(
        tmp_path / "a.ts",
        tmp_path / "a.mp4",
        "hevc_vaapi",
        convert.ENCODERS["hevc_vaapi"],
        "/dev/dri/test",
        6000000,
    )
    for flag, value in [
        ("-b:v", "4800k"),
        ("-c:a", "copy"),
        ("-global_quality", "22"),
        ("-vaapi_device", "/dev/dri/test"),
    ]:
        assert cmd[cmd.index(flag) + 1] == value
    with pytest.raises(ValueError):
        convert.tuning("-b:v 101%")


def test_favicon_cache(tmp_path: Path) -> None:
    path = tmp_path / "db.sqlite"
    store = Store(path)
    for url in ("https://EXAMPLE.com/a?token=secret", "https://example.com/b"):
        store.write(
            "INSERT INTO jobs(name,url,quality,encoder,options,enabled) VALUES('demo',?,'best','off','',0)",
            (url,),
        )
    stop = threading.Event()
    with patch.object(icons, "fetch", return_value=(b"icon", "image/x-icon")) as fetch:
        icons.refresh(store, stop)
        store = Store(path)
        icons.refresh(store, stop)
        fetch.assert_called_once_with("example.com")
    store.write("UPDATE favicons SET expires=0")
    with patch.object(icons, "fetch", return_value=(b"", "")) as retry:
        icons.refresh(store, stop)
        icons.refresh(store, stop)
        retry.assert_called_once_with("example.com")
    client = create_app(store, Supervisor(store)).test_client()
    assert client.get("/api/favicon/example.com").data == b"icon"
    assert all(j["icon_revision"] for j in client.get("/api/state").get_json()["jobs"])
    assert icons.domain("http://127.0.0.1/foo") == ""
    with (
        patch.object(icons.socket, "getaddrinfo", return_value=[(0, 0, 0, 0, ("192.168.0.1", 443))]),
        patch.object(icons.subprocess, "run") as run,
    ):
        assert icons.fetch("internal.example") == (b"", "")
        run.assert_not_called()
