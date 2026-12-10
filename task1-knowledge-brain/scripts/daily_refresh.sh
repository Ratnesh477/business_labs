#!/usr/bin/env bash
# Scheduled job entrypoint -- the "check the sitemap daily" requirement.
# Wire this to cron (or a GitHub Actions scheduled workflow, or a cloud
# scheduler) as: 0 3 * * * /path/to/daily_refresh.sh >> /var/log/kb_refresh.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=.
python3 scripts/run_ingestion.py
