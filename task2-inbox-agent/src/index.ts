/**
 * Demo / integration CLI: runs every email in data/emails.json through the
 * full pipeline (classify -> query Knowledge Brain -> draft -> simulated
 * review -> log), then prints the autonomy state and any learning
 * suggestions. This is what `npm run dev` / the root run.sh's Task 2 step
 * calls, and it's the easiest way to see Task 1 and Task 2 working
 * together end to end.
 *
 * Requires Task 1's API running (default http://localhost:8000) -- if it's
 * unreachable, every email gets `unavailableEvidence()` and a
 * needs_human_approval draft, which is itself the "clear failure state"
 * requirement, not a crash.
 */
import { readFile } from "node:fs/promises";
import path from "node:path";
import { classifyEmail } from "./email/classify.js";
import { generateDraft } from "./drafting/draft.js";
import { KnowledgeBrainClient, KnowledgeBrainUnavailableError, unavailableEvidence } from "./knowledge-client/client.js";
import { appendInteraction, buildInteractionRecord, readAllInteractions } from "./feedback/store.js";
import { simulateReview } from "./review/simulate.js";
import { computeAutonomyState } from "./autonomy/tracker.js";
import { detectEditPatterns, suggestPromptChanges } from "./feedback/learning.js";
import { EMAIL_CATEGORIES, type InboundEmail } from "./email/types.js";

interface SeedEmail extends InboundEmail {
  category: string;
  split: "train" | "holdout";
  expected_article_id?: string;
}

async function main(): Promise<void> {
  const dataPath = path.resolve(process.cwd(), "data", "emails.json");
  const raw = JSON.parse(await readFile(dataPath, "utf-8")) as SeedEmail[];
  const split = process.argv.includes("--holdout") ? "holdout" : "train";
  const emails = raw.filter((e) => e.split === split).map((e) => ({ ...e, receivedAt: new Date().toISOString() }));

  const kb = new KnowledgeBrainClient({ baseUrl: process.env["KNOWLEDGE_BRAIN_URL"] ?? "http://localhost:8000" });
  let kbReachable = true;
  try {
    await kb.health();
  } catch {
    kbReachable = false;
    console.warn("Knowledge Brain unreachable at startup -- proceeding in degraded mode (every draft needs human review).");
  }

  const logPath = path.resolve(process.cwd(), "data", `interactions.${split}.jsonl`);

  let answered = 0;
  let escalated = 0;

  for (const email of emails) {
    const classification = await classifyEmail(email);
    const evidence = kbReachable
      ? await kb.query(email.body).catch((err) => unavailableEvidence(String(err)))
      : unavailableEvidence("Knowledge Brain was unreachable at startup");

    if (evidence.needsHuman) escalated++;
    else answered++;

    const draft = await generateDraft(email, classification, evidence);
    const review = simulateReview(email, draft);
    await appendInteraction(buildInteractionRecord(email, draft, review.action, review.finalText), logPath);

    console.log(
      `${email.id} [${classification.category}/${classification.riskLevel}] -> ${review.action}` +
        (draft.needsHumanApproval ? " (human review required)" : "")
    );
  }

  const interactions = await readAllInteractions(logPath);
  const autonomy = computeAutonomyState(interactions, EMAIL_CATEGORIES);
  console.log("\n--- Autonomy state (this run's log only) ---");
  for (const state of Object.values(autonomy)) {
    console.log(
      `${state.category}: streak=${state.consecutiveUnedited}` +
        (state.permanentlyExcluded ? " [never autonomous]" : state.eligible ? " [ELIGIBLE]" : "")
    );
  }

  const patterns = detectEditPatterns(interactions);
  const suggestions = suggestPromptChanges(patterns);
  if (suggestions.length) {
    console.log("\n--- Suggested prompt changes from observed edits ---");
    for (const s of suggestions) console.log(`- [${s.category}] ${s.reason}\n  -> ${s.suggestion}`);
  }

  console.log(`\nProcessed ${emails.length} emails: ${answered} grounded answers, ${escalated} escalated to a human.`);
}

main().catch((err) => {
  if (err instanceof KnowledgeBrainUnavailableError) {
    console.error("Knowledge Brain error:", err.message);
    process.exit(1);
  }
  throw err;
});
