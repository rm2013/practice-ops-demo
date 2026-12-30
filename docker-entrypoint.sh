#!/bin/sh
set -eu

# Seed only when the database does not exist yet. The running API is read-only:
# no endpoint writes to SQLite, so the public deployment is read-only for visitors.
if [ ! -f "${DEMO_DB_PATH:-/app/data/demo.sqlite3}" ]; then
  python -m app.seed
fi

exec uvicorn app.main:app --host 0.0.0.0 --port 8000
