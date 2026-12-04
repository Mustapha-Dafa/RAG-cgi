"""Step 7a: metrics, dataset integrity, and the review tooling."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import build_questions as bq  # noqa: E402
from eval import review  # noqa: E402
from eval.metrics import (aggregate, bootstrap_ci, dedup, hit_at_k, ndcg_at_k,  # noqa: E402
                          precision_at_k, quantiles, question_metrics, recall_at_k,
                          reciprocal_rank)

QUESTIONS = ROOT / "eval" / "questions.jsonl"


# ======================================================================================
# Metrics
# ======================================================================================
def test_hit_and_recall():
    ranked = ["a", "b", "c", "d"]
    assert hit_at_k(ranked, {"c"}, 3) == 1.0
    assert hit_at_k(ranked, {"c"}, 2) == 0.0
    assert hit_at_k(ranked, {"z"}, 4) == 0.0
    assert recall_at_k(ranked, {"a", "c"}, 3) == 1.0
    assert recall_at_k(ranked, {"a", "z"}, 4) == 0.5
    assert recall_at_k(ranked, set(), 4) == 0.0


def test_precision_at_k():
    assert precision_at_k(["a", "b"], {"a"}, 2) == 0.5
    assert precision_at_k(["a", "b"], {"a"}, 0) == 0.0


def test_reciprocal_rank():
    assert reciprocal_rank(["a", "b", "c"], {"a"}) == 1.0
    assert reciprocal_rank(["a", "b", "c"], {"b"}) == 0.5
    assert reciprocal_rank(["a", "b", "c"], {"c"}) == pytest.approx(1 / 3)
    assert reciprocal_rank(["a"], {"z"}) == 0.0
    assert reciprocal_rank([], {"a"}) == 0.0


def test_ndcg_is_1_when_all_gold_comes_first():
    assert ndcg_at_k(["a", "b", "c"], {"a", "b"}, 3) == pytest.approx(1.0)
    assert ndcg_at_k(["c", "a", "b"], {"a", "b"}, 3) < 1.0
    assert ndcg_at_k(["a", "b"], set(), 2) == 0.0
    # a single gold id at rank 2: 1/log2(3) over the ideal 1/log2(2)
    assert ndcg_at_k(["x", "a"], {"a"}, 2) == pytest.approx(1 / 1.5849625007, rel=1e-6)


def test_dedup_keeps_the_first_occurrence():
    assert dedup(["a", "b", "a", "c", "b"]) == ["a", "b", "c"]


def test_question_metrics_shape():
    m = question_metrics(["a", "b"], {"b"}, ks=(1, 3))
    assert m["hit@1"] == 0.0 and m["hit@3"] == 1.0 and m["mrr"] == 0.5
    assert set(m) == {"mrr", "hit@1", "recall@1", "ndcg@1", "hit@3", "recall@3", "ndcg@3"}


def test_aggregate_macro_averages():
    assert aggregate([{"hit@1": 1.0}, {"hit@1": 0.0}]) == {"hit@1": 0.5}
    assert aggregate([]) == {}


def test_bootstrap_ci_is_deterministic_and_brackets_the_mean():
    values = [1.0] * 7 + [0.0] * 3
    lo, hi = bootstrap_ci(values, n_boot=500, seed=2026)
    assert lo <= 0.7 <= hi
    assert (lo, hi) == bootstrap_ci(values, n_boot=500, seed=2026)
    assert bootstrap_ci([1.0], seed=1) == (1.0, 1.0)
    assert bootstrap_ci([], seed=1) == (0.0, 0.0)


def test_bootstrap_ci_narrows_with_more_data():
    small = bootstrap_ci([1.0, 0.0] * 5, n_boot=400, seed=2026)
    large = bootstrap_ci([1.0, 0.0] * 100, n_boot=400, seed=2026)
    assert (large[1] - large[0]) < (small[1] - small[0])


def test_quantiles():
    q = quantiles([0.0, 1.0, 2.0, 3.0, 4.0])
    assert q["p0"] == 0.0 and q["p50"] == 2.0 and q["p100"] == 4.0


# ======================================================================================
# Dataset
# ======================================================================================
@pytest.fixture(scope="module")
def dataset():
    if not QUESTIONS.exists():
        pytest.skip("eval/questions.jsonl not built")
    with open(QUESTIONS, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


@pytest.fixture(scope="module")
def corpus():
    return bq.load_corpus()


def test_dataset_size_and_splits(dataset):
    assert 80 <= len(dataset) <= 120
    assert {r["split"] for r in dataset} == {"dev", "test"}
    dev = sum(r["split"] == "dev" for r in dataset)
    assert abs(dev - len(dataset) / 2) <= 2            # stratified 50/50


def test_every_type_is_covered_with_both_splits(dataset):
    for type_ in bq.TYPES:
        rs = [r for r in dataset if r["type"] == type_]
        assert rs, f"no question of type {type_}"
        assert {r["split"] for r in rs} == {"dev", "test"}, type_


def test_ids_are_unique(dataset):
    ids = [r["id"] for r in dataset]
    assert len(set(ids)) == len(ids)


def test_schema_of_every_record(dataset):
    required = {"id", "split", "question", "type", "gold_articles", "gold_chunks",
                "reference_answer", "must_refuse", "history", "notes", "validated",
                "human_reviewed", "evidence", "impot", "pages"}
    for rec in dataset:
        assert required <= set(rec), rec["id"]
        assert rec["type"] in bq.TYPES
        assert isinstance(rec["gold_articles"], list)
        assert isinstance(rec["gold_chunks"], dict)
        assert rec["question"].strip()


def test_must_refuse_questions_have_no_gold(dataset):
    for rec in dataset:
        if rec["must_refuse"]:
            assert rec["gold_articles"] == [], rec["id"]
        else:
            assert rec["gold_articles"], rec["id"]


def test_gold_ids_exist_and_evidence_matches(dataset, corpus):
    parents, _ = corpus["article"]
    for rec in dataset:
        for pid in rec["gold_articles"]:
            assert pid in parents, f"{rec['id']}: unknown gold {pid}"
        if rec["evidence"]:
            needle = bq.norm(rec["evidence"])
            found = any(needle in bq.haystack(parents[pid]) for pid in rec["gold_articles"])
            assert found, f"{rec['id']}: evidence not in its gold article"


def test_repealed_and_missing_article_traps_are_real(dataset, corpus):
    parents, _ = corpus["article"]
    traps = [r for r in dataset if r["type"] == "trap"]
    assert traps
    for rec in traps:
        if rec.get("expected_status"):
            for pid in rec["gold_articles"]:
                assert parents[pid]["statut"] == rec["expected_status"], rec["id"]
        if rec.get("trap_kind") == "missing_article":
            assert rec["must_refuse"] and not rec["gold_articles"], rec["id"]


def test_out_of_scope_absent_terms_really_are_absent(dataset, corpus):
    parents, _ = corpus["article"]
    whole = " ".join(bq.haystack(p) for p in parents.values()).lower()
    checked = 0
    for rec in dataset:
        for term in rec.get("absent_terms") or []:
            assert term.lower() not in whole, f"{rec['id']}: {term!r} is in the corpus"
            checked += 1
    assert checked > 0


def test_follow_ups_have_history_and_others_do_not(dataset):
    for rec in dataset:
        if rec["type"] == "follow_up":
            assert len(rec["history"]) >= 2, rec["id"]
            assert rec["history"][0]["role"] == "user"
        else:
            assert rec["history"] == [], rec["id"]


def test_gold_chunks_are_consistent_with_the_strategies(dataset, corpus):
    for rec in dataset:
        for strategy, ids in rec["gold_chunks"].items():
            assert strategy in corpus
            _, by_parent = corpus[strategy]
            known = {c["chunk_id"] for pid in rec["gold_articles"]
                     for c in by_parent.get(pid, [])}
            assert set(ids) <= known, rec["id"]


def test_all_records_are_mechanically_validated(dataset):
    assert all(r["validated"] for r in dataset)


def test_builder_is_reproducible(tmp_path, corpus):
    """Running the builder twice gives the same file (same seed, same checks)."""
    records, problems = bq.verify(bq.SPECS, corpus)
    assert problems == []
    bq.assign_splits(records)
    again, _ = bq.verify(bq.SPECS, corpus)
    bq.assign_splits(again)
    assert [(r["id"], r["split"]) for r in records] == [(r["id"], r["split"]) for r in again]


# ======================================================================================
# Review tooling
# ======================================================================================
def test_recheck_flags_a_broken_gold_label(dataset, corpus):
    parents, _ = corpus["article"]
    rec = dict(next(r for r in dataset if r["evidence"] and r["gold_articles"]))
    rec["gold_articles"] = ["300"] if rec["gold_articles"] != ["300"] else ["1"]
    problems = review.recheck(rec, parents)
    assert problems and not rec["validated"]


def test_recheck_accepts_the_shipped_dataset(dataset, corpus):
    parents, _ = corpus["article"]
    for rec in [dict(r) for r in dataset]:
        assert review.recheck(rec, parents) == [], rec["id"]


def test_review_sheet_is_written(dataset, corpus, tmp_path):
    parents, _ = corpus["article"]
    path = review.sheet(dataset, parents, tmp_path / "sheet.md")
    text = path.read_text(encoding="utf-8")
    assert "# Step 7a - review sheet" in text
    for rec in dataset[:5]:
        assert rec["id"] in text


def test_review_write_is_atomic_and_round_trips(dataset, tmp_path):
    path = tmp_path / "q.jsonl"
    review.write_questions(dataset, path)
    assert review.read_questions(path) == dataset


def test_stats_counts_match(dataset):
    out = review.stats(dataset)
    assert str(len(dataset)) in out
    assert "human_reviewed" not in out          # the table header uses "reviewed"
    assert "reviewed" in out
