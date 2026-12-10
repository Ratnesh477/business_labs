/**
 * A deterministic stand-in for the human reviewer, used by the demo CLI
 * (src/index.ts) and the eval harness so the whole pipeline can run
 * end-to-end without a real person clicking Approve/Edit/Reject fifty
 * times. It is explicitly NOT part of the production pipeline -- a real
 * deployment's review step is a person looking at src/review (a UI would
 * live here), and InteractionRecord's `reviewAction` is designed so a real
 * API route can write the same shape this simulator does.
 *
 * Behavior is seeded off the email id (not Math.random()) so a demo run is
 * reproducible -- useful for the eval harness, and for anyone re-running
 * the live-review demo and expecting the same numbers.
 */
import type { DraftRecord, InboundEmail, ReviewAction } from "../email/types.js";
import { containsUnsupportedPromise } from "../drafting/draft.js";

function seededFraction(seed: string): number {
  let hash = 0;
  for (let i = 0; i < seed.length; i++) {
    hash = (hash * 31 + seed.charCodeAt(i)) >>> 0;
  }
  return (hash % 1000) / 1000;
}

export function simulateReview(email: InboundEmail, draft: DraftRecord): { action: ReviewAction; finalText: string } {
  if (containsUnsupportedPromise(draft.suggestedReply)) {
    return { action: "rejected", finalText: "[rewritten by human reviewer -- unsupported promise removed]" };
  }

  const r = seededFraction(email.id);

  if (draft.needsHumanApproval) {
    // High-risk / low-confidence drafts: reviewers edit more often, reflecting
    // that these are exactly the categories where a model's first draft is
    // least likely to be send-ready.
    if (r < 0.5) {
      return { action: "approved_unedited", finalText: draft.suggestedReply };
    }
    if (r < 0.85) {
      const edited = draft.suggestedReply + "\n\n(Adjusted by a senior rep before sending.)";
      return { action: "approved_edited", finalText: edited };
    }
    return { action: "needs_expert", finalText: "" };
  }

  // Low-risk drafts: mostly sent as-is, occasionally lightly edited.
  if (r < 0.85) {
    return { action: "approved_unedited", finalText: draft.suggestedReply };
  }
  return { action: "approved_edited", finalText: draft.suggestedReply.replace(/Best,\n/, "Thanks again,\n") };
}
