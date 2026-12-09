#!/usr/bin/env bash
# Double-click to (re)open the Garmin AI Configurator in your browser.
cd "$(dirname "$0")" || exit 1
PY=".venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "Run 'Setup GarminAI.command' first (it creates the environment)."; read -r _; exit 1
fi
URL="http://localhost:8766/"
echo "Opening the Configurator at $URL  — keep this window open while you use it."
"$PY" scripts/config_server.py &
CFG_PID=$!
sleep 1
command -v open >/dev/null 2>&1 && open "$URL" || echo "Open in your browser: $URL"
wait "$CFG_PID"
