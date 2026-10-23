"""
dashboard_server.py — serve the dashboard locally and power its "↻ Update" button.

Binds to localhost only (127.0.0.1). GET / serves garmin/dashboard.html; POST /update
runs a fresh Garmin sync + rebuilds the dashboard, so the button can refresh the data
to the latest date. Read-only w.r.t. Garmin.

Open:  http://localhost:8765
"""

from __future__ import annotations

import http.server
import json
import socketserver
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import events  # noqa: E402  (local module for the events store)
from garmin_common import set_title  # noqa: E402
ROOT = HERE.parent
DASH = ROOT / "garmin" / "dashboard.html"
DASH_TEMPLATE = ROOT / "garmin" / "dashboard.example.html"
PY = sys.executable  # the venv python that launchd started us with
PORT = 8765


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype="text/html; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] in ("/", "/index.html", "/dashboard.html"):
            # Prefer the real dashboard; fall back to the committed welcome
            # template so a fresh setup never shows a broken page.
            if DASH.exists():
                body = DASH.read_bytes()
            elif DASH_TEMPLATE.exists():
                body = DASH_TEMPLATE.read_bytes()
            else:
                body = b"<h1>Dashboard not built yet.</h1>"
            self._send(200, body)
        else:
            self._send(404, b"not found")

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length", 0) or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:  # noqa: BLE001
            return {}

    def _rebuild(self):
        subprocess.run([PY, str(HERE / "build_dashboard.py")], cwd=str(ROOT), timeout=120)

    def do_POST(self):
        try:
            if self.path == "/update":
                subprocess.run([PY, str(HERE / "garmin_sync.py"), "--days", "7"],
                               cwd=str(ROOT), timeout=300)
                self._rebuild()
                self._send(200, json.dumps({"ok": True}).encode(), "application/json")
            elif self.path == "/add_event":
                b = self._body()
                events.add(b.get("name", ""), b.get("date", ""),
                           b.get("type", "event"), b.get("notes", ""))
                self._rebuild()
                self._send(200, json.dumps({"ok": True}).encode(), "application/json")
            elif self.path == "/remove_event":
                events.remove(int(self._body().get("index", -1)))
                self._rebuild()
                self._send(200, json.dumps({"ok": True}).encode(), "application/json")
            else:
                self._send(404, b"not found")
        except Exception as e:  # noqa: BLE001
            self._send(400, json.dumps({"ok": False, "error": str(e)}).encode(),
                       "application/json")

    def log_message(self, *args):  # keep the log quiet
        pass


def main() -> int:
    set_title("GarminAI-dashboard")
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", PORT), Handler) as httpd:
        print(f"dashboard server: http://localhost:{PORT}", flush=True)
        httpd.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
