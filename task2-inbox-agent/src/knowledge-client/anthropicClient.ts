import Anthropic from "@anthropic-ai/sdk";

export const MODEL_FAST = process.env["MODEL_FAST"] ?? "claude-haiku-4-5";
export const MODEL_STRONG = process.env["MODEL_STRONG"] ?? "claude-sonnet-4-5";

let cached: Anthropic | null = null;

/** Single shared client. Throws if called without a key -- callers that may
 * run offline must check `process.env.ANTHROPIC_API_KEY` first (see
 * classify.ts and draft.ts for the pattern: try Claude, catch, fall back to
 * the mock backend). */
export function getAnthropicClient(): Anthropic {
  if (!cached) {
    cached = new Anthropic({ apiKey: process.env["ANTHROPIC_API_KEY"] });
  }
  return cached;
}
