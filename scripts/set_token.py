"""
set_token.py — safely store your Claude long-lived token for the bot.

Run:
    .venv/bin/python scripts/set_token.py

Get the token first (in a normal Terminal window) with:
    ~/.npm-global/bin/claude setup-token

It starts with 'sk-ant-oat01-'. This script asks for it with a HIDDEN prompt
(nothing shows as you type / paste), then writes it to scripts/secrets.env,
which is git-ignored — so it never appears in chat and is never committed.
"""

from __future__ import annotations

from getpass import getpass

from ai import SECRETS_PATH, load_secrets

KEY = "CLAUDE_CODE_OAUTH_TOKEN"


def main() -> int:
    print("Paste your Claude token (from `claude setup-token`).")
    print("It is hidden as you paste; press Enter when done.\n")
    token = getpass("Token: ").strip()
    if not token:
        print("Nothing entered — no changes made.")
        return 1
    if not token.startswith("sk-ant-"):
        print("⚠️  That doesn't look like a Claude token (expected it to start with")
        print("   'sk-ant-oat01-'). Nothing was saved. Re-run and paste the whole token.")
        return 1

    secrets = load_secrets()
    secrets[KEY] = token
    lines = [
        "# Secrets for Garmin AI — git-ignored, never commit this file.",
        "# One KEY=value per line.",
    ]
    lines += [f"{k}={v}" for k, v in secrets.items()]
    SECRETS_PATH.write_text("\n".join(lines) + "\n")
    SECRETS_PATH.chmod(0o600)  # readable only by you

    print(f"\n✅ Saved to {SECRETS_PATH} (permissions set to private).")
    print("The bot will use it automatically. Test it with:")
    print("   .venv/bin/python scripts/ai.py \"coach me\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
