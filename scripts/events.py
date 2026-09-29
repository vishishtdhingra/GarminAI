"""
events.py — a tiny local store for the user's races / goal events.

Shared by the dashboard (add/remove/list), the morning brief (countdown), and the
coach + bot (so answers factor in upcoming events). Stored at garmin/events.json.
"""

from __future__ import annotations

import json
from datetime import date, datetime

from garmin_common import DATA_DIR

EVENTS_FILE = DATA_DIR / "events.json"


def load() -> list:
    if EVENTS_FILE.exists():
        try:
            return json.loads(EVENTS_FILE.read_text()).get("events", [])
        except Exception:  # noqa: BLE001
            return []
    return []


def save(events: list) -> None:
    events = sorted(events, key=lambda e: e.get("date", ""))
    EVENTS_FILE.write_text(json.dumps({"events": events}, indent=2, ensure_ascii=False),
                           encoding="utf-8")


def add(name: str, date_str: str, type_: str = "event", notes: str = "") -> list:
    datetime.strptime(date_str, "%Y-%m-%d")  # validate (raises on bad date)
    name = (name or "").strip()
    if not name:
        raise ValueError("event name is required")
    events = load()
    events.append({"name": name, "date": date_str, "type": (type_ or "event"), "notes": notes})
    save(events)
    return events


def remove(index: int) -> list:
    events = load()
    if 0 <= index < len(events):
        events.pop(index)
        save(events)
    return events


def upcoming(today: date | None = None) -> list:
    """Future (and today's) events, sorted, each with days_to."""
    today = today or date.today()
    out = []
    for e in load():
        try:
            d = datetime.strptime(e["date"], "%Y-%m-%d").date()
        except (KeyError, ValueError):
            continue
        days = (d - today).days
        if days >= 0:
            out.append({**e, "days_to": days})
    out.sort(key=lambda e: e["date"])
    return out


def next_event(today: date | None = None) -> dict | None:
    up = upcoming(today)
    return up[0] if up else None
