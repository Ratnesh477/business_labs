import { describe, expect, it, vi, afterEach } from "vitest";
import { KnowledgeBrainClient, KnowledgeBrainUnavailableError } from "../src/knowledge-client/client.js";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

describe("KnowledgeBrainClient", () => {
  it("maps a successful /query response into typed KnowledgeEvidence", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          answer: "Use Payment History then Refund Payment.",
          status: "answered",
          sources: [{ article_id: "a1", title: "How Refunds Work", url: "http://x", relevance: 0.9 }],
          confidence: 0.9,
          needs_human: false,
        }),
        { status: 200 }
      )
    ) as unknown as typeof fetch;

    const client = new KnowledgeBrainClient({ baseUrl: "http://localhost:8000" });
    const evidence = await client.query("How do I refund a payment?");
    expect(evidence.answer).toContain("Refund Payment");
    expect(evidence.sources[0]?.articleId).toBe("a1");
    expect(evidence.needsHuman).toBe(false);
  });

  it("retries on failure and eventually throws KnowledgeBrainUnavailableError", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue(new Response("", { status: 503 })) as unknown as typeof fetch;
    const client = new KnowledgeBrainClient({ baseUrl: "http://localhost:8000", maxRetries: 1 });
    await expect(client.query("anything")).rejects.toBeInstanceOf(KnowledgeBrainUnavailableError);
    expect(globalThis.fetch).toHaveBeenCalledTimes(2); // 1 initial + 1 retry
  });
});
