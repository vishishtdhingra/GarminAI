"""
One-time Garmin login.

Run this once. It asks for your Garmin email + password in a secure prompt
(the password is hidden as you type and is NEVER printed or saved as text).
It handles a 2FA code if Garmin asks for one, then saves a login *token* so
you never have to type your password again.

Your password is used only to obtain that token and is not stored anywhere.

Note on the login: the library tries several sign-in strategies in a row. You
may see harmless "429 rate limited" lines for the first strategies — that's
expected; it just falls through to the next one until one works.

Usage:
    .venv/bin/python scripts/garmin_login.py
"""

from __future__ import annotations

from getpass import getpass

from garminconnect import Garmin

from garmin_common import TOKENSTORE


def prompt_mfa() -> str:
    """Called by the library only if Garmin requests a 2FA code."""
    print("\nGarmin is asking for a 2FA code (check email / app / SMS).")
    return input("Enter the 2FA code: ").strip()


def main() -> int:
    print("=" * 60)
    print(" Garmin one-time login")
    print("=" * 60)
    print("This logs into Garmin Connect (sso.garmin.com) — your own account.")
    print("Your password is hidden as you type and is never stored or shown.")
    print()

    email = input("Garmin email: ").strip()
    password = getpass("Garmin password (hidden — nothing shows as you type): ")

    if not email or not password:
        print("\nEmail and password are both required. Nothing was saved.")
        return 1

    TOKENSTORE.mkdir(parents=True, exist_ok=True)

    print("\nLogging in to Garmin… (a few '429' lines here are normal)\n")
    try:
        # prompt_mfa handles 2FA if asked; passing TOKENSTORE makes login()
        # save the token automatically on success.
        garmin = Garmin(email=email, password=password, prompt_mfa=prompt_mfa)
        garmin.login(str(TOKENSTORE))
    except Exception as exc:  # noqa: BLE001 - show a friendly message
        msg = str(exc)
        print("\n❌ Login did not complete:", msg)
        if "429" in msg or "many" in msg.lower():
            print("Garmin is temporarily rate-limiting logins from your network.")
            print("Wait ~15–30 minutes, then run this command again.")
        else:
            print("Double-check your email/password and try again.")
        return 1

    # Confirm a token was actually written.
    saved = TOKENSTORE.exists() and any(TOKENSTORE.iterdir())
    if not saved:
        print("\n❌ Login seemed to run but no token was saved. Please try again.")
        return 1

    # Read-only confirmation of who we're signed in as.
    name = None
    try:
        name = garmin.get_full_name()
    except Exception:
        pass

    print("\n✅ Login successful — token saved.")
    if name:
        print(f"   Signed in as: {name}")
    print(f"   Token folder: {TOKENSTORE}")
    print("\nYou can close this window. You won't need to log in again.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
