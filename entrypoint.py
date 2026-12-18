import os
import signal
import sqlite3
from importlib.metadata import version
from pathlib import Path
from types import FrameType

from flask import Flask, Response, jsonify, request
from waitress import serve

from util import providers
from util.convert import ENCODERS, tuning
from util.recorder import Supervisor
from util.store import Store


def create_app(store: Store, supervisor: Supervisor) -> Flask:
    app = Flask(__name__, static_folder="web", static_url_path="/assets")
    app.config["MAX_CONTENT_LENGTH"] = 65536

    @app.errorhandler(ValueError)
    @app.errorhandler(KeyError)
    @app.errorhandler(TypeError)
    def invalid(_: Exception) -> tuple[Response, int]:
        return jsonify(error="작업 정보와 FFmpeg 옵션을 확인하세요."), 400

    @app.errorhandler(sqlite3.IntegrityError)
    def linked(_: sqlite3.IntegrityError) -> tuple[Response, int]:
        return jsonify(error="연결된 녹화 작업에서 먼저 스크립트를 해제하세요."), 409

    @app.errorhandler(providers.ProviderError)
    def provider_failed(error: providers.ProviderError) -> tuple[Response, int]:
        return jsonify(error=str(error)), 422

    @app.after_request
    def response_headers(response: Response) -> Response:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'"
        )
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def index() -> Response:
        return app.send_static_file("index.html")

    @app.get("/healthz")
    def health() -> tuple[Response, int]:
        alive = supervisor.monitor.is_alive() and supervisor.encoder.is_alive()
        return jsonify(ok=alive), 200 if alive else 503

    @app.get("/api/state")
    def state() -> Response:
        jobs = store.jobs()
        statuses = supervisor.statuses()
        for job in jobs:
            job["status"] = statuses.get(job["id"], {"state": "waiting" if job["enabled"] else "paused"})
        queue = store.read("""SELECT id,job_id,name,path,state,message,progress,source_size,output_size,
                              encoder,created,keep_ts FROM conversions
                              ORDER BY CASE state WHEN 'converting' THEN 0 WHEN 'queued' THEN 1 ELSE 2 END,id DESC
                              LIMIT 100""")
        for item in queue:
            item["file"] = Path(item.pop("path")).name
        return jsonify(
            jobs=jobs,
            providers=store.read("SELECT * FROM providers ORDER BY id"),
            encoders=ENCODERS,
            conversions=queue,
            streamlink=version("streamlink"),
        )

    @app.post("/api/providers")
    @app.put("/api/providers/<int:key>")
    def save_provider(key: int | None = None) -> Response:
        data = request.get_json()
        name = data.get("name", "").strip() or "인증 스크립트"
        language = data.get("language", "python")
        script = data.get("script", "")
        values = data.get("values", "{}")
        providers.variables(values)
        if key is None:
            key = store.write(
                "INSERT INTO providers(name,program,language,script,values_json) VALUES(?,'',?,?,?)",
                (name, language, script, values),
            )
        else:
            store.write(
                "UPDATE providers SET name=?,language=?,script=?,values_json=? WHERE id=?",
                (name, language, script, values, key),
            )
        return jsonify(id=key)

    @app.post("/api/test")
    def test() -> Response:
        data = request.get_json()
        result = providers.headers(data.get("script"), data.get("language"), data.get("values"))
        return jsonify(headers=list(result))

    @app.post("/api/jobs")
    @app.put("/api/jobs/<int:key>")
    def save_job(key: int | None = None) -> Response:
        data = request.get_json()
        url = data["url"].strip()
        encoder = data.get("encoder", "libx264")
        options = data.get("options", ENCODERS[encoder]).strip()
        tuning(options)
        args = (
            data.get("name", "").strip() or url.split("?")[0],
            url,
            data.get("quality") or "best",
            data.get("provider_id") or None,
            encoder,
            options,
            data.get("device", "").strip(),
            bool(data.get("keep_ts")),
        )
        if key is None:
            key = store.write(
                """INSERT INTO jobs(name,url,quality,provider_id,encoder,options,device,keep_ts)
                                 VALUES(?,?,?,?,?,?,?,?)""",
                args,
            )
        else:
            store.write(
                """UPDATE jobs SET name=?,url=?,quality=?,provider_id=?,encoder=?,options=?,device=?,keep_ts=?
                   WHERE id=?""",
                (*args, key),
            )
        return jsonify(id=key)

    @app.post("/api/jobs/<int:key>/enabled")
    def toggle(key: int) -> Response:
        store.write("UPDATE jobs SET enabled=? WHERE id=?", (bool(request.get_json()["enabled"]), key))
        return jsonify(ok=True)

    @app.delete("/api/jobs/<int:key>")
    def delete_job(key: int) -> Response:
        store.write("DELETE FROM jobs WHERE id=?", (key,))
        return jsonify(ok=True)

    @app.delete("/api/providers/<int:key>")
    def delete_provider(key: int) -> Response:
        store.write("DELETE FROM providers WHERE id=?", (key,))
        return jsonify(ok=True)

    @app.post("/api/conversions/<int:key>/retry")
    def retry(key: int) -> Response | tuple[Response, int]:
        with store.connect() as db:
            row = db.execute("SELECT * FROM conversions WHERE id=? AND state='error'", (key,)).fetchone()
            if not row:
                return jsonify(error="재시도 가능한 항목이 없습니다."), 404
            job = db.execute("SELECT * FROM jobs WHERE id=?", (row["job_id"],)).fetchone()
            settings = job if job and job["encoder"] != "off" else row
            db.execute(
                """UPDATE conversions SET state='queued',message='',progress=0,
                          encoder=?,options=?,device=?,keep_ts=? WHERE id=?""",
                (settings["encoder"], settings["options"], settings["device"], settings["keep_ts"], key),
            )
        return jsonify(ok=True)

    return app


def main() -> None:
    store = Store(os.getenv("DB_PATH", "/config/recorder.sqlite3"))
    supervisor = Supervisor(store)
    app = create_app(store, supervisor)

    def shutdown(_signum: int, _frame: FrameType | None) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, shutdown)
    supervisor.start()
    try:
        serve(
            app, host="0.0.0.0", port=int(os.getenv("PORT", "8080")), threads=8, max_request_body_size=65536
        )
    finally:
        supervisor.close()


if __name__ == "__main__":
    main()
