import { describe, expect, it, beforeEach } from "vitest";
import { classifyEmail } from "../src/email/classify.js";
import type { InboundEmail } from "../src/email/types.js";

function email(subject: string, body: string): InboundEmail {
  return { id: "t1", from: "a@b.com", subject, body, receivedAt: new Date().toISOString() };
}

describe("classifyEmail (mock backend)", () => {
  beforeEach(() => {
    delete process.env["ANTHROPIC_API_KEY"];
  });

  it("classifies a refund request with high risk", async () => {
    const result = await classifyEmail(email("Refund please", "Please cancel my plan and refund me."));
    expect(result.category).toBe("refund_cancellation");
    expect(result.riskLevel).toBe("high");
  });

  it("classifies a how-to question as low risk", async () => {
    const result = await classifyEmail(email("Question", "How do I change my logo image?"));
    expect(result.category).toBe("how_to");
    expect(result.riskLevel).toBe("low");
  });

  it("escalates risk to high when legal language appears, even in a normally lower-risk category", async () => {
    const result = await classifyEmail(
      email("Broken feature", "This feature is broken and I'm going to sue if it's not fixed.")
    );
    expect(result.riskLevel).toBe("high");
  });

  it("classifies a complaint", async () => {
    const result = await classifyEmail(email("Angry", "This is unacceptable and terrible service."));
    expect(result.category).toBe("complaint");
  });

  it("falls back to how_to with low confidence when nothing matches", async () => {
    const result = await classifyEmail(email("hey", "just saying hi"));
    expect(result.category).toBe("how_to");
    expect(result.confidence).toBeLessThan(0.5);
  });
});
