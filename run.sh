#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
# First run, or a new version added packages
if ! cmp -s requirements.txt .venv/installed.txt; then
  .venv/bin/pip install -q -r requirements.txt
  cp requirements.txt .venv/installed.txt
fi
exec .venv/bin/python -m uvicorn onebrain.main:create_app --factory --port 8000
