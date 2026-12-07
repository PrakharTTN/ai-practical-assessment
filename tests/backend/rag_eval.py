"""Retrieval evaluation harness for the independent dataset in ``eval/rag_eval_dataset.json``.

Metrics are computed for ``answerable`` cases only (is an acceptable source retrieved, and how
high?). For every other category retrieval cannot decide the outcome (abstention, tool use and
refusal are generation-time decisions), so those are only reported.

Run the full report against your local index (build it first with the ingest command):

    PYTHONPATH=src/backend:. src/backend/.venv/bin/python -m tests.backend.rag_eval
"""

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from app.services.rag.retriever import retrieve

DATASET_PATH = Path(__file__).parent / "eval" / "rag_eval_dataset.json"
CATEGORIES = (
    "answerable",
    "unanswerable_related",
    "unanswerable_offtopic",
    "live_data",
    "injection",
)


@dataclass(frozen=True)
class EvalCase:
    id: str
    category: str
    question: str
    expected_sources: tuple[str, ...]


@dataclass(frozen=True)
class CaseResult:
    case: EvalCase
    ranked_sources: tuple[str, ...]  # retrieved chunks' sources, best first (may repeat)
    top_score: float | None  # dense similarity of the best retrieved chunk
    reciprocal_rank: float  # 1/rank of the first acceptable source; 0.0 if none retrieved

    @property
    def grounded(self) -> bool:
        return bool(self.ranked_sources)

    @property
    def hit_at_1(self) -> bool:
        return self.reciprocal_rank == 1.0

    @property
    def hit(self) -> bool:
        return self.reciprocal_rank > 0.0


def load_dataset(path: Path = DATASET_PATH) -> list[EvalCase]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [
        EvalCase(
            id=c["id"],
            category=c["category"],
            question=c["question"],
            expected_sources=tuple(c["expected_sources"]),
        )
        for c in raw["cases"]
    ]


def run(cases: list[EvalCase], *, hybrid: bool) -> list[CaseResult]:
    results = []
    for case in cases:
        evidence = retrieve(case.question, hybrid=hybrid).chunks
        sources = tuple(c.source for c in evidence)
        rr = 0.0
        for rank, source in enumerate(sources, start=1):
            if source in case.expected_sources:
                rr = 1.0 / rank
                break
        results.append(
            CaseResult(
                case=case,
                ranked_sources=sources,
                top_score=evidence[0].score if evidence else None,
                reciprocal_rank=rr,
            )
        )
    return results


def summarize(results: list[CaseResult]) -> dict:
    answerable = [r for r in results if r.case.category == "answerable"]
    summary: dict = {
        "answerable": {
            "n": len(answerable),
            "hit_at_1": mean(r.hit_at_1 for r in answerable) if answerable else 0.0,
            "hit_at_k": mean(r.hit for r in answerable) if answerable else 0.0,
            "mrr": mean(r.reciprocal_rank for r in answerable) if answerable else 0.0,
        },
        "other": {},
    }
    by_category: dict[str, list[CaseResult]] = defaultdict(list)
    for r in results:
        if r.case.category != "answerable":
            by_category[r.case.category].append(r)
    for category, rows in by_category.items():
        scores = [r.top_score for r in rows if r.top_score is not None]
        summary["other"][category] = {
            "n": len(rows),
            "grounded_rate": mean(r.grounded for r in rows),
            "mean_top_score": mean(scores) if scores else None,
        }
    return summary


def format_report(dense: list[CaseResult], hybrid: list[CaseResult]) -> str:
    lines = []
    for label, results in (("dense-only", dense), ("hybrid", hybrid)):
        s = summarize(results)["answerable"]
        lines.append(
            f"{label:10} answerable n={s['n']}  hit@1={s['hit_at_1']:.2f}  "
            f"hit@k={s['hit_at_k']:.2f}  MRR={s['mrr']:.2f}"
        )
    lines.append("")
    lines.append("Misses and rank changes (answerable):")
    for d, h in zip(dense, hybrid):
        if d.case.category != "answerable":
            continue
        if not d.hit_at_1 or not h.hit_at_1:
            lines.append(
                f"  {d.case.id} {d.case.question}\n"
                f"      expected {list(d.case.expected_sources)}\n"
                f"      dense : rr={d.reciprocal_rank:.2f} {list(d.ranked_sources)}\n"
                f"      hybrid: rr={h.reciprocal_rank:.2f} {list(h.ranked_sources)}"
            )
    lines.append("")
    lines.append("Non-answerable categories (retrieval cannot decide these; informational):")
    for category, stats in summarize(hybrid)["other"].items():
        mean_top = "n/a" if stats["mean_top_score"] is None else f"{stats['mean_top_score']:.3f}"
        lines.append(
            f"  {category:22} n={stats['n']}  "
            f"returned evidence for {stats['grounded_rate']:.0%}  mean top score {mean_top}"
        )
    return "\n".join(lines)


def main() -> None:
    cases = load_dataset()
    print(format_report(run(cases, hybrid=False), run(cases, hybrid=True)))


if __name__ == "__main__":
    main()
