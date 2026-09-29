#!/usr/bin/env bash
# =============================================================================
#  Garmin AI — one-command setup
#  Creates a private Python environment, installs dependencies, then runs the
#  friendly first-run walkthrough (connect Garmin + choose your AI).
#
#  Usage:   ./setup.sh
# =============================================================================
set -euo pipefail

cd "$(dirname "$0")"
echo "==============================================================="
echo " Garmin AI — setup"
echo " Local-first & read-only. Nothing is uploaded to Garmin."
echo "==============================================================="

# 1) Create the virtual environment (prefer uv if present, else python3 venv)
if [ ! -d ".venv" ]; then
  if command -v uv >/dev/null 2>&1; then
    echo "→ Creating environment with uv…"
    uv venv .venv --python 3.12 >/dev/null 2>&1 || uv venv .venv
  elif command -v python3 >/dev/null 2>&1; then
    echo "→ Creating environment with python3…"
    python3 -m venv .venv
  else
    echo "❌ Neither 'uv' nor 'python3' was found."
    echo "   Install Python 3.10+ (https://www.python.org) or uv (https://astral.sh/uv), then re-run."
    exit 1
  fi
else
  echo "→ Reusing existing .venv"
fi

PY=".venv/bin/python"

# 2) Install dependencies
echo "→ Installing dependencies…"
if command -v uv >/dev/null 2>&1; then
  uv pip install --python "$PY" -r scripts/requirements.txt
else
  "$PY" -m pip install --upgrade pip >/dev/null
  "$PY" -m pip install -r scripts/requirements.txt
fi

# 3) Run the guided walkthrough
echo "→ Starting the setup walkthrough…"
"$PY" scripts/onboard.py

echo
echo "Done. Re-run ./setup.sh anytime to change your AI or re-connect Garmin."
