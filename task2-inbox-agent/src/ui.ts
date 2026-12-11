/**
 * Simple, clear web UI for Task 2 (Inbox Agent) on http://127.0.0.1:3001.
 * Lets a non-technical reviewer inspect emails, generate a grounded draft via
 * Task 1's Knowledge Brain API, approve/edit/rewrite in one click, and watch
 * the 20-in-a-row autonomy streak and learning suggestions update live.
 */
import http from "node:http";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { classifyEmail } from "./email/classify.js";
import { generateDraft } from "./drafting/draft.js";
import { KnowledgeBrainClient, unavailableEvidence } from "./knowledge-client/client.js";
import { appendInteraction, buildInteractionRecord, readAllInteractions } from "./feedback/store.js";
import { computeAutonomyState } from "./autonomy/tracker.js";
import { detectEditPatterns, suggestPromptChanges } from "./feedback/learning.js";
import { EMAIL_CATEGORIES, type DraftRecord, type InboundEmail, type ReviewAction } from "./email/types.js";

interface SeedEmail extends InboundEmail {
  category: string;
  split: "train" | "holdout";
}

const PORT = Number(process.env["UI_PORT"] ?? 3001);
const LOG_PATH = path.resolve(process.cwd(), "data", "interactions.ui.jsonl");
const kb = new KnowledgeBrainClient({ baseUrl: process.env["KNOWLEDGE_BRAIN_URL"] ?? "http://127.0.0.1:8000" });

const draftCache = new Map<string, { email: InboundEmail; draft: DraftRecord }>();

async function loadEmails(): Promise<SeedEmail[]> {
  const dataPath = path.resolve(process.cwd(), "data", "emails.json");
  const raw = JSON.parse(await readFile(dataPath, "utf-8")) as SeedEmail[];
  return raw.map((e) => ({ ...e, receivedAt: new Date().toISOString() }));
}

async function readJsonBody<T>(req: http.IncomingMessage): Promise<T> {
  const chunks: Buffer[] = [];
  for await (const chunk of req) chunks.push(chunk as Buffer);
  return JSON.parse(Buffer.concat(chunks).toString("utf-8")) as T;
}

function sendJson(res: http.ServerResponse, status: number, payload: unknown): void {
  res.writeHead(status, { "Content-Type": "application/json; charset=utf-8" });
  res.end(JSON.stringify(payload));
}

const HTML_PAGE = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Inbox Agent — AI Tech Consultant</title>
  <style>
    :root { --bg:#f6f7fb; --card:#fff; --border:#e2e6ef; --text:#1a202c; --muted:#64748b; --accent:#2563eb; }
    * { box-sizing:border-box; }
    body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--text); }
    header { background:var(--card); border-bottom:1px solid var(--border); padding:14px 24px; display:flex; justify-content:space-between; align-items:center; }
    header h1 { margin:0; font-size:18px; }
    .muted { color:var(--muted); font-size:13px; }
    main { max-width:1120px; margin:20px auto; padding:0 16px; display:grid; grid-template-columns:300px 1fr 290px; gap:16px; }
    @media (max-width:960px) { main { grid-template-columns:1fr; } }
    .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:16px; }
    .card h2 { margin:0 0 10px; font-size:15px; }
    .email-list { max-height:540px; overflow-y:auto; display:flex; flex-direction:column; gap:6px; }
    .email-btn { text-align:left; background:#f8fafc; border:1px solid var(--border); border-radius:8px; padding:8px 10px; cursor:pointer; }
    .email-btn.active { border-color:var(--accent); background:#eff6ff; }
    .pill { display:inline-block; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:600; background:#e0e7ff; color:#1e40af; }
    .pill.high { background:#fee2e2; color:#991b1b; }
    .pill.ok { background:#dcfce7; color:#166534; }
    textarea { width:100%; padding:10px; border:1px solid var(--border); border-radius:8px; font-family:inherit; font-size:14px; }
    .actions { display:flex; gap:8px; margin-top:10px; flex-wrap:wrap; }
    button.primary { background:var(--accent); color:#fff; border:none; border-radius:8px; padding:9px 14px; font-weight:600; cursor:pointer; }
    button.secondary { background:#f1f5f9; color:var(--text); border:1px solid var(--border); border-radius:8px; padding:9px 14px; font-weight:600; cursor:pointer; }
    .streak-row { display:flex; justify-content:space-between; font-size:13px; padding:6px 0; border-bottom:1px solid #f1f5f9; }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>Inbox Agent — Customer Reply Workbench</h1>
      <span class="muted">Task 2 · Calls Task 1 Knowledge Brain API · Learns from every human decision</span>
    </div>
    <span id="kb-status" class="pill">Checking Knowledge Brain...</span>
  </header>
  <main>
    <section class="card">
      <h2>Customer Emails (<span id="email-count">0</span>)</h2>
      <div id="email-list" class="email-list">Loading...</div>
    </section>
    <section class="card">
      <h2>Draft &amp; Human Review</h2>
      <div id="review-pane"><p class="muted">Select an email on the left to classify it and draft a reply.</p></div>
    </section>
    <section class="card">
      <h2>Autonomy Tracker (20-streak)</h2>
      <div id="autonomy-list" class="muted">No reviews logged yet.</div>
      <h2 style="margin-top:18px;">Learning Suggestions</h2>
      <div id="suggestions-list" class="muted">Edit a draft to generate prompt-improvement suggestions.</div>
    </section>
  </main>
  <script>
    let emails = [];
    let current = null;

    async function loadState() {
      const res = await fetch('/api/state');
      const data = await res.json();
      emails = data.emails;
      document.getElementById('email-count').textContent = emails.length;
      const kbPill = document.getElementById('kb-status');
      kbPill.textContent = data.kbHealthy ? 'Knowledge Brain: Connected' : 'Knowledge Brain: Offline (Degraded Mode)';
      kbPill.className = data.kbHealthy ? 'pill ok' : 'pill high';

      const list = document.getElementById('email-list');
      list.innerHTML = emails.map(e => \`
        <button class="email-btn \${current && current.id === e.id ? 'active' : ''}" onclick="selectEmail('\${e.id}')">
          <div style="font-weight:600;font-size:13px;">\${e.id}: \${e.subject}</div>
          <div class="muted">\${e.from} · \${e.category}</div>
        </button>\`).join('');

      renderSidebar(data.autonomy, data.suggestions);
    }

    function renderSidebar(autonomy, suggestions) {
      const aEl = document.getElementById('autonomy-list');
      const entries = Object.values(autonomy || {});
      aEl.innerHTML = entries.length ? entries.map(s => \`
        <div class="streak-row">
          <span>\${s.category}</span>
          <span><strong>\${s.consecutiveUnedited}/20</strong> \${s.permanentlyExcluded ? '(never auto)' : s.eligible ? 'ELIGIBLE' : ''}</span>
        </div>\`).join('') : '<p class="muted">No reviews logged yet.</p>';

      const sEl = document.getElementById('suggestions-list');
      sEl.innerHTML = (suggestions && suggestions.length)
        ? suggestions.map(s => \`<div style="font-size:12px;margin-bottom:8px;"><strong>[\${s.category}]</strong> \${s.reason}<br/>→ \${s.suggestion}</div>\`).join('')
        : '<p class="muted">No edit patterns detected yet.</p>';
    }

    async function selectEmail(id) {
      current = emails.find(e => e.id === id);
      loadState();
      const pane = document.getElementById('review-pane');
      pane.innerHTML = '<p class="muted">Classifying email and querying Knowledge Brain...</p>';
      const res = await fetch('/api/draft', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ emailId: id })
      });
      const data = await res.json();
      const d = data.draft;
      const riskClass = d.riskLevel === 'high' ? 'pill high' : 'pill';
      pane.innerHTML = \`
        <div style="margin-bottom:10px;">
          <span class="pill">\${d.category}</span>
          <span class="\${riskClass}">risk: \${d.riskLevel}</span>
          \${d.needsHumanApproval ? '<span class="pill high">Human approval required</span>' : '<span class="pill ok">Low risk</span>'}
        </div>
        <div style="background:#f8fafc;padding:10px;border-radius:8px;margin-bottom:12px;font-size:13px;">
          <strong>From:</strong> \${current.from}<br/>
          <strong>Subject:</strong> \${current.subject}<br/><br/>
          \${current.body.replace(/\\n/g, '<br/>')}
        </div>
        <label style="font-size:13px;font-weight:600;">Draft Reply (edit freely before sending):</label>
        <textarea id="draft-text" rows="8">\${d.suggestedReply}</textarea>
        <div class="actions">
          <button class="primary" onclick="submitReview('\${id}', 'approved_unedited')">Approve &amp; Send As-Is</button>
          <button class="secondary" onclick="submitReview('\${id}', 'approved_edited')">Save Edited Reply</button>
          <button class="secondary" onclick="submitReview('\${id}', 'rejected')">Reject &amp; Rewrite</button>
        </div>
        <div id="review-msg" class="muted" style="margin-top:8px;"></div>\`;
    }

    async function submitReview(id, action) {
      const finalText = document.getElementById('draft-text').value;
      const res = await fetch('/api/review', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ emailId: id, action, finalText })
      });
      const data = await res.json();
      renderSidebar(data.autonomy, data.suggestions);
      document.getElementById('review-msg').textContent = \`Saved (\${action}). Autonomy & learning updated.\`;
    }

    loadState();
  </script>
</body>
</html>`;

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url ?? "/", `http://127.0.0.1:${PORT}`);

  if (req.method === "GET" && url.pathname === "/") {
    res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
    res.end(HTML_PAGE);
    return;
  }

  if (req.method === "GET" && url.pathname === "/api/state") {
    const emails = await loadEmails();
    let kbHealthy = true;
    try {
      await kb.health();
    } catch {
      kbHealthy = false;
    }
    const interactions = await readAllInteractions(LOG_PATH);
    const autonomy = computeAutonomyState(interactions, EMAIL_CATEGORIES);
    const suggestions = suggestPromptChanges(detectEditPatterns(interactions));
    sendJson(res, 200, { emails, kbHealthy, autonomy, suggestions });
    return;
  }

  if (req.method === "POST" && url.pathname === "/api/draft") {
    const body = await readJsonBody<{ emailId: string }>(req);
    const emails = await loadEmails();
    const email = emails.find((e) => e.id === body.emailId);
    if (!email) {
      sendJson(res, 404, { error: "Email not found" });
      return;
    }
    const classification = await classifyEmail(email);
    const evidence = await kb.query(email.body).catch((err) => unavailableEvidence(String(err)));
    const draft = await generateDraft(email, classification, evidence);
    draftCache.set(email.id, { email, draft });
    sendJson(res, 200, { draft, evidence });
    return;
  }

  if (req.method === "POST" && url.pathname === "/api/review") {
    const body = await readJsonBody<{ emailId: string; action: ReviewAction; finalText: string }>(req);
    const cached = draftCache.get(body.emailId);
    if (!cached) {
      sendJson(res, 400, { error: "Draft not generated yet" });
      return;
    }
    await appendInteraction(
      buildInteractionRecord(cached.email, cached.draft, body.action, body.finalText),
      LOG_PATH
    );
    const interactions = await readAllInteractions(LOG_PATH);
    const autonomy = computeAutonomyState(interactions, EMAIL_CATEGORIES);
    const suggestions = suggestPromptChanges(detectEditPatterns(interactions));
    sendJson(res, 200, { ok: true, autonomy, suggestions });
    return;
  }

  sendJson(res, 404, { error: "Not found" });
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(`Inbox Agent UI running at http://127.0.0.1:${PORT}`);
});
