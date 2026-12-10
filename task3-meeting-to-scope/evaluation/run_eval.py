"""Task 3 evaluation harness.

Focused on the piece of this pipeline the brief calls out explicitly --
"Your agents must check this by calling the Knowledge Brain from Task 1" --
so this measures the Feasibility Agent's real accuracy against a *live*
Task 1 server, using 22 hand-labeled cases (16 drawn directly from this
repo's 3 real transcripts, 6 synthetic ones added to round out coverage
of every seeded Task 1 article and a clearly out-of-platform case). Ground
truth was set by reading Task 1's actual seeded articles (see each case's
"why" field in eval_cases.json), not guessed.

Requires Task 1's server running (default http://localhost:8000) --
if it's unreachable, this exits with a clear message rather than silently
reporting every case as "unclear" and calling that a result.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.feasibility import assess_requirement  # noqa: E402
from app.knowledge_client import KnowledgeBrainClient  # noqa: E402
from app.models import Requirement  # noqa: E402


def main() -> None:
    cases_path = Path(__file__).parent / "eval_cases.json"
    cases = json.loads(cases_path.read_text(encoding="utf-8"))

    kb = KnowledgeBrainClient()
    if not kb.health():
        print(f"Task 1's Knowledge Brain is not reachable at {kb.base_url}.", file=sys.stderr)
        print("Start it first (see task1-knowledge-brain/run.sh), then re-run this eval.", file=sys.stderr)
        sys.exit(1)

    results = []
    correct = 0
    latencies = []
    confusion: dict[str, dict[str, int]] = {}

    for case in cases:
        req = Requirement(req_id=case["id"], title=case["title"], client_statement=case["text"], detail=case["text"])
        t0 = time.monotonic()
        result = assess_requirement(req, kb)
        latency_ms = (time.monotonic() - t0) * 1000
        latencies.append(latency_ms)

        predicted = result.status.value
        expected = case["expected"]
        is_correct = predicted == expected
        correct += int(is_correct)

        confusion.setdefault(expected, {})
        confusion[expected][predicted] = confusion[expected].get(predicted, 0) + 1

        results.append(
            {
                "id": case["id"],
                "source": case["source"],
                "title": case["title"],
                "expected": expected,
                "predicted": predicted,
                "correct": is_correct,
                "kb_confidence": result.kb_confidence,
                "latency_ms": round(latency_ms, 1),
            }
        )

    accuracy = correct / len(cases)
    mean_latency = sum(latencies) / len(latencies)

    output = {
        "generated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "n_cases": len(cases),
        "accuracy": round(accuracy, 3),
        "mean_latency_ms": round(mean_latency, 1),
        "confusion_matrix": confusion,
        "per_case": results,
        "note": (
            "Measured against mock/no-API-key Feasibility Agent (deterministic question cleanup via "
            "_clean_question, no Claude reformulation) and a live Task 1 server. Set ANTHROPIC_API_KEY "
            "to also exercise _claude_reformulate_question's real question-reformulation path -- see "
            "DESIGN.md for the measured gap this closes on loose/vague client phrasing."
        ),
    }

    out_path = Path(__file__).parent / "eval_results.json"
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")

    print(f"Evaluated {len(cases)} feasibility cases against live Task 1 server.")
    print(f"Accuracy: {accuracy * 100:.1f}%")
    print(f"Mean latency: {mean_latency:.1f} ms")
    print("\nConfusion matrix (rows = expected, cols = predicted):")
    all_labels = sorted({*confusion.keys(), *(k for v in confusion.values() for k in v)})
    for exp in all_labels:
        row = confusion.get(exp, {})
        print(f"  {exp:20s} " + " ".join(f"{label}={row.get(label, 0)}" for label in all_labels))
    print("\nMisclassified cases:")
    for r in results:
        if not r["correct"]:
            print(f"  [{r['id']}] expected={r['expected']} predicted={r['predicted']} -- {r['title']}")
    print(f"\nFull results written to {out_path}")


if __name__ == "__main__":
    main()
