"""
uninstall_services.py — stop and remove every Garmin AI background service and
cancel the morning wake schedule. Your data, token, and config are left alone.

Run:
    .venv/bin/python scripts/uninstall_services.py
"""

from __future__ import annotations

import subprocess

import install_services as inst


def main() -> int:
    uid = subprocess.run(["id", "-u"], capture_output=True, text=True).stdout.strip()
    for name in inst.service_defs():
        lbl = inst.label(name)
        subprocess.run(["launchctl", "bootout", f"gui/{uid}/{lbl}"], capture_output=True)
        p = inst.plist_path(name)
        if p.exists():
            p.unlink()
        print(f"  ✓ removed {lbl}")
    # Cancel the morning wake (harmless if none was set). Needs admin rights.
    print("\nCancelling the daily wake schedule (may ask for your Mac password)…")
    subprocess.run(["sudo", "pmset", "repeat", "cancel"])
    print("\nAll services removed. Your garmin/ data, token, and config are untouched.")
    print("Re-install anytime with:  .venv/bin/python scripts/install_services.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
