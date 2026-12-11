# AI Tech Consultant

A capstone submission for the "Applied AI Dev/Engineer" solo project: one connected
system made of three tasks, built with Claude at the center of every model-calling
step.

| Task | What it is | Language | Folder |
|---|---|---|---|
| 1 | Knowledge Brain -- RAG chatbot over a real public help center | Python | `task1-knowledge-brain/` |
| 2 | Inbox Agent -- drafts customer-email replies, learns from edits | TypeScript | `task2-inbox-agent/` |
| 3 | Meeting to Scope of Work -- turns client meeting transcripts into a scope, estimate, and proposal | Python | `task3-meeting-to-scope/` |

Tasks 2 and 3 only ever call Task 1 through its documented HTTP API
(`POST /query`, `GET /health`, etc.) -- never by importing its internals.

## Running it

**One-command run (full demo):**
- Linux/macOS/Git Bash: `./run.sh`
- Windows PowerShell: `.\run.ps1`

**Simple Web UIs (all 3 tasks together on Windows PowerShell):**
```powershell
.\run_ui.ps1
# Task 1 (Knowledge Brain):  http://127.0.0.1:8000
# Task 2 (Inbox Agent):      http://127.0.0.1:3001
# Task 3 (Meeting to Scope): http://127.0.0.1:8003
```

**Task 1** (start this first -- Tasks 2 and 3 call it):
```
cd task1-knowledge-brain
./run.sh            # installs deps, seeds the DB if empty, starts the API on :8000
```

**Task 2:**
```
cd task2-inbox-agent
npm install
npm run dev          # runs all 50 demo emails through classify -> draft -> review
npm run ui           # starts the Inbox Agent web UI on http://127.0.0.1:3001
npm test             # 26 unit tests
npm run eval         # writes evaluation/eval_results.json
```

**Task 3** (needs Task 1 running):
```
cd task3-meeting-to-scope
./run.sh              # runs all 3 demo transcripts, writes DRAFT proposals to data/output/
PYTHONPATH=. python3 ui.py   # starts the Proposal Workbench web UI on http://127.0.0.1:8003
PYTHONPATH=. python3 -m pytest tests/ -q      # 36 unit tests
PYTHONPATH=. python3 evaluation/run_eval.py    # feasibility-agent accuracy vs. live Task 1
```

## No live API key in this environment

This was built in a sandbox with no `ANTHROPIC_API_KEY` and a network allowlist that
blocks the live help-center site. Two honest consequences, documented in full in each
task's own files and in `DESIGN.md`/`EVALS.md`:

- **Every LLM-calling code path has a real Claude-SDK call AND a deterministic mock
  fallback**, and runs end-to-end on the mock path with zero key required. Add your own
  key to `.env` in each task folder to exercise the real model calls -- nothing else
  needs to change.
- **Task 1's seed corpus** (`task1-knowledge-brain/data/raw/seed_articles.json`) is 16
  *real* articles fetched directly from the live Brilliant Directories Solution Center
  during this build (via a tool with broader read access than this sandbox's shell),
  not invented placeholder content. The real polite async crawler
  (`ingestion/crawler.py`) is fully written and ready to run against the live site; it
  just couldn't be exercised against the live site from this sandbox.

## What's genuinely real here

Every number in `EVALS.md` was measured by actually running the eval harnesses in this
repo, not estimated. That includes two documented retrieval failure cases in Task 1, a
documented classifier accuracy ceiling in Task 2's mock backend, and a documented
mock-vs-real-reformulation accuracy gap in Task 3's Feasibility Agent -- all left in as
honest findings rather than quietly tuned away, because "what breaks and what we'd fix
next" is itself part of what this capstone is scored on.

## One honest deviation: commit history

The assignment asks for commits spread across the 4-day build. This was built with
Claude in one continuous AI-assisted session, so the git history here is real (every
commit is actual work, in the actual order it was built -- scaffold, then Task 1, then
Task 2, then Task 3, then docs) but all timestamped the same day rather than spread
across four, because backdating commits to fake a multi-day timeline would be
dishonest. Before pushing this to your own GitHub repo, set your own identity
(`git config user.name` / `user.email`) and, if you want the history to reflect your
own working sessions, add further commits as you review, understand, and extend this
code -- which the live-review requirement means you should do regardless.
