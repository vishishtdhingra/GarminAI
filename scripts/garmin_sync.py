"""
Garmin data sync — READ ONLY.

Pulls your recent workouts and daily wellness (sleep, HRV, resting HR, Body
Battery, stress, steps, training readiness) from Garmin Connect and saves them
into the local `garmin/` folder as:
  - garmin/data.json                     (clean structured data — source of truth)
  - garmin/wellness/YYYY-MM-DD.md        (one plain-English note per day)
  - garmin/workouts/YYYY-MM-DD-*.md      (one plain-English note per workout)

This NEVER writes anything back to your Garmin account. It only reads.

Usage:
    .venv/bin/python scripts/garmin_sync.py            # last 30 days
    .venv/bin/python scripts/garmin_sync.py --days 365 # last year (backfill)
    .venv/bin/python scripts/garmin_sync.py --start 2026-01-01 --end 2026-02-01
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import date, datetime, timedelta

from garmin_common import (
    DATA_DIR,
    DATA_JSON,
    WELLNESS_DIR,
    WORKOUTS_DIR,
    daterange,
    dig,
    fmt_clock,
    fmt_hms,
    fmt_hours,
    fmt_mmss,
    humanize,
    load_client,
    local_from_gmt,
    local_ts_from_ms,
    m_to_ft,
    m_to_km,
    m_to_miles,
    nice_date,
    pace_per_km,
    set_title,
    slugify,
)


# --- Wellness extraction -----------------------------------------------------
def extract_wellness(g, cdate: str) -> dict:
    """Pull one day of wellness data and return a clean dict (defensive)."""
    w: dict = {"date": cdate}

    def safe(fn, *args):
        try:
            return fn(*args)
        except Exception:
            return None

    sleep = safe(g.get_sleep_data, cdate)
    hrv = safe(g.get_hrv_data, cdate)
    stress = safe(g.get_stress_data, cdate)
    readiness = safe(g.get_training_readiness, cdate)
    summary = safe(g.get_user_summary, cdate)
    bb = safe(g.get_body_battery, cdate)

    # Sleep
    if sleep:
        dto = dig(sleep, "dailySleepDTO", default={}) or {}
        w["sleep_seconds"] = dto.get("sleepTimeSeconds")
        w["sleep_hours"] = fmt_hours(dto.get("sleepTimeSeconds"))
        w["sleep_deep_seconds"] = dto.get("deepSleepSeconds")
        w["sleep_light_seconds"] = dto.get("lightSleepSeconds")
        w["sleep_rem_seconds"] = dto.get("remSleepSeconds")
        w["sleep_awake_seconds"] = dto.get("awakeSleepSeconds")
        w["sleep_score"] = dig(dto, "sleepScores", "overall", "value")
        w["sleep_start_local"] = local_ts_from_ms(dto.get("sleepStartTimestampLocal"))
        w["sleep_end_local"] = local_ts_from_ms(dto.get("sleepEndTimestampLocal"))
        # Naps (daytime sleep, tracked separately from the overnight sleep)
        w["nap_seconds"] = dto.get("napTimeSeconds")
        naps = []
        for n in (dto.get("dailyNapDTOS") or []):
            naps.append({
                "start_local": local_from_gmt(n.get("napStartTimestampGMT"), n.get("napStartTimeOffset")),
                "end_local": local_from_gmt(n.get("napEndTimestampGMT"), n.get("napEndTimeOffset")),
                "duration_s": n.get("napTimeSec"),
                "feedback": humanize(n.get("napFeedback")),
            })
        w["naps"] = naps or None

    # HRV
    if hrv:
        w["hrv_last_night"] = dig(hrv, "hrvSummary", "lastNightAvg")
        w["hrv_status"] = dig(hrv, "hrvSummary", "status")
        w["hrv_weekly_avg"] = dig(hrv, "hrvSummary", "weeklyAvg")
        w["hrv_baseline_low"] = dig(hrv, "hrvSummary", "baseline", "balancedLow")
        w["hrv_baseline_high"] = dig(hrv, "hrvSummary", "baseline", "balancedUpper")

    # Resting HR (prefer daily summary; fall back to rhr endpoint)
    rhr = dig(summary, "restingHeartRate") if summary else None
    if rhr is None:
        rhr_day = safe(g.get_rhr_day, cdate)
        rhr = dig(
            rhr_day, "allMetrics", "metricsMap", "WELLNESS_RESTING_HEART_RATE",
        )
        if isinstance(rhr, list) and rhr:
            rhr = rhr[0].get("value")
    w["resting_hr"] = rhr

    # Steps + calories from daily summary
    if summary:
        w["steps"] = summary.get("totalSteps")
        w["step_goal"] = summary.get("dailyStepGoal")
        w["calories"] = summary.get("totalKilocalories")

    # Body Battery (get_body_battery returns a list, usually one entry per day)
    if bb:
        entry = bb[0] if isinstance(bb, list) and bb else (bb if isinstance(bb, dict) else None)
        if isinstance(entry, dict):
            w["body_battery_charged"] = entry.get("charged")
            w["body_battery_drained"] = entry.get("drained")
            levels = []
            for row in entry.get("bodyBatteryValuesArray") or []:
                # rows look like [timestamp, (status,) level]; grab plausible 0-100 ints
                if isinstance(row, (list, tuple)):
                    for v in row:
                        if isinstance(v, (int, float)) and 0 <= v <= 100 and v != row[0]:
                            levels.append(int(v))
            if levels:
                w["body_battery_high"] = max(levels)
                w["body_battery_low"] = min(levels)

    # Stress
    if stress:
        avg = stress.get("avgStressLevel")
        w["stress_avg"] = avg if (avg is not None and avg >= 0) else None
        mx = stress.get("maxStressLevel")
        w["stress_max"] = mx if (mx is not None and mx >= 0) else None

    # Training readiness
    if readiness:
        r0 = readiness[0] if isinstance(readiness, list) and readiness else readiness
        if isinstance(r0, dict):
            w["readiness_score"] = r0.get("score")
            w["readiness_level"] = r0.get("level")
            w["readiness_feedback"] = r0.get("feedbackShort") or r0.get("feedbackLong")

    return w


def has_wellness_data(w: dict) -> bool:
    """True if the day has at least one real metric (not just the date)."""
    keys = [k for k in w.keys() if k != "date"]
    return any(w.get(k) is not None for k in keys)


# --- Activity extraction -----------------------------------------------------
def extract_activity(a: dict) -> dict:
    start_local = a.get("startTimeLocal") or a.get("startTimeGMT") or ""
    day = start_local[:10] if start_local else ""
    atype = dig(a, "activityType", "typeKey") or "activity"
    return {
        "activity_id": a.get("activityId"),
        "date": day,
        "start_local": start_local,
        "name": a.get("activityName") or atype.replace("_", " ").title(),
        "type": atype,
        "duration_seconds": a.get("duration"),
        "moving_seconds": a.get("movingDuration"),
        "distance_m": a.get("distance"),
        "elevation_gain_m": a.get("elevationGain"),
        "avg_hr": a.get("averageHR"),
        "max_hr": a.get("maxHR"),
        "avg_speed_mps": a.get("averageSpeed"),
        "calories": a.get("calories"),
        # Garmin training-effect fields (for the workout "take")
        "aerobic_te": a.get("aerobicTrainingEffect"),
        "anaerobic_te": a.get("anaerobicTrainingEffect"),
        "training_effect_label": a.get("trainingEffectLabel"),
        "training_load": a.get("activityTrainingLoad"),
        "moderate_min": a.get("moderateIntensityMinutes"),
        "vigorous_min": a.get("vigorousIntensityMinutes"),
    }


def extract_lap(l: dict) -> dict:
    return {
        "lap": l.get("lapIndex"),
        "distance_m": l.get("distance"),
        "duration_s": l.get("duration"),
        "avg_hr": round(l["averageHR"]) if l.get("averageHR") else None,
        "max_hr": round(l["maxHR"]) if l.get("maxHR") else None,
        "avg_speed_mps": l.get("averageSpeed"),
        "cadence": round(l["averageRunCadence"]) if l.get("averageRunCadence") else None,
        "elev_gain_m": round(l["elevationGain"]) if l.get("elevationGain") is not None else None,
        "intensity": l.get("intensityType"),
    }


def enrich_splits(g, activities: list, types=("running",)) -> int:
    """Fetch per-lap splits for activities of the given types that don't have them yet.
    Idempotent: skips activities that already carry `laps`. Returns count fetched."""
    n = 0
    for a in activities:
        if a.get("type") not in types or a.get("laps") or not a.get("activity_id"):
            continue
        try:
            sp = g.get_activity_splits(a["activity_id"]) or {}
            laps = [extract_lap(l) for l in (sp.get("lapDTOs") or [])]
        except Exception:  # noqa: BLE001
            laps = []
        if laps:
            a["laps"] = laps
            n += 1
    return n


# --- Note (markdown) writers -------------------------------------------------
def line(label: str, value) -> str | None:
    return f"**{label}:** {value}" if value not in (None, "", "—") else None


# --- Obsidian tags (consistent, nested so they group cleanly) ----------------
TYPE_TAG = {"strength_training": "strength", "indoor_rowing": "rowing"}


def _dur_bucket(sec):
    if not sec:
        return None
    m = sec / 60
    return "duration/short" if m < 40 else "duration/medium" if m <= 75 else "duration/long"


def _intensity_from_hr(avg_hr):
    if not avg_hr:
        return None
    return "intensity/hard" if avg_hr > 140 else "intensity/moderate" if avg_hr >= 115 else "intensity/easy"


def workout_tags(a: dict) -> list:
    t = a.get("type", "activity")
    tags = ["workout", "type/" + TYPE_TAG.get(t, t)]
    for extra in (_dur_bucket(a.get("duration_seconds")), _intensity_from_hr(a.get("avg_hr"))):
        if extra:
            tags.append(extra)
    return tags


def wellness_tags(w: dict, trained_today: bool, rhr_threshold) -> list:
    tags = ["recovery"]
    sh = w.get("sleep_hours")
    if sh is not None:
        tags.append("sleep/poor" if sh < 5 else "sleep/short" if sh <= 6.5 else "sleep/good")
    # HRV tag from Garmin's own status (so it matches the note text), numeric fallback
    status = (w.get("hrv_status") or "").upper()
    hrv, lo, hi = w.get("hrv_last_night"), w.get("hrv_baseline_low"), w.get("hrv_baseline_high")
    if status == "BALANCED":
        tags.append("hrv/balanced")
    elif status in ("LOW", "POOR"):
        tags.append("hrv/low")
    elif hrv is not None and lo and hi:
        tags.append("hrv/low" if hrv < lo else "hrv/high" if hrv > hi else "hrv/balanced")
    rhr = w.get("resting_hr")
    if rhr is not None and rhr_threshold:
        tags.append("rhr/elevated" if rhr > rhr_threshold else "rhr/normal")
    r = w.get("readiness_score")
    if r is not None:
        tags.append("readiness/rest" if r < 35 else "readiness/low" if r < 50
                    else "readiness/moderate" if r < 65 else "readiness/ready")
    if trained_today and r is not None and r < 35:
        tags.append("pushed-through-fatigue")
    return tags


def _yaml_tags(tags: list) -> list:
    return ["tags:"] + [f"  - {t}" for t in tags]


def write_wellness_note(w: dict, workout_links=None, prev_date=None,
                        next_date=None, rhr_threshold=None) -> None:
    workout_links = workout_links or []
    d = datetime.strptime(w["date"], "%Y-%m-%d").date()
    fm = [
        "---",
        f"date: {w['date']}",
        "type: wellness",
    ]
    for key in ("sleep_hours", "hrv_last_night", "resting_hr",
                "body_battery_high", "readiness_score"):
        if w.get(key) is not None:
            fm.append(f"{key}: {w[key]}")
    fm += _yaml_tags(wellness_tags(w, bool(workout_links), rhr_threshold))
    fm.append("---")

    body = [f"# Recovery — {nice_date(d)}", ""]

    # Sleep line
    if w.get("sleep_seconds"):
        stages = []
        if w.get("sleep_deep_seconds"):
            stages.append(f"deep {fmt_hms(w['sleep_deep_seconds'])}")
        if w.get("sleep_rem_seconds"):
            stages.append(f"REM {fmt_hms(w['sleep_rem_seconds'])}")
        if w.get("sleep_light_seconds"):
            stages.append(f"light {fmt_hms(w['sleep_light_seconds'])}")
        stage_txt = f" ({', '.join(stages)})" if stages else ""
        score_txt = f" — score {w['sleep_score']}/100" if w.get("sleep_score") else ""
        body.append(f"**Sleep:** {fmt_hms(w['sleep_seconds'])}{stage_txt}{score_txt}")

    # Naps (daytime)
    if w.get("nap_seconds"):
        detail = []
        for nap in (w.get("naps") or []):
            st = fmt_clock(nap.get("start_local"))
            detail.append(f"{fmt_hms(nap['duration_s'])}" + (f" at {st}" if st else ""))
        extra = f" ({', '.join(detail)})" if detail else ""
        body.append(f"**Naps:** {fmt_hms(w['nap_seconds'])}{extra}")

    # HRV line
    if w.get("hrv_last_night") is not None:
        norm = ""
        if w.get("hrv_baseline_low") and w.get("hrv_baseline_high"):
            norm = f" (your balanced range ~{w['hrv_baseline_low']}–{w['hrv_baseline_high']} ms)"
        status = f" — {humanize(w['hrv_status']).lower()}" if w.get("hrv_status") else ""
        body.append(f"**HRV:** {w['hrv_last_night']} ms{status}{norm}")

    for label, key, suffix in [
        ("Resting HR", "resting_hr", " bpm"),
    ]:
        if w.get(key) is not None:
            body.append(f"**{label}:** {w[key]}{suffix}")

    # Body battery
    if w.get("body_battery_high") is not None:
        low = f", dipped to {w['body_battery_low']}" if w.get("body_battery_low") is not None else ""
        body.append(f"**Body Battery:** peaked at {w['body_battery_high']}{low}")

    # Stress
    if w.get("stress_avg") is not None:
        mx = f", max {w['stress_max']}" if w.get("stress_max") is not None else ""
        body.append(f"**Stress:** avg {w['stress_avg']}{mx}")

    # Steps
    if w.get("steps") is not None:
        goal = f" / {w['step_goal']:,} goal" if w.get("step_goal") else ""
        body.append(f"**Steps:** {w['steps']:,}{goal}")

    # Readiness
    if w.get("readiness_score") is not None:
        fb = f' — {humanize(w["readiness_feedback"])}' if w.get("readiness_feedback") else ""
        body.append(f"**Training readiness:** {w['readiness_score']}/100{fb}")

    # Links section (connects this day to its workouts and the timeline)
    body.append("")
    body.append("## Links")
    if workout_links:
        body.append("- Workouts today: " + ", ".join(f"[[{n}]]" for n in workout_links))
    else:
        body.append("- Workouts today: none (rest day)")
    chain = []
    if prev_date:
        chain.append(f"[[{prev_date}]] (prev)")
    if next_date:
        chain.append(f"[[{next_date}]] (next)")
    if chain:
        body.append("- Timeline: " + " · ".join(chain))

    text = "\n".join(fm) + "\n\n" + "\n".join(body) + "\n"
    (WELLNESS_DIR / f"{w['date']}.md").write_text(text, encoding="utf-8")


def write_workout_note(a: dict, seen_slugs: set) -> str | None:
    if not a.get("date"):
        return
    slug = slugify(a.get("name") or a.get("type") or "activity")
    base = f"{a['date']}-{slug}"
    fname = base
    i = 2
    while fname in seen_slugs:
        fname = f"{base}-{i}"
        i += 1
    seen_slugs.add(fname)

    d = datetime.strptime(a["date"], "%Y-%m-%d").date()
    when = ""
    if a.get("start_local") and len(a["start_local"]) >= 16:
        try:
            t = datetime.strptime(a["start_local"][:19], "%Y-%m-%d %H:%M:%S")
            when = ", " + t.strftime("%-I:%M %p")
        except ValueError:
            pass

    fm = [
        "---",
        f"date: {a['date']}",
        "type: workout",
        f"activity: {a.get('type', 'activity')}",
    ]
    if a.get("distance_m"):
        fm.append(f"distance_km: {m_to_km(a['distance_m'])}")
    if a.get("duration_seconds"):
        fm.append(f"duration_min: {round(a['duration_seconds'] / 60)}")
    fm += _yaml_tags(workout_tags(a))
    fm.append("---")

    pretty_type = a.get("type", "activity").replace("_", " ").title()
    body = [f"# {a.get('name', pretty_type)} — {nice_date(d)}{when}", ""]

    candidates = [
        ("Type", pretty_type),
    ]
    if a.get("duration_seconds"):
        moving = f" (moving {fmt_hms(a['moving_seconds'])})" if a.get("moving_seconds") else ""
        candidates.append(("Duration", f"{fmt_hms(a['duration_seconds'])}{moving}"))
    if a.get("distance_m"):
        candidates.append(
            ("Distance", f"{m_to_km(a['distance_m'])} km ({m_to_miles(a['distance_m'])} mi)")
        )
    if a.get("elevation_gain_m"):
        candidates.append(
            ("Elevation gain", f"{round(a['elevation_gain_m'])} m ({m_to_ft(a['elevation_gain_m'])} ft)")
        )
    if a.get("avg_hr") or a.get("max_hr"):
        hr = []
        if a.get("avg_hr"):
            hr.append(f"avg {round(a['avg_hr'])}")
        if a.get("max_hr"):
            hr.append(f"max {round(a['max_hr'])}")
        candidates.append(("Heart rate", " · ".join(hr) + " bpm"))
    if a.get("distance_m") and a.get("duration_seconds"):
        p = pace_per_km(a["distance_m"], a["duration_seconds"])
        if p:
            candidates.append(("Avg pace", p))
    if a.get("calories"):
        candidates.append(("Calories", f"{round(a['calories']):,}"))

    for label, value in candidates:
        ln = line(label, value)
        if ln:
            body.append(ln)

    # Splits / intervals table (for runs and any activity with laps)
    laps = a.get("laps") or []
    if laps:
        show_type = len({(l.get("intensity") or "") for l in laps}) > 1
        body.append("")
        body.append(f"## Splits ({len(laps)} laps)")
        head = "| Lap | Dist | Time | Pace | Avg HR | Max HR | Cadence |"
        sep = "|--|--|--|--|--|--|--|"
        if show_type:
            head = "| Lap | Type | Dist | Time | Pace | Avg HR | Max HR | Cadence |"
            sep = "|--|--|--|--|--|--|--|--|"
        body.append(head)
        body.append(sep)
        for l in laps:
            dist = f"{m_to_km(l['distance_m'])} km" if l.get("distance_m") else "—"
            tm = fmt_mmss(l.get("duration_s"))
            pace = pace_per_km(l.get("distance_m"), l.get("duration_s")) or "—"
            ahr = l.get("avg_hr") or "—"
            mhr = l.get("max_hr") or "—"
            cad = l.get("cadence") or "—"
            if show_type:
                itype = humanize(l.get("intensity")) or "—"
                body.append(f"| {l.get('lap')} | {itype} | {dist} | {tm} | {pace} | {ahr} | {mhr} | {cad} |")
            else:
                body.append(f"| {l.get('lap')} | {dist} | {tm} | {pace} | {ahr} | {mhr} | {cad} |")

    # Link back to that day's recovery note
    body.append("")
    body.append("## Links")
    body.append(f"- Recovery: [[{a['date']}]]")

    text = "\n".join(fm) + "\n\n" + "\n".join(body) + "\n"
    (WORKOUTS_DIR / f"{fname}.md").write_text(text, encoding="utf-8")
    return fname


# --- Note orchestration (two passes so links resolve both ways) --------------
def write_all_notes(days: dict, activities: list) -> tuple[int, int]:
    """Regenerate all wellness + workout notes with tags and cross-links."""
    import statistics as _st

    # Resting-HR baseline → threshold for the rhr/elevated tag
    rhrs = [w["resting_hr"] for w in days.values() if w.get("resting_hr") is not None]
    rhr_threshold = (_st.mean(rhrs) + 5) if rhrs else None

    # Pass 1: workouts — write notes, collect date -> [note filenames]
    seen: set = set()
    by_date: dict = {}
    for a in sorted(activities, key=lambda x: (x.get("start_local") or "")):
        fname = write_workout_note(a, seen)
        if fname and a.get("date"):
            by_date.setdefault(a["date"], []).append(fname)

    # Pass 2: wellness — link to that day's workouts + prev/next day
    dates = sorted(days.keys())
    idx = {d: i for i, d in enumerate(dates)}
    for d in dates:
        i = idx[d]
        prev_d = dates[i - 1] if i > 0 else None
        next_d = dates[i + 1] if i < len(dates) - 1 else None
        write_wellness_note(days[d], by_date.get(d, []), prev_d, next_d, rhr_threshold)

    return len(days), len(activities)


# --- Main --------------------------------------------------------------------
def main() -> int:
    set_title("GarminAI-sync")
    parser = argparse.ArgumentParser(description="Sync Garmin data (read-only).")
    parser.add_argument("--days", type=int, default=30,
                        help="How many days back to pull (default 30).")
    parser.add_argument("--start", type=str, help="Start date YYYY-MM-DD.")
    parser.add_argument("--end", type=str, help="End date YYYY-MM-DD.")
    parser.add_argument("--replace", action="store_true",
                        help="Overwrite data.json instead of merging with existing history.")
    args = parser.parse_args()

    if args.start:
        start = datetime.strptime(args.start, "%Y-%m-%d").date()
        end = datetime.strptime(args.end, "%Y-%m-%d").date() if args.end else date.today()
    else:
        end = date.today()
        start = end - timedelta(days=args.days - 1)

    for d in (DATA_DIR, WELLNESS_DIR, WORKOUTS_DIR):
        d.mkdir(parents=True, exist_ok=True)

    print(f"Connecting to Garmin (read-only)…")
    g = load_client()
    print(f"Pulling data from {start} to {end}\n")

    # --- Activities (one call for the whole range) ---
    print("→ Fetching workouts…")
    activities_raw = []
    try:
        activities_raw = g.get_activities_by_date(str(start), str(end)) or []
    except Exception as exc:
        print(f"  (couldn't fetch activities: {exc})")
    activities = [extract_activity(a) for a in activities_raw]
    print(f"  found {len(activities)} workout(s)")

    # --- Wellness (per day) ---
    print("→ Fetching daily wellness (this takes a moment per day)…")
    days = {}
    total = (end - start).days + 1
    for i, d in enumerate(daterange(start, end), 1):
        cdate = str(d)
        w = extract_wellness(g, cdate)
        if has_wellness_data(w):
            days[cdate] = w
        print(f"  [{i}/{total}] {cdate} {'✓' if has_wellness_data(w) else '·'}", end="\r")
        time.sleep(0.15)  # be polite to Garmin's servers
    print(f"\n  got wellness for {len(days)} day(s)")

    # --- Merge with existing data so incremental daily syncs keep history ---
    existing_days: dict = {}
    existing_acts: dict = {}
    if DATA_JSON.exists() and not args.replace:
        try:
            prev = json.loads(DATA_JSON.read_text())
            existing_days = prev.get("days", {}) or {}
            existing_acts = {
                str(a.get("activity_id")): a
                for a in (prev.get("activities", []) or [])
                if a.get("activity_id") is not None
            }
        except Exception as e:  # noqa: BLE001
            print(f"  (couldn't read existing data.json — starting fresh: {e})")

    merged_days = {**existing_days, **days}          # newly pulled days win
    for a in activities:                              # newly pulled activities win
        aid = a.get("activity_id")
        if aid is None:
            continue
        old = existing_acts.get(str(aid))
        if old and old.get("laps") and not a.get("laps"):
            a["laps"] = old["laps"]                   # keep already-fetched splits
        existing_acts[str(aid)] = a
    merged_acts = list(existing_acts.values())

    # Fetch per-lap splits for runs that don't have them yet (idempotent)
    try:
        n_sp = enrich_splits(g, merged_acts)
        if n_sp:
            print(f"  fetched splits for {n_sp} run(s)")
    except Exception as e:  # noqa: BLE001
        print(f"  (splits enrich skipped: {e})")

    all_dates = list(merged_days.keys()) + [a.get("date") for a in merged_acts if a.get("date")]
    span_start = min(all_dates) if all_dates else str(start)
    span_end = max(all_dates) if all_dates else str(end)

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "last_pull": {"start": str(start), "end": str(end)},
        "range": {"start": span_start, "end": span_end},
        "days": dict(sorted(merged_days.items())),
        "activities": sorted(merged_acts, key=lambda x: (x.get("start_local") or "")),
    }
    DATA_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n✓ Wrote {DATA_JSON}  "
          f"({len(payload['days'])} days, {len(payload['activities'])} workouts total)")

    # --- Regenerate ALL notes (tagged + cross-linked for Obsidian) ---
    nw, na = write_all_notes(payload["days"], payload["activities"])
    print(f"✓ Wrote {nw} wellness + {na} workout notes (tagged + linked)")

    print("\nDone. Your data is in the 'garmin/' folder.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
