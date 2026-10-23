"""
ai.py — one small door to whatever AI the user chose.

Everything in this project that needs an AI reply calls `ai.ask(prompt)`.
The user picks their backend once (during setup) in scripts/ai_config.json:

    provider = claude_cli | codex_cli | cursor_cli | anthropic_api | openai_api

CLI providers use the user's own installed tool + logged-in plan (free-ish).
API providers read the key from an ENVIRONMENT VARIABLE — never from a file —
so a key can never be committed to git.

`ask()` returns the reply text, or None if the AI is unavailable. Callers
(e.g. claude_brain.py) fall back to a rule-based reply so the bot never goes
silent.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "scripts" / "ai_config.json"
EXAMPLE_PATH = ROOT / "scripts" / "ai_config.example.json"
# Git-ignored secrets (tokens / API keys). key=value per line, '#' comments ok.
SECRETS_PATH = ROOT / "scripts" / "secrets.env"

# Where CLIs commonly install, in case they're not on PATH under launchd.
_EXTRA_BIN_DIRS = [
    os.path.expanduser("~/.npm-global/bin"),
    os.path.expanduser("~/.local/bin"),
    "/opt/homebrew/bin",
    "/usr/local/bin",
]

# provider -> candidate executable names to auto-detect
_CLI_BINARIES = {
    "claude_cli": ["claude"],
    "codex_cli": ["codex"],
    "cursor_cli": ["cursor-agent", "cursor"],
}

# provider -> API defaults
_API_DEFAULTS = {
    "anthropic_api": {
        "url": "https://api.anthropic.com/v1/messages",
        "key_env": "ANTHROPIC_API_KEY",
        "model": "claude-sonnet-4-5",
    },
    "openai_api": {
        "url": "https://api.openai.com/v1/chat/completions",
        "key_env": "OPENAI_API_KEY",
        "model": "gpt-4o-mini",
    },
}

DEFAULT_CONFIG = {
    "provider": "claude_cli",
    "cli_path": "",
    "cli_extra_args": [],
    "model": "",
    "api_key_env": "",
    "timeout_seconds": 120,
}


# --- secrets -----------------------------------------------------------------
def load_secrets() -> dict:
    """Parse scripts/secrets.env (git-ignored) into a dict. Never logged."""
    out: dict[str, str] = {}
    if not SECRETS_PATH.exists():
        return out
    try:
        for line in SECRETS_PATH.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:  # noqa: BLE001
        return out
    return out


def _merged_env() -> dict:
    """Current environment plus anything in secrets.env (secrets win)."""
    return {**os.environ, **load_secrets()}


# --- config ------------------------------------------------------------------
def load_config() -> dict:
    """Read ai_config.json, falling back to the example, then to defaults."""
    for path in (CONFIG_PATH, EXAMPLE_PATH):
        if path.exists():
            try:
                cfg = json.loads(path.read_text())
                return {**DEFAULT_CONFIG, **cfg}
            except Exception:  # noqa: BLE001
                break
    return dict(DEFAULT_CONFIG)


def find_cli(provider: str, override: str = "") -> str | None:
    """Locate a CLI executable for a provider (honouring an explicit path)."""
    if override:
        return override if os.path.exists(override) else None
    for name in _CLI_BINARIES.get(provider, []):
        found = shutil.which(name)
        if found:
            return found
        for d in _EXTRA_BIN_DIRS:
            cand = os.path.join(d, name)
            if os.path.exists(cand):
                return cand
    return None


# --- backends ----------------------------------------------------------------
def _run_cli(argv: list[str], timeout: int) -> str | None:
    try:
        r = subprocess.run(
            argv,
            capture_output=True, text=True, timeout=timeout,
            cwd=tempfile.gettempdir(),  # neutral dir: don't load project skills/tools
            env=_merged_env(),          # inject CLAUDE_CODE_OAUTH_TOKEN etc.
        )
        out = (r.stdout or "").strip()
        if r.returncode == 0 and out:
            return out
    except Exception:  # noqa: BLE001
        return None
    return None


def _ask_cli(provider: str, prompt: str, cfg: dict) -> str | None:
    exe = find_cli(provider, cfg.get("cli_path", ""))
    if not exe:
        return None
    extra = list(cfg.get("cli_extra_args") or [])
    timeout = int(cfg.get("timeout_seconds") or 120)
    if provider == "claude_cli":
        argv = [exe, "-p", *extra, prompt]
    elif provider == "codex_cli":
        # Codex CLI non-interactive: `codex exec "<prompt>"`
        argv = [exe, "exec", *extra, prompt]
    elif provider == "cursor_cli":
        # cursor-agent print mode: `cursor-agent -p "<prompt>"`
        argv = [exe, "-p", *extra, prompt]
    else:
        return None
    return _run_cli(argv, timeout)


def _ask_api(provider: str, prompt: str, cfg: dict) -> str | None:
    import urllib.error
    import urllib.request

    d = _API_DEFAULTS[provider]
    key_env = cfg.get("api_key_env") or d["key_env"]
    api_key = _merged_env().get(key_env, "").strip()
    if not api_key:
        return None
    model = cfg.get("model") or d["model"]
    timeout = int(cfg.get("timeout_seconds") or 120)

    if provider == "anthropic_api":
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        body = {
            "model": model,
            "max_tokens": 600,
            "messages": [{"role": "user", "content": prompt}],
        }
    else:  # openai_api
        headers = {
            "authorization": f"Bearer {api_key}",
            "content-type": "application/json",
        }
        body = {
            "model": model,
            "max_tokens": 600,
            "messages": [{"role": "user", "content": prompt}],
        }

    req = urllib.request.Request(
        d["url"], data=json.dumps(body).encode(), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode())
    except Exception:  # noqa: BLE001 (network/auth/etc. -> caller falls back)
        return None

    try:
        if provider == "anthropic_api":
            parts = [b.get("text", "") for b in payload.get("content", [])]
            return "".join(parts).strip() or None
        choice = payload["choices"][0]["message"]["content"]
        return (choice or "").strip() or None
    except Exception:  # noqa: BLE001
        return None


# --- public API --------------------------------------------------------------
def ask(prompt: str) -> str | None:
    """Send a prompt to the user's chosen AI. Returns text, or None."""
    cfg = load_config()
    provider = cfg.get("provider", "claude_cli")
    if provider in _CLI_BINARIES:
        return _ask_cli(provider, prompt, cfg)
    if provider in _API_DEFAULTS:
        return _ask_api(provider, prompt, cfg)
    return None


def status() -> str:
    """Human-readable line describing the configured backend (for setup)."""
    cfg = load_config()
    provider = cfg.get("provider", "claude_cli")
    if provider in _CLI_BINARIES:
        exe = find_cli(provider, cfg.get("cli_path", ""))
        where = ("found at " + exe) if exe else "NOT found on PATH"
        tok = "yes" if _merged_env().get("CLAUDE_CODE_OAUTH_TOKEN") else "no"
        extra = f", CLAUDE_CODE_OAUTH_TOKEN set: {tok}" if provider == "claude_cli" else ""
        return f"{provider}: {where}{extra}"
    if provider in _API_DEFAULTS:
        env = cfg.get("api_key_env") or _API_DEFAULTS[provider]["key_env"]
        have = "set" if os.environ.get(env) else "MISSING"
        model = cfg.get("model") or _API_DEFAULTS[provider]["model"]
        return f"{provider}: key ${env} {have}, model {model}"
    return f"unknown provider '{provider}'"


if __name__ == "__main__":
    import sys
    print("Config:", status())
    q = " ".join(sys.argv[1:]) or "Say 'hello from your Garmin AI' in five words."
    print("\nAsking…\n")
    print(ask(q) or "(no reply — AI unavailable; check your ai_config.json / login)")
