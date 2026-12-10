#!/usr/bin/env bash
# One-command run for the whole repo: starts Task 1's Knowledge Brain API,
# waits for it to be healthy, then runs Task 2's and Task 3's demos against
# it (both call Task 1 only through its HTTP API). Each task also has its
# own run.sh if you want to run just that one.
set -euo pipefail
cd "$(dirname "$0")"

echo "=== Task 1: Knowledge Brain ==="
pushd task1-knowledge-brain > /dev/null
pip install --break-system-packages -q -r requirements.txt
if [ ! -f data/knowledge_brain.db ]; then
  echo "Seeding Knowledge Brain from data/raw/seed_articles.json..."
  PYTHONPATH=. python3 -m ingestion.seed_loader
fi
pkill -f "uvicorn app.main:app" 2>/dev/null || true
sleep 1
PYTHONPATH=. nohup python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000 > /tmp/task1-knowledge-brain.log 2>&1 &
TASK1_PID=$!
popd > /dev/null

echo "Waiting for Task 1 to come up on :8000..."
for i in $(seq 1 20); do
  if curl -s http://localhost:8000/health > /dev/null 2>&1; then
    echo "Task 1 is up (pid $TASK1_PID)."
    break
  fi
  sleep 1
done
curl -s http://localhost:8000/health
echo

echo
echo "=== Task 2: Inbox Agent (demo run over 50 emails) ==="
pushd task2-inbox-agent > /dev/null
npm install --silent
npm run dev
popd > /dev/null

echo
echo "=== Task 3: Meeting to Scope of Work (3 demo transcripts) ==="
pushd task3-meeting-to-scope > /dev/null
pip install --break-system-packages -q -r requirements.txt
rm -rf data/baselines data/output && mkdir -p data/baselines data/output
PYTHONPATH=. python3 orchestrator.py "Meridian Fitness Directory" meridian-01 transcripts/meridian-01-kickoff.txt
PYTHONPATH=. python3 orchestrator.py "Meridian Fitness Directory" meridian-02 transcripts/meridian-02-followup.txt
PYTHONPATH=. python3 orchestrator.py "Northpeak Legal Finders" northpeak-01 transcripts/northpeak-01-kickoff.txt
popd > /dev/null

echo
echo "=== Done ==="
echo "Task 1 API is still running in the background (pid $TASK1_PID) -- stop it with: kill $TASK1_PID"
echo "Task 2 output: task2-inbox-agent/data/interactions.train.jsonl"
echo "Task 3 output: task3-meeting-to-scope/data/output/"
