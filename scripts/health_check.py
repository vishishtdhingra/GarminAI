"""
health_check.py — make sure the coach's AI can actually be reached.

The AI backend (Claude CLI) has failed silently before — logged out, or the
binary moved after an update. When that happens the bot keeps sending, but the
replies quietly drop to the short rule-based fallback. This job catches that.

It runs on a schedule, does one real end-to-end AI call, and:
  • if the AI is DOWN and we haven't already warned today → texts you a heads-up.
  • if the AI has just RECOVERED since the last failure → texts you an all-clear.

Alerts are capped at one per day so a long outage doesn't spam you. All alerts
use the bot prefix so the bot ignores its own messages.

Read-only w.r.t. Garmin.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import ai
import imessage

HERE = Path(__file__).resolve().parent
STATE = HERE / ".health_state.json"
BOT_CONFIG = HERE / "bot_config.json"


def log(msg: str) -> None:
    print(f"{datetime.now().isoformat(timespec='seconds')}  {msg}", flush=True)


def _cfg() -> dict:
    try:
        return json.loads(BOT_CONFIG.read_text())
    except Exception:  # noqa: BLE001
        return {}


def _load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:  # noqa: BLE001
        return {}


def _save_state(d: dict) -> None:
    try:
        STATE.write_text(json.dumps(d))
    except Exception:  # noqa: BLE001
        pass


def _notify(text: str) -> None:
    cfg = _cfg()
    handle = cfg.get("imessage_handle")
    prefix = cfg.get("bot_prefix", "🤖")
    if not handle:
        log("no imessage_handle configured; cannot alert")
        return
    ok, detail = imessage.send(handle, f"{prefix} {text}")
    log(f"alert send: {'ok' if ok else 'FAILED: ' + detail}")


def main() -> int:
    from garmin_common import set_title
    set_title("GarminAI-health")
    reply = ai.ask("Reply with exactly: OK")
    healthy = bool(reply)
    today = date.today().isoformat()
    state = _load_state()
    prev_status = state.get("last_status")          # "ok" | "fail" | None
    last_alert = state.get("last_alert")            # date we last warned

    log(f"ai reachable: {healthy} ({ai.status()})")

    if not healthy:
        if last_alert != today:                     # warn at most once/day
            _notify("⚠️ Your Garmin coach can't reach Claude right now, so "
                    "workout takes and replies may be missing or basic. It usually "
                    "means the CLI needs a re-login (claude setup-token) or moved "
                    "after an update. Everything else is still running.")
            state["last_alert"] = today
    elif prev_status == "fail":                     # just recovered
        _notify("✅ Your Garmin coach is back online — Claude is reachable again.")

    state["last_status"] = "ok" if healthy else "fail"
    _save_state(state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
