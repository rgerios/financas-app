#!/usr/bin/env bash
# Backup, restauração e senha. Ex.: ./manage.sh backup
set -euo pipefail
umask 077
root="$(cd "$(dirname "$0")" && pwd)"
if [ ! -x "$root/.venv/bin/python" ]; then echo "Rode ./run.sh uma vez antes." >&2; exit 1; fi
PYTHONPATH="$root/backend" exec "$root/.venv/bin/python" -m app.manage "$@"
