#!/usr/bin/env bash
# Runs the headless test suite.
set -euo pipefail
cd "$(dirname "$0")"
exec .venv/bin/python tests/test_app.py
