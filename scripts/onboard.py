"""
onboard.py — friendly first-run setup.

Run once after installing (setup.sh does this for you):
    .venv/bin/python scripts/onboard.py

It walks you through:
  1. Connecting YOUR Garmin account (read-only).
  2. Choosing which AI you want to use (Claude / Codex / Cursor CLI, or an
     Anthropic / OpenAI API key).
  3. (Optional) the iMessage coach-bot settings.

Nothing here is ever uploaded to Garmin, and no password or API key is ever
written to a file that could be committed to git.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import ai
from garmin_common import ROOT, TOKENSTORE

SCRIPTS = ROOT / "scripts"
AI_CONFIG = SCRIPTS / "ai_config.json"
BOT_CONFIG = SCRIPTS / "bot_config.json"
BOT_EXAMPLE = SCRIPTS / "bot_config.example.json"


def hr(title: str) -> None:
    print("\n" + "=" * 62)
    print(f" {title}")
    print("=" * 62)


def ask_choice(prompt: str, options: list[str], default: int = 1) -> int:
    """Return a 1-based index chosen from a numbered list."""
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
    if not raw:
        return default_yes
    return raw.startswith("y")


# --- Step 1: Garmin ----------------------------------------------------------
def step_garmin() -> None:
    hr("Step 1 of 3 — Connect your Garmin account (read-only)")
    have_token = TOKENSTORE.exists() and any(TOKENSTORE.iterdir())
    if have_token:
        print("✅ A saved Garmin login already exists — you're connected.")
        if not yesno("Log in again with a different account?", default_yes=False):
            return
    print("This logs into YOUR Garmin Connect account to READ your data.")
    print("Your password is typed hidden, used once for a token, never stored.\n")
    if not yesno("Log in to Garmin now?", default_yes=True):
        print("Skipped. You can do it later:  .venv/bin/python scripts/garmin_login.py")
        return
    # Run the existing, well-tested login flow as a child process so its
    # getpass prompt behaves normally.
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
    hr("Step 2 of 3 — Choose your AI")
    print("Your coach's replies are written by an AI you pick. CLI options use")
    print("a tool you're already logged into (usually free with your plan).\n")

    # Show which CLIs we can already see, to help the choice.
    detected = []
    for pid, _ in PROVIDERS:
        if pid.endswith("_cli") and ai.find_cli(pid):
            detected.append(pid.replace("_cli", ""))
    if detected:
        print("Detected on this computer: " + ", ".join(detected) + "\n")

    labels = [label for _, label in PROVIDERS]
    idx = ask_choice("Which AI do you want to use?", labels, default=1)
    provider, _ = PROVIDERS[idx - 1]

    cfg = {
        "provider": provider,
        "cli_path": "",
        "cli_extra_args": [],
        "model": "",
        "api_key_env": "",
        "timeout_seconds": 120,
    }

    if provider.endswith("_cli"):
        exe = ai.find_cli(provider)
        if exe:
            print(f"\n✅ Found it: {exe}")
        else:
            name = provider.replace("_cli", "")
            print(f"\n⚠️  Couldn't find the {name} CLI on your PATH yet.")
            typed = input("   Full path to it (or press Enter to fix later): ").strip()
            if typed:
                cfg["cli_path"] = typed
    else:
        env = API_KEY_ENV[provider]
        cfg["api_key_env"] = env
        model = input(f"\nModel to use (Enter for default): ").strip()
        if model:
            cfg["model"] = model
        print(f"\n🔑 This project reads your key from the ${env} environment variable")
        print("   (so it's NEVER written to a file that git could push). Add this to")
        print(f"   your ~/.zshrc, then restart your terminal:\n")
        print(f'       export {env}="sk-...your key..."\n')

    AI_CONFIG.write_text(json.dumps(cfg, indent=2) + "\n")
    print(f"\nSaved your choice → scripts/ai_config.json (git-ignored)")
    print("Backend status:", ai.status())


# --- Step 3: iMessage bot (optional) -----------------------------------------
def step_bot() -> None:
    hr("Step 3 of 3 — iMessage coach bot (optional)")
    print("Skip this unless you want to text your coach on iMessage (macOS only).")
    if not yesno("Set up the iMessage bot now?", default_yes=False):
        if not BOT_CONFIG.exists() and BOT_EXAMPLE.exists():
            shutil.copyfile(BOT_EXAMPLE, BOT_CONFIG)
            print("Left a default scripts/bot_config.json you can edit later.")
        return
    cfg = {}
    if BOT_EXAMPLE.exists():
        cfg = json.loads(BOT_EXAMPLE.read_text())
    handle = input("Your iMessage handle (phone +countrycode or Apple ID email): ").strip()
    if handle:
        cfg["imessage_handle"] = handle
    race = input("Goal race name (optional): ").strip()
    if race:
        cfg["race_name"] = race
    date = input("Goal race date YYYY-MM-DD (optional): ").strip()
    if date:
        cfg["race_date"] = date
    cfg.pop("_comment", None)
    BOT_CONFIG.write_text(json.dumps(cfg, indent=2) + "\n")
    print("Saved → scripts/bot_config.json (git-ignored)")


def step_data_and_dashboard() -> None:
    """Offer a first sync, then always build the dashboard so it's ready."""
    hr("Finishing up — your dashboard")
    have_token = TOKENSTORE.exists() and any(TOKENSTORE.iterdir())
    if have_token and yesno("Pull your last 30 days from Garmin now?", default_yes=True):
        subprocess.run(
            [sys.executable, str(SCRIPTS / "garmin_sync.py"), "--days", "30"],
            check=False,
        )
    # Build regardless: with data → your real dashboard; without → a welcome page.
    subprocess.run([sys.executable, str(SCRIPTS / "build_dashboard.py")], check=False)


def main() -> int:
    hr("Garmin AI — setup")
    print("Local-first & read-only: your data and secrets stay on this computer.")
    step_garmin()
    step_ai()
    step_bot()
    step_data_and_dashboard()
    hr("All set 🎉")
    print("Your dashboard is ready:  garmin/dashboard.html")
    print("\nHandy commands:")
    print("  • Refresh your data:   .venv/bin/python scripts/garmin_sync.py --days 30")
    print("  • Rebuild dashboard:   .venv/bin/python scripts/build_dashboard.py")
    print("  • Serve it locally:    .venv/bin/python scripts/dashboard_server.py  → http://localhost:8765")
    print("  • Test your AI:        .venv/bin/python scripts/ai.py \"coach me\"")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
