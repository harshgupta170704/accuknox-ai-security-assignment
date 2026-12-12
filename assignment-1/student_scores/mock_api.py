"""A tiny REST API that serves the student scores dataset.

The problem statement says the data comes from an API but does not name one, so
this stands in for it. It uses only the standard library.

    python mock_api.py --port 8000
    GET http://127.0.0.1:8000/api/students
"""
from __future__ import annotations

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DATA_FILE = Path(__file__).with_name("data") / "students.json"


def make_handler(data_file: Path):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: object) -> None:
            raw = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802 (name required by BaseHTTPRequestHandler)
            if self.path.rstrip("/") == "/api/students":
                self._send(200, json.loads(data_file.read_text(encoding="utf-8")))
            elif self.path.rstrip("/") == "/health":
                self._send(200, {"status": "ok"})
            else:
                self._send(404, {"error": "not found"})

        def log_message(self, *args) -> None:  # keep the console quiet
            pass

    return Handler


def start_in_background(port: int = 0, data_file: Path = DATA_FILE) -> tuple[ThreadingHTTPServer, str]:
    """Start the API on a background thread. Port 0 picks a free port.
    Returns the server (call .shutdown() when done) and the students URL."""
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(data_file))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/api/students"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(DATA_FILE))
    print(f"Serving http://127.0.0.1:{args.port}/api/students  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
