/**
 * Turns the interaction log into an actionable, human-reviewable suggestion
 * -- "if reviewers consistently shorten a certain type of reply, you can
 * revise a versioned drafting instruction" (brief Step 2.7).
 *
 * Deliberately NOT automatic retraining or silent prompt mutation: this
 * module only *proposes* a change (`SuggestedPromptChange`) and the actual
 * swap to a new PROMPT_VERSION in drafting/schema.ts is a human decision,
 * tested against the fixed regression set in evaluation/ before it ships
 * (brief: "Test the revised version against a fixed regression dataset
 * before deploying it. Preserve the ability to roll back" -- rolling back
 * here is just pointing PROMPT_VERSION at the previous string, since every
 * interaction already recorded which version produced it).
 */
import type { EmailCategory } from "../email/types.js";
import type { InteractionRecord } from "./store.js";
import { isUnedited } from "../autonomy/tracker.js";

export interface CategoryEditPattern {
  category: EmailCategory;
  sampleSize: number;
  editRate: number; // fraction of drafts that were edited or rejected
  meanLengthDeltaChars: number; // final - generated, averaged; negative = reviewers shorten
  signal: "none" | "reviewers_shorten" | "reviewers_lengthen" | "high_edit_rate";
}

const MIN_SAMPLE_SIZE = 5;
const LENGTH_DELTA_THRESHOLD = 40; // chars; below this we don't treat it as a real pattern
const HIGH_EDIT_RATE_THRESHOLD = 0.4;

export function detectEditPatterns(interactions: InteractionRecord[]): CategoryEditPattern[] {
  const byCategory = new Map<string, InteractionRecord[]>();
  for (const i of interactions) {
    const list = byCategory.get(i.predictedCategory) ?? [];
    list.push(i);
    byCategory.set(i.predictedCategory, list);
  }

  const patterns: CategoryEditPattern[] = [];
  for (const [category, records] of byCategory) {
    if (records.length < MIN_SAMPLE_SIZE) continue;

    const edited = records.filter((r) => !isUnedited(r.generatedDraft, r.finalText) || r.reviewAction === "rejected");
    const editRate = edited.length / records.length;

    const deltas = records.map((r) => r.finalText.length - r.generatedDraft.length);
    const meanDelta = deltas.reduce((a, b) => a + b, 0) / deltas.length;

    let signal: CategoryEditPattern["signal"] = "none";
    if (editRate >= HIGH_EDIT_RATE_THRESHOLD) {
      signal = "high_edit_rate";
    } else if (meanDelta <= -LENGTH_DELTA_THRESHOLD) {
      signal = "reviewers_shorten";
    } else if (meanDelta >= LENGTH_DELTA_THRESHOLD) {
      signal = "reviewers_lengthen";
    }

    patterns.push({
      category: category as EmailCategory,
      sampleSize: records.length,
      editRate: Math.round(editRate * 1000) / 1000,
      meanLengthDeltaChars: Math.round(meanDelta),
      signal,
    });
  }
  return patterns;
}

export interface SuggestedPromptChange {
  category: EmailCategory;
  reason: string;
  suggestion: string;
}

export function suggestPromptChanges(patterns: CategoryEditPattern[]): SuggestedPromptChange[] {
  const suggestions: SuggestedPromptChange[] = [];
  for (const p of patterns) {
    if (p.signal === "reviewers_shorten") {
      suggestions.push({
        category: p.category,
        reason: `${p.sampleSize} drafts in '${p.category}' were shortened by reviewers by an average of ${Math.abs(p.meanLengthDeltaChars)} characters.`,
        suggestion: `Add to the drafting instructions for '${p.category}': "Keep replies to 2-3 sentences unless the customer asked a multi-part question."`,
      });
    } else if (p.signal === "reviewers_lengthen") {
      suggestions.push({
        category: p.category,
        reason: `${p.sampleSize} drafts in '${p.category}' were extended by reviewers by an average of ${p.meanLengthDeltaChars} characters.`,
        suggestion: `Add to the drafting instructions for '${p.category}': "Include one sentence of empathetic context before the resolution steps."`,
      });
    } else if (p.signal === "high_edit_rate") {
      suggestions.push({
        category: p.category,
        reason: `${Math.round(p.editRate * 100)}% of '${p.category}' drafts needed edits or were rejected (n=${p.sampleSize}) -- above the drafting quality floor.`,
        suggestion: `'${p.category}' is not a safe candidate for the autonomy rule yet; review its Knowledge Brain evidence quality and classification accuracy before revisiting prompt wording.`,
      });
    }
  }
  return suggestions;
}
