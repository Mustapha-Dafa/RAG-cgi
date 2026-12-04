# Step 7a - retrieval evaluation (test)

- run at: 2026-12-01 18:48:48  — **final run on the frozen split**
- questions: 60 on `test` (validated 120/120, human-reviewed 0)
- configuration: strategy `parent_child`, mode `hybrid_rerank`, expansion `True`, top_k 8, dense/bm25 top-N 30/30, RRF k 60, rerank candidates 12
- embedder `BAAI/bge-m3 [model.onnx, max_seq=512]`, reranker `BAAI/bge-reranker-v2-m3 [model_int8.onnx, max_seq=512] [memo]`
- metrics on article ids (binary relevance), bootstrap 95% CI, seed 2026
- total runtime: 415.8 s

## Overall

### all selected questions

- questions: 60 (scored on article ids: 52, must_refuse: 8)
- **hit@5 = 0.962** [95% CI 0.904–1.000]
- context hit (gold article present in the assembled context): 0.962
- refusal rate on must_refuse: 0.250; false refusals on answerable questions: 0.000
- median total latency: 8453 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.827 | 0.962 | 0.962 | 0.981 |
| recall@k | 0.721 | 0.913 | 0.933 | 0.952 |
| ndcg@k | 0.827 | 0.886 | 0.890 | 0.897 |
| MRR | 0.888 | | | |

Chunk-level (on the 50 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.760 | 0.880 | 0.920 | 0.960 |
| recall@k | 0.634 | 0.830 | 0.880 | 0.927 |
| MRR | 0.830 | | | |

## Per question type

### single_article

- questions: 15 (scored on article ids: 15, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 8621 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.800 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.767 | 1.000 | 1.000 | 1.000 |
| ndcg@k | 0.800 | 0.926 | 0.926 | 0.926 |
| MRR | 0.900 | | | |

Chunk-level (on the 15 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.800 | 0.933 | 1.000 | 1.000 |
| recall@k | 0.733 | 0.900 | 1.000 | 1.000 |
| MRR | 0.883 | | | |

### multi_article

- questions: 5 (scored on article ids: 5, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 7278 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 1.000 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.450 | 0.850 | 0.900 | 0.900 |
| ndcg@k | 1.000 | 0.923 | 0.923 | 0.923 |
| MRR | 1.000 | | | |

Chunk-level (on the 5 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.800 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.650 | 0.950 | 1.000 | 1.000 |
| MRR | 0.900 | | | |

### direct_access

- questions: 7 (scored on article ids: 7, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 0 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 1.000 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.929 | 1.000 | 1.000 | 1.000 |
| ndcg@k | 1.000 | 1.000 | 1.000 | 1.000 |
| MRR | 1.000 | | | |

Chunk-level (on the 7 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.857 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.717 | 0.859 | 0.859 | 0.859 |
| MRR | 0.905 | | | |

### keyword

- questions: 6 (scored on article ids: 6, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 8554 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 1.000 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.792 | 0.958 | 1.000 | 1.000 |
| ndcg@k | 1.000 | 1.000 | 0.997 | 0.997 |
| MRR | 1.000 | | | |

Chunk-level (on the 6 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 1.000 | 1.000 | 1.000 | 1.000 |
| recall@k | 0.736 | 0.875 | 0.972 | 1.000 |
| MRR | 1.000 | | | |

### semantic

- questions: 8 (scored on article ids: 8, must_refuse: 0)
- **hit@5 = 0.750** [95% CI 0.375–1.000]
- context hit (gold article present in the assembled context): 0.750
- false refusals: 0.000
- median total latency: 8884 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.250 | 0.750 | 0.750 | 0.875 |
| recall@k | 0.188 | 0.562 | 0.625 | 0.750 |
| ndcg@k | 0.250 | 0.444 | 0.473 | 0.518 |
| MRR | 0.458 | | | |

Chunk-level (on the 8 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.250 | 0.500 | 0.625 | 0.750 |
| recall@k | 0.250 | 0.500 | 0.521 | 0.667 |
| MRR | 0.406 | | | |

### table

- questions: 4 (scored on article ids: 4, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 5166 ms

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
| recall@k | 0.500 | 1.000 | 1.000 | 1.000 |
| MRR | 1.000 | | | |

### follow_up

- questions: 5 (scored on article ids: 5, must_refuse: 0)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- false refusals: 0.000
- median total latency: 8795 ms

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 1.000 | 1.000 | 1.000 | 1.000 |
| recall@k | 1.000 | 1.000 | 1.000 | 1.000 |
| ndcg@k | 1.000 | 1.000 | 1.000 | 1.000 |
| MRR | 1.000 | | | |

Chunk-level (on the 5 question(s) with chunk gold):

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.800 | 0.800 | 0.800 | 1.000 |
| recall@k | 0.800 | 0.800 | 0.800 | 1.000 |
| MRR | 0.829 | | | |

### out_of_scope

- questions: 5, none with a gold article (must_refuse: 5): Hit/Recall/MRR are undefined here
- refusal rate: 0.000 (the rest reach the search stages and are scored by the distribution below)
- median total latency: 10072 ms

### trap

- questions: 5 (scored on article ids: 2, must_refuse: 3)
- **hit@5 = 1.000** [95% CI 1.000–1.000]
- context hit (gold article present in the assembled context): 1.000
- refusal rate on must_refuse: 0.667; false refusals on answerable questions: 0.000
- median total latency: 0 ms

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
| answerable (gold article) | top_bm25 | 42 | 3.349 | 4.751 | 6.443 | 8.241 | 13.979 |
| answerable (gold article) | top_dense | 42 | 0.479 | 0.617 | 0.662 | 0.707 | 0.742 |
| answerable (gold article) | top_rerank | 42 | -3.091 | 1.596 | 2.926 | 5.245 | 7.098 |
| answerable (gold article) | top_rrf | 42 | 0.015 | 0.030 | 0.032 | 0.033 | 0.033 |
| must_refuse | top_bm25 | 6 | 2.997 | 3.011 | 4.021 | 6.236 | 6.312 |
| must_refuse | top_dense | 6 | 0.522 | 0.558 | 0.558 | 0.616 | 0.675 |
| must_refuse | top_rerank | 5 | -7.225 | -4.382 | -2.589 | -1.554 | -1.362 |
| must_refuse | top_rrf | 6 | 0.000 | 0.016 | 0.016 | 0.029 | 0.030 |

Status returned on the 8 must_refuse questions: `not_found`: 2, `search`: 6

## Latency (ms, this configuration)

| stage | n | median | mean | p90 | max |
|---|---:|---:|---:|---:|---:|
| rerank | 48 | 8551 | 8530 | 11034 | 15658 |
| total | 60 | 8453 | 6925 | 11113 | 15871 |
| dense | 48 | 79 | 121 | 94 | 1925 |
| table_lookup | 48 | 1 | 3 | 10 | 32 |
| expansion | 48 | 1 | 1 | 2 | 4 |
| bm25 | 48 | 1 | 1 | 1 | 1 |
| fusion | 48 | 0 | 0 | 0 | 0 |
| query_understanding | 60 | 0 | 0 | 0 | 0 |
| direct_access | 12 | 0 | 0 | 0 | 1 |

## Failures (gold article not in the top 5) - 2 of 52 scored questions

| id | type | status | gold | MRR | top 5 retrieved | tags |
|---|---|---|---|---:|---|---|
| P08 | semantic | `search` | 61(cgi, 888 tok) | 0.167 | 131:Base imposable / 64:Détermination du revenu fonc / 15-ter:Produits de location / 62:Exclusion du champ d'applica / 63:Exonérations | gold_is_cited_by_a_retrieved_article,retrieved_an_article_cited_by_the_gold |
| P10 | semantic | `search` | 40(cgi, 1146 tok); 41(cgi, 300 tok); 43(cgi, 682 tok) | 0.0 | 39:Conditions d'application du  / 221-bis:Procédures de dépôt de la dé / 44:Dates d'option / 38:Détermination du résultat ne / 144:Cotisation minimale | gold_is_cited_by_a_retrieved_article,multi_gold,retrieved_an_article_cited_by_the_gold |

Failure tags: `gold_is_cited_by_a_retrieved_article` × 2, `retrieved_an_article_cited_by_the_gold` × 2, `multi_gold` × 1

