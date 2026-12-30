#!/bin/sh
set -e
cd "$(dirname "$0")"
export DEMO="${DEMO-1}"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install -q -r requirements.txt
echo "Open http://127.0.0.1:${PORT:-8000}"
exec .venv/bin/python -m uvicorn app.main:app --port "${PORT:-8000}"
