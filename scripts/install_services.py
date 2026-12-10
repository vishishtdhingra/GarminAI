"""
install_services.py — install the background jobs that make Garmin AI run by
itself: the morning brief, the iMessage coach bot, the workout/sleep watchers,
the dashboard server, and the AI health-check.

It writes one launchd LaunchAgent per service into ~/Library/LaunchAgents,
templated to THIS user and THIS project folder (so it works on anyone's Mac),
then loads them. It can also schedule a daily wake so the morning brief fires
even while the laptop sleeps (that step needs your admin password).

Run:
    .venv/bin/python scripts/install_services.py
Remove everything again with:
    .venv/bin/python scripts/uninstall_services.py
"""

from __future__ import annotations

import plistlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
PY = str(ROOT / ".venv" / "bin" / "python")
LOGS = ROOT / "logs"
LAUNCH_AGENTS = Path.home() / "Library" / "LaunchAgents"
PREFIX = "com.garminai"          # label prefix for all services
DEFAULT_HOUR, DEFAULT_MIN = 7, 25

from garmin_common import load_bot_config  # noqa: E402


def _morning_time() -> tuple[int, int]:
    cfg = load_bot_config()
    try:
        return int(cfg.get("morning_hour", DEFAULT_HOUR)), int(cfg.get("morning_minute", DEFAULT_MIN))
    except (TypeError, ValueError):
        return DEFAULT_HOUR, DEFAULT_MIN


def _log_paths(name: str) -> dict:
    p = str(LOGS / f"{name}.log")
    return {"StandardOutPath": p, "StandardErrorPath": p}


def service_defs() -> dict[str, dict]:
    """Return {short_name: launchd plist dict} for every service."""
    h, m = _morning_time()
    py = PY

    def job(script: str) -> list[str]:
        return [py, str(SCRIPTS / script)]

    return {
        # Morning brief: fixed wake-time trigger + 15-min fallback, kept awake
        # by caffeinate so the run finishes. Does not fire at install time.
        "morning": {
            "ProgramArguments": ["/usr/bin/caffeinate", "-i", *job("morning_run.py")],
            "StartCalendarInterval": {"Hour": h, "Minute": m},
            "StartInterval": 900,
            "RunAtLoad": False,
            **_log_paths("sync"),
        },
        # Always-on iMessage coach bot.
        "bot": {
            "ProgramArguments": job("bot_daemon.py"),
            "KeepAlive": True,
            "RunAtLoad": True,
            **_log_paths("imessage_bot"),
        },
        # New-workout watcher.
        "workout-watch": {
            "ProgramArguments": job("workout_watch.py"),
            "StartInterval": 1800,
            "RunAtLoad": True,
            **_log_paths("workout_watch"),
        },
        # Sleep-sync follow-up.
        "sleep-watch": {
            "ProgramArguments": job("sleep_watch.py"),
            "StartInterval": 1200,
            "RunAtLoad": True,
            **_log_paths("sleep_watch"),
        },
        # Local dashboard server (http://localhost:8765).
        "dashboard": {
            "ProgramArguments": job("dashboard_server.py"),
            "KeepAlive": True,
            "RunAtLoad": True,
            **_log_paths("dashboard"),
        },
        # Daily AI reachability check.
        "health-check": {
            "ProgramArguments": job("health_check.py"),
            "StartInterval": 21600,
            "RunAtLoad": True,
            **_log_paths("health_check"),
        },
    }


def label(name: str) -> str:
    return f"{PREFIX}.{name}"


def plist_path(name: str) -> Path:
    return LAUNCH_AGENTS / f"{label(name)}.plist"


def install() -> None:
    LAUNCH_AGENTS.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    uid = str(subprocess.run(["id", "-u"], capture_output=True, text=True).stdout.strip())

    for name, body in service_defs().items():
        body = {"Label": label(name), **body}
        path = plist_path(name)
        with open(path, "wb") as f:
            plistlib.dump(body, f)
        # Reload: boot out any existing copy, then bootstrap the fresh one.
        subprocess.run(["launchctl", "bootout", f"gui/{uid}/{label(name)}"],
                       capture_output=True)
        r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(path)],
                           capture_output=True, text=True)
        ok = r.returncode == 0
        print(f"  {'✓' if ok else '✗'} {label(name)}"
              + ("" if ok else f"  ({(r.stderr or '').strip()})"))
    print(f"\nInstalled {len(service_defs())} services. Logs are in {LOGS}/.")


def schedule_wake() -> None:
    """Ask macOS to wake the Mac each morning so the brief can send on time."""
    h, m = _morning_time()
    print(f"\nTo get your brief at {h:02d}:{m:02d} even while the laptop sleeps, macOS")
    print("needs to wake it then. This uses `sudo` — it will ask for your Mac password.")
    print("(Skip with Ctrl-C; the brief will then arrive when you next open the laptop.)")
    try:
        input("Press Enter to schedule the daily wake (or Ctrl-C to skip): ")
    except KeyboardInterrupt:
        print("\nSkipped the wake schedule.")
        return
    cmd = ["sudo", "pmset", "repeat", "wake", "MTWRFSU", f"{h:02d}:{m:02d}:00"]
    r = subprocess.run(cmd)
    if r.returncode == 0:
        print(f"✓ Mac will wake daily at {h:02d}:{m:02d}. (Undo: sudo pmset repeat cancel)")
        print("  Tip: for the most reliable delivery, keep the Mac on power overnight.")
    else:
        print("Could not set the wake schedule (you can run it yourself later):")
        print(f"    {' '.join(cmd)}")


def main() -> int:
    if sys.platform != "darwin":
        print("Automatic background services use macOS launchd, so this installer is")
        print("macOS-only. On Windows/Linux, schedule these yourself (see the README's")
        print("‘Windows users’ section): garmin_sync.py + build_dashboard.py on a timer.")
        return 1
    print("Installing Garmin AI background services…")
    install()
    if "--no-wake" not in sys.argv[1:]:
        schedule_wake()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
