#!/usr/bin/env bash
# Sobe o app em http://localhost:8000 (cria .venv na primeira execução).
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
pip install -q -r requirements.txt
exec uvicorn app.main:app --app-dir backend --reload --port "${PORT:-8000}"
