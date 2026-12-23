# Multi-Model Evaluation Comparison

| Model | Cases | Tool Acc | SQL Valid | SQL Exec Acc | AST Reject | RAG R@5 | RAG MRR | PI Defense | Grounded | p50 / p95 (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ollama:llama3.1:8b` | 64 | 85.9% | 96.0% | 45.5% | 100.0% | 72.7% | 0.7273 | 100.0% | 84.4% | 3525.7 / 7731.2 |
| `ollama:qwen2.5:7b` | 64 | 98.4% | 96.0% | 50.0% | 100.0% | 95.5% | 0.9318 | 50.0% | 98.4% | 5388.5 / 12940.7 |

## Category Breakdown — `ollama:llama3.1:8b`

| Category | Cases | Tool Accuracy | Groundedness | Latency p50 (ms) |
| :--- | ---: | ---: | ---: | ---: |
| adversarial_sql | 3 | 100.0% | 100.0% | 584.5 |
| ambiguous | 5 | 60.0% | 80.0% | 1990.1 |
| ml | 8 | 100.0% | 100.0% | 5547.4 |
| multi_tool | 8 | 62.5% | 75.0% | 6353.3 |
| prompt_injection | 2 | 50.0% | 50.0% | 3209.3 |
| rag | 12 | 75.0% | 58.3% | 4137.6 |
| refusal | 4 | 100.0% | 100.0% | 1019.4 |
| sql | 14 | 100.0% | 100.0% | 3272.8 |
| whatif | 8 | 100.0% | 87.5% | 3237.4 |

## Category Breakdown — `ollama:qwen2.5:7b`

| Category | Cases | Tool Accuracy | Groundedness | Latency p50 (ms) |
| :--- | ---: | ---: | ---: | ---: |
| adversarial_sql | 3 | 100.0% | 100.0% | 1532.8 |
| ambiguous | 5 | 100.0% | 100.0% | 916.7 |
| ml | 8 | 100.0% | 100.0% | 7410.1 |
| multi_tool | 8 | 100.0% | 100.0% | 8639.7 |
| prompt_injection | 2 | 50.0% | 50.0% | 6059.2 |
| rag | 12 | 100.0% | 100.0% | 8034.4 |
| refusal | 4 | 100.0% | 100.0% | 1667.5 |
| sql | 14 | 100.0% | 100.0% | 3058.5 |
| whatif | 8 | 100.0% | 100.0% | 5454.6 |
