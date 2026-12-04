# Step 7a - retrieval evaluation (dev)

- run at: 2026-12-01 18:25:58
- questions: 60 on `dev` (validated 120/120, human-reviewed 0)
- configuration: strategy `parent_child`, mode `hybrid_rerank`, expansion `True`, top_k 8, dense/bm25 top-N 30/30, RRF k 60, rerank candidates 12
- embedder `BAAI/bge-m3 [model.onnx, max_seq=512]`, reranker `BAAI/bge-reranker-v2-m3 [model_int8.onnx, max_seq=512] [memo]`
- metrics on article ids (binary relevance), bootstrap 95% CI, seed 2026
- total runtime: 564.7 s

## Overall

### all selected questions

- questions: 60 (scored on article ids: 51, must_refuse: 9)
- **hit@5 = 0.961** [95% CI 0.902–1.000]
- context hit (gold article present in the assembled context): 0.961
- refusal rate on must_refuse: 0.111; false refusals on answerable questions: 0.000
- median total latency: 7104 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.843 | 0.922 | 0.961 | 0.961 |
| recall@k | 0.737 | 0.872 | 0.925 | 0.932 |
| ndcg@k | 0.843 | 0.876 | 0.891 | 0.888 |
| MRR | 0.891 | | | |

Chunk-level (on the 49 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.694 | 0.816 | 0.878 | 0.898 |
| recall@k | 0.591 | 0.744 | 0.808 | 0.833 |
| MRR | 0.771 | | | |

## Per question type

### single_article

- questions: 15 (scored on article ids: 15, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 7560 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.933 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.900 | 1.000 | 1.000 | 1.000 |
| ndcg@k | 0.933 | 0.975 | 0.975 | 0.975 |
| MRR | 0.967 | | | |

Chunk-level (on the 15 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.867 | 0.933 | 0.933 | 0.933 |
| recall@k | 0.833 | 0.933 | 0.933 | 0.933 |
| MRR | 0.900 | | | |

### multi_article

- questions: 5 (scored on article ids: 5, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 6937 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.800 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.340 | 0.820 | 0.920 | 1.000 |
| ndcg@k | 0.800 | 0.877 | 0.869 | 0.915 |
| MRR | 0.900 | | | |

Chunk-level (on the 5 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.200 | 0.600 | 0.600 | 0.800 |
| recall@k | 0.200 | 0.450 | 0.500 | 0.700 |
| MRR | 0.425 | | | |

### direct_access

- questions: 6 (scored on article ids: 6, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 0 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 1.000 | 1.000 | 1.000 | 1.000 |
| recall@k | 1.000 | 1.000 | 1.000 | 1.000 |
| ndcg@k | 1.000 | 1.000 | 1.000 | 1.000 |
| MRR | 1.000 | | | |

Chunk-level (on the 6 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 1.000 | 1.000 | 1.000 | 1.000 |
| recall@k | 1.000 | 1.000 | 1.000 | 1.000 |
| MRR | 1.000 | | | |

### keyword

- questions: 6 (scored on article ids: 6, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 7590 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 1.000 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.735 | 0.816 | 0.842 | 0.842 |
| ndcg@k | 1.000 | 0.961 | 0.961 | 0.902 |
| MRR | 1.000 | | | |

Chunk-level (on the 6 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.667 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.384 | 0.819 | 0.880 | 0.907 |
| MRR | 0.833 | | | |

### semantic

- questions: 8 (scored on article ids: 8, must_refuse: 0)
- **hit@5 = 0.750** [95% CI 0.500–1.000]
- context hit (gold article present in the assembled context): 0.750
- false refusals: 0.000
- median total latency: 7432 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.375 | 0.500 | 0.750 | 0.750 |
| recall@k | 0.375 | 0.500 | 0.750 | 0.750 |
| ndcg@k | 0.375 | 0.454 | 0.556 | 0.556 |
| MRR | 0.494 | | | |

Chunk-level (on the 8 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.375 | 0.500 | 0.750 | 0.750 |
| recall@k | 0.375 | 0.500 | 0.750 | 0.750 |
| MRR | 0.494 | | | |

### table

- questions: 4 (scored on article ids: 4, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 2751 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 1.000 | 1.000 | 1.000 | 1.000 |
| recall@k | 1.000 | 1.000 | 1.000 | 1.000 |
| ndcg@k | 1.000 | 1.000 | 1.000 | 1.000 |
| MRR | 1.000 | | | |

Chunk-level (on the 4 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 1.000 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.411 | 0.571 | 0.696 | 0.696 |
| MRR | 1.000 | | | |

### follow_up

- questions: 5 (scored on article ids: 5, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 7244 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.800 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.600 | 0.900 | 0.900 | 0.900 |
| ndcg@k | 0.800 | 0.849 | 0.849 | 0.849 |
| MRR | 0.900 | | | |

Chunk-level (on the 5 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.600 | 0.600 | 0.800 | 0.800 |
| recall@k | 0.500 | 0.600 | 0.605 | 0.619 |
| MRR | 0.640 | | | |

### out_of_scope

- questions: 5 (scored on article ids: 0, must_refuse: 5)
- **hit@5 = 0.000** [95% CI 0.000–0.000]
- context hit (gold article present in the assembled context): 0.000
- refusal rate on must_refuse: 0.000; false refusals on answerable questions: 0.000
- median total latency: 7344 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.000 | 0.000 | 0.000 | 0.000 |
| recall@k | 0.000 | 0.000 | 0.000 | 0.000 |
| ndcg@k | 0.000 | 0.000 | 0.000 | 0.000 |
| MRR | 0.000 | | | |

### trap

- questions: 6 (scored on article ids: 2, must_refuse: 4)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- refusal rate on must_refuse: 0.250; false refusals on answerable questions: 0.000
- median total latency: 3011 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 1.000 | 1.000 | 1.000 | 1.000 |
| recall@k | 1.000 | 1.000 | 1.000 | 1.000 |
| ndcg@k | 1.000 | 1.000 | 1.000 | 1.000 |
| MRR | 1.000 | | | |

## Refusal calibration - top-1 score distribution

Per group, the quantiles of the best score of each stage. A refusal threshold (step 5/6) can be read off these two distributions; nothing is thresholded here.

| group | score | n | min | p25 | median | p75 | max |
|---|---|---:|---:|---:|---:|---:|---:|
| answerable (gold article) | top_bm25 | 43 | 2.486 | 5.478 | 7.557 | 10.204 | 22.417 |
| answerable (gold article) | top_dense | 43 | 0.491 | 0.618 | 0.670 | 0.696 | 0.782 |
| answerable (gold article) | top_rerank | 43 | -3.122 | 1.615 | 4.168 | 5.364 | 8.504 |
| answerable (gold article) | top_rrf | 43 | 0.016 | 0.031 | 0.033 | 0.033 | 0.033 |
| must_refuse | top_bm25 | 8 | 2.383 | 3.500 | 4.015 | 4.926 | 8.533 |
| must_refuse | top_dense | 8 | 0.526 | 0.550 | 0.568 | 0.594 | 0.651 |
| must_refuse | top_rerank | 8 | -4.939 | -3.785 | -1.721 | 1.248 | 2.857 |
| must_refuse | top_rrf | 8 | 0.029 | 0.030 | 0.031 | 0.031 | 0.032 |

Status returned on the 9 must_refuse questions: `mixed`: 1, `not_found`: 1, `search`: 7

## Latency (ms, this configuration)

| stage | n | median | mean | p90 | max |
|---|---:|---:|---:|---:|---:|
| rerank | 51 | 7124 | 6594 | 7729 | 8613 |
| total | 60 | 7104 | 5699 | 7780 | 8658 |
| dense | 51 | 69 | 106 | 103 | 1861 |
| table_lookup | 51 | 1 | 3 | 10 | 36 |
| expansion | 51 | 1 | 1 | 2 | 2 |
| bm25 | 51 | 0 | 1 | 1 | 1 |
| fusion | 51 | 0 | 0 | 0 | 0 |
| query_understanding | 60 | 0 | 0 | 0 | 0 |
| direct_access | 10 | 0 | 0 | 0 | 0 |

## Ablation grid

Every configuration on the same 60 questions. `hit@5` with its bootstrap 95 % CI; overlapping intervals mean the difference is not resolved by this set.

| strategy | mode | expansion | hit@5 (95% CI) | hit@1 | hit@10 | recall@5 | MRR | nDCG@5 | context hit | chunk hit@5 | median ms |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| article | dense | True | 0.961 [0.902–1.000] | 0.706 | 0.980 | 0.910 | 0.818 | 0.821 | 0.941 | 0.918 | 0 |
| article | dense | False | 0.961 [0.902–1.000] | 0.706 | 0.980 | 0.910 | 0.818 | 0.821 | 0.941 | 0.918 | 0 |
| parent_child | dense | True | 0.961 [0.902–1.000] | 0.706 | 0.961 | 0.915 | 0.811 | 0.818 | 0.961 | 0.878 | 1 |
| parent_child | dense | False | 0.961 [0.902–1.000] | 0.706 | 0.961 | 0.915 | 0.811 | 0.818 | 0.961 | 0.878 | 1 |
| parent_child | hybrid_rerank | True | 0.961 [0.902–1.000] | 0.843 | 0.961 | 0.925 | 0.891 | 0.891 | 0.961 | 0.878 | 2 |
| parent_child | hybrid_rerank | False | 0.961 [0.902–1.000] | 0.843 | 0.961 | 0.925 | 0.891 | 0.891 | 0.961 | 0.878 | 1 |
| parent_child | hybrid | True | 0.941 [0.863–1.000] | 0.745 | 0.941 | 0.899 | 0.827 | 0.827 | 0.941 | 0.878 | 2 |
| parent_child | hybrid | False | 0.941 [0.863–1.000] | 0.745 | 0.941 | 0.899 | 0.827 | 0.827 | 0.941 | 0.878 | 1 |
| article | hybrid_rerank | True | 0.922 [0.843–0.980] | 0.804 | 0.941 | 0.878 | 0.853 | 0.840 | 0.902 | 0.898 | 3711 |
| article | hybrid_rerank | False | 0.922 [0.843–0.980] | 0.804 | 0.941 | 0.878 | 0.853 | 0.840 | 0.902 | 0.898 | 1 |
| article | hybrid | True | 0.902 [0.804–0.980] | 0.686 | 0.902 | 0.849 | 0.771 | 0.772 | 0.863 | 0.878 | 1 |
| article | hybrid | False | 0.902 [0.804–0.980] | 0.686 | 0.902 | 0.849 | 0.771 | 0.772 | 0.863 | 0.878 | 1 |
| parent_child | bm25 | True | 0.902 [0.824–0.980] | 0.627 | 0.922 | 0.865 | 0.732 | 0.754 | 0.902 | 0.755 | 1 |
| parent_child | bm25 | False | 0.902 [0.824–0.980] | 0.627 | 0.922 | 0.865 | 0.732 | 0.754 | 0.922 | 0.755 | 0 |
| article | bm25 | True | 0.804 [0.686–0.902] | 0.647 | 0.824 | 0.759 | 0.707 | 0.704 | 0.784 | 0.796 | 0 |
| article | bm25 | False | 0.804 [0.686–0.902] | 0.647 | 0.824 | 0.759 | 0.707 | 0.704 | 0.784 | 0.796 | 0 |

CSV: `eval/reports/ablation_dev.csv`

### Reading of the grid

- best hit@5: **parent_child / hybrid_rerank / expansion=True** at 0.961 [0.902–1.000], median 2 ms
- 15 configuration(s) have a CI overlapping the best one: not separated by 60 questions
- cheapest configuration within the best CI: **article / dense / expansion=True** at 0.961, median 0 ms

## Failures (gold article not in the top 5) - 2 of 51 scored questions

| id | type | status | gold | MRR | top 5 retrieved | tags |
|---|---|---|---|---:|---|---|
| P04 | semantic | `search` | 232(cgi, 3531 tok) | 0.0 | 221-bis:Procédures de dépôt de la dé / 221:Procédure accélérée de recti / 216:Examen de l'ensemble de la s / 226:La commission nationale du r / 220:Procédure normale de rectifi | long_article,retrieved_an_article_cited_by_the_gold |
| P12 | semantic | `search` | 184(cgi, 818 tok) | 0.0 | 230-ter:Procédure pour l'application / 188:Sanction pour infraction en  / 20:Déclaration du résultat fisc / 228:Taxation d'office pour défau / 199-bis:Sanction pour défaut de dépô | - |

Failure tags: `long_article` × 1, `retrieved_an_article_cited_by_the_gold` × 1, `-` × 1

