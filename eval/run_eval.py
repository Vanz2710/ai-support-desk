"""Evaluation suite for the /ask pipeline.

Runs every question in eval/questions.jsonl through the real pipeline (real LLM, real embeddings,
chunks from the real database) and scores:
  1. outcome match             (deterministic)
  2. category match            (deterministic)
  3. fact coverage             (deterministic: each expected_facts string appears in the answer)
  4. citation correctness      (deterministic: a citation URL contains expected_url_contains)
  5. faithfulness              (LLM-as-a-judge, 1-5, answered questions only)

Writes eval/report.md and eval/results.json. Tickets and request logs from the run are kept in
memory, so the eval never pollutes the dashboard.

    cd backend
    python ../eval/run_eval.py                    # full run
    python ../eval/run_eval.py --only how-01 --no-judge
    python ../eval/run_eval.py --check            # exit 1 if below eval/baseline.json (CI)
    python ../eval/run_eval.py --update-baseline  # after a deliberate improvement
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL_DIR.parent / "backend"))

# Metrics CI guards (CLAUDE.md: "CI fails if outcome accuracy or citation correctness drops below baseline").
GUARDED_METRICS = ("outcome_accuracy", "citation_correctness")


# ---------------- Scoring (pure functions, unit-tested) ----------------

@dataclass
class Case:
    id: str
    question: str
    expected_outcome: str
    expected_category: str
    expected_facts: list[str] = field(default_factory=list)
    expected_url_contains: str = ""
    notes: str = ""


@dataclass
class CaseResult:
    id: str
    question: str
    expected_outcome: str
    outcome: str
    expected_category: str
    category: str
    outcome_ok: bool
    category_ok: bool
    facts_ok: bool | None          # None = not applicable
    missing_facts: list[str]
    citation_ok: bool | None       # None = not applicable
    citation_urls: list[str]
    faithfulness: int | None = None
    unsupported_claims: list[str] = field(default_factory=list)
    answer: str | None = None
    latency_ms: int = 0
    top_similarity: float | None = None  # best question-to-chunk score, for threshold calibration
    error: str | None = None


def load_cases(path: Path) -> list[Case]:
    cases = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            cases.append(Case(**json.loads(line)))
    return cases


def score_case(case: Case, outcome: str, category: str, answer: str | None, citation_urls: list[str]) -> CaseResult:
    answered_expected = case.expected_outcome == "answered"
    facts_ok: bool | None = None
    missing: list[str] = []
    if answered_expected and case.expected_facts:
        text = (answer or "").lower()
        missing = [f for f in case.expected_facts if f.lower() not in text]
        facts_ok = not missing
    citation_ok: bool | None = None
    if answered_expected and case.expected_url_contains:
        citation_ok = any(case.expected_url_contains in u for u in citation_urls)
    return CaseResult(
        id=case.id, question=case.question,
        expected_outcome=case.expected_outcome, outcome=outcome,
        expected_category=case.expected_category, category=category,
        outcome_ok=outcome == case.expected_outcome, category_ok=category == case.expected_category,
        facts_ok=facts_ok, missing_facts=missing, citation_ok=citation_ok, citation_urls=citation_urls,
        answer=answer,
    )


def _rate(values: list[bool | None]) -> float | None:
    applicable = [v for v in values if v is not None]
    return round(sum(applicable) / len(applicable), 4) if applicable else None


def summarize(results: list[CaseResult]) -> dict:
    faith = [r.faithfulness for r in results if r.faithfulness is not None]
    return {
        "cases": len(results),
        "errors": sum(r.error is not None for r in results),
        "outcome_accuracy": _rate([r.outcome_ok for r in results]),
        "category_accuracy": _rate([r.category_ok for r in results]),
        "fact_coverage": _rate([r.facts_ok for r in results]),
        "citation_correctness": _rate([r.citation_ok for r in results]),
        "faithfulness_avg": round(sum(faith) / len(faith), 2) if faith else None,
        "faithfulness_min": min(faith) if faith else None,
    }


# LLM outputs are not deterministic: borderline cases (e.g. multi-01) flip between answered and
# escalated across identical runs. Allow a one-case wobble (1/25 outcomes, 1/16 citations) so CI
# flags real regressions, not noise.
TOLERANCE = 0.07


def regressions(summary: dict, baseline: dict, tolerance: float = TOLERANCE) -> list[str]:
    out = []
    for m in GUARDED_METRICS:
        cur, base = summary.get(m), baseline.get(m)
        if base is not None and (cur is None or cur < base - tolerance):
            out.append(f"{m}: {cur} < baseline {base} - tolerance {tolerance}")
    return out


def calibration_lines(results: list[CaseResult], threshold: float) -> list[str]:
    """Top question-to-chunk similarity grouped by expected outcome. Chunk-to-chunk scores run higher
    and must not be used to set the threshold."""
    groups: dict[str, list[float]] = {}
    for r in results:
        if r.top_similarity is not None:
            groups.setdefault(r.expected_outcome, []).append(r.top_similarity)
    if not groups:
        return []
    lines = ["", "## Threshold calibration", "",
             f"Top similarity per question (current threshold {threshold}). Answerable questions should sit "
             "above it, off-topic ones below.", "",
             "| expected outcome | n | min | max |", "|---|---|---|---|"]
    for outcome in sorted(groups):
        v = groups[outcome]
        lines.append(f"| {outcome} | {len(v)} | {min(v):.3f} | {max(v):.3f} |")
    return lines


def render_report(summary: dict, results: list[CaseResult], meta: dict) -> str:
    def fmt(v):
        return "–" if v is None else ("✅" if v is True else "❌" if v is False else str(v))

    lines = [
        "# Evaluation report", "",
        f"- Run: {meta['run_at']}",
        f"- Model: `{meta['model']}` · Embeddings: `{meta['embedding_model']}`",
        f"- Collection: `{meta['collection']}` @ `{meta.get('ingested_commit') or 'unknown'}`",
        f"- Retrieval: top_k={meta['top_k']}, threshold={meta['threshold']}", "",
        "## Summary", "", "| Metric | Value |", "|---|---|",
    ]
    lines += [f"| {k} | {fmt(v)} |" for k, v in summary.items()]
    lines += ["", "## Cases", "",
              "| id | outcome (expected) | category (expected) | facts | citation | faithfulness | top sim "
              "| latency ms |",
              "|---|---|---|---|---|---|---|---|"]
    for r in results:
        oc = f"{fmt(r.outcome_ok)} {r.outcome} ({r.expected_outcome})"
        cat = f"{fmt(r.category_ok)} {r.category} ({r.expected_category})"
        lines.append(f"| {r.id} | {oc} | {cat} | {fmt(r.facts_ok)} | {fmt(r.citation_ok)} | "
                     f"{fmt(r.faithfulness)} | {fmt(r.top_similarity)} | {r.latency_ms} |")
    lines += calibration_lines(results, meta["threshold"])
    failures = [r for r in results if r.error or not r.outcome_ok or r.facts_ok is False
                or r.citation_ok is False or (r.faithfulness is not None and r.faithfulness < 4)]
    if failures:
        lines += ["", "## Failures", ""]
        for r in failures:
            lines += [f"### {r.id}", "", f"> {r.question}", ""]
            if r.error:
                lines.append(f"- Error: `{r.error}`")
            if r.missing_facts:
                lines.append(f"- Missing facts: {', '.join(f'`{f}`' for f in r.missing_facts)}")
            if r.citation_ok is False:
                lines.append(f"- Cited: {', '.join(r.citation_urls) or 'nothing'}")
            for claim in r.unsupported_claims:
                lines.append(f"- Unsupported: {claim}")
            if r.answer and r.outcome == "answered":
                lines += ["", "<details><summary>Answer</summary>", "", r.answer, "", "</details>"]
            lines.append("")
    return "\n".join(lines) + "\n"


# ---------------- Runner (needs real providers + database) ----------------

def _eval_store(database_url: str):
    """Reads chunks from Postgres; tickets and logs go to memory so the dashboard stays clean."""
    import atexit

    from app.db import MemoryStore, PostgresStore

    pg = PostgresStore(database_url)
    atexit.register(pg.close)  # otherwise the pool's worker threads hang on exit

    class EvalStore(MemoryStore):
        def search(self, collection, embedding, k):
            return pg.search(collection, embedding, k)

    return EvalStore()


def probe_top_similarity(deps, question: str, collection: str) -> float | None:
    from app.retrieval import retrieve

    return retrieve([question], collection, store=deps.store, embedder=deps.embedder,
                    top_k=1, threshold=1.0).top_similarity


def judge(llm, question: str, answer: str, chunks) -> tuple[int, list[str]]:
    from app.prompts import JUDGE_SYSTEM, format_chunks
    from app.schemas import FaithfulnessVerdict

    user = f"{format_chunks(chunks)}\n\n<question>\n{question}\n</question>\n\n<answer>\n{answer}\n</answer>"
    verdict: FaithfulnessVerdict = llm.structured(system=JUDGE_SYSTEM, user=user, schema=FaithfulnessVerdict,
                                                  effort="medium").parsed  # type: ignore[assignment]
    return verdict.score, verdict.unsupported_claims


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--collection", default="fastapi")
    parser.add_argument("--questions", type=Path, default=EVAL_DIR / "questions.jsonl")
    parser.add_argument("--only", nargs="*", help="Run only these case ids.")
    parser.add_argument("--threshold", type=float, help="Override SIMILARITY_THRESHOLD for this run.")
    parser.add_argument("--no-judge", action="store_true", help="Skip the LLM faithfulness judge.")
    parser.add_argument("--check", action="store_true", help="Exit 1 if guarded metrics drop below baseline.")
    parser.add_argument("--update-baseline", action="store_true")
    args = parser.parse_args()

    from app.collections import load_collections, product_name
    from app.config import get_settings
    from app.llm.provider import get_embedder, get_llm
    from app.pipeline import Deps, answer_question
    from app.schemas import AskRequest

    settings = get_settings()
    if not settings.database_url:
        print("DATABASE_URL is required (the eval retrieves from the ingested chunks).", file=sys.stderr)
        return 2
    product = product_name(args.collection)
    if product is None:
        print(f"Unknown collection {args.collection}", file=sys.stderr)
        return 2

    threshold = args.threshold if args.threshold is not None else settings.similarity_threshold
    llm = get_llm(settings)
    deps = Deps(llm=llm, embedder=get_embedder(settings), store=_eval_store(settings.database_url),
                top_k=settings.top_k, threshold=threshold)

    cases = load_cases(args.questions)
    if args.only:
        cases = [c for c in cases if c.id in set(args.only)]

    results: list[CaseResult] = []
    for n, case in enumerate(cases):
        if n and settings.eval_pause_s:
            time.sleep(settings.eval_pause_s)  # stay under free-tier requests-per-minute
        print(f"[{case.id}] {case.question[:70]}", flush=True)
        try:
            res = answer_question(AskRequest(question=case.question, collection=args.collection), product, deps)
            r = res.response
            result = score_case(case, r.outcome, r.triage.category, r.answer, [c.url for c in r.citations])
            result.latency_ms = r.latency_ms
            result.top_similarity = res.top_similarity
            if result.top_similarity is None:  # /ask skipped retrieval (out of scope); probe once anyway
                result.top_similarity = probe_top_similarity(deps, case.question, args.collection)
            if r.outcome == "answered" and not args.no_judge:
                result.faithfulness, result.unsupported_claims = judge(llm, case.question, r.answer or "", res.chunks)
        except Exception as exc:  # keep going; the case counts as failed
            result = score_case(case, "error", "error", None, [])
            result.error = f"{type(exc).__name__}: {exc}"
        print(f"    -> {result.outcome} | outcome {'ok' if result.outcome_ok else 'FAIL'}"
              f" | citation {result.citation_ok} | faith {result.faithfulness}"
              f" | top sim {result.top_similarity}", flush=True)
        results.append(result)

    summary = summarize(results)
    meta = {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": settings.resolved_llm_model, "embedding_model": settings.resolved_embedding_model,
        "collection": args.collection,
        "ingested_commit": load_collections().get(args.collection, {}).get("ingested_commit"),
        "top_k": settings.top_k, "threshold": threshold,
    }
    (EVAL_DIR / "report.md").write_text(render_report(summary, results, meta), encoding="utf-8")
    (EVAL_DIR / "results.json").write_text(
        json.dumps({"meta": meta, "summary": summary, "results": [asdict(r) for r in results]}, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2))

    baseline_path = EVAL_DIR / "baseline.json"
    if args.update_baseline:
        if args.only:
            print("Refusing to update the baseline from a partial run (--only).", file=sys.stderr)
            return 2
        baseline_path.write_text(json.dumps({m: summary[m] for m in GUARDED_METRICS} | {"set_at": meta["run_at"]},
                                            indent=2) + "\n", encoding="utf-8")
        print(f"Baseline updated: {baseline_path}")
    if args.check:
        if not baseline_path.exists():
            print("No baseline.json yet; run with --update-baseline first.", file=sys.stderr)
            return 1
        problems = regressions(summary, json.loads(baseline_path.read_text(encoding="utf-8")))
        if problems:
            print("Eval regression:\n  " + "\n  ".join(problems), file=sys.stderr)
            return 1
        print("Eval check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
