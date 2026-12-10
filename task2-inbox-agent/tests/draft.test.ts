import { describe, expect, it, beforeEach } from "vitest";
import { generateDraft, containsUnsupportedPromise } from "../src/drafting/draft.js";
import type { ClassificationResult, InboundEmail, KnowledgeEvidence } from "../src/email/types.js";

const email: InboundEmail = {
  id: "e1",
  from: "member@example.com",
  subject: "How do refunds work?",
  body: "Can I get a refund on my last payment?",
  receivedAt: new Date().toISOString(),
};

describe("generateDraft (mock backend)", () => {
  beforeEach(() => {
    delete process.env["ANTHROPIC_API_KEY"];
  });

  it("grounds the reply in evidence when evidence is present", async () => {
    const classification: ClassificationResult = {
      category: "refund_cancellation",
      riskLevel: "high",
      confidence: 0.8,
      rationale: "test",
    };
    const evidence: KnowledgeEvidence = {
      answer: "Go to Payment History, then Refund Payment.",
      sources: [{ articleId: "5000674165", title: "How Refunds Work", url: "http://x", relevance: 0.9 }],
      confidence: 0.9,
      needsHuman: false,
    };
    const draft = await generateDraft(email, classification, evidence);
    expect(draft.suggestedReply).toContain("Refund Payment");
    // high risk always forces human approval, regardless of what the backend returned
    expect(draft.needsHumanApproval).toBe(true);
  });

  it("asks for human help instead of fabricating an answer when evidence is missing", async () => {
    const classification: ClassificationResult = {
      category: "how_to",
      riskLevel: "low",
      confidence: 0.5,
      rationale: "test",
    };
    const evidence: KnowledgeEvidence = { answer: "", sources: [], confidence: 0, needsHuman: true };
    const draft = await generateDraft(email, classification, evidence);
    expect(draft.needsHumanApproval).toBe(true);
    expect(draft.suggestedReply.toLowerCase()).toContain("specialist");
  });

  it("low-risk, grounded, non-escalated evidence does not force human approval", async () => {
    const classification: ClassificationResult = {
      category: "how_to",
      riskLevel: "low",
      confidence: 0.9,
      rationale: "test",
    };
    const evidence: KnowledgeEvidence = {
      answer: "You can change your logo under Settings.",
      sources: [{ articleId: "x", title: "t", url: "http://x", relevance: 0.9 }],
      confidence: 0.9,
      needsHuman: false,
    };
    const draft = await generateDraft(email, classification, evidence);
    expect(draft.needsHumanApproval).toBe(false);
  });
});

describe("containsUnsupportedPromise", () => {
  it("flags a specific dollar-amount refund promise", () => {
    expect(containsUnsupportedPromise("Sure, I will refund you $50 today.")).toBe(true);
  });

  it("does not flag a grounded, sourced statement", () => {
    expect(containsUnsupportedPromise("Refunds are available within 180 days per our policy [source].")).toBe(false);
  });
});
