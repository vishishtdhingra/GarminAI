"""
config_server.py — the new-user Configurator.

Serves a local web page (http://localhost:8766/) that walks a new user through
setting everything up, and a small JSON API behind it that does the real work
on this Mac. It binds to 127.0.0.1 only — nothing is exposed to the network and
nothing leaves the computer.

Design notes:
  • The Garmin PASSWORD is never handled by the web page. "Connect Garmin"
    opens a Terminal window running garmin_login.py (hidden prompt); the page
    just polls until the token file appears.
  • macOS permissions (Full Disk Access, Automation) can't be toggled by any
    app — the page opens the right System Settings pane and then verifies.

Run directly:
    .venv/bin/python scripts/config_server.py       # then open the printed URL
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import TCPServer

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROOT = HERE.parent
PY = str(ROOT / ".venv" / "bin" / "python")
PAGE = HERE / "configure.html"
PORT = 8766

import ai  # noqa: E402
from garmin_common import TOKENSTORE, DATA_JSON, set_title  # noqa: E402

AI_CONFIG = HERE / "ai_config.json"
BOT_CONFIG = HERE / "bot_config.json"
IS_MAC = sys.platform == "darwin"


# --- small helpers -----------------------------------------------------------
def _bot_cfg() -> dict:
    for p in (BOT_CONFIG, HERE / "bot_config.example.json"):
        if p.exists():
            try:
                c = json.loads(p.read_text())
                c.pop("_comment", None)
                return c
            except Exception:  # noqa: BLE001
                pass
    return {}


def _save_bot_cfg(cfg: dict) -> None:
    cfg.pop("_comment", None)
    BOT_CONFIG.write_text(json.dumps(cfg, indent=2) + "\n")


def _garmin_connected() -> bool:
    return TOKENSTORE.exists() and any(TOKENSTORE.iterdir())


def _fda_ok() -> bool:
    """Can we read the Messages database? (Full Disk Access granted?)"""
    try:
        import imessage
        imessage.max_rowid()
        return True
    except Exception:  # noqa: BLE001
        return False


def _services_installed() -> bool:
    la = Path.home() / "Library" / "LaunchAgents"
    return any(la.glob("com.garminai.*.plist"))


def _data_summary() -> dict:
    try:
        d = json.loads(DATA_JSON.read_text())
        days = sorted(d.get("days", {}).keys())
        return {"days": len(days), "first": days[0] if days else None,
                "last": days[-1] if days else None,
                "workouts": len(d.get("activities", []))}
    except Exception:  # noqa: BLE001
        return {"days": 0, "first": None, "last": None, "workouts": 0}


def status() -> dict:
    cfg = _bot_cfg()
    return {
        "is_mac": IS_MAC,
        "garmin_connected": _garmin_connected(),
        "ai": ai.status(),
        "imessage_handle": cfg.get("imessage_handle", ""),
        "morning": f"{int(cfg.get('morning_hour', 7)):02d}:{int(cfg.get('morning_minute', 25)):02d}",
        "race_name": cfg.get("race_name", ""),
        "race_date": cfg.get("race_date", ""),
        "fda_ok": _fda_ok() if IS_MAC else False,
        "services_installed": _services_installed() if IS_MAC else False,
        "data": _data_summary(),
    }


# --- request handler ---------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json_body(self) -> dict:
        n = int(self.headers.get("Content-Length", 0) or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode())
        except Exception:  # noqa: BLE001
            return {}

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html", "/configure"):
            if PAGE.exists():
                self._send(200, PAGE.read_text(), "text/html; charset=utf-8")
            else:
                self._send(200, "<h1>configure.html missing</h1>", "text/html")
        elif path == "/status":
            self._send(200, status())
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        path = self.path.split("?")[0]
        b = self._json_body()
        try:
            if path == "/garmin_login":
                self._garmin_login()
            elif path == "/save_ai":
                self._save_ai(b)
            elif path == "/save_imessage":
                self._save_imessage(b)
            elif path == "/set_time":
                self._set_time(b)
            elif path == "/open_fda":
                subprocess.run(["open",
                    "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"])
                self._send(200, {"ok": True})
            elif path == "/test_imessage":
                self._test_imessage()
            elif path == "/backfill":
                self._backfill(b)
            elif path == "/install_services":
                self._install_services()
            else:
                self._send(404, {"error": "not found"})
        except Exception as e:  # noqa: BLE001
            self._send(400, {"ok": False, "error": str(e)})

    # --- actions ---
    def _garmin_login(self):
        """Open Terminal running the hidden-prompt login (password never hits the page)."""
        if not IS_MAC:
            self._send(400, {"ok": False, "error": "Run: .venv/bin/python scripts/garmin_login.py"})
            return
        script = f'cd {json.dumps(str(ROOT))} && {json.dumps(PY)} scripts/garmin_login.py'
        subprocess.run(["osascript", "-e",
                        f'tell application "Terminal" to do script "{script}"',
                        "-e", 'tell application "Terminal" to activate'])
        self._send(200, {"ok": True, "message": "A Terminal window opened for the Garmin "
                         "login. Type your password there; this page will update when done."})

    def _save_ai(self, b):
        provider = b.get("provider", "claude_cli")
        cfg = {"provider": provider, "cli_path": b.get("cli_path", ""),
               "cli_extra_args": [], "model": b.get("model", ""),
               "api_key_env": b.get("api_key_env", ""), "timeout_seconds": 120}
        AI_CONFIG.write_text(json.dumps(cfg, indent=2) + "\n")
        self._send(200, {"ok": True, "status": ai.status()})

    def _save_imessage(self, b):
        cfg = _bot_cfg()
        if "handle" in b:
            cfg["imessage_handle"] = (b.get("handle") or "").strip()
        if b.get("race_name") is not None:
            cfg["race_name"] = b.get("race_name", "")
        if b.get("race_date") is not None:
            cfg["race_date"] = b.get("race_date", "")
        cfg.setdefault("poll_seconds", 4)
        cfg.setdefault("bot_prefix", "🤖")
        _save_bot_cfg(cfg)
        self._send(200, {"ok": True})

    def _set_time(self, b):
        cfg = _bot_cfg()
        cfg["morning_hour"] = max(0, min(23, int(b.get("hour", 7))))
        cfg["morning_minute"] = max(0, min(59, int(b.get("minute", 25))))
        _save_bot_cfg(cfg)
        self._send(200, {"ok": True, "morning":
                         f"{cfg['morning_hour']:02d}:{cfg['morning_minute']:02d}"})

    def _test_imessage(self):
        cfg = _bot_cfg()
        handle = cfg.get("imessage_handle", "")
        if not handle:
            self._send(400, {"ok": False, "error": "Set your iMessage handle first."})
            return
        import imessage
        ok, detail = imessage.send(handle, "🤖 Garmin AI configurator test — if you can "
                                   "read this, your coach can reach you. Reply 'coach me' to try it.")
        self._send(200, {"ok": ok, "detail": detail})

    def _backfill(self, b):
        try:
            years = float(b.get("years", 3))
        except Exception:  # noqa: BLE001
            years = 3
        start = (date.today() - timedelta(days=int(years * 365))).isoformat()
        # Run in the background so the page doesn't hang on a long pull.
        subprocess.Popen([PY, str(HERE / "garmin_sync.py"), "--start", start],
                         stdout=open(ROOT / "logs" / "sync.log", "a"),
                         stderr=subprocess.STDOUT, cwd=str(ROOT))
        subprocess.Popen([PY, str(HERE / "build_dashboard.py")], cwd=str(ROOT))
        self._send(200, {"ok": True, "message": f"Downloading history from {start} in the "
                         "background. Watch logs/sync.log; the dashboard fills in as it runs."})

    def _install_services(self):
        if not IS_MAC:
            self._send(400, {"ok": False, "error": "macOS only."})
            return
        import install_services as inst
        inst.install()
        self._send(200, {"ok": True, "message": "Services installed. Schedule the morning "
                         "wake in Terminal: .venv/bin/python scripts/install_services.py"})

    def log_message(self, *args):  # keep it quiet
        pass


def main() -> int:
    set_title("GarminAI-configurator")
    TCPServer.allow_reuse_address = True
    with TCPServer(("127.0.0.1", PORT), Handler) as httpd:
        print(f"Configurator: http://localhost:{PORT}/", flush=True)
        httpd.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
