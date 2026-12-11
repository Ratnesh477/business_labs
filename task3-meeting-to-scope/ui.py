"""Simple, clear web UI for Task 3 (Meeting to Scope of Work) on http://127.0.0.1:8003.
Lets a non-technical reviewer run the multi-agent pipeline on a transcript,
inspect the scope, estimate, feasibility, and follow-up diff, and approve or
request changes before anything reaches the client.
"""
from __future__ import annotations

import json
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from app.knowledge_client import KnowledgeBrainClient
from app.models import ApprovalRecord, ApprovalStatus, Proposal
from approval import _append_record
from orchestrator import run_meeting

PORT = 8003
TRANSCRIPTS_DIR = Path(__file__).parent / "transcripts"
_LAST_PROPOSALS: dict[str, Proposal] = {}

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Meeting to Scope — AI Tech Consultant</title>
  <style>
    :root { --bg:#f6f7fb; --card:#fff; --border:#e2e6ef; --text:#1a202c; --muted:#64748b; --accent:#2563eb; }
    * { box-sizing:border-box; }
    body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--text); }
    header { background:var(--card); border-bottom:1px solid var(--border); padding:14px 24px; display:flex; justify-content:space-between; align-items:center; }
    header h1 { margin:0; font-size:18px; }
    .muted { color:var(--muted); font-size:13px; }
    main { max-width:1100px; margin:20px auto; padding:0 16px; display:grid; grid-template-columns:360px 1fr; gap:18px; }
    @media (max-width:860px) { main { grid-template-columns:1fr; } }
    .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:18px; }
    .card h2 { margin:0 0 12px; font-size:15px; }
    label { display:block; font-size:13px; font-weight:600; margin:10px 0 4px; }
    input, select, textarea { width:100%; padding:8px 10px; border:1px solid var(--border); border-radius:8px; font-family:inherit; font-size:13px; }
    button.primary { background:var(--accent); color:#fff; border:none; border-radius:8px; padding:10px 16px; font-weight:600; cursor:pointer; margin-top:12px; }
    button.secondary { background:#f1f5f9; color:var(--text); border:1px solid var(--border); border-radius:8px; padding:9px 14px; font-weight:600; cursor:pointer; }
    .pill { display:inline-block; padding:3px 10px; border-radius:999px; font-size:12px; font-weight:600; background:#fef3c7; color:#92400e; }
    .pill.ok { background:#dcfce7; color:#166534; }
    pre { white-space:pre-wrap; background:#f8fafc; border:1px solid var(--border); border-radius:8px; padding:14px; font-size:13px; max-height:520px; overflow-y:auto; }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>Meeting to Scope of Work — Proposal Workbench</h1>
      <span class="muted">Task 3 · Multi-agent pipeline · Calls Task 1 Knowledge Brain API</span>
    </div>
    <span id="kb-pill" class="pill">Checking Knowledge Brain...</span>
  </header>
  <main>
    <section class="card">
      <h2>Run Pipeline on Transcript</h2>
      <label>Preset Transcript</label>
      <select id="preset" onchange="loadPreset()">
        <option value="">-- Choose a demo transcript --</option>
      </select>
      <label>Client Name</label>
      <input id="client" type="text" value="Meridian Fitness Directory" />
      <label>Meeting ID</label>
      <input id="meeting" type="text" value="meridian-01" />
      <label>Transcript Text</label>
      <textarea id="transcript" rows="12" placeholder="Paste meeting transcript here..."></textarea>
      <button class="primary" onclick="runPipeline()">Generate Scope &amp; Proposal</button>
      <div id="run-status" class="muted" style="margin-top:8px;"></div>
    </section>

    <section class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
        <h2 style="margin:0;">Generated Proposal &amp; Scope</h2>
        <span id="status-pill" class="pill">No proposal yet</span>
      </div>
      <div id="approval-bar" style="display:none;margin-bottom:12px;gap:8px;">
        <button class="primary" style="margin-top:0;" onclick="approve('approved')">Approve Proposal</button>
        <button class="secondary" onclick="approve('changes_requested')">Request Changes</button>
      </div>
      <div id="diff-box" style="margin-bottom:12px;"></div>
      <pre id="proposal-md">Select a demo transcript on the left and click "Generate Scope &amp; Proposal".</pre>
    </section>
  </main>
  <script>
    let presets = [];
    let activeKey = null;

    async function init() {
      const res = await fetch('/api/init');
      const data = await res.json();
      presets = data.presets;
      const kb = document.getElementById('kb-pill');
      kb.textContent = data.kbHealthy ? 'Knowledge Brain: Connected' : 'Knowledge Brain: Offline (Degraded)';
      kb.className = data.kbHealthy ? 'pill ok' : 'pill';

      const sel = document.getElementById('preset');
      presets.forEach((p, idx) => {
        const opt = document.createElement('option');
        opt.value = idx;
        opt.textContent = `${p.client} — ${p.meeting} (${p.filename})`;
        sel.appendChild(opt);
      });
    }

    function loadPreset() {
      const idx = document.getElementById('preset').value;
      if (idx === '') return;
      const p = presets[Number(idx)];
      document.getElementById('client').value = p.client;
      document.getElementById('meeting').value = p.meeting;
      document.getElementById('transcript').value = p.text;
    }

    async function runPipeline() {
      const client = document.getElementById('client').value.trim();
      const meeting = document.getElementById('meeting').value.trim();
      const transcript = document.getElementById('transcript').value.trim();
      if (!client || !meeting || !transcript) return;
      document.getElementById('run-status').textContent = 'Running 5-agent pipeline...';
      const res = await fetch('/api/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ client, meeting, transcript })
      });
      const data = await res.json();
      activeKey = data.key;
      document.getElementById('run-status').textContent = 'Done.';
      document.getElementById('proposal-md').textContent = data.proposalMarkdown;
      const pill = document.getElementById('status-pill');
      pill.textContent = `Status: ${data.status}`;
      pill.className = data.status === 'approved' ? 'pill ok' : 'pill';
      document.getElementById('approval-bar').style.display = 'flex';
      document.getElementById('diff-box').innerHTML = data.diffSummary
        ? `<div class="muted" style="background:#eff6ff;padding:8px 12px;border-radius:8px;"><strong>Follow-up Scope Diff:</strong> ${data.diffSummary}</div>`
        : '';
    }

    async function approve(decision) {
      if (!activeKey) return;
      const res = await fetch('/api/approve', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ key: activeKey, decision })
      });
      const data = await res.json();
      const pill = document.getElementById('status-pill');
      pill.textContent = `Status: ${data.status}`;
      pill.className = data.status === 'approved' ? 'pill ok' : 'pill';
    }

    init();
  </script>
</body>
</html>
"""


def _presets() -> list[dict[str, str]]:
    mapping = [
        ("Meridian Fitness Directory", "meridian-01", "meridian-01-kickoff.txt"),
        ("Meridian Fitness Directory", "meridian-02", "meridian-02-followup.txt"),
        ("Northpeak Legal Finders", "northpeak-01", "northpeak-01-kickoff.txt"),
    ]
    out = []
    for client, meeting, fname in mapping:
        p = TRANSCRIPTS_DIR / fname
        if p.exists():
            out.append({"client": client, "meeting": meeting, "filename": fname, "text": p.read_text(encoding="utf-8")})
    return out


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: Any) -> None:
        self._send(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/":
            self._send(200, HTML_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return
        if self.path == "/api/init":
            kb_healthy = True
            try:
                KnowledgeBrainClient().health()
            except Exception:
                kb_healthy = False
            self._json(200, {"kbHealthy": kb_healthy, "presets": _presets()})
            return
        self._json(404, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        data = json.loads(self.rfile.read(length).decode("utf-8"))

        if self.path == "/api/run":
            with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tmp:
                tmp.write(data["transcript"])
                tmp_path = Path(tmp.name)
            try:
                proposal, scope_diff = run_meeting(data["client"], data["meeting"], tmp_path, approve="none")
            finally:
                tmp_path.unlink(missing_ok=True)
            key = f"{data['client']}|{data['meeting']}"
            _LAST_PROPOSALS[key] = proposal
            diff_summary = None
            if scope_diff is not None:
                diff_summary = (
                    f"{len(scope_diff.added_items)} new (billable extra), "
                    f"{len(scope_diff.removed_items)} removed, "
                    f"{len(scope_diff.modified_items)} modified, "
                    f"{len(scope_diff.unchanged_items)} unchanged"
                )
            self._json(
                200,
                {
                    "key": key,
                    "status": proposal.status.value,
                    "proposalMarkdown": proposal.full_markdown,
                    "diffSummary": diff_summary,
                },
            )
            return

        if self.path == "/api/approve":
            proposal = _LAST_PROPOSALS.get(data["key"])
            if proposal is None:
                self._json(404, {"error": "Proposal not found"})
                return
            status = ApprovalStatus.APPROVED if data["decision"] == "approved" else ApprovalStatus.CHANGES_REQUESTED
            proposal.status = status
            _append_record(
                ApprovalRecord(
                    artifact_type="proposal",
                    client_name=proposal.client_name,
                    meeting_ids=proposal.meeting_ids,
                    status=status,
                    reviewer_note="Reviewed via Task 3 Web UI",
                )
            )
            self._json(200, {"status": status.value})
            return

        self._json(404, {"error": "Not found"})

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


if __name__ == "__main__":
    print(f"Meeting-to-Scope UI running at http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
