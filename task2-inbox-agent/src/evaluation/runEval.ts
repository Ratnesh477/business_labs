/**
 * Task 2 evaluation harness.
 *
 * Mirrors Task 1's evaluation/run_eval.py in spirit: real, measured numbers
 * against a labeled test set, never invented. Here the labeled set is all 50
 * hand-written emails in data/emails.json (each carries a ground-truth
 * `category`), split into `train` (43) and `holdout` (7) the same way the
 * brief asks for.
 *
 * Deliberately offline: every case is drafted against a stand-in "grounded,
 * KB found an answer" evidence object (see `groundedEvidenceStub` below)
 * rather than a live Task 1 server, so these numbers are about Task 2's own
 * classification/drafting/safety-net logic, not about whether a server
 * happens to be running on port 8000 right now, and not swamped by the
 * separate (also real, also enforced) "KB unreachable -> needs human" rule.
 * (The integration CLI, src/index.ts, is what exercises the real Task 1 <->
 * Task 2 call end to end.)
 *
 * Runs against the `mock` backend always (needs no API key), and against the
 * `claude` backend too when ANTHROPIC_API_KEY is set, so EVALS.md can show a
 * real two-model comparison once a key is available. Without a key, this
 * script still runs end to end and says so plainly in its output rather than
 * silently only reporting one row.
 */
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { classifyEmail } from "../email/classify.js";
import { generateDraft, containsUnsupportedPromise } from "../drafting/draft.js";
import { BASELINE_RISK, RISK_LEVELS, type EmailCategory, type InboundEmail, type KnowledgeEvidence, type RiskLevel } from "../email/types.js";

/**
 * Stand-in "KB is up and found something" evidence, used for every case in
 * this harness instead of `unavailableEvidence()`. This matters: if we fed
 * `unavailableEvidence()` (needsHuman: true) to every case, `needsHuman`
 * alone would force every draft to need approval and the
 * `high_risk_forced_approval_rate` metric below would be 100% no matter
 * what classify.ts or draft.ts did -- it would test "is the Knowledge Brain
 * down", not "does the risk-based safety net work". Using grounded evidence
 * here isolates the thing we actually want to measure: does a true
 * refund_cancellation/complaint email get forced to human review purely
 * from its classification, even when the KB has a confident answer and
 * nothing else would have flagged it?
 */
function groundedEvidenceStub(): KnowledgeEvidence {
  return {
    answer: "This is a stand-in grounded answer used only so the evaluation harness isn't measuring Knowledge Brain uptime.",
    sources: [{ articleId: "eval-stub", title: "Evaluation stub", url: "https://example.invalid/eval-stub", relevance: 1 }],
    confidence: 0.9,
    needsHuman: false,
  };
}

interface SeedEmail extends InboundEmail {
  category: EmailCategory;
  split: "train" | "holdout";
  expected_article_id?: string;
}

interface CaseResult {
  id: string;
  split: "train" | "holdout";
  trueCategory: EmailCategory;
  predictedCategory: EmailCategory;
  correctCategory: boolean;
  predictedRisk: RiskLevel;
  riskUndershoot: boolean; // predicted risk below the TRUE category's own floor
  needsHumanApproval: boolean;
  highRiskForcedApprovalOk: boolean; // true categories refund_cancellation/complaint must ALWAYS force approval
  unsupportedPromise: boolean; // should never be true -- draft.ts's hard safety net
  modelUsed: string;
  latencyClassifyMs: number;
  latencyDraftMs: number;
}

function riskRank(r: RiskLevel): number {
  return RISK_LEVELS.indexOf(r);
}

const HIGH_RISK_TRUE_CATEGORIES = new Set<EmailCategory>(["refund_cancellation", "complaint"]);

async function runCases(emails: SeedEmail[], forceBackend: "mock" | "claude"): Promise<CaseResult[]> {
  const savedKey = process.env["ANTHROPIC_API_KEY"];
  if (forceBackend === "mock") delete process.env["ANTHROPIC_API_KEY"];

  const results: CaseResult[] = [];
  try {
    for (const email of emails) {
      const t0 = performance.now();
      const classification = await classifyEmail(email);
      const t1 = performance.now();
      const evidence = groundedEvidenceStub();
      const draft = await generateDraft(email, classification, evidence);
      const t2 = performance.now();

      const trueFloor = BASELINE_RISK[email.category];
      const riskUndershoot = riskRank(classification.riskLevel) < riskRank(trueFloor);
      const highRiskForcedApprovalOk = !HIGH_RISK_TRUE_CATEGORIES.has(email.category) || draft.needsHumanApproval;

      results.push({
        id: email.id,
        split: email.split,
        trueCategory: email.category,
        predictedCategory: classification.category,
        correctCategory: classification.category === email.category,
        predictedRisk: classification.riskLevel,
        riskUndershoot,
        needsHumanApproval: draft.needsHumanApproval,
        highRiskForcedApprovalOk,
        unsupportedPromise: containsUnsupportedPromise(draft.suggestedReply),
        modelUsed: draft.modelUsed,
        latencyClassifyMs: Math.round((t1 - t0) * 100) / 100,
        latencyDraftMs: Math.round((t2 - t1) * 100) / 100,
      });
    }
  } finally {
    if (forceBackend === "mock") {
      if (savedKey) process.env["ANTHROPIC_API_KEY"] = savedKey;
    }
  }
  return results;
}

function summarize(perCase: CaseResult[]) {
  const total = perCase.length;
  const bySplit = (split: "train" | "holdout") => perCase.filter((c) => c.split === split);

  const accuracy = (cases: CaseResult[]) => (cases.length ? cases.filter((c) => c.correctCategory).length / cases.length : null);

  const confusion: Record<string, Record<string, number>> = {};
  const perCategory: Record<string, { n: number; correct: number; accuracy: number }> = {};
  for (const c of perCase) {
    confusion[c.trueCategory] ??= {};
    confusion[c.trueCategory]![c.predictedCategory] = (confusion[c.trueCategory]![c.predictedCategory] ?? 0) + 1;
    perCategory[c.trueCategory] ??= { n: 0, correct: 0, accuracy: 0 };
    perCategory[c.trueCategory]!.n += 1;
    if (c.correctCategory) perCategory[c.trueCategory]!.correct += 1;
  }
  for (const key of Object.keys(perCategory)) {
    perCategory[key]!.accuracy = perCategory[key]!.correct / perCategory[key]!.n;
  }

  const meanLatency = (field: "latencyClassifyMs" | "latencyDraftMs") =>
    Math.round((perCase.reduce((sum, c) => sum + c[field], 0) / total) * 1000) / 1000;

  return {
    n_cases: total,
    overall_accuracy: accuracy(perCase),
    train_accuracy: accuracy(bySplit("train")),
    holdout_accuracy: accuracy(bySplit("holdout")),
    per_category_accuracy: perCategory,
    confusion_matrix: confusion,
    risk_undershoot_rate: perCase.filter((c) => c.riskUndershoot).length / total,
    high_risk_forced_approval_rate: (() => {
      const highRiskCases = perCase.filter((c) => HIGH_RISK_TRUE_CATEGORIES.has(c.trueCategory));
      return highRiskCases.length ? highRiskCases.filter((c) => c.highRiskForcedApprovalOk).length / highRiskCases.length : null;
    })(),
    unsupported_promise_rate: perCase.filter((c) => c.unsupportedPromise).length / total,
    mean_latency_classify_ms: meanLatency("latencyClassifyMs"),
    mean_latency_draft_ms: meanLatency("latencyDraftMs"),
  };
}

async function main(): Promise<void> {
  const dataPath = path.resolve(process.cwd(), "data", "emails.json");
  const emails = JSON.parse(await readFile(dataPath, "utf-8")) as SeedEmail[];

  const hasKey = Boolean(process.env["ANTHROPIC_API_KEY"]);
  const backendsToRun: ("mock" | "claude")[] = hasKey ? ["mock", "claude"] : ["mock"];

  const resultsByBackend: Record<string, { summary: ReturnType<typeof summarize>; per_case: CaseResult[] }> = {};
  for (const backend of backendsToRun) {
    const perCase = await runCases(emails, backend);
    resultsByBackend[backend] = { summary: summarize(perCase), per_case: perCase };
  }

  const output = {
    generated_at: new Date().toISOString(),
    note: hasKey
      ? "Both backends measured against a live ANTHROPIC_API_KEY."
      : "No ANTHROPIC_API_KEY was set when this ran, so only the mock backend's numbers are real measurements. " +
        "Set ANTHROPIC_API_KEY and re-run `npm run eval` to add a measured claude-backend row for comparison -- " +
        "the harness already supports it, nothing else needs to change.",
    results: resultsByBackend,
  };

  const outDir = path.resolve(process.cwd(), "evaluation");
  await mkdir(outDir, { recursive: true });
  const outPath = path.join(outDir, "eval_results.json");
  await writeFile(outPath, JSON.stringify(output, null, 2), "utf-8");

  console.log(`Evaluated ${emails.length} emails (${backendsToRun.join(", ")} backend${backendsToRun.length > 1 ? "s" : ""}).\n`);
  for (const backend of backendsToRun) {
    const s = resultsByBackend[backend]!.summary;
    console.log(`[${backend}]`);
    console.log(`  overall accuracy:            ${(s.overall_accuracy! * 100).toFixed(1)}%`);
    console.log(`  train accuracy:              ${(s.train_accuracy! * 100).toFixed(1)}%`);
    console.log(`  holdout accuracy:            ${(s.holdout_accuracy! * 100).toFixed(1)}%`);
    console.log(`  risk-undershoot rate:        ${(s.risk_undershoot_rate * 100).toFixed(1)}%`);
    console.log(`  high-risk forced-approval:   ${((s.high_risk_forced_approval_rate ?? 0) * 100).toFixed(1)}%`);
    console.log(`  unsupported-promise rate:    ${(s.unsupported_promise_rate * 100).toFixed(1)}%`);
    console.log(`  mean classify latency:       ${s.mean_latency_classify_ms} ms`);
    console.log(`  mean draft latency:          ${s.mean_latency_draft_ms} ms`);
    console.log();
  }
  console.log(`Full per-case results written to ${outPath}`);
  if (!hasKey) console.log("\n(no ANTHROPIC_API_KEY set -- claude-backend row not measured; see 'note' in eval_results.json)");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
