"""
bot_daemon.py — the iMessage bot loop.

Polls chat.db for new incoming messages in the user's self-thread, asks the brain
for a reply, and sends it back (prefixed so the bot never answers itself).

Runs continuously (installed as a launchd KeepAlive agent). Read-only w.r.t. Garmin.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import claude_brain
import imessage
from garmin_common import set_title

CONFIG = Path(__file__).with_name("bot_config.json")
STATE = Path(__file__).with_name(".bot_state.json")


def log(msg: str) -> None:
    print(f"{datetime.now().isoformat(timespec='seconds')}  {msg}", flush=True)


def load_state() -> int:
    if STATE.exists():
        try:
            return json.loads(STATE.read_text()).get("last_rowid", 0)
        except Exception:  # noqa: BLE001
            pass
    return 0


def save_state(rowid: int) -> None:
    STATE.write_text(json.dumps({"last_rowid": rowid}))


def main() -> int:
    set_title("GarminAI-bot")
    cfg = json.loads(CONFIG.read_text())
    handle = cfg["imessage_handle"]
    prefix = cfg.get("bot_prefix", "🤖")
    poll = cfg.get("poll_seconds", 4)

    # Start from the current end so we don't reply to old history.
    last = load_state()
    if last == 0:
        last = imessage.max_rowid()
        save_state(last)
    log(f"Bot started. Watching {handle}, from ROWID {last}, every {poll}s.")

    while True:
        try:
            msgs = imessage.read_since(last)
            for m in msgs:
                last = max(last, m["rowid"])
                if m["is_from_me"]:
                    continue
                if m["handle"] != handle:
                    continue
                if m["text"].startswith(prefix):
                    continue  # our own reply echoed back — ignore
                text = m["text"].strip()
                if not text:
                    continue
                log(f"Q: {text[:120]}")
                try:
                    reply = claude_brain.answer(text)
                except Exception as e:  # noqa: BLE001
                    reply = f"(coach hiccup: {e})"
                ok, detail = imessage.send(handle, f"{prefix} {reply}")
                log(f"A ({'ok' if ok else 'FAIL:' + detail}): {reply[:120]}")
                # advance past the messages our send just created
                last = imessage.max_rowid()
            save_state(last)
        except Exception as e:  # noqa: BLE001
            log(f"loop error: {e}")
        time.sleep(poll)


if __name__ == "__main__":
    raise SystemExit(main())
