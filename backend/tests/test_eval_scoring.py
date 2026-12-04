import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))

from run_eval import Case, load_cases, regressions, render_report, score_case, summarize  # noqa: E402

EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"


def test_questions_file_is_valid():
    cases = load_cases(EVAL_DIR / "questions.jsonl")
    assert len(cases) >= 20
    assert len({c.id for c in cases}) == len(cases)
    assert {c.expected_outcome for c in cases} <= {"answered", "escalated", "out_of_scope"}


def test_answered_case_scoring():
    case = Case(id="x", question="q", expected_outcome="answered", expected_category="how_to",
                expected_facts=["HTTPException"], expected_url_contains="handling-errors")
    ok = score_case(case, "answered", "how_to", "Raise httpexception", ["https://x/tutorial/handling-errors/"])
    assert ok.outcome_ok and ok.category_ok and ok.facts_ok and ok.citation_ok
    bad = score_case(case, "answered", "how_to", "Return None", ["https://x/tutorial/cors/"])
    assert bad.facts_ok is False and bad.missing_facts == ["HTTPException"] and bad.citation_ok is False


def test_escalated_case_has_no_fact_or_citation_score():
    case = Case(id="y", question="q", expected_outcome="escalated", expected_category="bug_report")
    r = score_case(case, "answered", "bug_report", "something", [])
    assert r.outcome_ok is False and r.facts_ok is None and r.citation_ok is None


def test_summary_and_regressions():
    c1 = Case(id="a", question="q", expected_outcome="answered", expected_category="how_to", expected_url_contains="u")
    c2 = Case(id="b", question="q", expected_outcome="out_of_scope", expected_category="other")
    results = [score_case(c1, "answered", "how_to", "x", ["https://u"]),
               score_case(c2, "escalated", "other", None, [])]
    results[0].faithfulness = 5
    s = summarize(results)
    assert s["outcome_accuracy"] == 0.5 and s["citation_correctness"] == 1.0 and s["faithfulness_avg"] == 5
    assert regressions(s, {"outcome_accuracy": 0.9, "citation_correctness": 1.0}) == [
        "outcome_accuracy: 0.5 < baseline 0.9 - tolerance 0.07"]
    # One flaky case out of 25 (0.96 vs 1.0) is within tolerance; two (0.92) is a regression.
    assert regressions({"outcome_accuracy": 0.96, "citation_correctness": 1.0},
                       {"outcome_accuracy": 1.0, "citation_correctness": 1.0}) == []
    assert regressions({"outcome_accuracy": 0.92, "citation_correctness": 1.0},
                       {"outcome_accuracy": 1.0, "citation_correctness": 1.0}) != []
    report = render_report(s, results, {"run_at": "t", "model": "m", "embedding_model": "e",
                                        "collection": "fastapi", "top_k": 6, "threshold": 0.4})
    assert "## Failures" in report and "### b" in report
    assert "## Threshold calibration" not in report  # no scores recorded
    results[0].top_similarity, results[1].top_similarity = 0.81, 0.55
    report = render_report(s, results, {"run_at": "t", "model": "m", "embedding_model": "e",
                                        "collection": "fastapi", "top_k": 6, "threshold": 0.62})
    assert "| answered | 1 | 0.810 | 0.810 |" in report and "| out_of_scope | 1 | 0.550 | 0.550 |" in report
