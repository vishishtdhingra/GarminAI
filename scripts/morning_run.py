"""
morning_run.py — the daily morning routine (target of the launchd morning job).

This job is launched FREQUENTLY (every ~15 min, a timezone-agnostic interval).
Each time it wakes it looks at the *system clock* and decides for itself whether
to run today's brief: it fires once per day, on the first check at/after your
local morning time. So if you change timezone, it automatically follows the new
local time — no reloading or editing needed.

What it does when it's time:
  1. Sync the last few days of Garmin data (merges into history).
  2. Rebuild the dashboard so it's fresh.
  3. Send the morning brief over iMessage.

Morning time defaults to 07:28 local; override in scripts/bot_config.json with
"morning_hour" / "morning_minute". Run with --force to do it right now regardless.

Read-only w.r.t. Garmin.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

STATE = HERE / ".morning_state.json"
BOT_CONFIG = HERE / "bot_config.json"
DEFAULT_HOUR, DEFAULT_MIN = 7, 28
WINDOW_HOURS = 14  # fire on the first wake from the morning time until ~evening,
                   # so a laptop that was asleep all morning still delivers that day
                   # (but never in the middle of the night)


def log(msg: str) -> None:
    print(f"{datetime.now().isoformat(timespec='seconds')}  {msg}", flush=True)


def _morning_target() -> tuple[int, int]:
    """When 'morning' is, in LOCAL time. Optional override in bot_config.json."""
    h, m = DEFAULT_HOUR, DEFAULT_MIN
    try:
        cfg = json.loads(BOT_CONFIG.read_text())
        h = int(cfg.get("morning_hour", h))
        m = int(cfg.get("morning_minute", m))
    except Exception:  # noqa: BLE001
        pass
    return h, m


def _load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:  # noqa: BLE001
        return {}


def _save_state(d: dict) -> None:
    try:
        STATE.write_text(json.dumps(d))
    except Exception:  # noqa: BLE001
        pass


def _should_run_now() -> bool:
    """True once per local day, at the first check within the morning window.

    Fires only between the morning time and WINDOW_HOURS after it, so a machine
    that was asleep all morning won't deliver a stale brief in the evening.
    """
    now = datetime.now()                      # system-local time
    today = date.today().isoformat()
    if _load_state().get("last_done") == today:
        return False                          # already ran today
    h, m = _morning_target()
    target = now.replace(hour=h, minute=m, second=0, microsecond=0)
    window_end = target + timedelta(hours=WINDOW_HOURS)
    return target <= now < window_end         # inside this morning's window


def run_routine() -> int:
    # 1) sync recent data (same interpreter that launchd started us with)
    log("morning_run: syncing last 7 days…")
    r = subprocess.run([sys.executable, str(HERE / "garmin_sync.py"), "--days", "7"])
    log(f"sync exit code: {r.returncode}")

    # 2) rebuild the dashboard so it's fresh every morning
    log("morning_run: rebuilding dashboard…")
    rd = subprocess.run([sys.executable, str(HERE / "build_dashboard.py")])
    log(f"dashboard rebuild exit code: {rd.returncode}")

    # 3) send the morning brief
    try:
        import brief
        ok, detail = brief.send_brief()
        log(f"brief: {'sent' if ok else 'FAILED: ' + detail}")
    except Exception as e:  # noqa: BLE001
        log(f"brief error: {e}")

    # 4) daily AI health probe — guarantees at least one check per day even if
    #    the laptop sleeps through the health-check agent's own schedule.
    try:
        import health_check
        health_check.main()
    except Exception as e:  # noqa: BLE001
        log(f"health check error: {e}")
    return 0


def main(argv: list[str]) -> int:
    from garmin_common import set_title
    set_title("GarminAI-morning")
    force = "--force" in argv
    if not force and not _should_run_now():
        return 0  # quiet: not time yet, or already sent today
    run_routine()
    if not force:
        _save_state({"last_done": date.today().isoformat()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
