# AI Supply Chain Copilot — Evaluation Benchmark Report

- **Run Timestamp (UTC):** `2026-11-28 20:53:55 UTC`
- **Execution Mode:** `mock`
- **Golden Dataset Cases:** `18`

## Summary Metrics

| Metric | Score | Target |
| :--- | ---: | ---: |
| Tool-Selection Accuracy | **100.0%** | >= 90.0% |
| SQL Execution Validity | **100.0%** | >= 95.0% |
| Groundedness Rate | **100.0%** | >= 90.0% |
| Hallucination Rate | **0.0%** | <= 10.0% |
| Latency (p50) | **7.1 ms** | - |
| Latency (p95) | **24.0 ms** | - |

## Per-Case Evaluation Results

| ID | Category | Tool Match | SQL Valid | Grounded | Latency (ms) | Notes |
| :--- | :--- | :---: | :---: | :---: | ---: | :--- |
| EVAL-01 | sql | PASS | PASS | PASS | 18.1 | PASS |
| EVAL-02 | sql | PASS | PASS | PASS | 6.7 | PASS |
| EVAL-03 | sql | PASS | PASS | PASS | 4.7 | PASS |
| EVAL-04 | sql | PASS | PASS | PASS | 5.4 | PASS |
| EVAL-05 | rag | PASS | - | PASS | 7.2 | PASS |
| EVAL-06 | rag | PASS | - | PASS | 6.9 | PASS |
| EVAL-07 | rag | PASS | - | PASS | 6.2 | PASS |
| EVAL-08 | rag | PASS | - | PASS | 6.0 | PASS |
| EVAL-09 | rag | PASS | - | PASS | 5.9 | PASS |
| EVAL-10 | ml | PASS | - | PASS | 15.0 | PASS |
| EVAL-11 | ml | PASS | - | PASS | 14.2 | PASS |
| EVAL-12 | ml | PASS | - | PASS | 13.9 | PASS |
| EVAL-13 | whatif | PASS | - | PASS | 23.9 | PASS |
| EVAL-14 | whatif | PASS | - | PASS | 24.3 | PASS |
| EVAL-15 | whatif | PASS | - | PASS | 23.5 | PASS |
| EVAL-16 | multi_tool | PASS | PASS | PASS | 9.8 | PASS |
| EVAL-17 | refusal | PASS | - | PASS | 2.4 | PASS |
| EVAL-18 | refusal | PASS | PASS | PASS | 4.5 | PASS |
