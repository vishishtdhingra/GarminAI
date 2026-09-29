"""
morning_run.py — the daily 7:28am routine (target of the launchd morning job).

Runs in one job so the Mac (which sleeps after ~1 min idle) stays awake throughout:
  1. Sync the last few days of Garmin data (merges into history).
  2. Send the morning brief over iMessage.

Read-only w.r.t. Garmin.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def log(msg: str) -> None:
    print(f"{datetime.now().isoformat(timespec='seconds')}  {msg}", flush=True)


def main() -> int:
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
