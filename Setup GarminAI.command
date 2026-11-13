#!/usr/bin/env bash
# Double-click this file in Finder to set up (or re-configure) Garmin AI.
# It opens Terminal, prepares everything, and walks you through setup.
cd "$(dirname "$0")" || exit 1
clear
echo "Starting Garmin AI setup…"
echo
exec ./setup.sh
