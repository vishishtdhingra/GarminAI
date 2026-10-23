"""
build_dashboard.py — render garmin/dashboard.html from your data.

Reads garmin/data.json (via garmin_stats.py), builds a single self-contained HTML
file with inline CSS + inline SVG charts. No internet, no CDN, works offline, and
adapts to light/dark. Read-only; nothing is sent to Garmin.

Usage:
    .venv/bin/python scripts/build_dashboard.py
    open garmin/dashboard.html
"""

from __future__ import annotations

import html
from datetime import date, datetime, timedelta

import events as ev_mod
import garmin_stats as gs
from garmin_common import DATA_DIR, set_title

OUT = DATA_DIR / "dashboard.html"


# --- drawn icons (one consistent stroke, currentColor) -----------------------
IC_PULSE = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" '
            'aria-hidden="true"><path d="M3 12h3.5l2-6 3.5 13 3-9 2 2H21"/></svg>')
IC_REFRESH = ('<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
              'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
              'aria-hidden="true"><path d="M20.5 11a8 8 0 1 0-2.1 5.6"/>'
              '<path d="M20.5 4.5V11h-6.5"/></svg>')
IC_CAL = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
          'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
          'aria-hidden="true"><rect x="3.5" y="5" width="17" height="15" rx="2.5"/>'
          '<path d="M3.5 9.5h17M8 3.5v3M16 3.5v3"/></svg>')
IC_FLAG = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
           'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
           'aria-hidden="true"><path d="M5.5 21V4M5.5 5h11l-2 3.5 2 3.5h-11"/></svg>')
IC_X = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" aria-hidden="true">'
        '<path d="M6 6l12 12M18 6L6 18"/></svg>')


# --- tiny inline-SVG chart helpers -------------------------------------------
def svg_bars(values, labels, *, unit="", color="var(--train)", h=182):
    """Bar chart. The most recent bar is emphasized; earlier bars sit quieter."""
    vals = [v if v is not None else 0 for v in values]
    W, H = 560, h
    pad_l, pad_b, pad_t = 8, 28, 20
    mx = max(vals) or 1
    n = len(vals)
    gap = 8 if n <= 14 else 3          # tighter gaps when there are many (daily) bars
    bw = (W - pad_l - 8 - gap * (n - 1)) / n
    plot_h = H - pad_b - pad_t
    base_y = pad_t + plot_h
    quiet = f"color-mix(in srgb, {color} 26%, transparent)"
    parts = [f'<line x1="{pad_l}" y1="{base_y:.1f}" x2="{W-8}" y2="{base_y:.1f}" '
             f'stroke="var(--line)" stroke-width="1"/>']
    for i, v in enumerate(vals):
        x = pad_l + i * (bw + gap)
        bh = (v / mx) * plot_h if mx else 0
        y = pad_t + (plot_h - bh)
        is_last = i == n - 1
        fill = color if is_last else quiet
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{max(bh,2):.1f}" '
                     f'rx="4" fill="{fill}"><title>{labels[i]}: {v}{unit}</title></rect>')
        if n <= 14:
            cls = "bl bl-now" if is_last else "bl"
            parts.append(f'<text class="{cls}" x="{x + bw/2:.1f}" y="{H-9:.1f}" '
                         f'text-anchor="middle">{labels[i]}</text>')
        if v and n <= 14:
            cls = "vl vl-now" if is_last else "vl"
            parts.append(f'<text class="{cls}" x="{x + bw/2:.1f}" y="{y-5:.1f}" '
                         f'text-anchor="middle">{v:g}</text>')
    if n > 14 and labels:  # many (daily) bars: just label the two ends
        parts.append(f'<text class="bl" x="{pad_l:.1f}" y="{H-9:.1f}">{labels[0]}</text>')
        parts.append(f'<text class="bl" x="{W-8:.1f}" y="{H-9:.1f}" '
                     f'text-anchor="end">{labels[-1]}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" preserveAspectRatio="xMidYMid meet" '
            f'role="img">{"".join(parts)}</svg>')


def svg_stacked_bars(night, nap, labels, *, dark="var(--slp)", unit="h", h=182, baseline=None):
    """Stacked bars per day: overnight sleep (dark) + nap (light) on top = total sleep.
    baseline draws a dashed average line across the totals."""
    light = f"color-mix(in srgb, {dark} 34%, transparent)"
    totals = [(night[i] or 0) + (nap[i] or 0) for i in range(len(night))]
    W, H = 560, h
    pad_l, pad_b, pad_t = 8, 28, 20
    mx = max(totals + ([baseline] if baseline else [])) or 1
    n = len(totals)
    gap = 8 if n <= 14 else 3
    bw = (W - pad_l - 8 - gap * (n - 1)) / n
    plot_h = H - pad_b - pad_t
    base_y = pad_t + plot_h
    parts = [f'<line x1="{pad_l}" y1="{base_y:.1f}" x2="{W-8}" y2="{base_y:.1f}" '
             f'stroke="var(--line)" stroke-width="1"/>']
    for i in range(n):
        x = pad_l + i * (bw + gap)
        nh = ((night[i] or 0) / mx) * plot_h
        ah = ((nap[i] or 0) / mx) * plot_h
        y_night = base_y - nh
        if nh > 0:
            parts.append(f'<rect x="{x:.1f}" y="{y_night:.1f}" width="{bw:.1f}" height="{nh:.1f}" '
                         f'rx="3" fill="{dark}"><title>{labels[i]}: night {night[i]}{unit}</title></rect>')
        if ah > 0:
            parts.append(f'<rect x="{x:.1f}" y="{y_night-ah:.1f}" width="{bw:.1f}" height="{ah:.1f}" '
                         f'rx="3" fill="{light}"><title>{labels[i]}: nap {nap[i]}{unit}</title></rect>')
        if n <= 14 and totals[i]:
            parts.append(f'<text class="vl" x="{x + bw/2:.1f}" y="{y_night-ah-5:.1f}" '
                         f'text-anchor="middle">{totals[i]:g}</text>')
    if baseline:
        yb = base_y - (baseline / mx) * plot_h
        parts.append(f'<line x1="{pad_l}" y1="{yb:.1f}" x2="{W-8}" y2="{yb:.1f}" '
                     f'stroke="var(--muted)" stroke-dasharray="4 4" stroke-width="1"/>')
        parts.append(f'<text class="avg" x="{pad_l+2}" y="{yb-4:.1f}">avg {baseline:g}{unit}</text>')
    if n > 14 and labels:
        parts.append(f'<text class="bl" x="{pad_l:.1f}" y="{H-9:.1f}">{labels[0]}</text>')
        parts.append(f'<text class="bl" x="{W-8:.1f}" y="{H-9:.1f}" '
                     f'text-anchor="end">{labels[-1]}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" preserveAspectRatio="xMidYMid meet" '
            f'role="img">{"".join(parts)}</svg>')


def svg_line(series, *, color="var(--rec)", band=None, baseline=None, h=162, gid="g"):
    """series: list of (date, value). band=(lo,hi) shaded; baseline=value dashed line."""
    if not series:
        return '<div class="empty">no data yet</div>'
    W, H = 560, h
    pad_l, pad_r, pad_t, pad_b = 34, 10, 16, 22
    d0 = series[0][0]
    d1 = series[-1][0]
    span_days = max((d1 - d0).days, 1)
    ys = [v for _, v in series]
    lo = min(ys)
    hi = max(ys)
    if band:
        lo = min(lo, band[0])
        hi = max(hi, band[1])
    if baseline is not None:
        lo = min(lo, baseline)
        hi = max(hi, baseline)
    rng = (hi - lo) or 1
    lo -= rng * 0.1
    hi += rng * 0.1
    rng = hi - lo
    bottom = H - pad_b

    def X(d):
        return pad_l + ((d - d0).days / span_days) * (W - pad_l - pad_r)

    def Y(v):
        return pad_t + (1 - (v - lo) / rng) * (H - pad_t - pad_b)

    parts = [f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1">'
             f'<stop offset="0" stop-color="{color}" stop-opacity="0.20"/>'
             f'<stop offset="1" stop-color="{color}" stop-opacity="0"/>'
             f'</linearGradient></defs>']
    if band:
        y_hi, y_lo = Y(band[1]), Y(band[0])
        parts.append(f'<rect x="{pad_l}" y="{y_hi:.1f}" width="{W-pad_l-pad_r:.1f}" '
                     f'height="{max(y_lo-y_hi,1):.1f}" rx="4" fill="{color}" opacity="0.10"/>')
    if baseline is not None:
        yb = Y(baseline)
        parts.append(f'<line x1="{pad_l}" y1="{yb:.1f}" x2="{W-pad_r}" y2="{yb:.1f}" '
                     f'stroke="var(--muted)" stroke-dasharray="3 5" stroke-width="1" opacity="0.7"/>')
    parts.append(f'<text class="ax" x="4" y="{Y(hi-rng*0.1)+4:.1f}">{hi-rng*0.1:.0f}</text>')
    parts.append(f'<text class="ax" x="4" y="{Y(lo+rng*0.1)+4:.1f}">{lo+rng*0.1:.0f}</text>')
    if baseline is not None:
        bval = f"{baseline:.0f}" if baseline >= 10 else f"{baseline:.1f}"
        parts.append(f'<text class="ax avg" x="4" y="{yb - 3:.1f}">{bval}</text>')
    pts = [(X(d), Y(v)) for d, v in series]
    area = ("M " + f"{pts[0][0]:.1f},{pts[0][1]:.1f} "
            + " ".join(f"L {x:.1f},{y:.1f}" for x, y in pts[1:])
            + f" L {pts[-1][0]:.1f},{bottom:.1f} L {pts[0][0]:.1f},{bottom:.1f} Z")
    parts.append(f'<path d="{area}" fill="url(#{gid})"/>')
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    parts.append(f'<polyline points="{poly}" fill="none" stroke="{color}" '
                 f'stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round"/>')
    lx, ly = pts[-1]
    parts.append(f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="6.5" fill="{color}" opacity="0.16"/>')
    parts.append(f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="3.4" fill="{color}" '
                 f'stroke="var(--card)" stroke-width="1.6"/>')
    parts.append(f'<text class="ax" x="{pad_l}" y="{H-5}">{d0.strftime("%d %b")}</text>')
    parts.append(f'<text class="ax" x="{W-pad_r}" y="{H-5}" text-anchor="end">{d1.strftime("%d %b")}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" preserveAspectRatio="xMidYMid meet" '
            f'role="img">{"".join(parts)}</svg>')


def arrow(trend, good_when_up=True):
    if trend == "up":
        cls = "good" if good_when_up else "bad"
        return (f'<svg class="arr {cls}" viewBox="0 0 12 12" width="11" height="11" '
                f'aria-hidden="true"><path d="M6 2.5l4 6H2z" fill="currentColor"/></svg>')
    if trend == "down":
        cls = "bad" if good_when_up else "good"
        return (f'<svg class="arr {cls}" viewBox="0 0 12 12" width="11" height="11" '
                f'aria-hidden="true"><path d="M6 9.5l4-6H2z" fill="currentColor"/></svg>')
    return ('<svg class="arr flat" viewBox="0 0 12 12" width="11" height="11" '
            'aria-hidden="true"><path d="M2.5 6h7" stroke="currentColor" stroke-width="1.7" '
            'fill="none" stroke-linecap="round"/></svg>')


def tile(label, value, sub="", extra=""):
    return (f'<div class="tile"><div class="t-label">{label}</div>'
            f'<div class="t-value">{value}{(" " + extra) if extra else ""}</div>'
            f'<div class="t-sub">{sub}</div></div>')


def esc(x):
    return html.escape(str(x))


# --- build -------------------------------------------------------------------
def build_html() -> str:
    data = gs.load_data()
    s = gs.build(data)
    ref = gs._ref_date(data)
    days = data["days"]
    b = s["baselines"]
    lr = s["latest_recovery"]
    ld = s["recent_load"]
    r = s["daily_read"]
    wv = s["weekly_volume"]

    # ---- Training tiles: this week vs last week ----
    tw, lw = wv[-1], wv[-2] if len(wv) >= 2 else wv[-1]
    dh = tw["hours"] - lw["hours"]
    training_tiles = "".join([
        tile("This week", f'{tw["hours"]}h', f'{"+" if dh>=0 else ""}{dh:.1f}h vs last week'),
        tile("Sessions", tw["sessions"], f'{lw["sessions"]} last week'),
        tile("Run distance", f'{tw["run_km"]}km', "this week"),
        tile("Avg HR", tw["avg_hr"] or "—", "this week"),
    ])

    # ---- weekly hours bar chart ----
    labels = [gs._d(w["week_end"]).strftime("%d/%m") for w in wv]
    weekly_bars = svg_bars([w["hours"] for w in wv], labels, unit="h")

    # ---- period totals table ----
    rows = []
    names = {"7d": "Last 7 days", "30d": "Last 30 days", "90d": "Last 90 days",
             "180d": "Last 6 months", "365d": "Last 12 months"}
    for k, p in s["period_totals"].items():
        tag = ' <span class="partial">partial</span>' if p["partial"] else ""
        rows.append(f'<tr><td>{names[k]}{tag}</td><td>{p["sessions"]}</td>'
                    f'<td>{p["hours"]}h</td><td>{p["run_km"]}km</td></tr>')
    period_table = ('<table><thead><tr><th>Period</th><th>Sessions</th><th>Hours</th>'
                    f'<th>Run</th></tr></thead><tbody>{"".join(rows)}</tbody></table>')

    # ---- activity mix ----
    mix = s["activity_breakdown"]
    mx_h = max((a["hours"] for a in mix), default=1) or 1
    mix_rows = []
    for a in mix:
        w = 100 * a["hours"] / mx_h
        name = a["type"].replace("_", " ")
        mix_rows.append(
            f'<div class="mix-row"><span class="mix-name">{esc(name)}</span>'
            f'<span class="mix-bar"><span style="width:{w:.0f}%"></span></span>'
            f'<span class="mix-val">{a["sessions"]}× · {a["hours"]}h</span></div>')
    activity_mix = "".join(mix_rows)

    # ---- "Sleep + nap" total-rest stat (parallels the Sleep tile) ----
    def _rest_for(ds):
        rec = data["days"].get(ds) or {}
        s = rec.get("sleep_hours")
        return None if s is None else s + (rec.get("nap_seconds") or 0) / 3600.0

    sd = lr.get("sleep_date")
    rest_latest = _rest_for(sd) if sd else None
    r7 = [v for v in (_rest_for(str(ref - timedelta(days=i))) for i in range(7)) if v is not None]
    r60 = [v for v in (_rest_for(str(ref - timedelta(days=i))) for i in range(60)) if v is not None]
    rest_7 = round(sum(r7) / len(r7), 1) if r7 else None
    rest_norm = round(sum(r60) / len(r60), 1) if r60 else None
    rest_latest = round(rest_latest, 1) if rest_latest is not None else None

    # ---- recovery tiles ----
    band = (b.get("hrv_band_low"), b.get("hrv_band_high"))
    recovery_tiles = "".join([
        tile("HRV", f'{lr.get("hrv","—")}ms', f'7-day avg {lr.get("hrv_7d_avg","—")} · band {band[0]}–{band[1]}',
             arrow(lr.get("hrv_trend"), good_when_up=True)),
        tile("Resting HR", f'{lr.get("resting_hr","—")}', f'7-day avg {lr.get("rhr_7d_avg","—")} · norm ~{b.get("rhr_mean")}',
             arrow(lr.get("rhr_trend"), good_when_up=False)),
        tile("Sleep", f'{lr.get("sleep_hours","—")}h', f'7-day avg {lr.get("sleep_7d_avg","—")}h · norm ~{b.get("sleep_mean")}h'),
        tile("Sleep + nap", f'{rest_latest if rest_latest is not None else "—"}h',
             f'7-day avg {rest_7 if rest_7 is not None else "—"}h · norm ~{rest_norm if rest_norm is not None else "—"}h'),
        tile("Readiness", f'{lr.get("readiness","—")}', esc(lr.get("readiness_feedback") or "")),
    ])

    # ---- recovery trend charts (last 84 days daily) ----
    win = 84
    hrv_series = gs._series(days, "hrv_last_night", ref, win)
    rhr_series = gs._series(days, "resting_hr", ref, win)
    slp_series = gs._series(days, "sleep_hours", ref, win)
    rdy_series = gs._series(days, "readiness_score", ref, win)
    hrv_chart = svg_line(hrv_series, color="var(--rec)", band=band if all(band) else None,
                         baseline=b.get("hrv_mean"), gid="gh")
    rhr_chart = svg_line(rhr_series, color="var(--rhr)", baseline=b.get("rhr_mean"), gid="gr")
    slp_chart = svg_line(slp_series, color="var(--slp)", baseline=b.get("sleep_mean"), gid="gs")
    rdy_chart = svg_line(rdy_series, color="var(--rec)", gid="gy")

    # --- Naps chart + summary ---
    nap_weeks = gs.weekly_naps(data, ref)
    nap_labels = [gs._d(w["week_end"]).strftime("%d/%m") for w in nap_weeks]
    nap_total_window = sum(w["nap_min"] for w in nap_weeks)
    # last 7 days nap total + count
    nap7_min, nap7_days = 0, 0
    for i in range(7):
        rec = data["days"].get(str(ref - timedelta(days=i)))
        if rec and rec.get("nap_seconds"):
            nap7_min += rec["nap_seconds"] / 60
            nap7_days += 1
    if nap_total_window > 0:
        nap_chart = svg_bars([w["nap_min"] for w in nap_weeks], nap_labels, unit="m",
                             color="#b08fd6")
        nap_note = (f"Last 7 days: {round(nap7_min)} min across {nap7_days} nap(s)"
                    if nap7_min else "No naps in the last 7 days")
    else:
        nap_chart = '<div class="empty">No naps recorded in this period</div>'
        nap_note = "Garmin logs naps automatically when you nap wearing the watch."

    # daily naps — last 30 days (bars; a bar per day you napped)
    nap_daily, nap_daily_labels = [], []
    for i in range(29, -1, -1):
        d = ref - timedelta(days=i)
        rec = data["days"].get(str(d))
        nap_daily.append(round(rec["nap_seconds"] / 60) if (rec and rec.get("nap_seconds")) else 0)
        nap_daily_labels.append(d.strftime("%d/%m"))
    if sum(nap_daily) > 0:
        nap_daily_chart = svg_bars(nap_daily, nap_daily_labels, unit="m", color="#b08fd6")
    else:
        nap_daily_chart = '<div class="empty">No naps in the last 30 days</div>'

    # total sleep per day (night + nap), last 30 days — stacked bars
    night_h, nap_h, ts_labels = [], [], []
    for i in range(29, -1, -1):
        d = ref - timedelta(days=i)
        rec = data["days"].get(str(d)) or {}
        night_h.append(round(rec["sleep_hours"], 1) if rec.get("sleep_hours") else 0)
        nap_h.append(round(rec["nap_seconds"] / 3600, 1) if rec.get("nap_seconds") else 0)
        ts_labels.append(d.strftime("%d/%m"))
    ts_nonzero = [night_h[i] + nap_h[i] for i in range(len(night_h)) if night_h[i] > 0]
    ts_avg = round(sum(ts_nonzero) / len(ts_nonzero), 1) if ts_nonzero else None
    total_sleep_chart = svg_stacked_bars(night_h, nap_h, ts_labels, dark="var(--slp)",
                                         baseline=ts_avg)

    verdict = r["verdict"]
    reasons = "".join(f"<li>{esc(x)}</li>" for x in r["reasons"])

    # ---- verdict-hero glance stats: the "why" numbers, right where the call is ----
    def vstat(label, value):
        return (f'<div class="vs"><div class="vs-val">{value}</div>'
                f'<div class="vs-lab">{label}</div></div>')
    verdict_stats = "".join([
        vstat("Readiness", esc(lr.get("readiness", "—"))),
        vstat("Sleep", f'{lr.get("sleep_hours","—")}h'),
        vstat("HRV", f'{lr.get("hrv","—")}ms'),
    ])

    # --- Events card (list upcoming + add/remove form) ---
    today = date.today()
    ev_rows = []
    for idx, e in enumerate(ev_mod.load()):  # idx = position in full store (for removal)
        try:
            d = datetime.strptime(e["date"], "%Y-%m-%d").date()
        except (KeyError, ValueError):
            continue
        ndays = (d - today).days
        if ndays < 0:
            continue
        when = "today" if ndays == 0 else ("tomorrow" if ndays == 1 else f"{ndays} days")
        ev_rows.append(
            f'<li><span class="ev-name">{IC_FLAG}<b>{esc(e["name"])}</b>'
            f'<span class="muted">{d.strftime("%d %b %Y")}</span></span>'
            f'<span class="ev-right"><span class="ev-when">{when}</span>'
            f'<button class="evx" title="remove" aria-label="Remove {esc(e["name"])}" '
            f'onclick="removeEvent({idx})">{IC_X}</button></span></li>')
    ev_list = ("<ul class='evlist'>"
               + ("".join(ev_rows) or "<li class='muted'>No upcoming events yet</li>")
               + "</ul>")
    events_card = EVENTS_CARD.format(ev_list=ev_list, ic_cal=IC_CAL)

    return TEMPLATE.format(
        as_of=ref.strftime("%A, %d %b %Y"),
        range_start=gs._d(s["data_range"]["start"]).strftime("%d %b %Y"),
        range_end=gs._d(s["data_range"]["end"]).strftime("%d %b %Y"),
        verdict=verdict,
        verdict_headline=esc(r["headline"]),
        reasons=reasons,
        verdict_stats=verdict_stats,
        ic_pulse=IC_PULSE,
        training_tiles=training_tiles,
        weekly_bars=weekly_bars,
        period_table=period_table,
        activity_mix=activity_mix,
        recovery_tiles=recovery_tiles,
        hrv_chart=hrv_chart, rhr_chart=rhr_chart, slp_chart=slp_chart, rdy_chart=rdy_chart,
        nap_chart=nap_chart, nap_note=nap_note, nap_daily_chart=nap_daily_chart,
        total_sleep_chart=total_sleep_chart,
        load_line=f'{ld["sessions_7d"]} sessions · {ld["hours_7d"]}h this week '
                  f'(~{ld["chronic_weekly_hours"]}h/wk norm, ratio {ld["acute_chronic_ratio"]}) · '
                  f'{ld["consecutive_training_days"]} straight training days',
        update_button=UPDATE_BUTTON,
        update_script=UPDATE_SCRIPT,
        events_card=events_card,
        events_script=EVENTS_SCRIPT,
        theme_toggle=THEME_TOGGLE,
        theme_head=THEME_SCRIPT,
    )


# The events card shell (ev_list filled per-build). {{ }} escaped for the outer .format.
EVENTS_CARD = """<div class="card events">
  <div class="ev-head"><h3><span class="ev-ic">{ic_cal}</span>Events</h3></div>
  {ev_list}
  <div class="evform">
    <input id="evName" type="text" placeholder="Event name (e.g. Delhi Half Marathon)">
    <input id="evDate" type="date">
    <button class="updbtn ghost" onclick="addEvent()">Add event</button>
  </div>
</div>"""

# Button + JS are passed as .format values (their { } are literal, not template fields).
UPDATE_BUTTON = ('<button id="updateBtn" class="updbtn" onclick="doUpdate()">'
                 '<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                 'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
                 'aria-hidden="true"><path d="M20.5 11a8 8 0 1 0-2.1 5.6"/>'
                 '<path d="M20.5 4.5V11h-6.5"/></svg><span id="updLabel">Update</span></button>')

UPDATE_SCRIPT = """<script>
function updLabel(t){ var s=document.getElementById('updLabel'); if(s) s.textContent=t; }
async function doUpdate(){
  var b=document.getElementById('updateBtn');
  b.disabled=true; b.classList.add('busy'); updLabel('Updating… (~40s)');
  try{
    var r=await fetch('/update',{method:'POST'});
    var j=await r.json();
    if(j&&j.ok){ updLabel('Updated'); b.classList.remove('busy'); b.classList.add('done');
      setTimeout(function(){location.reload();},500); }
    else { updLabel('Update failed'); b.disabled=false; b.classList.remove('busy'); }
  }catch(e){
    updLabel('Needs the dashboard server'); b.classList.remove('busy');
    setTimeout(function(){updLabel('Update');b.disabled=false;},3000);
  }
}
</script>"""

EVENTS_SCRIPT = """<script>
async function addEvent(){
  var n=(document.getElementById('evName').value||'').trim();
  var d=document.getElementById('evDate').value;
  if(!n||!d){ alert('Enter both an event name and a date.'); return; }
  try{
    var r=await fetch('/add_event',{method:'POST',headers:{'Content-Type':'application/json'},
                                    body:JSON.stringify({name:n,date:d})});
    var j=await r.json();
    if(j&&j.ok){ location.reload(); } else { alert('Could not add: '+((j&&j.error)||'error')); }
  }catch(e){ alert('Needs the dashboard server (open via http://localhost:8765).'); }
}
async function removeEvent(i){
  try{
    var r=await fetch('/remove_event',{method:'POST',headers:{'Content-Type':'application/json'},
                                       body:JSON.stringify({index:i})});
    var j=await r.json();
    if(j&&j.ok){ location.reload(); }
  }catch(e){}
}
</script>"""

THEME_TOGGLE = ('<button id="themeBtn" class="iconbtn" type="button" onclick="toggleTheme()" '
                'aria-label="Switch light or dark theme" title="Switch light / dark"></button>')

# Runs in <head> before paint: applies a stored theme with no flash, and swaps the
# sun/moon icon to reflect the effective theme.
THEME_SCRIPT = """<script>
(function(){
  var SUN='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
  var MOON='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A8.5 8.5 0 1 1 11.2 3 6.6 6.6 0 0 0 21 12.8z"/></svg>';
  function stored(){ try{ return localStorage.getItem('gm-theme'); }catch(e){ return null; } }
  function sysDark(){ return window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches; }
  function effective(){ var s=stored(); return s ? s : (sysDark() ? 'dark' : 'light'); }
  var s0=stored(); if(s0){ document.documentElement.setAttribute('data-theme', s0); }
  function paintIcon(){ var b=document.getElementById('themeBtn'); if(b){ b.innerHTML = (effective()==='dark') ? SUN : MOON; } }
  window.toggleTheme=function(){
    var n=(effective()==='dark') ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', n);
    try{ localStorage.setItem('gm-theme', n); }catch(e){}
    paintIcon();
  };
  document.addEventListener('DOMContentLoaded', paintIcon);
})();
</script>"""


TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Training Dashboard</title>
<style>
:root {{
  --bg:#f3f5f8; --card:#ffffff; --ink:#151a20; --muted:#5c6572; --faint:#7c8492;
  --line:#e6e9ee; --line-soft:#eef1f5;
  --train:#2f6fd0; --rec:#189e80; --accent:#2f6fd0; --rhr:#d55f49; --slp:#5a78d6;
  --rest:#d55f49; --easy:#c1811a; --moderate:#2f7fce; --hard:#189e80;
  --shadow:0 1px 1px rgba(16,24,40,.05);
  --lift:0 2px 4px rgba(16,24,40,.07);
  --ring:color-mix(in srgb, var(--accent) 45%, transparent);
}}
/* Dark palette: applies on system-dark (unless user forced light), and always when
   the user explicitly chose dark via the header toggle. */
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --bg:#101317; --card:#191d23; --ink:#e9ecef; --muted:#9aa2ae; --faint:#8b93a1;
    --line:#282e36; --line-soft:#20252c;
    --train:#5b9bff; --rec:#38cea6; --accent:#5b9bff; --rhr:#f0806a; --slp:#88a4f0;
    --rest:#f0806a; --easy:#e0ab4d; --moderate:#5b9bff; --hard:#38cea6;
    --shadow:0 1px 1px rgba(0,0,0,.35); --lift:0 2px 5px rgba(0,0,0,.45);
  }}
}}
:root[data-theme="dark"] {{
  --bg:#101317; --card:#191d23; --ink:#e9ecef; --muted:#9aa2ae; --faint:#8b93a1;
  --line:#282e36; --line-soft:#20252c;
  --train:#5b9bff; --rec:#38cea6; --accent:#5b9bff; --rhr:#f0806a; --slp:#88a4f0;
  --rest:#f0806a; --easy:#e0ab4d; --moderate:#5b9bff; --hard:#38cea6;
  --shadow:0 1px 1px rgba(0,0,0,.35); --lift:0 2px 5px rgba(0,0,0,.45);
}}
* {{ box-sizing:border-box; }}
html {{ -webkit-text-size-adjust:100%; }}
body {{ margin:0; background:var(--bg); color:var(--ink);
  font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",sans-serif;
  font-variant-numeric:tabular-nums; -webkit-font-smoothing:antialiased; }}
::selection {{ background:color-mix(in srgb, var(--accent) 28%, transparent); }}
:focus-visible {{ outline:2px solid var(--ring); outline-offset:2px; border-radius:6px; }}
* {{ scrollbar-width:thin; scrollbar-color:var(--line) transparent; }}
::-webkit-scrollbar {{ width:11px; height:11px; }}
::-webkit-scrollbar-thumb {{ background:var(--line); border:3px solid var(--bg); border-radius:8px; }}
::-webkit-scrollbar-thumb:hover {{ background:var(--faint); }}
.wrap {{ max-width:1120px; margin:0 auto; padding:28px 20px 64px; }}

header {{ display:flex; justify-content:space-between; align-items:center; gap:12px; }}
.brand {{ display:flex; align-items:center; gap:12px; min-width:0; }}
.brand-mark {{ flex:none; width:38px; height:38px; border-radius:11px; display:grid;
  place-items:center; color:var(--accent);
  background:color-mix(in srgb, var(--accent) 12%, var(--card));
  box-shadow:inset 0 0 0 1px color-mix(in srgb, var(--accent) 22%, transparent); }}
.brand-mark svg {{ width:22px; height:22px; }}
header h1 {{ margin:0; font-size:21px; font-weight:680; letter-spacing:-0.02em; }}
header .sub {{ color:var(--muted); font-size:12.5px; margin-top:1px; }}

.updbtn {{ display:inline-flex; align-items:center; gap:7px; background:var(--accent);
  color:#fff; border:none; border-radius:10px; padding:9px 15px; font-size:13px;
  font-weight:600; font-family:inherit; cursor:pointer; white-space:nowrap;
  box-shadow:var(--shadow); transition:transform .16s ease, box-shadow .16s ease, opacity .16s ease; }}
.updbtn .ic {{ width:15px; height:15px; }}
.updbtn:hover {{ transform:translateY(-1px);
  box-shadow:0 2px 4px rgba(16,24,40,.08), 0 10px 22px -10px color-mix(in srgb, var(--accent) 60%, transparent); }}
.updbtn:active {{ transform:translateY(0); }}
.updbtn:disabled {{ opacity:.7; cursor:default; transform:none; }}
.updbtn.busy .ic {{ animation:spin .9s linear infinite; }}
.updbtn.ghost {{ background:transparent; color:var(--accent); box-shadow:none;
  border:1px solid color-mix(in srgb, var(--accent) 32%, var(--line)); }}
.updbtn.ghost:hover {{ background:color-mix(in srgb, var(--accent) 8%, transparent); }}
.hdr-actions {{ display:flex; align-items:center; gap:8px; flex:none; }}
.iconbtn {{ display:inline-grid; place-items:center; width:38px; height:38px; border-radius:10px;
  background:var(--card); color:var(--muted); border:1px solid var(--line); cursor:pointer;
  box-shadow:var(--shadow); transition:transform .16s ease, color .16s ease, border-color .16s ease; }}
.iconbtn:hover {{ transform:translateY(-1px); color:var(--ink); border-color:var(--faint); }}
.iconbtn:active {{ transform:translateY(0); }}
.iconbtn svg {{ width:18px; height:18px; }}

.verdict {{ --state:var(--muted); margin:22px 0 24px; padding:22px 24px; border-radius:18px;
  background:color-mix(in srgb, var(--state) 9%, var(--card));
  border:1px solid color-mix(in srgb, var(--state) 26%, var(--line));
  box-shadow:var(--shadow); display:flex; align-items:center; justify-content:space-between;
  gap:24px; flex-wrap:wrap; animation:rise .55s cubic-bezier(.16,1,.3,1) both; }}
.verdict.Rest {{ --state:var(--rest); }}
.verdict.Easy {{ --state:var(--easy); }}
.verdict.Moderate {{ --state:var(--moderate); }}
.verdict.Hard {{ --state:var(--hard); }}
.v-main {{ min-width:min(100%, 340px); flex:1 1 340px; }}
.v-tag {{ display:inline-flex; align-items:center; gap:8px; font-size:12px; font-weight:700;
  letter-spacing:.1em; text-transform:uppercase;
  color:color-mix(in srgb, var(--state) 68%, var(--ink)); }}
.v-dot {{ width:9px; height:9px; border-radius:50%; background:var(--state);
  box-shadow:0 0 0 4px color-mix(in srgb, var(--state) 22%, transparent); }}
.v-head {{ margin:9px 0 0; font-size:clamp(20px, 3.2vw, 27px); font-weight:700;
  letter-spacing:-0.025em; line-height:1.18; }}
.v-why {{ margin:12px 0 0; padding:0; list-style:none; display:flex; flex-direction:column; gap:5px; }}
.v-why li {{ position:relative; padding-left:18px; color:var(--muted); font-size:13px; }}
.v-why li::before {{ content:""; position:absolute; left:2px; top:8px; width:5px; height:5px;
  border-radius:50%; background:color-mix(in srgb, var(--state) 55%, var(--muted)); }}
.v-stats {{ display:flex; gap:26px; padding-left:4px; }}
.vs {{ text-align:right; }}
.vs-val {{ font-size:24px; font-weight:680; letter-spacing:-0.02em; line-height:1; }}
.vs-lab {{ font-size:12px; color:var(--muted); margin-top:5px; text-transform:uppercase;
  letter-spacing:.06em; }}
@media (max-width:640px) {{
  .verdict {{ padding:18px 18px; }}
  .v-stats {{ gap:22px; padding-left:0; }}
  .vs {{ text-align:left; }}
}}

.cols {{ display:grid; grid-template-columns:1fr; gap:30px; }}
/* each group is full-width; its cards flow in a balanced 2-column masonry so the
   left and right sides end at roughly the same height */
.deck {{ columns:2; column-gap:20px; }}
.deck > .card {{ break-inside:avoid; }}
@media (max-width:820px) {{ .deck {{ columns:1; }} }}
.col > h2 {{ font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:.1em;
  color:var(--muted); margin:4px 0 12px; display:flex; align-items:center; gap:8px; }}
.col > h2::after {{ content:""; flex:1; height:1px;
  background:linear-gradient(to right, var(--line), transparent); }}
.col.training > h2 {{ color:var(--train); }}
.col.recovery > h2 {{ color:var(--rec); }}

.tiles {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr));
  gap:11px; margin-bottom:16px; }}
.tile {{ background:var(--card); border:1px solid var(--line); border-radius:14px;
  padding:13px 15px; box-shadow:var(--shadow); transition:transform .16s ease, box-shadow .16s ease; }}
.tile:hover {{ transform:translateY(-1px); box-shadow:var(--lift);
  border-color:color-mix(in srgb, var(--accent) 28%, var(--line)); }}
.t-label {{ font-size:12px; color:var(--muted); font-weight:500; letter-spacing:.01em; }}
.t-value {{ font-size:25px; font-weight:680; letter-spacing:-0.025em; margin-top:3px;
  display:flex; align-items:baseline; gap:5px; }}
.t-sub {{ font-size:12px; color:var(--muted); margin-top:3px; }}

.card {{ background:var(--card); border:1px solid var(--line); border-radius:16px;
  padding:16px 17px; margin-bottom:16px; box-shadow:var(--shadow); }}
.card h3 {{ margin:0 0 12px; font-size:12.5px; font-weight:640; color:var(--ink);
  letter-spacing:-0.005em; }}
.card .note {{ font-size:12px; color:var(--muted); margin-top:8px; line-height:1.5; }}

table {{ width:100%; border-collapse:collapse; font-size:13px; }}
th,td {{ text-align:left; padding:7px 4px; border-bottom:1px solid var(--line-soft); }}
tbody tr:last-child td {{ border-bottom:none; }}
th {{ color:var(--muted); font-weight:500; font-size:12px; text-transform:uppercase;
  letter-spacing:.04em; }}
td {{ font-weight:550; }}
td:not(:first-child), th:not(:first-child) {{ text-align:right; }}
td:first-child {{ font-weight:500; color:var(--ink); }}
.partial {{ font-size:11px; color:var(--muted); border:1px solid var(--line);
  border-radius:6px; padding:1px 6px; text-transform:none; letter-spacing:0; font-weight:500; }}

.mix-row {{ display:grid; grid-template-columns:92px 1fr auto; align-items:center;
  gap:10px; margin:9px 0; font-size:12.5px; }}
.mix-name {{ text-transform:capitalize; }}
.mix-bar {{ background:var(--line-soft); border-radius:6px; height:8px; overflow:hidden; }}
.mix-bar span {{ display:block; height:100%; border-radius:6px;
  background:linear-gradient(to right, color-mix(in srgb, var(--train) 78%, var(--rec)), var(--train)); }}
.mix-val {{ color:var(--muted); font-size:12px; white-space:nowrap; }}

.arr {{ vertical-align:middle; }}
.arr.good {{ color:var(--hard); }} .arr.bad {{ color:var(--rest); }} .arr.flat {{ color:var(--faint); }}

.events .ev-head h3 {{ display:flex; align-items:center; gap:9px; margin-bottom:14px; }}
.ev-ic {{ display:inline-grid; place-items:center; width:26px; height:26px; border-radius:8px;
  color:var(--accent); background:color-mix(in srgb, var(--accent) 11%, var(--card)); }}
.ev-ic svg {{ width:16px; height:16px; }}
.events .evlist {{ list-style:none; padding:0; margin:0 0 14px; }}
.events .evlist li {{ display:flex; justify-content:space-between; align-items:center;
  gap:10px; padding:9px 0; border-bottom:1px solid var(--line-soft); font-size:13.5px; }}
.events .evlist li:last-child {{ border-bottom:none; }}
.events .evlist li.muted {{ color:var(--muted); border:none; }}
.ev-name {{ display:flex; align-items:center; gap:9px; min-width:0; }}
.ev-name svg {{ width:15px; height:15px; color:var(--accent); flex:none; }}
.ev-name b {{ font-weight:640; }}
.ev-name .muted {{ color:var(--muted); font-weight:400; font-size:12.5px; }}
.ev-right {{ display:flex; align-items:center; gap:8px; flex:none; }}
.ev-when {{ font-size:12px; font-weight:600; color:var(--accent); padding:3px 9px;
  border-radius:999px; background:color-mix(in srgb, var(--accent) 11%, var(--card));
  white-space:nowrap; }}
.events .muted {{ color:var(--muted); }}
.evx {{ display:inline-grid; place-items:center; width:26px; height:26px; background:none;
  border:none; color:var(--faint); cursor:pointer; border-radius:7px; transition:.15s; }}
.evx svg {{ width:14px; height:14px; }}
.evx:hover {{ color:var(--rest); background:color-mix(in srgb, var(--rest) 12%, transparent); }}
.evform {{ display:flex; gap:9px; flex-wrap:wrap; align-items:center; }}
.evform input {{ background:var(--bg); border:1px solid var(--line); border-radius:10px;
  padding:9px 12px; color:var(--ink); font-size:13px; font-family:inherit;
  accent-color:var(--accent); caret-color:var(--accent); transition:border-color .15s ease, box-shadow .15s ease; }}
.evform input:focus {{ outline:none; border-color:var(--accent);
  box-shadow:0 0 0 3px color-mix(in srgb, var(--accent) 18%, transparent); }}
.evform input::placeholder {{ color:var(--muted); }}
.evform input#evName {{ flex:1; min-width:200px; }}

svg text.bl {{ font-size:10.5px; fill:var(--muted); }}
svg text.bl-now {{ fill:var(--ink); font-weight:600; }}
svg text.vl {{ font-size:10.5px; fill:var(--muted); }}
svg text.vl-now {{ fill:var(--ink); font-weight:700; font-size:11.5px; }}
svg text.ax {{ font-size:10.5px; fill:var(--muted); }}
svg text.avg {{ fill:var(--ink); font-weight:600; }}
.empty {{ color:var(--muted); font-size:12px; padding:22px 0; text-align:center; }}
footer {{ color:var(--muted); font-size:12px; margin-top:26px; text-align:center; }}

@keyframes spin {{ to {{ transform:rotate(360deg); }} }}
@keyframes rise {{ from {{ opacity:0; transform:translateY(9px); }} to {{ opacity:1; transform:none; }} }}
@media (prefers-reduced-motion: reduce) {{
  * {{ animation:none !important; transition:none !important; }}
}}
</style>
{theme_head}
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <span class="brand-mark">{ic_pulse}</span>
      <div>
        <h1>Training Dashboard</h1>
        <div class="sub">As of {as_of} · data {range_start} → {range_end}</div>
      </div>
    </div>
    <div class="hdr-actions">{theme_toggle}{update_button}</div>
  </header>

  <section class="verdict {verdict}">
    <div class="v-main">
      <div class="v-tag"><span class="v-dot"></span>Today · {verdict}</div>
      <h2 class="v-head">{verdict_headline}</h2>
      <ul class="v-why">{reasons}</ul>
    </div>
    <div class="v-stats">{verdict_stats}</div>
  </section>

  {events_card}

  <div class="cols">
    <section class="col recovery">
      <h2>Recovery</h2>
      <div class="tiles">{recovery_tiles}</div>
      <div class="deck">
        <div class="card"><h3>HRV (last 12 weeks)</h3>{hrv_chart}
          <div class="note">Shaded = your balanced band · dashed = your average</div></div>
        <div class="card"><h3>Readiness (last 12 weeks)</h3>{rdy_chart}</div>
        <div class="card"><h3>Resting HR (last 12 weeks)</h3>{rhr_chart}
          <div class="note">Dashed = your average · lower is usually better</div></div>
        <div class="card"><h3>Sleep hours (last 12 weeks)</h3>{slp_chart}
          <div class="note">Dashed = your average</div></div>
        <div class="card"><h3>Total sleep (night + nap, last 30 days)</h3>{total_sleep_chart}
          <div class="note"><span style="display:inline-block;width:10px;height:10px;border-radius:3px;vertical-align:middle;margin-right:4px;background:var(--slp)"></span>Night sleep&nbsp;&nbsp;<span style="display:inline-block;width:10px;height:10px;border-radius:3px;vertical-align:middle;margin-right:4px;background:color-mix(in srgb,var(--slp) 34%,transparent)"></span>Nap</div></div>
        <div class="card"><h3>Naps (min/day, last 30 days)</h3>{nap_daily_chart}
          <div class="note">{nap_note}</div></div>
        <div class="card"><h3>Naps (min/week, last 12 weeks)</h3>{nap_chart}</div>
      </div>
    </section>

    <section class="col training">
      <h2>Training</h2>
      <div class="tiles">{training_tiles}</div>
      <div class="deck">
        <div class="card"><h3>Weekly volume (hours, last 12 weeks)</h3>{weekly_bars}</div>
        <div class="card"><h3>Totals by period</h3>{period_table}</div>
        <div class="card"><h3>Activity mix (last 90 days)</h3>{activity_mix}</div>
        <div class="card"><h3>Load</h3><div class="note">{load_line}</div></div>
      </div>
    </section>
  </div>

  <footer>Built locally from your Garmin data · read-only · ↻ Update pulls your latest and rebuilds</footer>
</div>
{update_script}
{events_script}
</body>
</html>
"""


EXAMPLE_OUT = DATA_DIR / "dashboard.example.html"

WELCOME_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Training Dashboard</title>
<style>
:root {
  --bg:#f3f5f8; --card:#ffffff; --ink:#151a20; --muted:#5c6572; --faint:#7c8492;
  --line:#e6e9ee; --accent:#2f6fd0; --rec:#189e80;
  --shadow:0 1px 1px rgba(16,24,40,.05); --lift:0 2px 4px rgba(16,24,40,.07);
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg:#101317; --card:#191d23; --ink:#e9ecef; --muted:#9aa2ae; --faint:#8b93a1;
    --line:#282e36; --accent:#5b9bff; --rec:#38cea6;
    --shadow:0 1px 1px rgba(0,0,0,.35); --lift:0 2px 5px rgba(0,0,0,.45);
  }
}
:root[data-theme="dark"] {
  --bg:#101317; --card:#191d23; --ink:#e9ecef; --muted:#9aa2ae; --faint:#8b93a1;
  --line:#282e36; --accent:#5b9bff; --rec:#38cea6;
  --shadow:0 1px 1px rgba(0,0,0,.35); --lift:0 2px 5px rgba(0,0,0,.45);
}
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
  font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",sans-serif;
  font-variant-numeric:tabular-nums; -webkit-font-smoothing:antialiased; }
.wrap { max-width:760px; margin:0 auto; padding:64px 20px; }
.eyebrow { color:var(--accent); font-weight:600; letter-spacing:.02em; font-size:13px;
  text-transform:uppercase; margin:0 0 10px; }
h1 { font-size:30px; line-height:1.15; margin:0 0 12px; letter-spacing:-.02em; }
.lede { color:var(--muted); font-size:17px; margin:0 0 32px; max-width:52ch; }
.card { background:var(--card); border:1px solid var(--line); border-radius:16px;
  padding:22px 24px; box-shadow:var(--shadow); margin-bottom:18px; }
.card h2 { font-size:16px; margin:0 0 14px; }
ol { margin:0; padding-left:0; list-style:none; counter-reset:step; }
li { position:relative; padding:0 0 18px 44px; counter-increment:step; }
li:last-child { padding-bottom:0; }
li::before { content:counter(step); position:absolute; left:0; top:-2px;
  width:28px; height:28px; border-radius:50%; background:var(--accent); color:#fff;
  font-size:14px; font-weight:600; display:flex; align-items:center; justify-content:center; }
li b { display:block; margin-bottom:6px; }
code, pre { font:13px/1.5 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; }
pre { background:var(--bg); border:1px solid var(--line); border-radius:9px;
  padding:11px 13px; margin:8px 0 0; overflow-x:auto; color:var(--ink); }
.muted { color:var(--muted); }
.tiles { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px;
  margin-top:8px; }
.ghost { background:var(--card); border:1px dashed var(--line); border-radius:14px;
  padding:16px; }
.ghost .k { height:9px; width:46%; background:var(--line); border-radius:5px; }
.ghost .v { height:22px; width:64%; background:var(--line); border-radius:6px; margin-top:12px; opacity:.75; }
footer { color:var(--faint); font-size:13px; margin-top:36px; text-align:center; }
</style>
<script>
try { var t = localStorage.getItem('gm-theme'); if (t) document.documentElement.setAttribute('data-theme', t); } catch (e) {}
</script>
</head>
<body>
<div class="wrap">
  <p class="eyebrow">Garmin AI</p>
  <h1>Your dashboard is ready to fill in.</h1>
  <p class="lede">This is a template. Connect your Garmin account and pull your data,
  and this page turns into your live training &amp; recovery dashboard — read-only,
  100% on your own computer.</p>

  <div class="card">
    <h2>Get set up</h2>
    <ol>
      <li><b>Run the one-time setup</b>
        <pre>./setup.sh</pre>
        <span class="muted">Creates the environment, connects Garmin (read-only), and lets you pick your AI.</span>
      </li>
      <li><b>Pull your data</b>
        <pre>.venv/bin/python scripts/garmin_sync.py --days 30</pre>
      </li>
      <li><b>Build your dashboard</b>
        <pre>.venv/bin/python scripts/build_dashboard.py</pre>
        <span class="muted">Reload this page — you'll see your real numbers here.</span>
      </li>
    </ol>
  </div>

  <div class="card">
    <h2>Optional: browse it in Obsidian</h2>
    <p class="muted" style="margin:0">Every sync also writes tagged, cross-linked notes into the
    <code>garmin/</code> folder. Open that folder as a vault in
    <a href="https://obsidian.md" style="color:var(--accent)">Obsidian</a> to explore your
    training as a connected graph.</p>
  </div>

  <div class="tiles">
    <div class="ghost"><div class="k"></div><div class="v"></div></div>
    <div class="ghost"><div class="k"></div><div class="v"></div></div>
    <div class="ghost"><div class="k"></div><div class="v"></div></div>
    <div class="ghost"><div class="k"></div><div class="v"></div></div>
  </div>

  <footer>Built locally from your Garmin data · read-only · nothing is uploaded to Garmin</footer>
</div>
</body>
</html>
"""


def welcome_html() -> str:
    """A data-free empty-state page shown before the first sync."""
    return WELCOME_TEMPLATE


def _has_data() -> bool:
    try:
        d = gs.load_data()
    except Exception:  # noqa: BLE001 - no data.json yet on a fresh setup
        return False
    return bool(d.get("days")) or bool(d.get("activities"))


def main() -> int:
    import sys
    set_title("GarminAI-dashboard-build")
    # `--example` regenerates the committed template only (no personal data).
    if "--example" in sys.argv[1:]:
        EXAMPLE_OUT.write_text(welcome_html(), encoding="utf-8")
        print(f"✓ Template written to {EXAMPLE_OUT}")
        return 0

    if _has_data():
        OUT.write_text(build_html(), encoding="utf-8")
        print(f"✓ Dashboard written to {OUT}")
    else:
        OUT.write_text(welcome_html(), encoding="utf-8")
        print(f"✓ No data yet — wrote the welcome dashboard to {OUT}")
        print("  Run: .venv/bin/python scripts/garmin_sync.py --days 30")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
