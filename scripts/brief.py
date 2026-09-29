"""
brief.py — compose (and optionally send) the detailed morning brief.

Templated for reliability (runs unattended at 7:28am): today's verdict + why, a full
sleep breakdown (bed/wake time, stages, score), recovery numbers, a suggested session,
and the race countdown.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import garmin_stats as gs
from garmin_common import fmt_clock, fmt_hms

CONFIG = Path(__file__).with_name("bot_config.json")

SESSION_SUGGESTION = {
    "Hard": "Good day for your hard session — intervals or a strong effort.",
    "Moderate": "Steady, controlled session today — don't redline it.",
    "Easy": "Keep it light — Zone 2, easy jog, or mobility.",
    "Rest": "Rest or gentle movement (walk/yoga). Recovery is today's work.",
}

ARROW = {"up": "↑", "down": "↓", "flat": "→"}

# Motivational quotes matched to the day's call, so they fit the situation.
QUOTES = {
    "Rest": [
        '"Take rest; a field that has rested gives a bountiful crop." — Ovid',
        '"There is virtue in work and there is virtue in rest. Use both and overlook neither." — Alan Cohen',
        '"Recovery is where you get stronger. Rest is part of the work."',
    ],
    "Easy": [
        '"Slow is smooth, and smooth is fast."',
        '"Train smarter, not just harder."',
        '"The groundwork of all happiness is health." — Leigh Hunt',
    ],
    "Moderate": [
        '"Discipline is choosing between what you want now and what you want most."',
        '"Little by little, one travels far." — J.R.R. Tolkien',
        '"Consistency is what turns average into excellence."',
    ],
    "Hard": [
        '"It\'s supposed to be hard. If it wasn\'t hard, everyone would do it." — A League of Their Own',
        '"You don\'t have to be great to start, but you have to start to be great." — Zig Ziglar',
        '"Whether you think you can or you think you can\'t — you\'re right." — Henry Ford',
    ],
}


def _quote(verdict: str) -> str:
    pool = QUOTES.get(verdict, QUOTES["Moderate"])
    return pool[date.today().toordinal() % len(pool)]  # rotates daily, stable within a day


def _cfg() -> dict:
    return json.loads(CONFIG.read_text())


SLEEP_STATE = Path(__file__).with_name(".sleep_state.json")


def last_night(data: dict) -> tuple[str, dict | None]:
    """Return (today_iso, sleep_record) for LAST NIGHT only.

    Garmin dates a night's sleep by the wake-up day, so last night = today's record.
    Returns the record only if last night's sleep is actually present; otherwise None
    (we never fall back to an older night)."""
    today = date.today().isoformat()
    rec = data.get("days", {}).get(today)
    return today, (rec if rec and rec.get("sleep_hours") is not None else None)


def sleep_detail_lines(rec: dict) -> list:
    """The bed/wake + stages lines for a sleep record (shared by brief + sleep_watch)."""
    out = []
    bed = fmt_clock(rec.get("sleep_start_local"))
    wake = fmt_clock(rec.get("sleep_end_local"))
    if bed and wake:
        out.append(f"Bed {bed} → Wake {wake}")
    if rec.get("sleep_seconds"):
        line = f"Total {fmt_hms(rec['sleep_seconds'])}"
        if rec.get("sleep_score"):
            line += f" · score {rec['sleep_score']}/100"
        out.append(line)
    stages = []
    for label, key in [("Deep", "sleep_deep_seconds"), ("REM", "sleep_rem_seconds"),
                       ("Light", "sleep_light_seconds"), ("Awake", "sleep_awake_seconds")]:
        if rec.get(key):
            stages.append(f"{label} {fmt_hms(rec[key])}")
    if stages:
        out.append(" · ".join(stages))
    return out


def load_sleep_state() -> dict:
    if SLEEP_STATE.exists():
        try:
            return json.loads(SLEEP_STATE.read_text())
        except Exception:  # noqa: BLE001
            pass
    return {}


def save_sleep_state(d: dict) -> None:
    SLEEP_STATE.write_text(json.dumps(d))


def compose() -> str:
    cfg = _cfg()
    s = gs.build()
    r = s["daily_read"]
    lr = s["latest_recovery"]
    b = s["baselines"]

    data = gs.load_data()
    _, sleep_rec = last_night(data)  # LAST NIGHT only — no older fallback

    L = [f"☀️ Morning brief — {date.today().strftime('%a %d %b')}", ""]

    # --- Verdict ---
    L.append(f"Today: {r['verdict']} — {r['headline']}")
    if r["reasons"]:
        L.append(r["reasons"][0])
    L.append(SESSION_SUGGESTION.get(r["verdict"], ""))

    # --- Sleep detail (last night only) ---
    L.append("")
    L.append("🛌 Sleep (last night)")
    if sleep_rec:
        L += sleep_detail_lines(sleep_rec)
    else:
        L.append("Not synced yet — I'll text you your sleep as soon as it lands.")

    # --- Recovery numbers ---
    L.append("")
    L.append("📊 Recovery")
    hrv_tr = ARROW.get(lr.get("hrv_trend"), "")
    L.append(f"HRV {lr.get('hrv')}ms (7-day {lr.get('hrv_7d_avg')} {hrv_tr}, band {b.get('hrv_band_low')}–{b.get('hrv_band_high')})")
    rhr_tr = ARROW.get(lr.get("rhr_trend"), "")
    L.append(f"Resting HR {lr.get('resting_hr')} (7-day {lr.get('rhr_7d_avg')} {rhr_tr}, norm ~{b.get('rhr_mean')})")
    fb = lr.get("readiness_feedback")
    L.append(f"Readiness {lr.get('readiness')}/100" + (f" — {fb}" if fb else ""))
    bb, stress = lr.get("body_battery_high"), lr.get("stress_avg")
    extras = []
    if bb is not None:
        extras.append(f"Body Battery peaked {bb}")
    if stress is not None:
        extras.append(f"Stress avg {stress}")
    if extras:
        L.append(" · ".join(extras))

    # --- Event countdown (from the events store) ---
    try:
        import events
        up = events.upcoming()
        if up:
            L.append("")
            for e in up[:2]:  # next couple of events
                d = datetime.strptime(e["date"], "%Y-%m-%d").strftime("%d %b")
                L.append(f"\U0001F3C1 {e['name']}: {e['days_to']} days to go ({d})")
    except Exception:  # noqa: BLE001
        pass

    # Motivational quote matched to today's call
    L.append("")
    L.append(f"💬 {_quote(r['verdict'])}")

    return "\n".join(L)


def send_brief() -> tuple[bool, str]:
    import imessage
    cfg = _cfg()
    today, sleep_rec = last_night(gs.load_data())
    text = cfg.get("bot_prefix", "") + compose()
    ok, detail = imessage.send(cfg["imessage_handle"], text)
    if ok:
        # If last night's sleep was in the brief, it's delivered; if not, the
        # sleep_watch will send it separately once it syncs.
        save_sleep_state({"date": today, "sent": bool(sleep_rec)})
    return ok, detail


if __name__ == "__main__":
    import sys
    if "--send" in sys.argv:
        ok, msg = send_brief()
        print("sent:" if ok else "FAILED:", msg)
    else:
        print(compose())
