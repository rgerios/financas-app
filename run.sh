#!/usr/bin/env bash
# Sobe o app em http://localhost:8000, acessível só neste computador.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
pip install -q -r requirements.txt -c constraints.txt
exec uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port "${PORT:-8000}"
