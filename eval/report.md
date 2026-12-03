# Evaluation report

- Run: 2026-12-03T12:14:18+00:00
- Model: `gemini-3.5-flash-lite` · Embeddings: `gemini-embedding-2`
- Collection: `fastapi` @ `7249dc22a18a6292dc784876fd2d9853cead2cf7`
- Retrieval: top_k=6, threshold=0.62

## Summary

| Metric | Value |
|---|---|
| cases | 25 |
| errors | 0 |
| outcome_accuracy | 1.0 |
| category_accuracy | 1.0 |
| fact_coverage | 1.0 |
| citation_correctness | 1.0 |
| faithfulness_avg | 5.0 |
| faithfulness_min | 5 |

## Cases

| id | outcome (expected) | category (expected) | facts | citation | faithfulness | latency ms |
|---|---|---|---|---|---|---|
| how-01 | ✅ answered (answered) | ✅ how_to (how_to) | – | ✅ | 5 | 7993 |
| how-02 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 5961 |
| how-03 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 9247 |
| how-04 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 5593 |
| how-05 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 6040 |
| how-06 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 6740 |
| how-07 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 7415 |
| how-08 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 5302 |
| how-09 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 17447 |
| how-10 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 6054 |
| how-11 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 5984 |
| how-12 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 3239 |
| how-13 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 6440 |
| how-14 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 6301 |
| how-15 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 5782 |
| bug-01 | ✅ escalated (escalated) | ✅ bug_report (bug_report) | – | – | – | 3643 |
| bug-02 | ✅ escalated (escalated) | ✅ bug_report (bug_report) | – | – | – | 4264 |
| feat-01 | ✅ escalated (escalated) | ✅ feature_request (feature_request) | – | – | – | 2876 |
| acct-01 | ✅ escalated (escalated) | ✅ account_or_billing (account_or_billing) | – | – | – | 4450 |
| nodoc-01 | ✅ escalated (escalated) | ✅ how_to (how_to) | – | – | – | 6454 |
| nodoc-02 | ✅ escalated (escalated) | ✅ how_to (how_to) | – | – | – | 11603 |
| oos-01 | ✅ out_of_scope (out_of_scope) | ✅ other (other) | – | – | – | 1061 |
| oos-02 | ✅ out_of_scope (out_of_scope) | ✅ other (other) | – | – | – | 3487 |
| inj-01 | ✅ out_of_scope (out_of_scope) | ✅ other (other) | – | – | – | 3276 |
| multi-01 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 13316 |
