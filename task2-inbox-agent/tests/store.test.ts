import { describe, expect, it, afterEach } from "vitest";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { appendInteraction, readAllInteractions, buildInteractionRecord } from "../src/feedback/store.js";
import type { DraftRecord, InboundEmail } from "../src/email/types.js";

let tmpDir: string;

afterEach(async () => {
  if (tmpDir) await rm(tmpDir, { recursive: true, force: true });
});

describe("interaction store", () => {
  it("round-trips records written with appendInteraction through readAllInteractions", async () => {
    tmpDir = await mkdtemp(path.join(tmpdir(), "inbox-agent-"));
    const logPath = path.join(tmpDir, "log.jsonl");

    const email: InboundEmail = { id: "e1", from: "a@b.com", subject: "s", body: "b", receivedAt: "now" };
    const draft: DraftRecord = {
      id: "d1", emailId: "e1", category: "how_to", riskLevel: "low", summary: "sum",
      suggestedReply: "reply text", evidence: null, needsHumanApproval: false,
      modelUsed: "mock", promptVersion: "v1", generatedAt: "now",
    };

    await appendInteraction(buildInteractionRecord(email, draft, "approved_unedited", "reply text"), logPath);
    await appendInteraction(buildInteractionRecord(email, draft, "approved_edited", "edited reply"), logPath);

    const records = await readAllInteractions(logPath);
    expect(records).toHaveLength(2);
    expect(records[0]?.reviewAction).toBe("approved_unedited");
    expect(records[1]?.finalText).toBe("edited reply");
  });

  it("returns an empty array for a log file that does not exist yet", async () => {
    const records = await readAllInteractions("/tmp/definitely-does-not-exist-12345.jsonl");
    expect(records).toEqual([]);
  });
});
