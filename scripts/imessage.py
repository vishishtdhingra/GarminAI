"""
imessage.py — send and read iMessages on this Mac.

- send(handle, text): sends via AppleScript (needs Automation → Messages permission).
- read_since(rowid): returns new messages from chat.db with ROWID > rowid
  (needs Full Disk Access for the Python binary).

Reading is done read-only on a copy-free URI connection. Newer macOS stores the
message body in `attributedBody` (a binary blob) rather than `text`; we decode both.
"""

from __future__ import annotations

import os
import subprocess
import sqlite3

CHAT_DB = os.path.expanduser("~/Library/Messages/chat.db")


# --- sending -----------------------------------------------------------------
def send(handle: str, text: str) -> tuple[bool, str]:
    """Send an iMessage to `handle`. Returns (ok, message)."""
    # Escape for AppleScript string literals
    t = text.replace("\\", "\\\\").replace('"', '\\"')
    h = handle.replace("\\", "\\\\").replace('"', '\\"')
    # `launch` ensures Messages is running (needed when triggered from launchd with no
    # GUI app in front); `with timeout` raises the default 60s AppleEvent limit that
    # otherwise causes error -1712 on a cold send.
    script = f'''
    launch application "Messages"
    with timeout of 120 seconds
        tell application "Messages"
            set targetService to 1st account whose service type = iMessage
            set targetBuddy to participant "{h}" of targetService
            send "{t}" to targetBuddy
        end tell
    end timeout
    '''
    try:
        # Long timeout so a one-time "Allow control of Messages" prompt has time to
        # be approved; steady-state sends complete in ~1-2s.
        r = subprocess.run(["osascript", "-e", script],
                           capture_output=True, text=True, timeout=150)
        if r.returncode == 0:
            return True, "sent"
        return False, (r.stderr or r.stdout or "osascript failed").strip()
    except Exception as e:  # noqa: BLE001
        return False, str(e)


# --- reading -----------------------------------------------------------------
def _decode_attributed_body(blob) -> str | None:
    """Best-effort extraction of text from a Messages attributedBody blob."""
    if not blob:
        return None
    try:
        if isinstance(blob, str):
            return blob
        data = blob
        marker = b"NSString"
        i = data.find(marker)
        if i == -1:
            return None
        p = i + len(marker) + 5  # skip class marker bytes
        length_byte = data[p]
        if length_byte == 0x81:          # 2-byte little-endian length follows
            length = int.from_bytes(data[p + 1:p + 3], "little")
            start = p + 3
        else:
            length = length_byte
            start = p + 1
        return data[start:start + length].decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        return None


def _connect():
    return sqlite3.connect(f"file:{CHAT_DB}?mode=ro", uri=True)


def max_rowid() -> int:
    con = _connect()
    try:
        row = con.execute("SELECT MAX(ROWID) FROM message").fetchone()
        return row[0] or 0
    finally:
        con.close()


def read_since(rowid: int, handle: str | None = None) -> list[dict]:
    """Return messages with ROWID > rowid, oldest first.

    Each dict: {rowid, text, is_from_me, handle, date}. If `handle` is given,
    only messages in conversations with that handle are returned.
    """
    con = _connect()
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT m.ROWID as rowid, m.text as text, m.attributedBody as body,
                   m.is_from_me as is_from_me, h.id as handle, m.date as date
            FROM message m
            LEFT JOIN handle h ON m.handle_id = h.ROWID
            WHERE m.ROWID > ?
            ORDER BY m.ROWID ASC
            """,
            (rowid,),
        ).fetchall()
    finally:
        con.close()

    out = []
    for r in rows:
        text = r["text"] or _decode_attributed_body(r["body"])
        if not text:
            continue
        if handle and r["handle"] != handle:
            continue
        out.append({
            "rowid": r["rowid"],
            "text": text.strip(),
            "is_from_me": bool(r["is_from_me"]),
            "handle": r["handle"],
            "date": r["date"],
        })
    return out


if __name__ == "__main__":
    # Quick manual test: print the last few messages.
    import sys
    start = max_rowid() - 20
    for m in read_since(start):
        who = "me" if m["is_from_me"] else (m["handle"] or "?")
        print(f'[{m["rowid"]}] {who}: {m["text"][:80]}')
