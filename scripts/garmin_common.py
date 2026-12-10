"""
Shared helpers for the Garmin sync tools.

IMPORTANT: This project is READ-ONLY with respect to your Garmin account.
Nothing in here (or in garmin_sync.py) ever uploads, updates, or deletes anything
on Garmin. We only call get_* methods that read your own data.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

# --- Paths -------------------------------------------------------------------
# Project root = the folder that contains this "scripts" directory.
ROOT = Path(__file__).resolve().parent.parent
TOKENSTORE = ROOT / ".garmin-tokens"      # saved login token (secret, git-ignored)
DATA_DIR = ROOT / "garmin"                 # your data lives here
WELLNESS_DIR = DATA_DIR / "wellness"
WORKOUTS_DIR = DATA_DIR / "workouts"
DATA_JSON = DATA_DIR / "data.json"

BOT_CONFIG = Path(__file__).with_name("bot_config.json")          # personal, git-ignored
BOT_CONFIG_EXAMPLE = Path(__file__).with_name("bot_config.example.json")


# --- Config ------------------------------------------------------------------
def load_bot_config(fallback_to_example: bool = True) -> dict:
    """Return bot_config.json as a dict (or the committed example, or {})."""
    candidates = [BOT_CONFIG] + ([BOT_CONFIG_EXAMPLE] if fallback_to_example else [])
    for path in candidates:
        try:
            cfg = json.loads(path.read_text())
        except FileNotFoundError:
            continue
        cfg.pop("_comment", None)
        return cfg
    return {}


def save_bot_config(cfg: dict) -> None:
    """Write bot_config.json (dropping the throwaway _comment key)."""
    cfg.pop("_comment", None)
    BOT_CONFIG.write_text(json.dumps(cfg, indent=2) + "\n")


# --- Process title -----------------------------------------------------------
def set_title(name: str = "GarminAI") -> None:
    """Rename this process so it's recognizable in Activity Monitor / `ps`.

    Uses setproctitle if available; silently does nothing otherwise (so the
    project still runs for anyone who hasn't installed that optional package).
    """
    try:
        import setproctitle
        setproctitle.setproctitle(name)
    except Exception:  # noqa: BLE001
        pass


# --- Login -------------------------------------------------------------------
def load_client():
    """
    Return a logged-in Garmin client using the saved token.

    Raises a friendly error if no token exists yet (i.e. you haven't run the
    one-time login). Never handles your password here — that only happens in
    garmin_login.py.
    """
    from garminconnect import Garmin

    if not TOKENSTORE.exists() or not any(TOKENSTORE.iterdir()):
        raise RuntimeError(
            "No saved Garmin login found. Run the one-time login first:\n"
            f"    {ROOT}/.venv/bin/python {ROOT}/scripts/garmin_login.py"
        )

    garmin = Garmin()
    garmin.login(str(TOKENSTORE))   # loads and resumes the saved token
    return garmin


# --- Small formatting helpers ------------------------------------------------
def fmt_hms(seconds) -> str:
    """Seconds -> '1h 12m' / '52m' / '—'."""
    if seconds is None:
        return "—"
    try:
        s = int(round(float(seconds)))
    except (TypeError, ValueError):
        return "—"
    h, rem = divmod(s, 3600)
    m, _ = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m"
    return f"{m}m"


def fmt_mmss(seconds) -> str:
    """Seconds -> 'm:ss' (for lap/interval times where seconds matter)."""
    if seconds is None:
        return "—"
    try:
        s = int(round(float(seconds)))
    except (TypeError, ValueError):
        return "—"
    return f"{s // 60}:{s % 60:02d}"


def fmt_hours(seconds):
    """Seconds -> hours as float rounded to 1 dp, or None."""
    if seconds is None:
        return None
    try:
        return round(float(seconds) / 3600.0, 1)
    except (TypeError, ValueError):
        return None


def m_to_km(meters):
    try:
        return round(float(meters) / 1000.0, 2)
    except (TypeError, ValueError):
        return None


def m_to_miles(meters):
    try:
        return round(float(meters) / 1609.344, 2)
    except (TypeError, ValueError):
        return None


def m_to_ft(meters):
    try:
        return int(round(float(meters) * 3.28084))
    except (TypeError, ValueError):
        return None


def pace_per_km(distance_m, duration_s):
    """Return 'm:ss /km' from distance (m) and duration (s)."""
    try:
        km = float(distance_m) / 1000.0
        if km <= 0:
            return None
        sec_per_km = float(duration_s) / km
        m, s = divmod(int(round(sec_per_km)), 60)
        return f"{m}:{s:02d} /km"
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def dig(obj, *path, default=None):
    """Safely walk nested dicts: dig(d, 'a', 'b', default=0)."""
    cur = obj
    for key in path:
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        else:
            return default
    return cur


def daterange(start: date, end: date):
    """Yield each date from start to end inclusive."""
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def slugify(text: str) -> str:
    keep = []
    for ch in (text or "").lower().strip():
        if ch.isalnum():
            keep.append(ch)
        elif ch in " -_/":
            keep.append("-")
    slug = "".join(keep)
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug.strip("-") or "activity"


def nice_date(d: date) -> str:
    """2026-06-10 -> 'Monday, 10 Jun 2026'."""
    return d.strftime("%A, %d %b %Y")


def local_ts_from_ms(ms) -> str | None:
    """Garmin 'Local' sleep timestamps are epoch-ms already offset to local wall time.
    Reading them as UTC yields the correct local clock time. Returns 'YYYY-MM-DDTHH:MM'."""
    if not ms:
        return None
    try:
        from datetime import datetime, timezone
        return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M")
    except (TypeError, ValueError, OSError):
        return None


def local_from_gmt(gmt_iso, offset_min) -> str | None:
    """Naps report a GMT timestamp + a minutes offset; combine to local wall time.
    Returns 'YYYY-MM-DDTHH:MM'."""
    if not gmt_iso:
        return None
    try:
        from datetime import timedelta
        dt = datetime.strptime(gmt_iso[:19], "%Y-%m-%dT%H:%M:%S") + timedelta(minutes=offset_min or 0)
        return dt.strftime("%Y-%m-%dT%H:%M")
    except (TypeError, ValueError):
        return None


def fmt_clock(iso_hm) -> str | None:
    """'2026-07-25T05:32' -> '5:32 AM'."""
    if not iso_hm:
        return None
    try:
        return datetime.strptime(iso_hm, "%Y-%m-%dT%H:%M").strftime("%-I:%M %p")
    except (TypeError, ValueError):
        return None


def humanize(text) -> str | None:
    """Turn Garmin enum codes into readable text: 'FIND_TIME_TO_RELAX' -> 'Find time to relax'."""
    if not text or not isinstance(text, str):
        return text
    # Only reformat if it looks like an ALL_CAPS_ENUM code.
    if text.isupper() or "_" in text:
        s = text.replace("_", " ").strip().lower()
        return s[:1].upper() + s[1:]
    return text
