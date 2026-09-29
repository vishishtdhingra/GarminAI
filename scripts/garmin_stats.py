"""
garmin_stats.py — the shared "brain" for the coach and the dashboard.

Pure, read-only computation over garmin/data.json. No network, nothing written
back to Garmin. Produces baselines, recent recovery, training volume/load, and a
transparent daily training verdict (Rest / Easy / Moderate / Hard) with reasons.

Usage:
    .venv/bin/python scripts/garmin_stats.py                 # human-readable text
    .venv/bin/python scripts/garmin_stats.py --format json   # machine-readable JSON
"""

from __future__ import annotations

import argparse
import json
import statistics as st
from datetime import date, datetime, timedelta

from garmin_common import DATA_JSON, humanize, m_to_km, m_to_miles, pace_per_km

ZONES = ["Rest", "Easy", "Moderate", "Hard"]

# Activity types that count as "hard" for consecutive-hard-day logic.
HARD_TYPES = {"hiit", "running", "indoor_rowing", "cycling", "strength_training"}


# --- loading / small helpers -------------------------------------------------
def load_data() -> dict:
    return json.loads(DATA_JSON.read_text())


def _d(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def _series(days: dict, key: str, upto: date | None = None, window: int | None = None):
    """Return (date, value) pairs sorted by date for a metric, optionally windowed."""
    out = []
    for ds, rec in days.items():
        v = rec.get(key)
        if v is None:
            continue
        dd = _d(ds)
        if upto and dd > upto:
            continue
        if window and dd < (upto - timedelta(days=window - 1)):
            continue
        out.append((dd, v))
    out.sort()
    return out


def _ref_date(data: dict) -> date:
    """Most recent date present in the data (days or activities)."""
    ds = list(data["days"].keys()) + [a["date"] for a in data["activities"] if a.get("date")]
    return _d(max(ds)) if ds else date.today()


def _act_date(a: dict) -> date | None:
    try:
        return _d(a["date"])
    except (KeyError, ValueError, TypeError):
        return None


def _round(x, n=1):
    return round(x, n) if isinstance(x, (int, float)) else x


# --- baselines ---------------------------------------------------------------
def baselines(data: dict, ref: date, window: int = 60) -> dict:
    days = data["days"]
    hrv = [v for _, v in _series(days, "hrv_last_night", ref, window)]
    rhr = [v for _, v in _series(days, "resting_hr", ref, window)]
    slp = [v for _, v in _series(days, "sleep_hours", ref, window)]

    # Garmin's own HRV balanced band (latest available)
    band = _series(days, "hrv_baseline_low", ref)
    band_hi = _series(days, "hrv_baseline_high", ref)
    return {
        "window_days": window,
        "hrv_mean": _round(st.mean(hrv)) if hrv else None,
        "hrv_sd": _round(st.pstdev(hrv)) if len(hrv) > 1 else None,
        "hrv_band_low": band[-1][1] if band else None,
        "hrv_band_high": band_hi[-1][1] if band_hi else None,
        "rhr_mean": _round(st.mean(rhr)) if rhr else None,
        "rhr_sd": _round(st.pstdev(rhr)) if len(rhr) > 1 else None,
        "sleep_mean": _round(st.mean(slp)) if slp else None,
    }


def _trend(latest, mean, tol) -> str:
    if latest is None or mean is None:
        return "flat"
    if latest > mean + tol:
        return "up"
    if latest < mean - tol:
        return "down"
    return "flat"


# --- latest recovery ---------------------------------------------------------
def latest_recovery(data: dict, ref: date, base: dict) -> dict:
    days = data["days"]
    days_desc = [ds for ds in sorted(days.keys(), reverse=True) if _d(ds) <= ref]

    def latest_with(key):
        """Most recent (date, record) that actually has this metric — so a metric
        that synced (e.g. HRV) never hides one that lagged (e.g. sleep) or vice versa."""
        for ds in days_desc:
            if days[ds].get(key) is not None:
                return ds, days[ds]
        return None, None

    hrv_d, hrv_r = latest_with("hrv_last_night")
    slp_d, slp_r = latest_with("sleep_hours")
    rhr_d, rhr_r = latest_with("resting_hr")
    rdy_d, rdy_r = latest_with("readiness_score")
    _, bb_r = latest_with("body_battery_high")
    _, str_r = latest_with("stress_avg")

    anchor = max([d for d in (hrv_d, slp_d, rdy_d) if d], default=None)
    if anchor is None:
        return {}

    def avg7(key, upto):
        if not upto:
            return None
        xs = [v for _, v in _series(days, key, _d(upto), 7)]
        return _round(st.mean(xs)) if xs else None

    def g(rec, key):
        return rec.get(key) if rec else None

    return {
        "date": anchor,
        "sleep_date": slp_d,          # the night the sleep figures are from
        "hrv": g(hrv_r, "hrv_last_night"),
        "hrv_7d_avg": avg7("hrv_last_night", hrv_d),
        "hrv_trend": _trend(g(hrv_r, "hrv_last_night"), base.get("hrv_mean"), 3),
        "resting_hr": g(rhr_r, "resting_hr"),
        "rhr_7d_avg": avg7("resting_hr", rhr_d),
        "rhr_trend": _trend(g(rhr_r, "resting_hr"), base.get("rhr_mean"), 2),
        "sleep_hours": g(slp_r, "sleep_hours"),
        "sleep_7d_avg": avg7("sleep_hours", slp_d),
        "sleep_score": g(slp_r, "sleep_score"),
        "readiness": g(rdy_r, "readiness_score"),
        "readiness_7d_avg": avg7("readiness_score", rdy_d),
        "readiness_feedback": humanize(g(rdy_r, "readiness_feedback")),
        "body_battery_high": g(bb_r, "body_battery_high"),
        "stress_avg": g(str_r, "stress_avg"),
    }


# --- training volume / load --------------------------------------------------
def _window_acts(acts, start: date, end: date):
    return [a for a in acts if (dd := _act_date(a)) and start <= dd <= end]


def _hours(acts):
    return sum((a.get("duration_seconds") or 0) for a in acts) / 3600.0


def weekly_volume(data: dict, ref: date, n: int = 12) -> list:
    acts = data["activities"]
    weeks = []
    for w in range(n):
        end = ref - timedelta(days=7 * w)
        start = end - timedelta(days=6)
        wk = _window_acts(acts, start, end)
        weeks.append({
            "week_start": str(start),
            "week_end": str(end),
            "sessions": len(wk),
            "hours": _round(_hours(wk)),
            "run_km": _round(sum((a.get("distance_m") or 0) for a in wk) / 1000.0),
            "vert_m": round(sum((a.get("elevation_gain_m") or 0) for a in wk)),
            "avg_hr": (round(st.mean([a["avg_hr"] for a in wk if a.get("avg_hr")]))
                       if any(a.get("avg_hr") for a in wk) else None),
        })
    weeks.reverse()  # oldest → newest for charting
    return weeks


def weekly_naps(data: dict, ref: date, n: int = 12) -> list:
    """Per-week total nap minutes for the last n weeks (oldest → newest)."""
    days = data["days"]
    weeks = []
    for w in range(n):
        end = ref - timedelta(days=7 * w)
        start = end - timedelta(days=6)
        total = 0
        for ds, rec in days.items():
            try:
                d = _d(ds)
            except ValueError:
                continue
            if start <= d <= end and rec.get("nap_seconds"):
                total += rec["nap_seconds"]
        weeks.append({"week_end": str(end), "nap_min": round(total / 60)})
    weeks.reverse()
    return weeks


def period_totals(data: dict, ref: date) -> dict:
    acts = data["activities"]
    data_start = min((_act_date(a) for a in acts if _act_date(a)), default=ref)
    out = {}
    for label, dd in [("7d", 7), ("30d", 30), ("90d", 90), ("180d", 180), ("365d", 365)]:
        start = ref - timedelta(days=dd - 1)
        wk = _window_acts(acts, start, ref)
        out[label] = {
            "sessions": len(wk),
            "hours": _round(_hours(wk)),
            "run_km": _round(sum((a.get("distance_m") or 0) for a in wk) / 1000.0),
            "vert_m": round(sum((a.get("elevation_gain_m") or 0) for a in wk)),
            "partial": start < data_start,  # true if window predates our data
        }
    return out


def activity_breakdown(data: dict, ref: date, window: int = 90) -> list:
    acts = _window_acts(data["activities"], ref - timedelta(days=window - 1), ref)
    by_type: dict = {}
    for a in acts:
        t = a.get("type", "other")
        b = by_type.setdefault(t, {"type": t, "sessions": 0, "hours": 0.0})
        b["sessions"] += 1
        b["hours"] += (a.get("duration_seconds") or 0) / 3600.0
    for b in by_type.values():
        b["hours"] = _round(b["hours"])
    return sorted(by_type.values(), key=lambda x: -x["sessions"])


def recent_load(data: dict, ref: date) -> dict:
    acts = data["activities"]
    h7 = _hours(_window_acts(acts, ref - timedelta(days=6), ref))
    h28 = _hours(_window_acts(acts, ref - timedelta(days=27), ref))
    chronic_weekly = h28 / 4.0
    acr = (h7 / chronic_weekly) if chronic_weekly > 0 else None

    # consecutive training days ending at the most recent training day
    trained_days = {_act_date(a) for a in acts if _act_date(a)}
    streak = 0
    cur = ref
    # find most recent trained day at/just before ref
    while cur >= ref - timedelta(days=10) and cur not in trained_days:
        cur -= timedelta(days=1)
    while cur in trained_days:
        streak += 1
        cur -= timedelta(days=1)

    return {
        "sessions_3d": len(_window_acts(acts, ref - timedelta(days=2), ref)),
        "sessions_7d": len(_window_acts(acts, ref - timedelta(days=6), ref)),
        "hours_7d": _round(h7),
        "hours_28d": _round(h28),
        "chronic_weekly_hours": _round(chronic_weekly),
        "acute_chronic_ratio": _round(acr, 2) if acr else None,
        "consecutive_training_days": streak,
    }


# --- the daily verdict -------------------------------------------------------
def daily_read(latest: dict, base: dict, load: dict) -> dict:
    readiness = latest.get("readiness")
    reasons = []

    # Base zone from Garmin readiness (calibrated to the user's distribution)
    if readiness is None:
        idx = 2  # default Moderate if we somehow lack readiness
        reasons.append("No readiness score today; defaulting to a moderate call.")
    elif readiness >= 65:
        idx = 3
    elif readiness >= 50:
        idx = 2
    elif readiness >= 35:
        idx = 1
    else:
        idx = 0
    if readiness is not None:
        reasons.append(f"Garmin training readiness is {readiness}/100.")

    # Red flags — each nudges one level easier
    flags = []
    hrv, hrv7 = latest.get("hrv"), latest.get("hrv_7d_avg")
    band_low = base.get("hrv_band_low")
    if hrv is not None and band_low is not None and hrv < band_low and (hrv7 is None or hrv < hrv7):
        flags.append(f"HRV {hrv}ms is below your balanced band (≥{band_low}) and your 7-day average.")
    rhr, rhr_mean = latest.get("resting_hr"), base.get("rhr_mean")
    if rhr is not None and rhr_mean is not None and rhr > rhr_mean + 5:
        flags.append(f"Resting HR {rhr} is well above your norm (~{rhr_mean}).")
    slp = latest.get("sleep_hours")
    if slp is not None and slp < 5:
        flags.append(f"Only {slp}h sleep last night.")
    acr = load.get("acute_chronic_ratio")
    if acr is not None and acr > 1.5:
        flags.append(f"Training load is spiking (last 7 days {acr}× your recent weekly norm).")
    if load.get("consecutive_training_days", 0) >= 4:
        flags.append(f"{load['consecutive_training_days']} straight training days — fatigue accumulates.")

    idx = max(0, idx - len(flags))
    if readiness is not None and readiness < 35:
        idx = 0  # never above Rest when readiness is very low

    reasons.extend(flags)
    verdict = ZONES[idx]
    # A short headline line the coach can lean on
    headline = {
        "Hard": "Green light — you can push today.",
        "Moderate": "Moderate day — train, but keep it controlled.",
        "Easy": "Ease off — keep it light today.",
        "Rest": "Rest day — let your body recover.",
    }[verdict]
    return {"verdict": verdict, "headline": headline, "reasons": reasons, "flags": flags}


# --- recent detail (for the bot to answer "how was yesterday's workout?") ----
def recent_workouts(data: dict, ref: date, days: int = 14) -> list:
    start = ref - timedelta(days=days - 1)
    out = []
    for a in data["activities"]:
        d = _act_date(a)
        if not d or d < start or d > ref:
            continue
        dur = a.get("duration_seconds")
        dist = a.get("distance_m")
        out.append({
            "date": a.get("date"),
            "name": a.get("name"),
            "type": a.get("type"),
            "duration_min": round(dur / 60) if dur else None,
            "distance_km": m_to_km(dist) if dist else None,
            "vert_m": round(a["elevation_gain_m"]) if a.get("elevation_gain_m") else None,
            "avg_hr": round(a["avg_hr"]) if a.get("avg_hr") else None,
            "max_hr": round(a["max_hr"]) if a.get("max_hr") else None,
            "pace_per_km": pace_per_km(dist, dur) if (dist and dur) else None,
            "calories": round(a["calories"]) if a.get("calories") else None,
            "aerobic_te": a.get("aerobic_te"),
            "anaerobic_te": a.get("anaerobic_te"),
            "training_effect_label": a.get("training_effect_label"),
            # per-lap splits/intervals (with readable pace) when available
            "laps": [{**l, "pace_per_km": pace_per_km(l.get("distance_m"), l.get("duration_s"))}
                     for l in (a.get("laps") or [])] or None,
        })
    out.sort(key=lambda x: (x["date"] or ""), reverse=True)
    return out


def recent_days(data: dict, ref: date, days: int = 10) -> list:
    out = []
    start = ref - timedelta(days=days - 1)
    for ds in sorted(data["days"].keys(), reverse=True):
        d = _d(ds)
        if d > ref or d < start:
            continue
        rec = data["days"][ds]
        out.append({
            "date": ds,
            "sleep_hours": rec.get("sleep_hours"),
            "sleep_score": rec.get("sleep_score"),
            "hrv": rec.get("hrv_last_night"),
            "resting_hr": rec.get("resting_hr"),
            "readiness": rec.get("readiness_score"),
            "body_battery_high": rec.get("body_battery_high"),
            "stress_avg": rec.get("stress_avg"),
            "nap_minutes": round(rec["nap_seconds"] / 60) if rec.get("nap_seconds") else 0,
        })
    return out


# --- assemble everything -----------------------------------------------------
def build(data: dict | None = None) -> dict:
    data = data or load_data()
    ref = _ref_date(data)
    base = baselines(data, ref)
    latest = latest_recovery(data, ref, base)
    load = recent_load(data, ref)
    return {
        "as_of": str(ref),
        "data_range": data.get("range"),
        "baselines": base,
        "latest_recovery": latest,
        "recent_load": load,
        "daily_read": daily_read(latest, base, load),
        "weekly_volume": weekly_volume(data, ref),
        "period_totals": period_totals(data, ref),
        "activity_breakdown": activity_breakdown(data, ref),
        "upcoming_events": _upcoming_events(),
    }


def _upcoming_events() -> list:
    try:
        import events
        return events.upcoming()
    except Exception:  # noqa: BLE001
        return []


# --- text rendering ----------------------------------------------------------
def to_text(s: dict) -> str:
    L = []
    r = s["daily_read"]
    lr = s["latest_recovery"]
    ld = s["recent_load"]
    b = s["baselines"]
    L.append(f"AS OF {s['as_of']}  (data {s['data_range']['start']} → {s['data_range']['end']})")
    L.append("")
    L.append(f"TODAY'S READ: {r['verdict'].upper()} — {r['headline']}")
    for reason in r["reasons"]:
        L.append(f"  • {reason}")
    L.append("")
    L.append("RECOVERY (latest / 7-day avg):")
    L.append(f"  HRV        {lr.get('hrv')}ms / {lr.get('hrv_7d_avg')}ms   (band {b.get('hrv_band_low')}–{b.get('hrv_band_high')}, trend {lr.get('hrv_trend')})")
    L.append(f"  Resting HR {lr.get('resting_hr')} / {lr.get('rhr_7d_avg')}   (norm ~{b.get('rhr_mean')}, trend {lr.get('rhr_trend')})")
    L.append(f"  Sleep      {lr.get('sleep_hours')}h / {lr.get('sleep_7d_avg')}h   (norm ~{b.get('sleep_mean')}h)")
    L.append(f"  Readiness  {lr.get('readiness')} / {lr.get('readiness_7d_avg')}   ({lr.get('readiness_feedback')})")
    L.append("")
    L.append("TRAINING LOAD:")
    L.append(f"  Last 7 days: {ld['sessions_7d']} sessions, {ld['hours_7d']}h "
             f"(vs ~{ld['chronic_weekly_hours']}h/wk norm, ratio {ld['acute_chronic_ratio']})")
    L.append(f"  Consecutive training days: {ld['consecutive_training_days']}")
    L.append("")
    L.append("WEEKLY VOLUME (last weeks):")
    for w in s["weekly_volume"][-6:]:
        L.append(f"  {w['week_start']}..{w['week_end']}: {w['sessions']} sess, {w['hours']}h, "
                 f"{w['run_km']}km, {w['vert_m']}m vert, avgHR {w['avg_hr']}")
    L.append("")
    L.append("PERIOD TOTALS:")
    for label, p in s["period_totals"].items():
        tag = " (partial)" if p["partial"] else ""
        L.append(f"  {label}: {p['sessions']} sessions, {p['hours']}h{tag}")
    L.append("")
    L.append("ACTIVITY MIX (last 90d):")
    for a in s["activity_breakdown"]:
        L.append(f"  {a['type']}: {a['sessions']} sessions, {a['hours']}h")
    if s.get("upcoming_events"):
        L.append("")
        L.append("UPCOMING EVENTS:")
        for e in s["upcoming_events"]:
            L.append(f"  {e['name']} — {e['date']} ({e['days_to']} days, {e.get('type','event')})")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute Garmin training/recovery stats (read-only).")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    args = ap.parse_args()
    s = build()
    if args.format == "json":
        print(json.dumps(s, indent=2, ensure_ascii=False))
    else:
        print(to_text(s))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
