"""
sleep_watch.py — deliver last night's sleep the moment it syncs.

Runs every ~30 min (launchd). It only acts once the morning brief has already run
today and reported sleep as "not synced yet" (state.sent == False). On each run it
re-pulls today's wellness; as soon as last night's sleep is available it sends a
dedicated iMessage with the sleep details and marks it delivered (so it fires once).

Read-only w.r.t. Garmin.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import brief
import garmin_sync as gsync
import imessage
from garmin_common import DATA_JSON, load_client, set_title

CONFIG = HERE / "bot_config.json"


def log(msg: str) -> None:
    print(f"{datetime.now().isoformat(timespec='seconds')}  [sleep-watch] {msg}", flush=True)


def main() -> int:
    set_title("GarminAI-sleep")
    today = date.today().isoformat()
    state = brief.load_sleep_state()

    # Only the "catch-up" case: the brief ran today and said sleep wasn't available.
    # (If the brief already included sleep, state.sent is True → nothing to do.)
    if state.get("date") != today or state.get("sent"):
        return 0

    # Re-pull today's wellness (last night)
    try:
        g = load_client()
        w = gsync.extract_wellness(g, today)
    except Exception as e:  # noqa: BLE001
        log(f"pull failed: {e}")
        return 0
    if not gsync.has_wellness_data(w):
        return 0

    # Merge today into data.json so the dashboard/coach are current too
    try:
        data = json.loads(DATA_JSON.read_text())
        data.setdefault("days", {})[today] = w
        all_dates = list(data["days"].keys()) + [a.get("date") for a in data.get("activities", []) if a.get("date")]
        if all_dates:
            data["range"] = {"start": min(all_dates), "end": max(all_dates)}
        DATA_JSON.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        log(f"merge skipped: {e}")

    # Sleep synced yet?
    if w.get("sleep_hours") is None:
        return 0  # still not available — try again next run

    cfg = json.loads(CONFIG.read_text())
    lines = ["🛌 Last night's sleep just synced —"] + brief.sleep_detail_lines(w)
    ok, detail = imessage.send(cfg["imessage_handle"], cfg.get("bot_prefix", "") + "\n".join(lines))
    log(f"sleep follow-up: {'sent' if ok else 'FAIL ' + detail}")
    if ok:
        brief.save_sleep_state({"date": today, "sent": True})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
