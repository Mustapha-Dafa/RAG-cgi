# Step 7a - retrieval evaluation (dev)

- run at: 2026-12-01 18:28:27
- questions: 60 on `dev` (validated 120/120, human-reviewed 0)
- configuration: strategy `parent_child`, mode `hybrid`, expansion `True`, top_k 8, dense/bm25 top-N 30/30, RRF k 60, rerank candidates 12, corpus_rank_offset {'cgi': 0, 'annexe': 20.0, 'table': 0}
- embedder `BAAI/bge-m3 [model.onnx, max_seq=512]`, reranker `BAAI/bge-reranker-v2-m3 [model_int8.onnx, max_seq=512] [memo]`
- metrics on article ids (binary relevance), bootstrap 95% CI, seed 2026
- total runtime: 5.3 s

## Overall

### all selected questions

- questions: 60 (scored on article ids: 51, must_refuse: 9)
- **hit@5 = 0.961** [95% CI 0.902–1.000]
- context hit (gold article present in the assembled context): 0.961
- refusal rate on must_refuse: 0.111; false refusals on answerable questions: 0.000
- median total latency: 59 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.745 | 0.941 | 0.961 | 0.961 |
| recall@k | 0.645 | 0.862 | 0.915 | 0.919 |
| ndcg@k | 0.745 | 0.821 | 0.844 | 0.840 |
| MRR | 0.837 | | | |

Chunk-level (on the 49 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.612 | 0.816 | 0.898 | 0.898 |
| recall@k | 0.509 | 0.706 | 0.826 | 0.830 |
| MRR | 0.722 | | | |

## Per question type

### single_article

- questions: 15 (scored on article ids: 15, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 62 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.800 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.767 | 0.967 | 1.000 | 1.000 |
| ndcg@k | 0.800 | 0.892 | 0.909 | 0.909 |
| MRR | 0.889 | | | |

Chunk-level (on the 15 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.733 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.700 | 0.967 | 1.000 | 1.000 |
| MRR | 0.856 | | | |

### multi_article

- questions: 5 (scored on article ids: 5, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 69 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.800 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.400 | 0.780 | 0.860 | 0.900 |
| ndcg@k | 0.800 | 0.829 | 0.855 | 0.879 |
| MRR | 0.900 | | | |

Chunk-level (on the 5 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.400 | 0.600 | 0.800 | 0.800 |
| recall@k | 0.400 | 0.450 | 0.700 | 0.700 |
| MRR | 0.540 | | | |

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
- median total latency: 43 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.833 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.568 | 0.761 | 0.897 | 0.897 |
| ndcg@k | 0.833 | 0.828 | 0.892 | 0.834 |
| MRR | 0.889 | | | |

Chunk-level (on the 6 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.500 | 0.667 | 1.000 | 1.000 |
| recall@k | 0.218 | 0.444 | 0.880 | 0.907 |
| MRR | 0.639 | | | |

### semantic

- questions: 8 (scored on article ids: 8, must_refuse: 0)
- **hit@5 = 0.750** [95% CI 0.500–1.000]
- context hit (gold article present in the assembled context): 0.750
- false refusals: 0.000
- median total latency: 73 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.250 | 0.625 | 0.750 | 0.750 |
| recall@k | 0.250 | 0.562 | 0.688 | 0.688 |
| ndcg@k | 0.250 | 0.456 | 0.504 | 0.504 |
| MRR | 0.463 | | | |

Chunk-level (on the 8 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.250 | 0.500 | 0.625 | 0.625 |
| recall@k | 0.250 | 0.500 | 0.625 | 0.625 |
| MRR | 0.400 | | | |

### table

- questions: 4 (scored on article ids: 4, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 60 ms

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
| recall@k | 0.411 | 0.536 | 0.661 | 0.661 |
| MRR | 1.000 | | | |

### follow_up

- questions: 5 (scored on article ids: 5, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 53 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.600 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.400 | 0.900 | 0.900 | 0.900 |
| ndcg@k | 0.600 | 0.749 | 0.749 | 0.749 |
| MRR | 0.767 | | | |

Chunk-level (on the 5 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.400 | 0.800 | 0.800 | 0.800 |
| recall@k | 0.300 | 0.605 | 0.610 | 0.619 |
| MRR | 0.567 | | | |

### out_of_scope

- questions: 5 (scored on article ids: 0, must_refuse: 5)
- **hit@5 = 0.000** [95% CI 0.000–0.000]
- context hit (gold article present in the assembled context): 0.000
- refusal rate on must_refuse: 0.000; false refusals on answerable questions: 0.000
- median total latency: 61 ms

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
- median total latency: 29 ms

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
| answerable (gold article) | top_rrf | 43 | 0.027 | 0.032 | 0.033 | 0.033 | 0.033 |
| must_refuse | top_bm25 | 8 | 2.383 | 3.500 | 4.015 | 4.926 | 8.533 |
| must_refuse | top_dense | 8 | 0.526 | 0.550 | 0.568 | 0.594 | 0.651 |
| must_refuse | top_rrf | 8 | 0.030 | 0.031 | 0.032 | 0.032 | 0.033 |

Status returned on the 9 must_refuse questions: `mixed`: 1, `not_found`: 1, `search`: 7

## Latency (ms, this configuration)

| stage | n | median | mean | p90 | max |
|---|---:|---:|---:|---:|---:|
| dense | 51 | 59 | 94 | 75 | 1828 |
| total | 60 | 59 | 83 | 78 | 1871 |
| table_lookup | 51 | 1 | 3 | 10 | 41 |
| expansion | 51 | 1 | 1 | 2 | 3 |
| bm25 | 51 | 0 | 0 | 1 | 1 |
| fusion | 51 | 0 | 0 | 0 | 0 |
| query_understanding | 60 | 0 | 0 | 0 | 0 |
| direct_access | 10 | 0 | 0 | 0 | 0 |

## Failures (gold article not in the top 5) - 2 of 51 scored questions

| id | type | status | gold | MRR | top 5 retrieved | tags |
|---|---|---|---|---:|---|---|
| P03 | semantic | `search` | 65(cgi, 1478 tok) | 0.0 | 161-quinquies:Régime incitatif applicable  / 63:Exonérations / 247:Dates d'effet et disposition / 70-bis:Définition des autres revenu / 96:Détermination de la base imp | gold_is_cited_by_a_retrieved_article,retrieved_an_article_cited_by_the_gold |
| P04 | semantic | `search` | 232(cgi, 3531 tok) | 0.0 | 221-bis:Procédures de dépôt de la dé / 216:Examen de l'ensemble de la s / 226:La commission nationale du r / 247:Dates d'effet et disposition / 176:Recouvrement par paiement sp | gold_is_cited_by_a_retrieved_article,long_article,retrieved_an_article_cited_by_the_gold |

Failure tags: `gold_is_cited_by_a_retrieved_article` × 2, `retrieved_an_article_cited_by_the_gold` × 2, `long_article` × 1

