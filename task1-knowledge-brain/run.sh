#!/usr/bin/env bash
# One-command run for Task 1.
set -euo pipefail
cd "$(dirname "$0")"
pip install -q -r requirements.txt --break-system-packages 2>/dev/null || pip install -q -r requirements.txt
export PYTHONPATH=.
if [ ! -f data/knowledge_brain.db ]; then
  echo "No local database found -- loading the seed corpus (real Brilliant Directories articles)..."
  python3 -m ingestion.seed_loader
fi
echo "Starting Knowledge Brain API on http://localhost:8000 (docs at /docs)"
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
