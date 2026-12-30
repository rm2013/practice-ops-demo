#!/usr/bin/env bash
# Vercel build step for practice-ops-demo.
# Builds the Vite frontend and seeds the synthetic read-only SQLite database.
set -euo pipefail

cd "$(dirname "$0")/.."

PYTHON="${PYTHON_BIN:-}"
if [ -z "$PYTHON" ]; then
  if command -v python >/dev/null 2>&1; then
    PYTHON=python
  else
    PYTHON=python3
  fi
fi

echo "[vercel build] building frontend"
cd frontend
npm ci --no-audit --no-fund
npm run build
cd ..

echo "[vercel build] seeding synthetic SQLite database"
PYTHONPATH=backend "$PYTHON" -m app.seed
echo "[vercel build] done"
