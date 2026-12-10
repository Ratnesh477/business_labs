/**
 * The 20-consecutive-unedited-draft autonomy rule (brief Step 2.8).
 *
 * Three design decisions the brief explicitly leaves to us, made here and
 * documented so a reviewer can audit them:
 *
 * 1. "Same kind" = same EmailCategory. Not a finer-grained cluster (e.g.
 *    "refund requests mentioning Stripe") -- categories are already the
 *    stable unit used everywhere else in this codebase (classification,
 *    risk, evidence routing), and inventing a second taxonomy just for
 *    autonomy would be a second thing to keep in sync and explain.
 *
 * 2. "Without changing" = `isUnedited()` below: the final sent text, with
 *    leading/trailing whitespace and repeated blank lines normalized,
 *    exactly matches the generated draft. A reviewer clicking "Approve"
 *    without reading isn't unedited if they then pasted something
 *    different -- we compare content, never the UI action (brief's own
 *    warning: "Do not count an email as unedited merely because the
 *    reviewer clicked approve").
 *
 * 3. High-stakes categories are PERMANENTLY excluded from autonomy,
 *    regardless of streak length -- this is the brief's explicit carve-out
 *    ("An email involving refunds, legal commitments, account security, or
 *    a serious complaint should remain subject to appropriate human review
 *    even if the category has accumulated 20 unchanged drafts"). We
 *    interpret that literally: refund_cancellation and complaint can never
 *    reach autonomous-send, no matter the streak.
 */
import type { EmailCategory } from "../email/types.js";
import type { InteractionRecord } from "../feedback/store.js";

export const AUTONOMY_THRESHOLD = 20;

/** Categories the brief says must always keep a human in the loop. */
export const NEVER_AUTONOMOUS: ReadonlySet<EmailCategory> = new Set(["refund_cancellation", "complaint"]);

export function isUnedited(generatedDraft: string, finalText: string): boolean {
  const normalize = (s: string) => s.trim().replace(/\n{2,}/g, "\n").replace(/[ \t]+/g, " ");
  return normalize(generatedDraft) === normalize(finalText);
}

export interface AutonomyState {
  category: EmailCategory;
  consecutiveUnedited: number;
  eligible: boolean; // consecutiveUnedited >= AUTONOMY_THRESHOLD and category allows it
  permanentlyExcluded: boolean;
}

/**
 * Replays the full interaction log in order and computes each category's
 * current streak. A streak resets to 0 the moment a draft in that category
 * is edited or rejected -- so "quality drops" automatically revokes
 * autonomy (brief: "you also decide how the agent loses that freedom when
 * quality drops"), with no separate monitoring job needed: the very next
 * edited draft in that category zeroes the counter again.
 */
export function computeAutonomyState(
  interactions: InteractionRecord[],
  categories: readonly EmailCategory[]
): Record<EmailCategory, AutonomyState> {
  const streaks: Record<string, number> = Object.fromEntries(categories.map((c) => [c, 0]));

  for (const interaction of interactions) {
    const category = interaction.predictedCategory as EmailCategory;
    if (!(category in streaks)) continue;

    const unedited = interaction.reviewAction === "approved_unedited";
    if (unedited) {
      streaks[category] = (streaks[category] ?? 0) + 1;
    } else {
      streaks[category] = 0;
    }
  }

  const result = {} as Record<EmailCategory, AutonomyState>;
  for (const category of categories) {
    const consecutiveUnedited = streaks[category] ?? 0;
    const permanentlyExcluded = NEVER_AUTONOMOUS.has(category);
    result[category] = {
      category,
      consecutiveUnedited,
      permanentlyExcluded,
      eligible: !permanentlyExcluded && consecutiveUnedited >= AUTONOMY_THRESHOLD,
    };
  }
  return result;
}
