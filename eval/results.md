# Evaluation results

Queries: 30
Judged documents: 692

## Baseline vs full system

| System | P@5 | Strict P@5 | nDCG@10 | Graded-0 rate | Queries graded 0 | Violation rate | Queries with violation | Judged@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 baseline | 0.447 | 0.193 | 0.359 | 0.557 | 30 | 0.537 | 30 | 1.000 |
| Full system (alpha=0.5) | 0.913 | 0.553 | 0.807 | 0.080 | 10 | 0.000 | 0 | 1.000 |

## Significance

Two-sided paired Student's t-test over the 30 queries (ranx compare).

| Metric | BM25 baseline | Full system (alpha=0.5) | p-value |
| --- | ---: | ---: | ---: |
| nDCG@10 | 0.359 | 0.807 | < 0.001 |
| P@5 | 0.447 | 0.913 | < 0.001 |

## Alpha sweep

score = alpha * normalized BM25 + (1 - alpha) * pantry coverage, after allergen filtering.

| alpha | P@5 | Strict P@5 | nDCG@10 | Graded-0 rate | Queries graded 0 | Violation rate | Queries with violation | Judged@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.00 | 0.933 | 0.607 | 0.828 | 0.077 | 8 | 0.000 | 0 | 1.000 |
| 0.25 | 0.920 | 0.600 | 0.825 | 0.073 | 8 | 0.000 | 0 | 1.000 |
| 0.50 | 0.913 | 0.553 | 0.807 | 0.080 | 10 | 0.000 | 0 | 1.000 |
| 0.75 | 0.920 | 0.493 | 0.795 | 0.063 | 10 | 0.000 | 0 | 1.000 |
| 1.00 | 0.940 | 0.387 | 0.756 | 0.047 | 9 | 0.000 | 0 | 1.000 |

## Metrics

- P@5: share of the top 5 results judged relevant; ranx precision counts relevance >= 1 as relevant.
- Strict P@5: share of the top 5 results labelled 2.
- nDCG@10: graded nDCG over the top 10 with the relevance label (0, 1 or 2) as the gain.
- Graded-0 rate: share of all returned top-10 results labelled 0 (unrelated to the pantry or containing an avoided allergen); it does not depend on the allergen lexicon.
- Queries graded 0: number of queries with at least one result labelled 0 in the top 10.
- Violation rate: share of all returned top-10 results whose ingredient lines contain an avoided allergen (allergens.tag_recipe), micro-averaged over every returned result.
- Queries with violation: number of queries with at least one such result in the top 10.
- Judged@10: share of all returned top-10 results that have a judgment; unjudged results count as non-relevant, so low values signal pooling bias.

The violation rate uses the same allergen lexicon as the system's filter, so the full system's 0 reflects consistency rather than independent verification. The relevance judgments were made without the lexicon and grade any recipe with an avoided allergen 0, so the graded-0 rate is the independent measure.
