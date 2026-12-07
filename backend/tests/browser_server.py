import os
import socket
import subprocess
import threading
import time
from pathlib import Path

import uvicorn


def run_browser(app, spec, **settings):
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="warning"))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                assert worker.is_alive() and time.monotonic() < deadline, "upload API failed to start"
                time.sleep(0.05)
            subprocess.run(
                ["node", "node_modules/@playwright/test/cli.js", "test", spec, "--reporter=line"],
                cwd=frontend, env={**os.environ, **settings, "UPLOAD_TEST_HTTP_URL": f"http://127.0.0.1:{port}"},
                check=True, timeout=120,
            )
        finally:
            server.should_exit = True
            worker.join(timeout=10)
