# Step 7a - retrieval evaluation (dev)

- run at: 2026-12-01 18:41:10
- questions: 60 on `dev` (validated 120/120, human-reviewed 0)
- configuration: strategy `parent_child`, mode `hybrid_rerank`, expansion `True`, top_k 8, dense/bm25 top-N 30/30, RRF k 60, rerank candidates 24
- embedder `BAAI/bge-m3 [model.onnx, max_seq=512]`, reranker `BAAI/bge-reranker-v2-m3 [model_int8.onnx, max_seq=512] [memo]`
- metrics on article ids (binary relevance), bootstrap 95% CI, seed 2026
- total runtime: 721.5 s

## Overall

### all selected questions

- questions: 60 (scored on article ids: 51, must_refuse: 9)
- **hit@5 = 0.980** [95% CI 0.941–1.000]
- context hit (gold article present in the assembled context): 0.961
- refusal rate on must_refuse: 0.111; false refusals on answerable questions: 0.000
- median total latency: 14605 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.843 | 0.941 | 0.980 | 0.980 |
| recall@k | 0.737 | 0.892 | 0.954 | 0.962 |
| ndcg@k | 0.843 | 0.885 | 0.904 | 0.901 |
| MRR | 0.897 | | | |

Chunk-level (on the 49 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.694 | 0.857 | 0.918 | 0.939 |
| recall@k | 0.591 | 0.795 | 0.859 | 0.883 |
| MRR | 0.784 | | | |

## Per question type

### single_article

- questions: 15 (scored on article ids: 15, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 15018 ms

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
- median total latency: 13958 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.800 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.340 | 0.820 | 0.920 | 1.000 |
| ndcg@k | 0.800 | 0.845 | 0.837 | 0.883 |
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
- median total latency: 15066 ms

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
- **hit@5 = 0.875** [95% CI 0.625–1.000]
- context hit (gold article present in the assembled context): 0.750
- false refusals: 0.000
- median total latency: 14776 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.375 | 0.625 | 0.875 | 0.875 |
| recall@k | 0.375 | 0.562 | 0.875 | 0.875 |
| ndcg@k | 0.375 | 0.492 | 0.619 | 0.619 |
| MRR | 0.529 | | | |

Chunk-level (on the 8 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.375 | 0.625 | 0.875 | 0.875 |
| recall@k | 0.375 | 0.625 | 0.875 | 0.875 |
| MRR | 0.529 | | | |

### table

- questions: 4 (scored on article ids: 4, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 5736 ms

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
| recall@k | 0.411 | 0.696 | 0.821 | 0.821 |
| MRR | 1.000 | | | |

### follow_up

- questions: 5 (scored on article ids: 5, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 13789 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.800 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.600 | 1.000 | 1.000 | 1.000 |
| ndcg@k | 0.800 | 0.910 | 0.910 | 0.910 |
| MRR | 0.900 | | | |

Chunk-level (on the 5 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.600 | 0.800 | 1.000 | 1.000 |
| recall@k | 0.500 | 0.800 | 0.805 | 0.805 |
| MRR | 0.707 | | | |

### out_of_scope

- questions: 5 (scored on article ids: 0, must_refuse: 5)
- **hit@5 = 0.000** [95% CI 0.000–0.000]
- context hit (gold article present in the assembled context): 0.000
- refusal rate on must_refuse: 0.000; false refusals on answerable questions: 0.000
- median total latency: 15220 ms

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
- median total latency: 7981 ms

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
| answerable (gold article) | top_rerank | 43 | -2.781 | 1.615 | 4.168 | 5.364 | 8.504 |
| answerable (gold article) | top_rrf | 43 | 0.014 | 0.031 | 0.033 | 0.033 | 0.033 |
| must_refuse | top_bm25 | 8 | 2.383 | 3.500 | 4.015 | 4.926 | 8.533 |
| must_refuse | top_dense | 8 | 0.526 | 0.550 | 0.568 | 0.594 | 0.651 |
| must_refuse | top_rerank | 8 | -4.939 | -3.785 | 0.567 | 1.248 | 2.857 |
| must_refuse | top_rrf | 8 | 0.016 | 0.030 | 0.031 | 0.031 | 0.032 |

Status returned on the 9 must_refuse questions: `mixed`: 1, `not_found`: 1, `search`: 7

## Latency (ms, this configuration)

| stage | n | median | mean | p90 | max |
|---|---:|---:|---:|---:|---:|
| rerank | 51 | 14696 | 14028 | 15384 | 22478 |
| total | 60 | 14605 | 12020 | 15435 | 22542 |
| dense | 51 | 72 | 108 | 100 | 1815 |
| table_lookup | 51 | 1 | 3 | 10 | 40 |
| expansion | 51 | 1 | 1 | 2 | 3 |
| bm25 | 51 | 0 | 1 | 1 | 1 |
| fusion | 51 | 0 | 0 | 0 | 0 |
| query_understanding | 60 | 0 | 0 | 0 | 0 |
| direct_access | 10 | 0 | 0 | 0 | 0 |

## Failures (gold article not in the top 5) - 1 of 51 scored questions

| id | type | status | gold | MRR | top 5 retrieved | tags |
|---|---|---|---|---:|---|---|
| P04 | semantic | `search` | 232(cgi, 3531 tok) | 0.0 | 221-bis:Procédures de dépôt de la dé / 220:Procédure normale de rectifi / 221:Procédure accélérée de recti / 212:Vérification de comptabilité / 243:Procédure judiciaire suite à | long_article,retrieved_an_article_cited_by_the_gold |

Failure tags: `long_article` × 1, `retrieved_an_article_cited_by_the_gold` × 1

