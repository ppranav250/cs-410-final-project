# Spot-check agreement

50 pooled rows sampled at random (seed 410) and labelled blind by the author, compared with the LLM labels in eval/judgments.csv.

| Measure | Value |
| --- | ---: |
| Rows compared | 50 |
| Exact agreement | 0.880 |
| Cohen's kappa (unweighted) | 0.820 |

Confusion matrix (rows: author label, columns: LLM label):

| Author \ LLM | 0 | 1 | 2 | Total |
| --- | ---: | ---: | ---: | ---: |
| 0 | 13 | 0 | 0 | 13 |
| 1 | 2 | 16 | 4 | 22 |
| 2 | 0 | 0 | 15 | 15 |
