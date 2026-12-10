"""
Runs evaluation/eval_cases.json against the live seeded index and reports:
  - retrieval accuracy@1 (did the top chunk come from the expected article?)
  - abstention precision/recall (did we escalate exactly the out-of-scope
    questions, and answer exactly the in-scope ones?)
  - latency per query, per retrieval mode
  - a semantic vs keyword vs hybrid comparison (capstone Step 1.7)

This produces real, measured numbers from code that actually runs in this
repo -- no numbers in EVALS.md are invented. Generation quality (does the
Claude-written *prose* answer correctly, not just "did we retrieve the right
chunk") needs a live ANTHROPIC_API_KEY and is reported separately in
EVALS.md as "requires a key to measure here" -- see that file's note.

Usage: PYTHONPATH=. python3 evaluation/run_eval.py
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from app.db import init_db
from config import settings
from ingestion.seed_loader import run as load_seed
from retrieval.embeddings import get_embedder
from retrieval.hybrid_search import retrieve
from retrieval.vector_store import get_index

CASES_PATH = Path(__file__).parent / "eval_cases.json"


def run_mode(cases: list[dict], index, embedder, mode: str) -> dict:
    correct_top1 = 0
    answerable_cases = [c for c in cases if c["expect_status"] == "answered"]
    oos_cases = [c for c in cases if c["expect_status"] == "escalated"]

    tp = fp = tn = fn = 0  # abstention confusion matrix (positive = "escalated")
    latencies = []
    per_case = []

    for case in cases:
        start = time.perf_counter()
        result = retrieve(case["question"], index, embedder, top_k=5, mode=mode)
        latencies.append(time.perf_counter() - start)

        top_score = result.chunks[0].score if result.chunks else 0.0
        would_escalate = (
            not result.chunks or top_score < settings.retrieval_min_score or not result.grounded
        )
        predicted_status = "escalated" if would_escalate else "answered"

        if case["expect_status"] == "escalated":
            if predicted_status == "escalated":
                tp += 1
            else:
                fn += 1
        else:
            if predicted_status == "answered":
                tn += 1
            else:
                fp += 1

        top1_correct = None
        if case["expect_status"] == "answered" and result.chunks:
            top1_correct = result.chunks[0].article_id == case["expect_article_id"]
            correct_top1 += int(top1_correct)

        per_case.append({
            "id": case["id"], "question": case["question"], "mode": mode,
            "expected": case["expect_status"], "predicted": predicted_status,
            "top1_correct": top1_correct, "top_score": round(top_score, 3),
        })

    n_answerable = len(answerable_cases) or 1
    n_oos = len(oos_cases) or 1
    return {
        "mode": mode,
        "retrieval_top1_accuracy": round(correct_top1 / n_answerable, 3),
        "abstention_recall_on_oos": round(tp / n_oos, 3),       # of truly OOS, how many we caught
        "false_escalation_rate_on_answerable": round(fp / n_answerable, 3),  # answerable we wrongly escalated
        "mean_latency_ms": round(1000 * sum(latencies) / len(latencies), 2),
        "n_cases": len(cases),
        "per_case": per_case,
    }


def main() -> None:
    init_db()
    load_seed()  # idempotent: ensures the seeded corpus + fitted embedder exist

    index = get_index(refresh=True)
    embedder = get_embedder()
    embedder.load(settings.embedder_path)

    cases = json.loads(CASES_PATH.read_text())
    report = {mode: run_mode(cases, index, embedder, mode) for mode in ("semantic", "keyword", "hybrid")}

    out_path = Path(__file__).parent / "eval_results.json"
    out_path.write_text(json.dumps(report, indent=2))

    print(f"{'mode':<10} {'top1_acc':<10} {'oos_recall':<12} {'false_esc_rate':<16} {'latency_ms':<10}")
    for mode, r in report.items():
        print(f"{mode:<10} {r['retrieval_top1_accuracy']:<10} {r['abstention_recall_on_oos']:<12} "
              f"{r['false_escalation_rate_on_answerable']:<16} {r['mean_latency_ms']:<10}")
    print(f"\nFull per-case results written to {out_path}")


if __name__ == "__main__":
    main()
