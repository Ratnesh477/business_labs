import { z } from "zod";

/**
 * The structured-output contract every draft must satisfy (capstone Step
 * 2.5). Validated with zod on every generation -- Claude output goes
 * through `DraftSchema.parse()` just like the mock backend's output does,
 * so "the model returned malformed JSON" is caught here, not three layers
 * up in a UI crash.
 */
export const DraftSchema = z.object({
  summary: z.string().min(1).max(400),
  suggestedReply: z.string().min(1),
  needsHumanApproval: z.boolean(),
  suggestedNextAction: z.string().optional(),
});

export type DraftPayload = z.infer<typeof DraftSchema>;

/** Prompts are versioned (brief: "prompts are versioned"). Bump this any
 * time DRAFT_SYSTEM_PROMPT's wording changes, and every DraftRecord stores
 * the version that produced it -- feedback/learning.ts uses this to run a
 * before/after comparison when a prompt is revised. */
export const PROMPT_VERSION = "draft-system-v1";
