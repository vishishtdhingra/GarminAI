"""
build_vault.py — (re)build the Obsidian vault from garmin/data.json.

Regenerates every wellness + workout note with tags and [[wikilinks]] so the
`garmin/` folder works as a connected Obsidian vault. No Garmin call; read-only.

Usage:
    .venv/bin/python scripts/build_vault.py
"""

from __future__ import annotations

import json

from garmin_common import DATA_JSON
from garmin_sync import write_all_notes


def main() -> int:
    data = json.loads(DATA_JSON.read_text())
    nw, na = write_all_notes(data.get("days", {}), data.get("activities", []))
    print(f"✓ Vault rebuilt: {nw} recovery notes + {na} workout notes (tagged + linked)")
    print("  Open the 'garmin/' folder as a vault in Obsidian.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
