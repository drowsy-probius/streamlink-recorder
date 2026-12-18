import fcntl
import os
import signal
import threading
from importlib.metadata import version
from pathlib import Path
from types import FrameType

from util.recorder import Supervisor
from util.store import Store


def main() -> None:
    stop = threading.Event()

    def shutdown(_signum: int, _frame: FrameType | None) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    path = Path(os.getenv("DB_PATH", "/config/recorder.sqlite3"))
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.with_suffix(path.suffix + ".worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        store = Store(path)
        store.recover_queue()
        supervisor = Supervisor(store)
        sl = version("streamlink")
        supervisor.start()
        try:
            while not stop.is_set():
                if not supervisor.monitor.is_alive() or not supervisor.encoder.is_alive():
                    raise RuntimeError("Worker thread stopped")
                store.heartbeat(sl, supervisor.statuses())
                stop.wait(2)
        finally:
            supervisor.close()
            store.write("DELETE FROM worker_status")


if __name__ == "__main__":
    main()
