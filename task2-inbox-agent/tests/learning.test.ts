import { describe, expect, it } from "vitest";
import { detectEditPatterns, suggestPromptChanges } from "../src/feedback/learning.js";
import type { InteractionRecord } from "../src/feedback/store.js";

function record(category: string, generated: string, final: string, action: InteractionRecord["reviewAction"] = "approved_edited"): InteractionRecord {
  return {
    emailId: "e", draftId: "d", originalEmail: { subject: "s", body: "b" },
    predictedCategory: category, retrievedSourceIds: [], generatedDraft: generated, finalText: final,
    reviewAction: action, modelUsed: "mock", promptVersion: "v1",
    approvalOutcome: action === "rejected" ? "rejected" : "approved", loggedAt: new Date().toISOString(),
  };
}

describe("detectEditPatterns", () => {
  it("detects that reviewers consistently shorten a category's drafts", () => {
    const longDraft = "Hello, " + "this is a long explanation. ".repeat(10);
    const shortFinal = "Hello, here is the answer.";
    // Mostly sent unedited (keeps the edit rate low, below the high-edit-rate
    // signal's own threshold) but the few edits that do happen consistently
    // shorten the draft a lot -- this isolates the "shorten" signal from the
    // separate "high edit rate" signal, which the next test covers.
    const interactions = [
      ...Array.from({ length: 7 }, () => record("how_to", longDraft, longDraft, "approved_unedited")),
      ...Array.from({ length: 3 }, () => record("how_to", longDraft, shortFinal, "approved_edited")),
    ];
    const patterns = detectEditPatterns(interactions);
    const howTo = patterns.find((p) => p.category === "how_to");
    expect(howTo?.signal).toBe("reviewers_shorten");

    const suggestions = suggestPromptChanges(patterns);
    expect(suggestions.some((s) => s.category === "how_to" && s.suggestion.includes("2-3 sentences"))).toBe(true);
  });

  it("flags a high edit/reject rate as its own signal, separate from length", () => {
    const interactions = Array.from({ length: 6 }, (_, i) =>
      record("complaint", "draft", i % 2 === 0 ? "draft" : "rejected", i % 2 === 0 ? "approved_unedited" : "rejected")
    );
    const patterns = detectEditPatterns(interactions);
    const complaint = patterns.find((p) => p.category === "complaint");
    expect(complaint?.signal).toBe("high_edit_rate");
  });

  it("does not report a pattern below the minimum sample size", () => {
    const interactions = Array.from({ length: 3 }, () => record("follow_up", "x", "y"));
    const patterns = detectEditPatterns(interactions);
    expect(patterns.find((p) => p.category === "follow_up")).toBeUndefined();
  });

  it("reports 'none' when drafts are mostly sent unedited and roughly the same length", () => {
    const interactions = Array.from({ length: 6 }, () => record("how_to", "same text", "same text", "approved_unedited"));
    const patterns = detectEditPatterns(interactions);
    expect(patterns.find((p) => p.category === "how_to")?.signal).toBe("none");
  });
});
