# Step 6 layer 1 - refusal threshold on `dev`

- source: `eval/reports/per_question_dev.csv` (60 questions)
- score swept: **top_rerank** (top-1 of that stage)
- false-refusal budget: 5%

9 question(s) never reach the threshold because direct access settles them before any search: `direct` × 8, `not_found` × 1

Of those, 1 are must_refuse questions already refused deterministically (a non-existent article id), and 8 are answered from `parents.jsonl` with no LLM call at all.

## Sweep on `top_rerank`

51 questions reach the search stages: 8 must_refuse, 41 answerable with the gold article retrieved, 2 answerable with the gold article missed.

| threshold | caught (must_refuse) | false refusals | salvaged (missed gold) |
|---:|---:|---:|---:|
| -4.94 | 0/8 | 0/41 | 0/2 |
| -4.38 | 1/8 | 0/41 | 0/2 |
| -3.82 | 2/8 | 0/41 | 0/2 |
| -3.26 | 3/8 | 0/41 | 0/2 |
| -2.70 | 3/8 | 1/41 | 0/2 |
| -2.14 | 3/8 | 1/41 | 0/2 |
| -1.58 | 5/8 | 1/41 | 0/2 |
| -1.02 | 5/8 | 2/41 | 0/2 |
| -0.46 | 5/8 | 3/41 | 0/2 |
| 0.10 | 5/8 | 3/41 | 0/2 |
| 0.66 | 5/8 | 5/41 | 2/2 |
| 1.22 | 5/8 | 7/41 | 2/2 |
| 1.78 | 6/8 | 9/41 | 2/2 |
| 2.34 | 7/8 | 11/41 | 2/2 |
| 2.90 | 8/8 | 12/41 | 2/2 |
| 3.46 | 8/8 | 15/41 | 2/2 |
| 4.02 | 8/8 | 19/41 | 2/2 |
| 4.58 | 8/8 | 22/41 | 2/2 |
| 5.14 | 8/8 | 29/41 | 2/2 |
| 5.70 | 8/8 | 32/41 | 2/2 |
| 6.26 | 8/8 | 34/41 | 2/2 |
| 6.82 | 8/8 | 39/41 | 2/2 |
| 7.38 | 8/8 | 40/41 | 2/2 |
| 7.94 | 8/8 | 40/41 | 2/2 |
| 8.50 | 8/8 | 40/41 | 2/2 |

## Recommended threshold

**top_rerank < -1.58 -> refuse before calling the LLM.**

- catches 5 of 8 must_refuse questions that reach the search stages
- refuses 1 of 41 answerable questions whose gold article *was* retrieved (2.4%, budget 5%)
- also refuses 0 of 2 answerable questions whose gold article was missed, where refusing is the better outcome

## Separation of the other stage scores

| score | must_refuse median | answerable median | overlap |
|---|---:|---:|---|
| top_rerank | -1.721 | 4.168 | no (must_refuse max 2.857 vs answerable p50 4.168) |
| top_dense | 0.568 | 0.670 | no (must_refuse max 0.651 vs answerable p50 0.670) |
| top_bm25 | 4.015 | 7.557 | yes (must_refuse max 8.533 vs answerable p50 7.557) |

