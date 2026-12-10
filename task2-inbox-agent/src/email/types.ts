/**
 * Typed end-to-end domain model for the Inbox Agent.
 *
 * The seven categories below are fixed by the capstone's own worked example
 * (brief Step 2.1 and the "Email category" table). Category drives three
 * things everywhere else in this codebase: which Knowledge Brain query gets
 * made, what risk tier a draft inherits, and which autonomy bucket the
 * 20-consecutive-unedited rule tracks (src/autonomy/tracker.ts).
 */

export const EMAIL_CATEGORIES = [
  "how_to",
  "troubleshooting",
  "project_request",
  "refund_cancellation",
  "complaint",
  "quote_request",
  "follow_up",
] as const;

export type EmailCategory = (typeof EMAIL_CATEGORIES)[number];

export const RISK_LEVELS = ["low", "moderate", "high"] as const;
export type RiskLevel = (typeof RISK_LEVELS)[number];

/** Baseline risk per category, from the brief's own table. A classifier can
 * raise this (never lower it) based on specifics in one email -- see
 * classify.ts's `escalateRisk`. */
export const BASELINE_RISK: Record<EmailCategory, RiskLevel> = {
  how_to: "low",
  troubleshooting: "moderate",
  project_request: "moderate", // "scope and pricing risk"
  refund_cancellation: "high", // "financial/policy risk"
  complaint: "high", // "reputation risk"
  quote_request: "moderate", // "commercial risk"
  follow_up: "low", // "context and continuity risk" -- low unless it references a high-risk thread
};

export interface InboundEmail {
  id: string;
  from: string;
  subject: string;
  body: string;
  receivedAt: string; // ISO timestamp
  /** Set when this email is a reply in an existing thread -- used by the
   * follow_up category and by feedback/store.ts to link history. */
  threadId?: string;
}

export interface ClassificationResult {
  category: EmailCategory;
  riskLevel: RiskLevel;
  confidence: number; // 0-1
  rationale: string;
}

export interface KnowledgeEvidence {
  answer: string;
  sources: { articleId: string; title: string; url: string; relevance: number }[];
  confidence: number;
  needsHuman: boolean;
  escalationId?: string;
}

export type ReviewAction = "approved_unedited" | "approved_edited" | "rejected" | "needs_expert";

export interface DraftRecord {
  id: string;
  emailId: string;
  category: EmailCategory;
  riskLevel: RiskLevel;
  summary: string;
  suggestedReply: string;
  evidence: KnowledgeEvidence | null;
  needsHumanApproval: boolean;
  suggestedNextAction?: string;
  modelUsed: string;
  promptVersion: string;
  generatedAt: string;
}

export interface ReviewRecord {
  draftId: string;
  emailId: string;
  action: ReviewAction;
  finalText: string; // what was actually sent (or would be, if rejected+rewritten)
  reviewerNote?: string;
  reviewedAt: string;
}
