/**
 * Typed client for Task 1's Knowledge Brain API. This is the ONLY way this
 * codebase is allowed to touch Task 1 -- never a direct SQLite read, never
 * an import from the Python package. That boundary is what the capstone
 * brief calls "a stable contract, not access to the Knowledge Brain's
 * internal functions," and it's what lets Task 1 change its retrieval
 * internals freely without ever breaking this client.
 *
 * The shapes below are kept in lockstep with task1-knowledge-brain/app/models.py
 * by hand (both are small enough that generating an OpenAPI client would be
 * more ceremony than value at this size -- see DESIGN.md).
 */
import type { KnowledgeEvidence } from "../email/types.js";

export interface KnowledgeClientConfig {
  baseUrl: string;
  timeoutMs?: number;
  maxRetries?: number;
}

export class KnowledgeBrainUnavailableError extends Error {}

export class KnowledgeBrainClient {
  private readonly baseUrl: string;
  private readonly timeoutMs: number;
  private readonly maxRetries: number;

  constructor(config: KnowledgeClientConfig) {
    this.baseUrl = config.baseUrl.replace(/\/$/, "");
    this.timeoutMs = config.timeoutMs ?? 10_000;
    this.maxRetries = config.maxRetries ?? 2;
  }

  async query(question: string, topK = 5): Promise<KnowledgeEvidence> {
    const body = await this.requestWithRetry("/query", { question, top_k: topK });
    return {
      answer: body["answer"] as string,
      sources: ((body["sources"] as Record<string, unknown>[]) ?? []).map((s) => ({
        articleId: s["article_id"] as string,
        title: s["title"] as string,
        url: s["url"] as string,
        relevance: s["relevance"] as number,
      })),
      confidence: body["confidence"] as number,
      needsHuman: body["needs_human"] as boolean,
      ...(body["escalation_id"] ? { escalationId: body["escalation_id"] as string } : {}),
    };
  }

  async health(): Promise<{ status: string; articlesIndexed: number }> {
    const resp = await fetch(`${this.baseUrl}/health`, { signal: AbortSignal.timeout(this.timeoutMs) });
    if (!resp.ok) throw new KnowledgeBrainUnavailableError(`health check failed: HTTP ${resp.status}`);
    const body = (await resp.json()) as Record<string, unknown>;
    return { status: body["status"] as string, articlesIndexed: body["articles_indexed"] as number };
  }

  private async requestWithRetry(path: string, payload: unknown): Promise<Record<string, unknown>> {
    let lastError: unknown;
    for (let attempt = 1; attempt <= this.maxRetries + 1; attempt++) {
      try {
        const resp = await fetch(`${this.baseUrl}${path}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
          signal: AbortSignal.timeout(this.timeoutMs),
        });
        if (!resp.ok) {
          throw new KnowledgeBrainUnavailableError(`${path} failed: HTTP ${resp.status}`);
        }
        return (await resp.json()) as Record<string, unknown>;
      } catch (err) {
        lastError = err;
        if (attempt <= this.maxRetries) {
          await new Promise((r) => setTimeout(r, 300 * attempt));
        }
      }
    }
    throw new KnowledgeBrainUnavailableError(
      `Knowledge Brain unreachable after ${this.maxRetries + 1} attempts: ${String(lastError)}`
    );
  }
}

/** The "clear failure state" the brief asks for: when the Knowledge Brain is
 * down, never fabricate a reply -- return evidence that plainly says so,
 * which draft.ts and the review UI surface as "Knowledge service
 * unavailable" rather than an empty or misleading answer. */
export function unavailableEvidence(reason: string): KnowledgeEvidence {
  return {
    answer: `Knowledge service unavailable: ${reason}`,
    sources: [],
    confidence: 0,
    needsHuman: true,
  };
}
