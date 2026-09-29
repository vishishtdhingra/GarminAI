"""
claude_brain.py — turn a texted question into a short coach reply.

Gathers the athlete's stats locally (garmin_stats), then asks the user's Claude
(via `claude -p`, using their own plan) to answer briefly. If Claude is
unavailable, falls back to a rule-based reply so the bot never goes silent.
"""

from __future__ import annotations

import json

import ai
import garmin_stats as gs

PERSONA = (
    "You are the user's personal endurance/fitness coach, replying over iMessage. "
    "Be warm, direct and BRIEF: 2-5 short sentences, plain text (no markdown, no "
    "bullet headers). Base everything ONLY on the JSON stats provided — never invent "
    "numbers. Do NOT use any tools; just answer. The daily verdict scale is "
    "Rest / Easy / Moderate / Hard. If they ask about today or whether to train, lead "
    "with the verdict, then a one-line why, then a concrete suggestion. "
    "The JSON includes 'recent_workouts' (individual sessions, newest first) and "
    "'recent_days' (per-day recovery, including 'nap_minutes' — count naps as extra "
    "recovery on top of overnight sleep), so you CAN answer specific questions like "
    "'how was yesterday's workout' using real pace/HR/distance/duration. "
    "It also includes 'upcoming_events' (races/goals with days_to) — ALWAYS factor these "
    "into your advice (taper as a race nears, prioritise race-specific work, frame "
    "questions against the countdown), and mention the countdown when relevant."
)


def _claude_reply(prompt: str) -> str | None:
    """Ask whatever AI backend the user configured (see ai.py)."""
    return ai.ask(prompt)


def rule_based_reply(stats: dict, question: str) -> str:
    """Deterministic fallback using the same engine as the dashboard."""
    q = (question or "").lower()
    r = stats["daily_read"]
    lr = stats["latest_recovery"]
    wv = stats["weekly_volume"][-1]
    if any(w in q for w in ("week", "volume", "last 7")):
        return (f"Last 7 days: {wv['sessions']} sessions, {wv['hours']}h"
                + (f", {wv['run_km']}km running" if wv['run_km'] else "")
                + f". Readiness is averaging {lr.get('readiness_7d_avg')} and HRV "
                f"{lr.get('hrv_7d_avg')}ms.")
    if any(w in q for w in ("flat", "tired", "sore", "off", "why")):
        bits = r["flags"] or ["Nothing obvious is off in your numbers."]
        return "Here's what stands out: " + " ".join(bits)
    # default: today's read
    return (f"Today: {r['verdict']} — {r['headline']} "
            f"Readiness {lr.get('readiness')}, HRV {lr.get('hrv')}ms, "
            f"sleep {lr.get('sleep_hours')}h.")


def answer(question: str) -> str:
    data = gs.load_data()
    stats = gs.build(data)
    ref = gs._ref_date(data)
    payload = {
        **stats,
        "recent_workouts": gs.recent_workouts(data, ref, days=14),
        "recent_days": gs.recent_days(data, ref, days=10),
    }
    prompt = (
        PERSONA
        + "\n\nAthlete's current data (JSON):\n"
        + json.dumps(payload, ensure_ascii=False)
        + f"\n\nAthlete just texted: \"{question}\"\n\nYour brief reply:"
    )
    reply = _claude_reply(prompt)
    if not reply:
        reply = rule_based_reply(stats, question)
    # keep it text-message sized
    return reply.strip()[:1200]


WORKOUT_PERSONA = (
    "You are the user's endurance coach. They JUST finished the workout in the data. "
    "In 2-4 short sentences (plain text, no markdown, no bullets), give your take: what "
    "this session mainly developed — aerobic base / tempo / anaerobic / speed / strength "
    "/ recovery — using Garmin's training-effect numbers (aerobic_te and anaerobic_te are "
    "0-5: ~1 minor, 2-3 maintaining, 3-4 improving, 4.5+ highly improving/overreaching). "
    "Then one line on how it fits their recent load, recovery, and any upcoming event. Be "
    "specific and encouraging; reference the actual numbers. If the workout has a 'laps' "
    "array (splits/intervals), comment briefly on the splits — pacing consistency, HR "
    "drift, or work vs rest efforts."
)


def _rule_based_take(a: dict) -> str:
    ae = a.get("aerobic_te") or 0
    an = a.get("anaerobic_te") or 0
    mins = round((a.get("duration_seconds") or 0) / 60)
    if ae >= an + 0.5:
        focus = "mostly aerobic (endurance base)"
    elif an >= ae + 0.5:
        focus = "mostly anaerobic (speed/power)"
    else:
        focus = "a mixed aerobic + anaerobic effort"
    return (f"{a.get('name', 'Workout')} — {mins} min. Garmin training effect: "
            f"aerobic {ae:.1f}/5, anaerobic {an:.1f}/5, so this was {focus}. "
            f"Logged it to your training record.")


def workout_take(activity: dict, stats: dict | None = None) -> str:
    stats = stats or gs.build()
    # add readable min/km pace to each lap so the take talks pace, not m/s
    act = activity
    if activity.get("laps"):
        from garmin_common import pace_per_km
        act = {**activity, "laps": [
            {**l, "pace_per_km": pace_per_km(l.get("distance_m"), l.get("duration_s"))}
            for l in activity["laps"]]}
    payload = {
        "workout": act,
        "recent_load": stats.get("recent_load"),
        "latest_recovery": stats.get("latest_recovery"),
        "this_week": stats.get("weekly_volume", [{}])[-1],
        "upcoming_events": stats.get("upcoming_events"),
    }
    prompt = (WORKOUT_PERSONA + "\n\nData (JSON):\n"
              + json.dumps(payload, ensure_ascii=False) + "\n\nYour take:")
    reply = _claude_reply(prompt) or _rule_based_take(activity)
    return reply.strip()[:1200]


if __name__ == "__main__":
    import sys
    q = " ".join(sys.argv[1:]) or "coach me"
    print(answer(q))
