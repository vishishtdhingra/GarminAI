"""
workout_watch.py — notice newly-finished workouts and text a coach's take.

Runs on a short interval (launchd, while the Mac is awake). Each run does a light
activities-only pull for the last couple of days, merges into data.json, and for any
workout it hasn't commented on yet, sends an iMessage with a take (aerobic vs anaerobic,
how it fits recent training). First run just records existing workouts silently so it
never floods you with takes about old sessions.

Read-only w.r.t. Garmin.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import garmin_sync as gsync
import claude_brain
import imessage
from garmin_common import DATA_JSON, load_client, set_title

CONFIG = HERE / "bot_config.json"
SEEN = HERE / ".workout_seen.json"
PULL_DAYS = 2  # only ever comment on workouts from the last couple of days


def log(msg: str) -> None:
    print(f"{datetime.now().isoformat(timespec='seconds')}  [watch] {msg}", flush=True)


def load_seen():
    if SEEN.exists():
        try:
            return set(json.loads(SEEN.read_text()))
        except Exception:  # noqa: BLE001
            pass
    return None  # None = not initialised yet


def save_seen(s: set) -> None:
    SEEN.write_text(json.dumps(sorted(s)))


def main() -> int:
    set_title("GarminAI-workouts")
    cfg = json.loads(CONFIG.read_text())
    handle = cfg["imessage_handle"]
    prefix = cfg.get("bot_prefix", "🤖")

    # 1) light pull of recent activities
    try:
        g = load_client()
        end = date.today()
        start = end - timedelta(days=PULL_DAYS - 1)
        raw = g.get_activities_by_date(str(start), str(end)) or []
    except Exception as e:  # noqa: BLE001
        log(f"pull failed: {e}")
        return 0
    recent = [gsync.extract_activity(a) for a in raw]
    recent_ids = {str(a["activity_id"]) for a in recent if a.get("activity_id") is not None}

    # 2) merge into data.json (keep full history; newest activity data wins)
    data = json.loads(DATA_JSON.read_text())
    acts = {str(a["activity_id"]): a for a in data.get("activities", [])
            if a.get("activity_id") is not None}
    for a in recent:
        aid = a.get("activity_id")
        if aid is None:
            continue
        old = acts.get(str(aid))
        if old and old.get("laps") and not a.get("laps"):
            a["laps"] = old["laps"]
        acts[str(aid)] = a
    merged = sorted(acts.values(), key=lambda x: (x.get("start_local") or ""))
    try:
        gsync.enrich_splits(g, merged)  # fetch splits for any new runs
    except Exception as e:  # noqa: BLE001
        log(f"splits enrich skipped: {e}")
    data["activities"] = merged
    DATA_JSON.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    # 3) first run → record everything silently
    all_ids = set(acts.keys())
    seen = load_seen()
    if seen is None:
        save_seen(all_ids)
        log(f"initialised: recorded {len(all_ids)} existing workouts (no messages sent)")
        return 0

    # 4) new workouts = recent ones we haven't commented on
    new_ids = recent_ids - seen
    if not new_ids:
        return 0
    log(f"{len(new_ids)} new workout(s) detected")

    # notes only need regenerating when something new arrived
    gsync.write_all_notes(data.get("days", {}), data["activities"])

    id2act = {str(a["activity_id"]): a for a in data["activities"]}
    stats = None
    for aid in sorted(new_ids, key=lambda i: id2act.get(i, {}).get("start_local") or ""):
        a = id2act.get(aid)
        if not a:
            seen.add(aid)
            continue
        try:
            if stats is None:
                import garmin_stats as gs
                stats = gs.build(data)
            take = claude_brain.workout_take(a, stats)
        except Exception as e:  # noqa: BLE001
            take = f"(take failed: {e})"
        mins = round((a.get("duration_seconds") or 0) / 60)
        header = f"🏋️ New workout — {a.get('name')} ({mins} min)\n"
        ok, detail = imessage.send(handle, f"{prefix} {header}{take}")
        log(f"take for {aid} ({a.get('name')}): {'sent' if ok else 'FAIL ' + detail}")
        seen.add(aid)

    save_seen(seen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
