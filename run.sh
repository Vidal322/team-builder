#!/usr/bin/env bash
# Launches the desktop app using the local virtualenv.
set -euo pipefail
cd "$(dirname "$0")"
exec .venv/bin/python -m team_builder.main "$@"
