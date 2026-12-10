import { describe, expect, it } from "vitest";
import { computeAutonomyState, isUnedited, AUTONOMY_THRESHOLD } from "../src/autonomy/tracker.js";
import { EMAIL_CATEGORIES } from "../src/email/types.js";
import type { InteractionRecord } from "../src/feedback/store.js";

function interaction(category: string, action: InteractionRecord["reviewAction"]): InteractionRecord {
  return {
    emailId: "x",
    draftId: "d",
    originalEmail: { subject: "s", body: "b" },
    predictedCategory: category,
    retrievedSourceIds: [],
    generatedDraft: "draft text",
    finalText: action === "approved_unedited" ? "draft text" : "edited text",
    reviewAction: action,
    modelUsed: "mock",
    promptVersion: "v1",
    approvalOutcome: action === "rejected" ? "rejected" : "approved",
    loggedAt: new Date().toISOString(),
  };
}

describe("isUnedited", () => {
  it("treats whitespace-only differences as unedited", () => {
    expect(isUnedited("Hello\n\nworld", "Hello\nworld  ")).toBe(true);
  });

  it("treats a real content change as edited", () => {
    expect(isUnedited("Hello world", "Hello there, world")).toBe(false);
  });
});

describe("computeAutonomyState", () => {
  it("becomes eligible after exactly AUTONOMY_THRESHOLD consecutive unedited approvals", () => {
    const interactions = Array.from({ length: AUTONOMY_THRESHOLD }, () => interaction("how_to", "approved_unedited"));
    const state = computeAutonomyState(interactions, EMAIL_CATEGORIES);
    expect(state.how_to.eligible).toBe(true);
    expect(state.how_to.consecutiveUnedited).toBe(AUTONOMY_THRESHOLD);
  });

  it("is not yet eligible one short of the threshold", () => {
    const interactions = Array.from({ length: AUTONOMY_THRESHOLD - 1 }, () =>
      interaction("how_to", "approved_unedited")
    );
    const state = computeAutonomyState(interactions, EMAIL_CATEGORIES);
    expect(state.how_to.eligible).toBe(false);
  });

  it("resets the streak the moment a draft is edited", () => {
    const interactions = [
      ...Array.from({ length: AUTONOMY_THRESHOLD }, () => interaction("how_to", "approved_unedited")),
      interaction("how_to", "approved_edited"),
    ];
    const state = computeAutonomyState(interactions, EMAIL_CATEGORIES);
    expect(state.how_to.consecutiveUnedited).toBe(0);
    expect(state.how_to.eligible).toBe(false);
  });

  it("resets the streak on a rejection, not just an edit", () => {
    const interactions = [
      ...Array.from({ length: AUTONOMY_THRESHOLD }, () => interaction("troubleshooting", "approved_unedited")),
      interaction("troubleshooting", "rejected"),
    ];
    const state = computeAutonomyState(interactions, EMAIL_CATEGORIES);
    expect(state.troubleshooting.consecutiveUnedited).toBe(0);
  });

  it("never marks refund_cancellation or complaint as eligible, regardless of streak length", () => {
    const interactions = [
      ...Array.from({ length: AUTONOMY_THRESHOLD + 10 }, () => interaction("refund_cancellation", "approved_unedited")),
      ...Array.from({ length: AUTONOMY_THRESHOLD + 10 }, () => interaction("complaint", "approved_unedited")),
    ];
    const state = computeAutonomyState(interactions, EMAIL_CATEGORIES);
    expect(state.refund_cancellation.eligible).toBe(false);
    expect(state.refund_cancellation.permanentlyExcluded).toBe(true);
    expect(state.complaint.eligible).toBe(false);
    expect(state.complaint.permanentlyExcluded).toBe(true);
  });

  it("tracks categories independently", () => {
    const interactions = [
      ...Array.from({ length: AUTONOMY_THRESHOLD }, () => interaction("how_to", "approved_unedited")),
      ...Array.from({ length: 3 }, () => interaction("quote_request", "approved_unedited")),
    ];
    const state = computeAutonomyState(interactions, EMAIL_CATEGORIES);
    expect(state.how_to.eligible).toBe(true);
    expect(state.quote_request.eligible).toBe(false);
    expect(state.quote_request.consecutiveUnedited).toBe(3);
  });
});
