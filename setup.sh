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

# 3) Open the Configurator (a local web page that does the rest)
URL="http://localhost:8766/"
echo "→ Opening the Configurator at $URL"
echo "   Configure everything there (Garmin, AI, iMessage, time, history, services)."
echo "   Prefer a terminal walkthrough instead?  Ctrl-C, then: $PY scripts/onboard.py"
echo
"$PY" scripts/config_server.py &
CFG_PID=$!
sleep 1
if command -v open >/dev/null 2>&1; then
  open "$URL"
else
  echo "   Open this in your browser: $URL"
fi
echo "The Configurator is running. Keep this window open while you use it;"
echo "close it (or press Ctrl-C) when you're done."
wait "$CFG_PID"
