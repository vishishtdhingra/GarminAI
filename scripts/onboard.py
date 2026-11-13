"""
onboard.py — friendly first-run setup.

Run once (the "Setup GarminAI.command" / setup.sh does this for you):
    .venv/bin/python scripts/onboard.py

It walks you through:
  1. Connecting YOUR Garmin account (read-only).
  2. Choosing which AI you want to use (Claude / Codex / Cursor CLI, or an API key).
  3. iMessage: your self-handle + the two macOS permissions it needs.
  4. The time your morning brief should arrive.
  5. Downloading your history (as far back as you want).
  6. Installing the background services + daily wake, and building the dashboard.

Nothing here is ever uploaded to Garmin, and no password or API key is ever
written to a file that could be committed to git.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import ai
from garmin_common import ROOT, TOKENSTORE

IS_MAC = sys.platform == "darwin"
SCRIPTS = ROOT / "scripts"
AI_CONFIG = SCRIPTS / "ai_config.json"
BOT_CONFIG = SCRIPTS / "bot_config.json"
BOT_EXAMPLE = SCRIPTS / "bot_config.example.json"
NSTEPS = 6


def hr(title: str) -> None:
    print("\n" + "=" * 64)
    print(f" {title}")
    print("=" * 64)


def ask_choice(prompt: str, options: list[str], default: int = 1) -> int:
    for i, o in enumerate(options, 1):
        print(f"  {i}. {o}")
    while True:
        raw = input(f"{prompt} [{default}]: ").strip()
        if not raw:
            return default
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return int(raw)
        print("  Please type one of the numbers shown.")


def yesno(prompt: str, default_yes: bool = True) -> bool:
    d = "Y/n" if default_yes else "y/N"
    raw = input(f"{prompt} [{d}]: ").strip().lower()
    return default_yes if not raw else raw.startswith("y")


def _load_bot_cfg() -> dict:
    for p in (BOT_CONFIG, BOT_EXAMPLE):
        if p.exists():
            try:
                cfg = json.loads(p.read_text())
                cfg.pop("_comment", None)
                return cfg
            except Exception:  # noqa: BLE001
                pass
    return {}


def _save_bot_cfg(cfg: dict) -> None:
    cfg.pop("_comment", None)
    BOT_CONFIG.write_text(json.dumps(cfg, indent=2) + "\n")


# --- Step 1: Garmin ----------------------------------------------------------
def step_garmin() -> None:
    hr(f"Step 1 of {NSTEPS} — Connect your Garmin account (read-only)")
    have_token = TOKENSTORE.exists() and any(TOKENSTORE.iterdir())
    if have_token:
        print("✅ A saved Garmin login already exists — you're connected.")
        if not yesno("Log in again with a different account?", default_yes=False):
            return
    print("This logs into YOUR Garmin Connect account to READ your data.")
    print("Your password is typed hidden, used once for a token, never stored.\n")
    if not yesno("Log in to Garmin now?", default_yes=True):
        print("Skipped. Later:  .venv/bin/python scripts/garmin_login.py")
        return
    subprocess.run([sys.executable, str(SCRIPTS / "garmin_login.py")], check=False)


# --- Step 2: AI backend ------------------------------------------------------
PROVIDERS = [
    ("claude_cli", "Claude CLI  (uses your Claude subscription — recommended)"),
    ("codex_cli", "Codex CLI   (uses your OpenAI/Codex login)"),
    ("cursor_cli", "Cursor CLI  (cursor-agent)"),
    ("anthropic_api", "Anthropic API key  (advanced — you provide an API key)"),
    ("openai_api", "OpenAI API key     (advanced — you provide an API key)"),
]
API_KEY_ENV = {"anthropic_api": "ANTHROPIC_API_KEY", "openai_api": "OPENAI_API_KEY"}


def step_ai() -> None:
    hr(f"Step 2 of {NSTEPS} — Choose your AI")
    print("Your coach's replies are written by an AI you pick. CLI options use")
    print("a tool you're already logged into (usually free with your plan).\n")
    detected = [p.replace("_cli", "") for p, _ in PROVIDERS
                if p.endswith("_cli") and ai.find_cli(p)]
    if detected:
        print("Detected on this computer: " + ", ".join(detected) + "\n")
    idx = ask_choice("Which AI do you want to use?", [l for _, l in PROVIDERS], default=1)
    provider, _ = PROVIDERS[idx - 1]
    cfg = {"provider": provider, "cli_path": "", "cli_extra_args": [],
           "model": "", "api_key_env": "", "timeout_seconds": 120}
    if provider.endswith("_cli"):
        exe = ai.find_cli(provider)
        if exe:
            print(f"\n✅ Found it: {exe}")
        else:
            name = provider.replace("_cli", "")
            print(f"\n⚠️  Couldn't find the {name} CLI on your PATH yet.")
            typed = input("   Full path to it (or Enter to fix later): ").strip()
            if typed:
                cfg["cli_path"] = typed
    else:
        env = API_KEY_ENV[provider]
        cfg["api_key_env"] = env
        model = input("\nModel to use (Enter for default): ").strip()
        if model:
            cfg["model"] = model
        print(f"\n🔑 Your key is read from the ${env} environment variable (never stored")
        print("   in the repo). Add to ~/.zshrc, then restart your terminal:")
        print(f'       export {env}="sk-...your key..."')
    AI_CONFIG.write_text(json.dumps(cfg, indent=2) + "\n")
    print("\nSaved → scripts/ai_config.json (git-ignored).  Status:", ai.status())


# --- Step 3: iMessage self-setup --------------------------------------------
def step_imessage() -> None:
    hr(f"Step 3 of {NSTEPS} — iMessage (so your coach can text you)")
    if not IS_MAC:
        print("iMessage is Apple-only, so the text-your-coach features aren't available")
        print("on this system. Everything else still works: data sync, the dashboard,")
        print("the Obsidian vault, and asking your coach from the terminal/dashboard.")
        print("See the README's ‘Windows users’ section. Skipping this step.")
        return
    print("The coach texts YOU on iMessage and reads your replies. macOS only.")
    if not yesno("Set up iMessage now?", default_yes=True):
        print("Skipped. You can edit scripts/bot_config.json later.")
        return

    cfg = _load_bot_cfg()
    print("\nBest handle is your Apple ID EMAIL — it reaches you on any device signed")
    print("into iMessage, even if your phone number/SIM changes (e.g. when travelling).")
    handle = input("Your iMessage handle (Apple ID email, or phone +countrycode): ").strip()
    if handle:
        cfg["imessage_handle"] = handle
    race = input("Goal race name (optional): ").strip()
    if race:
        cfg["race_name"] = race
    d = input("Goal race date YYYY-MM-DD (optional): ").strip()
    if d:
        cfg["race_date"] = d
    cfg.setdefault("poll_seconds", 4)
    cfg.setdefault("bot_prefix", "🤖")
    _save_bot_cfg(cfg)
    print("Saved → scripts/bot_config.json (git-ignored).")

    # The two permissions macOS requires — these CANNOT be scripted; you click.
    pybin = os.path.realpath(sys.executable)
    print("\n── Two macOS permissions are required (you grant these by clicking) ──")
    print("1) FULL DISK ACCESS — lets the bot READ your incoming iMessages.")
    print("   System Settings ▸ Privacy & Security ▸ Full Disk Access ▸ ‘+’ and add:")
    print(f"       {pybin}")
    print("   (In the file picker press Cmd+Shift+G and paste that path.)")
    print("2) AUTOMATION ▸ Messages — lets the bot SEND iMessages.")
    print("   The first time it sends, macOS pops up ‘allow control of Messages’ — click OK.")
    if yesno("\nOpen those System Settings panes now?", default_yes=True):
        subprocess.run(["open",
            "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"])
    input("\nWhen Full Disk Access is granted (toggle ON), press Enter to continue… ")


# --- Step 4: morning brief time ---------------------------------------------
def step_time() -> None:
    hr(f"Step 4 of {NSTEPS} — When should your morning brief arrive?")
    if not IS_MAC:
        print("The scheduled morning iMessage is macOS-only, so there's no time to set")
        print("here. On Windows you can schedule a daily data sync instead (README).")
        return
    cfg = _load_bot_cfg()
    cur = f"{int(cfg.get('morning_hour', 7)):02d}:{int(cfg.get('morning_minute', 25)):02d}"
    while True:
        raw = input(f"Morning time, 24h HH:MM [{cur}]: ").strip()
        if not raw:
            h, m = int(cfg.get("morning_hour", 7)), int(cfg.get("morning_minute", 25))
            break
        try:
            h, m = (int(x) for x in raw.split(":"))
            if 0 <= h < 24 and 0 <= m < 60:
                break
        except Exception:  # noqa: BLE001
            pass
        print("  Please enter a time like 07:25.")
    cfg["morning_hour"], cfg["morning_minute"] = h, m
    _save_bot_cfg(cfg)
    print(f"Saved → brief time {h:02d}:{m:02d}. (The installer schedules a wake then.)")


# --- Step 5: download history ------------------------------------------------
def step_backfill() -> None:
    hr(f"Step 5 of {NSTEPS} — Download your Garmin history")
    if not (TOKENSTORE.exists() and any(TOKENSTORE.iterdir())):
        print("No Garmin login yet — skipping. Run step 1 first, then re-run setup.")
        return
    print("Garmin data is pulled day-by-day, so a long history takes a while")
    print("(roughly 1–2 minutes per month). You can always extend it later.")
    years = input("How many years of history to download? [3]: ").strip() or "3"
    try:
        start = (date.today() - timedelta(days=int(float(years) * 365)))
    except Exception:  # noqa: BLE001
        start = date.today() - timedelta(days=3 * 365)
    print(f"\nDownloading from {start.isoformat()} to today… (Ctrl-C stops; you can resume)")
    subprocess.run([sys.executable, str(SCRIPTS / "garmin_sync.py"),
                    "--start", start.isoformat()], check=False)
    subprocess.run([sys.executable, str(SCRIPTS / "build_dashboard.py")], check=False)


# --- Step 6: install services ------------------------------------------------
def step_services() -> None:
    hr(f"Step 6 of {NSTEPS} — Turn on the automatic services")
    if not IS_MAC:
        print("Automatic services use macOS launchd. On Windows/Linux, schedule")
        print("garmin_sync.py + build_dashboard.py yourself (README ‘Windows users’).")
        print("You can still run the dashboard now:")
        print("    .venv/bin/python scripts/dashboard_server.py   → http://localhost:8765")
        return
    print("This installs background jobs that run by themselves:")
    print("  • morning brief   • iMessage coach bot   • workout & sleep watchers")
    print("  • dashboard server (localhost:8765)   • daily AI health-check")
    if not yesno("Install and start them now?", default_yes=True):
        print("Skipped. Later:  .venv/bin/python scripts/install_services.py")
        return
    subprocess.run([sys.executable, str(SCRIPTS / "install_services.py")], check=False)


def main() -> int:
    hr("Garmin AI — setup")
    print("Local-first & read-only: your data and secrets stay on this computer.")
    step_garmin()
    step_ai()
    step_imessage()
    step_time()
    step_backfill()
    step_services()
    hr("All set 🎉")
    print("• Dashboard:  http://localhost:8765  (also garmin/dashboard.html)")
    print("• Text your coach 'coach me' on iMessage to try the bot.")
    print("• Your morning brief will start arriving at your chosen time.")
    print("\nManage later:")
    print("  • Re-run setup:      ./\"Setup GarminAI.command\"   (or scripts/onboard.py)")
    print("  • Remove services:   .venv/bin/python scripts/uninstall_services.py")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
