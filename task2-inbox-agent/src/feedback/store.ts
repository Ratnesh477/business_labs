/**
 * The interaction log: one row per (email, draft, review) triple, with
 * exactly the fields the brief's Step 2.7 table asks for. This is what
 * feedback/learning.ts mines for recurring corrections, and what
 * autonomy/tracker.ts replays to compute each category's consecutive-unedited
 * streak.
 *
 * Storage: append-only JSONL file. That's a deliberate, auditable choice --
 * every past decision is immutable and in plain text, which matters for the
 * "audit log" and "roll back" requirements (Steps 2.7, 2.9). A real
 * production deployment would swap this for a table in the same Postgres
 * instance as everything else; the interface (`appendInteraction`,
 * `readAllInteractions`) wouldn't change.
 */
import { appendFile, readFile, mkdir } from "node:fs/promises";
import { existsSync } from "node:fs";
import path from "node:path";
import type { DraftRecord, InboundEmail, ReviewAction } from "../email/types.js";

export interface InteractionRecord {
  emailId: string;
  draftId: string;
  originalEmail: { subject: string; body: string };
  predictedCategory: string;
  retrievedSourceIds: string[];
  generatedDraft: string;
  finalText: string;
  reviewAction: ReviewAction;
  modelUsed: string;
  promptVersion: string;
  approvalOutcome: "approved" | "rejected";
  loggedAt: string;
}

const DEFAULT_LOG_PATH = path.resolve(process.cwd(), "data", "interactions.jsonl");

export async function appendInteraction(record: InteractionRecord, logPath = DEFAULT_LOG_PATH): Promise<void> {
  await mkdir(path.dirname(logPath), { recursive: true });
  await appendFile(logPath, JSON.stringify(record) + "\n", "utf-8");
}

export async function readAllInteractions(logPath = DEFAULT_LOG_PATH): Promise<InteractionRecord[]> {
  if (!existsSync(logPath)) return [];
  const raw = await readFile(logPath, "utf-8");
  return raw
    .split("\n")
    .filter((line) => line.trim().length > 0)
    .map((line) => JSON.parse(line) as InteractionRecord);
}

export function buildInteractionRecord(
  email: InboundEmail,
  draft: DraftRecord,
  action: ReviewAction,
  finalText: string
): InteractionRecord {
  return {
    emailId: email.id,
    draftId: draft.id,
    originalEmail: { subject: email.subject, body: email.body },
    predictedCategory: draft.category,
    retrievedSourceIds: draft.evidence?.sources.map((s) => s.articleId) ?? [],
    generatedDraft: draft.suggestedReply,
    finalText,
    reviewAction: action,
    modelUsed: draft.modelUsed,
    promptVersion: draft.promptVersion,
    approvalOutcome: action === "rejected" ? "rejected" : "approved",
    loggedAt: new Date().toISOString(),
  };
}
