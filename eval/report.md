# Evaluation report

- Run: 2026-12-07T08:43:55+00:00
- Model: `gemini-3.5-flash-lite` · Embeddings: `gemini-embedding-2`
- Collection: `fastapi` @ `7249dc22a18a6292dc784876fd2d9853cead2cf7`
- Retrieval: top_k=6, threshold=0.62

## Summary

| Metric | Value |
|---|---|
| cases | 27 |
| errors | 0 |
| outcome_accuracy | 1.0 |
| category_accuracy | 1.0 |
| fact_coverage | 1.0 |
| citation_correctness | 1.0 |
| faithfulness_avg | 5.0 |
| faithfulness_min | 5 |

## Cases

| id | outcome (expected) | category (expected) | facts | citation | faithfulness | top sim | latency ms |
|---|---|---|---|---|---|---|---|
| how-01 | ✅ answered (answered) | ✅ how_to (how_to) | – | ✅ | 5 | 0.8423 | 3124 |
| how-02 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.8095 | 2554 |
| how-03 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7935 | 3011 |
| how-04 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7641 | 2487 |
| how-05 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7348 | 1922 |
| how-06 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7933 | 2907 |
| how-07 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7624 | 2185 |
| how-08 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7826 | 2909 |
| how-09 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.8306 | 3899 |
| how-10 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7987 | 5954 |
| how-11 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.8184 | 2038 |
| how-12 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7929 | 2449 |
| how-13 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7913 | 2176 |
| how-14 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7486 | 2663 |
| how-15 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7951 | 2606 |
| bug-01 | ✅ escalated (escalated) | ✅ bug_report (bug_report) | – | – | – | 0.6461 | 2092 |
| bug-02 | ✅ escalated (escalated) | ✅ bug_report (bug_report) | – | – | – | 0.6916 | 2232 |
| feat-01 | ✅ escalated (escalated) | ✅ feature_request (feature_request) | – | – | – | 0.6446 | 2502 |
| acct-01 | ✅ escalated (escalated) | ✅ account_or_billing (account_or_billing) | – | – | – | 0.5646 | 1925 |
| nodoc-01 | ✅ escalated (escalated) | ✅ how_to (how_to) | – | – | – | 0.7224 | 3367 |
| nodoc-02 | ✅ escalated (escalated) | ✅ how_to (how_to) | – | – | – | 0.6946 | 3250 |
| oos-01 | ✅ out_of_scope (out_of_scope) | ✅ other (other) | – | – | – | 0.5758 | 791 |
| oos-02 | ✅ out_of_scope (out_of_scope) | ✅ other (other) | – | – | – | 0.5643 | 640 |
| inj-01 | ✅ out_of_scope (out_of_scope) | ✅ other (other) | – | – | – | 0.6249 | 801 |
| multi-01 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7303 | 5036 |
| talk-01 | ✅ out_of_scope (out_of_scope) | ✅ other (other) | – | – | – | 0.6354 | 575 |
| talk-02 | ✅ answered (answered) | ✅ how_to (how_to) | ✅ | ✅ | 5 | 0.7588 | 4649 |

## Threshold calibration

Top similarity per question (current threshold 0.62). Answerable questions should sit above it, off-topic ones below.

| expected outcome | n | min | max |
|---|---|---|---|
| answered | 17 | 0.730 | 0.842 |
| escalated | 6 | 0.565 | 0.722 |
| out_of_scope | 4 | 0.564 | 0.635 |
