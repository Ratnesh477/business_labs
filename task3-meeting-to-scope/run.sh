#!/usr/bin/env bash
# One-command run for Task 3: processes all 3 demo transcripts for both
# clients (Meridian's kickoff + follow-up, then Northpeak's independent
# kickoff), writing a DRAFT proposal + scope-diff per meeting to
# data/output/<client>/. For the human-in-the-loop approval demo, run
# orchestrator.py directly with --approve simulate (or --approve human).
set -euo pipefail
cd "$(dirname "$0")"

pip install --break-system-packages -q -r requirements.txt

echo "--- Meridian Fitness Directory: kickoff ---"
python3 orchestrator.py "Meridian Fitness Directory" meridian-01 transcripts/meridian-01-kickoff.txt

echo
echo "--- Meridian Fitness Directory: follow-up (diffed against the kickoff) ---"
python3 orchestrator.py "Meridian Fitness Directory" meridian-02 transcripts/meridian-02-followup.txt

echo
echo "--- Northpeak Legal Finders: independent kickoff ---"
python3 orchestrator.py "Northpeak Legal Finders" northpeak-01 transcripts/northpeak-01-kickoff.txt

echo
echo "Done. See data/output/ for the generated proposals and scope-diffs."
