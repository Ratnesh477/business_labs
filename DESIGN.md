# DESIGN.md

## 1. The problem

A small software company's support, sales-ops, and consulting work all have the same
shape: a human has to read something long and loosely worded (a help article request,
a customer email, a client meeting) and turn it into something precise (an answer with
citations, a reply, a scope of work) -- consistently, honestly, and fast enough that the
business doesn't lose money on work it never quoted or time it never had to spend.
Three tasks, one underlying pattern: **ground every output in a real source of truth,
say "I don't know" instead of guessing, and keep a human in the loop wherever the cost
of being wrong is real** (a wrong refund promise, a scope that silently grows, a client
proposal nobody reviewed).

## 2. Architecture overview

```
                    ┌─────────────────────────────┐
                    │   Task 1: Knowledge Brain   │
                    │  (Python, FastAPI, SQLite)  │
                    │                             │
   Help center ───► │ crawler → parser → chunker  │
   (sitemap.xml)     │  → embedder → hybrid search │
                    │  → grounded generation      │◄────────┐
                    │  → abstention/escalation     │         │
                    └──────────────┬──────────────┘         │
                                   │ HTTP API                │ HTTP API
                        (/query, /escalations, ...)          │ (/query)
                                   │                         │
              ┌────────────────────┴───────┐   ┌─────────────┴──────────────┐
              │   Task 2: Inbox Agent      │   │  Task 3: Meeting to Scope  │
              │   (TypeScript, Node)        │   │  of Work (Python)          │
              │                             │   │                            │
   Email ───► │ classify → query Task 1 →   │   │ Transcript Analyst →       │
              │ draft → human review →      │   │ Feasibility Agent (→Task1) │
              │ learn → (maybe) autonomy    │   │ → Scope → Estimate →       │
              └─────────────────────────────┘   │ Proposal → (diff) →        │
                                                 │ human approval gate        │
                                                 └────────────────────────────┘
```

Every arrow crossing a task boundary is an HTTP call to Task 1's documented API, never
an import. Every box inside Task 2/3 that calls Claude has a deterministic mock sibling
so the whole system runs with zero API key.

## 3. Task 1 -- Knowledge Brain

**Features chosen:** sitemap-driven polite async crawling with per-page checkpointing
and idempotent re-ingestion (a changed/removed page updates cleanly, not as a full
rebuild); hybrid (TF-IDF semantic + BM25 keyword) retrieval, chosen over a single mode
because the two fail in opposite, complementary ways (semantic misses exact tokens like
product/setting names; keyword misses paraphrase); an **abstention gate** layered on top
of raw similarity score, because a relative ranking score alone can't tell you "nothing
here is actually relevant" (see EVALS.md's two documented failure cases); human escalation
that writes back into the knowledge base once resolved, so the system actually improves
over time instead of repeating the same "I don't know."

**Features dropped / scoped down:** `sentence-transformers` embeddings (needs a
Hugging Face model download, likely blocked by this sandbox's network allowlist) in
favor of TF-IDF as the default, with the sentence-transformers path left fully
implemented and selectable via config for a real deployment with network access.

**Model choice:** Claude is used for grounded answer generation (citation-aware,
told explicitly to abstain rather than hallucinate) and for vision-based image
description, each with a deterministic mock fallback. See EVALS.md for why a
cheaper/stronger-model split wasn't force-fit here -- retrieval quality, not
generation-model choice, was the bottleneck this corpus actually exposed.

**What breaks / what we'd build next:** the abstention gate is a cheap lexical-overlap
heuristic, not a real groundedness judge -- it has two documented, measured failure
modes (EVALS.md: `KB-021`, `OOS-008`). The real fix is an LLM-based groundedness check
("given this question and this retrieved text, is the text actually sufficient to
answer it?") run as a second pass before answering, which costs one more cheap-model
call per query but would close both gaps. We'd also add a real scheduled daily crawl
(the code is there; cron wiring against a live site is the only missing piece) and
swap in sentence-transformer embeddings once network access allows it, since EVALS.md
shows semantic-mode retrieval is already competitive with hybrid on this corpus size.

## 4. Task 2 -- Inbox Agent

**Features chosen:** a fixed 7-category taxonomy with a *baseline risk floor per
category* that specific wording can only raise, never lower (a refund email is never
"low risk" just because it's polite); a hard, code-level safety net
(`containsUnsupportedPromise`) that forces human approval on a specific-dollar-amount
or bare-delivery-date promise *regardless* of which backend (mock or Claude) produced
the text, so a model's confident-sounding draft can never silently bypass review; the
20-consecutive-unedited autonomy rule computed by replaying an append-only interaction
log (so streaks are always re-derivable from history, never a mutable counter that can
drift), with `refund_cancellation` and `complaint` permanently excluded from autonomy
regardless of streak length, per the brief's own carve-out; a self-improvement loop
that *proposes* prompt changes from observed edit patterns but never auto-applies them.

**Features dropped / scoped down:** a real review UI (the human-in-the-loop step is a
function signature today, `simulateReview` is explicitly documented as demo/eval-only
and swappable for a real UI writing the same `ReviewRecord` shape); fine-grained
per-customer tone personalization (out of scope for the time budget -- company-wide
voice only).

**Model choice:** classification uses the fast/cheap model tier (a 7-way label with a
short rationale doesn't need the strongest model); drafting uses the strong tier
(grounded prose generation is where quality differences actually show up). See
EVALS.md's real, measured comparison data to the mock baseline.

**What breaks / what we'd build next:** EVALS.md's real measured numbers show the
mock (keyword-rule) classifier gets category right only 64% of the time, and in 24% of
cases assigns a risk level below what the *true* category actually warrants purely from
misclassification -- a real, measured safety gap in the free baseline, not a claimed
one. The code-level safety net (risk-independent of category + KB-unavailable +
unsupported-promise forcing) still forces human review 75% of the time on the true
high-risk categories even when miscategorized, which is the actual reason this doesn't
translate into unsafe emails going out -- but that's a second line of defense, not a
substitute for better classification. The real fix is exactly what the brief expects:
swap in the Claude classification backend (already fully implemented, just needs a key)
and measure the improvement, rather than keep hand-tuning the keyword rules.

## 5. Task 3 -- Meeting to Scope of Work

**Agent roles chosen:** Transcript Analyst (loose talk → atomic `Requirement` objects +
open questions) → Feasibility Agent (per-requirement call into Task 1's API: existing
setting vs. custom build vs. unclear) → Scope Agent (what's in/out of scope, with
deferred-item detection) → Estimation Agent (transparent hour-range rubric, not an
opaque model guess) → Proposal Agent (client-ready markdown + a real budget/timeline
sanity check against what the client actually said) → Scope-Diff (follow-up meeting vs.
baseline) → human approval gate. Every hand-off between agents is a typed pydantic
object, never free text, so a human reviewer -- or the live-review panel -- can inspect
exactly what each stage produced.

**Why these roles and not fewer/more:** a single end-to-end "transcript to proposal"
agent would hide exactly the decisions a senior consultant makes explicitly (is this
custom or configuration? does this follow-up actually change the baseline, or just
restate it?) inside one opaque prompt. Splitting them lets each stage be independently
tested, measured, and -- critically -- lets the Feasibility Agent's one real
Knowledge-Brain-grounded decision sit by itself where it can be evaluated against ground
truth (see EVALS.md), rather than buried inside a bigger generation.

**Features dropped / scoped down:** a real NLU-grade requirement extractor (the mock
path is a sentence-level rule-based extractor, not a model call by default -- see
"what breaks" below); automatic line-item renegotiation when budget/timeline doesn't
fit (the system flags the mismatch explicitly rather than silently resolving it, which
is the correct behavior for something a human should actually decide).

**Model choice:** the Transcript Analyst and Feasibility Agent's question-reformulation
step use the fast tier (structured extraction, short classification-shaped output);
nothing in Task 3 currently calls the strong tier, because nothing here is open-ended
long-form generation the way Task 2's drafting or Task 1's answer generation is --
scope/estimate/proposal text is template-assembled from structured data, not
free-generated, specifically so a human reviewer always sees exactly where each number
and sentence came from.

**What breaks / what we'd build next (this is the most honestly imperfect of the three
tasks, and worth being direct about):**

- The mock Transcript Analyst is a deterministic sentence-splitter with keyword
  "ask-signal" matching, not real NLU. It over-splits compound asks, occasionally
  extracts a filler/confirmation sentence as if it were a new requirement, and needs
  several rounds of tuning against just 3 transcripts to get even reasonably clean --
  a strong sign this specific step benefits the most of anywhere in this whole repo
  from a real model call (the Claude path is implemented; it just couldn't be
  exercised here).
- The deferral/removal/diff-matching heuristics (`agents/scope.py`,
  `scope-diff/diff.py`) are all keyword-overlap based, and every single one of them
  produced a real false positive during development before the current thresholds and
  stopword lists were settled on (documented inline in the code: "own" falsely matching
  a deferral sentence, "off the list" falsely flagging an *unsubscribe* request as scope
  removal, a shared domain-generic word like "gym" falsely matching unrelated items).
  These are now fixed for the 3 transcripts in this repo, but the underlying technique
  is fragile in general -- it would very plausibly break differently on a transcript
  this repo hasn't seen. The real fix is the same one Task 1 and Task 2 converge on:
  replace the lexical heuristic with an LLM judgment ("does this follow-up sentence
  describe dropping/changing the earlier item X, or something unrelated?") once a key
  is available.
- EVALS.md's Feasibility Agent accuracy (measured against a *live* Task 1 server) is
  40.9% on the mock backend -- genuinely low, and the reason is traceable and specific:
  the deterministic question-cleanup step (`_clean_question`) isn't enough to bridge
  loose client phrasing ("make search smarter") to help-center vocabulary
  ("Predictive Keyword Search"). The *direction* of every error is safe, though: every
  misclassification was "unclear" (defer to a human), never a confident wrong answer in
  either direction -- zero cases of calling something "existing setting" when it was
  actually custom, or vice versa. The real Claude-based reformulation path
  (`_claude_reformulate_question`) is fully implemented for exactly this reason and is
  the single highest-leverage next step for this task.
- No real review UI here either, same caveat as Task 2 -- `approval.py`'s
  `simulate_approval` is explicitly demo/eval-only.
