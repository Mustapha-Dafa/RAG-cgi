"""Step 7a - evaluate retrieval on eval/questions.jsonl. One command, several outputs.

    python eval/evaluate_retrieval.py                      # default config on dev
    python eval/evaluate_retrieval.py --ablation           # + the switch grid (dev only)
    python eval/evaluate_retrieval.py --split test --final # the one allowed test run
    python eval/evaluate_retrieval.py --split dev --mode bm25 --strategy article
    python eval/evaluate_retrieval.py --embedding-backend hash --rerank-backend lexical  # offline

Writes, under ``eval/reports/``:

    retrieval_eval_<split>.md      metrics per type, latency, refusal scores, failures
    ablation_<split>.csv / .md     one row per configuration (if --ablation)
    per_question_<split>.csv       one row per question, for inspection

Rules of the exercise, enforced here:

* only questions with ``validated: true`` count (the count is printed and reported);
* ``must_refuse`` questions are excluded from Hit/Recall/MRR (they have no gold article)
  and reported separately as a score distribution, so a refusal threshold can be
  calibrated later;
* the ablation grid runs on ``dev``; running it on ``test`` needs ``--allow-test-grid``
  and is marked in the report as a protocol violation;
* bootstrap confidence intervals (percentile, fixed seed) are printed next to every
  headline number, with the question counts, so small differences are not over-read;
* no LLM judges anything: the labels come from the dataset, the metrics from ranked ids.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.metrics import (aggregate, bootstrap_ci, dedup, quantiles,  # noqa: E402
                          question_metrics)
from src.retrieval.config import RetrievalSettings  # noqa: E402
from src.retrieval.rerank import MemoReranker, make_reranker  # noqa: E402
from src.retrieval.retrieve import Retriever  # noqa: E402

QUESTIONS = ROOT / "eval" / "questions.jsonl"
REPORTS = ROOT / "eval" / "reports"
KS = (1, 3, 5, 10)
PRIMARY = "hit@5"                       # the metric the recommendation is based on
BOOT_SEED = 2026
TYPES_ORDER = ("single_article", "multi_article", "direct_access", "keyword", "semantic",
               "table", "follow_up", "out_of_scope", "trap")

# The grid asked for in step 7a: 4 modes x 2 strategies x expansion on/off.
GRID_MODES = ("dense", "bm25", "hybrid", "hybrid_rerank")
GRID_STRATEGIES = ("article", "parent_child")
GRID_EXPANSION = (True, False)


# ======================================================================================
@dataclass
class QResult:
    """What one question produced under one configuration."""

    qid: str
    type: str
    split: str
    must_refuse: bool
    gold: list[str]
    gold_chunks: list[str]
    status: str
    ranked_articles: list[str] = field(default_factory=list)
    ranked_chunks: list[str] = field(default_factory=list)
    context_articles: list[str] = field(default_factory=list)
    refused: bool = False
    scores: dict[str, float] = field(default_factory=dict)
    latency_ms: dict[str, float] = field(default_factory=dict)
    metrics: dict[str, float] = field(default_factory=dict)
    chunk_metrics: dict[str, float] = field(default_factory=dict)
    context_hit: float = 0.0
    rewritten: str = ""


def ranked_ids(result) -> tuple[list[str], list[str]]:
    """Ranked article ids and chunk ids of one retrieval result.

    Direct access and "not found" short-circuit the search, so the ranked list falls back
    to the context blocks: that is what the generator would see, and it keeps direct-access
    questions comparable with searched ones.
    """
    # a direct (or mixed) request puts the article asked for first, before any search hit
    direct = [p for p in result.pieces if p.from_hit == "direct"]
    articles = dedup([p.parent_id for p in direct]
                     + [(h.payload or {}).get("parent_id") or "" for h in result.hits])
    chunks = dedup([c for p in direct for c in (p.chunk_ids or [])]
                   + [h.chunk_id for h in result.hits])
    if not articles:                       # no hits and no direct piece: fall back to the context
        articles = dedup([p.parent_id for p in result.pieces])
        chunks = dedup([c for p in result.pieces for c in (p.chunk_ids or [])])
    return [a for a in articles if a], chunks


def top_scores(result) -> dict[str, float]:
    """Top-1 score of each stage - the input of a future refusal threshold."""
    out: dict[str, float] = {}
    for stage in ("dense", "bm25"):
        st = result.trace.stage(stage)
        if st and st.results:
            out[f"top_{stage}"] = float(st.results[0].get("score", 0.0))
    if result.hits:
        best = result.hits[0]
        if best.rerank_score is not None:
            out["top_rerank"] = float(best.rerank_score)
        out["top_rrf"] = float(best.score)
    return out


def evaluate_question(retriever: Retriever, q: dict, overrides: dict, strategy: str) -> QResult:
    res = retriever.retrieve(q["question"], q["history"] or None, **overrides)
    articles, chunks = ranked_ids(res)
    gold_chunks = (q.get("gold_chunks") or {}).get(strategy) or []
    out = QResult(
        qid=q["id"], type=q["type"], split=q["split"], must_refuse=q["must_refuse"],
        gold=q["gold_articles"], gold_chunks=gold_chunks, status=res.status,
        ranked_articles=articles, ranked_chunks=chunks,
        context_articles=[p.parent_id for p in res.pieces],
        refused=res.status in ("not_found", "empty"),
        scores=top_scores(res), latency_ms=res.trace.timings_ms(),
        rewritten=res.query_used if res.query_used != q["question"] else "",
    )
    if q["gold_articles"]:
        out.metrics = question_metrics(articles, q["gold_articles"], KS)
        out.context_hit = 1.0 if set(q["gold_articles"]) & set(out.context_articles) else 0.0
        if gold_chunks:
            out.chunk_metrics = question_metrics(dedup(chunks), gold_chunks, KS)
    return out


# ======================================================================================
def run_config(retriever: Retriever, questions: list[dict], *, strategy: str, mode: str,
               expansion: bool, extra: dict | None = None, log=print) -> list[QResult]:
    overrides = {"strategy": strategy, "mode": mode, "expansion__enabled": expansion,
                 "rerank__enabled": mode == "hybrid_rerank", **(extra or {})}
    t0 = time.perf_counter()
    out = [evaluate_question(retriever, q, overrides, strategy) for q in questions]
    log(f"  {strategy:13s} {mode:14s} expansion={str(expansion):5s} "
        f"{len(questions)} questions in {time.perf_counter() - t0:.1f}s")
    return out


def summarise(results: list[QResult], *, label: str = "") -> dict:
    scored = [r for r in results if r.gold]
    per_q = [r.metrics for r in scored]
    agg = aggregate(per_q)
    chunk_scored = [r for r in scored if r.chunk_metrics]
    refuse = [r for r in results if r.must_refuse]
    answerable = [r for r in results if not r.must_refuse]
    primary = [r.metrics.get(PRIMARY, 0.0) for r in scored]
    lo, hi = bootstrap_ci(primary, seed=BOOT_SEED)
    return {
        "label": label,
        "n_questions": len(results),
        "n_scored": len(scored),
        "metrics": agg,
        "primary": agg.get(PRIMARY, 0.0),
        "primary_ci": (lo, hi),
        "ci": {m: bootstrap_ci([r.metrics.get(m, 0.0) for r in scored], seed=BOOT_SEED)
               for m in (f"hit@{KS[0]}", PRIMARY, "mrr", f"recall@{KS[2]}")},
        "chunk_metrics": aggregate([r.chunk_metrics for r in chunk_scored]),
        "n_chunk_scored": len(chunk_scored),
        "context_hit": sum(r.context_hit for r in scored) / len(scored) if scored else 0.0,
        "refusal_rate_on_must_refuse": (sum(r.refused for r in refuse) / len(refuse)
                                        if refuse else 0.0),
        "false_refusal_rate": (sum(r.refused for r in answerable) / len(answerable)
                               if answerable else 0.0),
        "n_must_refuse": len(refuse),
        "latency_ms_total_median": statistics.median(
            [r.latency_ms.get("total", 0.0) for r in results]) if results else 0.0,
    }


def by_type(results: list[QResult]) -> dict[str, dict]:
    out = {}
    for type_ in TYPES_ORDER:
        rs = [r for r in results if r.type == type_]
        if rs:
            out[type_] = summarise(rs, label=type_)
    return out


# ======================================================================================
def failure_rows(results: list[QResult], parents: dict, k: int = 5) -> list[dict]:
    """Questions whose gold article is not in the top k, with diagnostics."""
    rows = []
    for r in results:
        if not r.gold or r.metrics.get(f"hit@{k}", 0.0):
            continue
        gold_info = []
        for pid in r.gold:
            p = parents.get(pid) or {}
            gold_info.append(f"{pid}({p.get('corpus')}, {p.get('n_tokens')} tok)")
        retrieved = []
        for pid in r.ranked_articles[:k]:
            p = parents.get(pid) or {}
            retrieved.append(f"{pid}:{(p.get('intitule') or '')[:28]}")
        tags = []
        if any((parents.get(pid) or {}).get("corpus") == "table" for pid in r.gold):
            tags.append("table")
        if any(int((parents.get(pid) or {}).get("n_tokens") or 0) > 1500 for pid in r.gold):
            tags.append("long_article")
        if any(int((parents.get(pid) or {}).get("n_tokens") or 0) < 120 for pid in r.gold):
            tags.append("short_article")
        if len(r.gold) > 1:
            tags.append("multi_gold")
        if r.rewritten:
            tags.append("rewritten")
        cited_by_gold = {x for g in r.gold for x in ((parents.get(g) or {}).get("renvois") or [])}
        if cited_by_gold & set(r.ranked_articles[:k]):
            tags.append("retrieved_an_article_cited_by_the_gold")
        cited_by_retrieved = {x for pid in r.ranked_articles[:k]
                              for x in ((parents.get(pid) or {}).get("renvois") or [])}
        if set(r.gold) & cited_by_retrieved:
            tags.append("gold_is_cited_by_a_retrieved_article")
        rows.append({"id": r.qid, "type": r.type, "status": r.status,
                     "gold": "; ".join(gold_info), "mrr": round(r.metrics.get("mrr", 0.0), 3),
                     "top_k": " | ".join(retrieved) or "(nothing)",
                     "tags": ",".join(sorted(set(tags))) or "-"})
    return rows


# ======================================================================================
def md_metrics_table(summary: dict, title: str) -> list[str]:
    m = summary["metrics"]
    if not summary["n_scored"]:
        # a group with no gold article at all (out_of_scope): ranking metrics are undefined,
        # printing zeros would read as "it failed" when there is nothing to rank against
        return [f"### {title}", "",
                f"- questions: {summary['n_questions']}, none with a gold article "
                f"(must_refuse: {summary['n_must_refuse']}): Hit/Recall/MRR are undefined here",
                f"- refusal rate: {summary['refusal_rate_on_must_refuse']:.3f} "
                f"(the rest reach the search stages and are scored by the distribution below)",
                f"- median total latency: {summary['latency_ms_total_median']:.0f} ms", ""]
    w = [f"### {title}", "",
         f"- questions: {summary['n_questions']} "
         f"(scored on article ids: {summary['n_scored']}, "
         f"must_refuse: {summary['n_must_refuse']})",
         f"- **{PRIMARY} = {summary['primary']:.3f}** "
         f"[95% CI {summary['primary_ci'][0]:.3f}–{summary['primary_ci'][1]:.3f}]",
         f"- context hit (gold article present in the assembled context): "
         f"{summary['context_hit']:.3f}",
         (f"- refusal rate on must_refuse: {summary['refusal_rate_on_must_refuse']:.3f}; "
          f"false refusals on answerable questions: {summary['false_refusal_rate']:.3f}"
          if summary["n_must_refuse"] or summary["false_refusal_rate"] else
          f"- false refusals: {summary['false_refusal_rate']:.3f}"),
         f"- median total latency: {summary['latency_ms_total_median']:.0f} ms", "",
         "| metric | " + " | ".join(f"k={k}" for k in KS) + " |",
         "|---|" + "---:|" * len(KS)]
    for name in ("hit", "recall", "ndcg"):
        w.append(f"| {name}@k | " + " | ".join(f"{m.get(f'{name}@{k}', 0):.3f}" for k in KS) + " |")
    w.append(f"| MRR | {m.get('mrr', 0):.3f} |" + " |" * (len(KS) - 1))
    w.append("")
    if summary["n_chunk_scored"]:
        cm = summary["chunk_metrics"]
        w += [f"Chunk-level (on the {summary['n_chunk_scored']} question(s) with chunk gold):", "",
              "| metric | " + " | ".join(f"k={k}" for k in KS) + " |",
              "|---|" + "---:|" * len(KS)]
        for name in ("hit", "recall"):
            w.append(f"| {name}@k | "
                     + " | ".join(f"{cm.get(f'{name}@{k}', 0):.3f}" for k in KS) + " |")
        w.append(f"| MRR | {cm.get('mrr', 0):.3f} |" + " |" * (len(KS) - 1))
        w.append("")
    return w


def md_refusal_scores(results: list[QResult]) -> list[str]:
    """Score distribution: answerable vs must_refuse, for threshold calibration."""
    w = ["## Refusal calibration - top-1 score distribution", "",
         "Per group, the quantiles of the best score of each stage. A refusal threshold "
         "(step 5/6) can be read off these two distributions; nothing is thresholded here.", ""]
    groups = {"answerable (gold article)": [r for r in results if r.gold],
              "must_refuse": [r for r in results if r.must_refuse]}
    keys = sorted({k for r in results for k in r.scores})
    if not keys:
        return w + ["_no stage scores (direct access only)_", ""]
    w += ["| group | score | n | min | p25 | median | p75 | max |",
          "|---|---|---:|---:|---:|---:|---:|---:|"]
    for name, rs in groups.items():
        for key in keys:
            vals = [r.scores[key] for r in rs if key in r.scores]
            if not vals:
                continue
            q = quantiles(vals)
            w.append(f"| {name} | {key} | {len(vals)} | {q['p0']:.3f} | {q['p25']:.3f} | "
                     f"{q['p50']:.3f} | {q['p75']:.3f} | {q['p100']:.3f} |")
    w.append("")
    statuses = {}
    for r in results:
        if r.must_refuse:
            statuses[r.status] = statuses.get(r.status, 0) + 1
    w += [f"Status returned on the {sum(statuses.values())} must_refuse questions: "
          + ", ".join(f"`{k}`: {v}" for k, v in sorted(statuses.items())), ""]
    return w


def write_per_question_csv(results: list[QResult], path: Path) -> None:
    fields = ["id", "type", "split", "status", "must_refuse", "gold", "ranked_top10",
              "hit@1", "hit@5", "recall@5", "mrr", "ndcg@5", "context_hit", "refused",
              "top_dense", "top_bm25", "top_rerank", "latency_ms", "rewritten"]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, delimiter=";")
        writer.writeheader()
        for r in results:
            writer.writerow({
                "id": r.qid, "type": r.type, "split": r.split, "status": r.status,
                "must_refuse": int(r.must_refuse), "gold": "|".join(r.gold),
                "ranked_top10": "|".join(r.ranked_articles[:10]),
                "hit@1": r.metrics.get("hit@1", ""), "hit@5": r.metrics.get("hit@5", ""),
                "recall@5": r.metrics.get("recall@5", ""), "mrr": r.metrics.get("mrr", ""),
                "ndcg@5": r.metrics.get("ndcg@5", ""), "context_hit": r.context_hit,
                "refused": int(r.refused), "top_dense": r.scores.get("top_dense", ""),
                "top_bm25": r.scores.get("top_bm25", ""),
                "top_rerank": r.scores.get("top_rerank", ""),
                "latency_ms": round(r.latency_ms.get("total", 0.0), 1),
                "rewritten": r.rewritten})


def write_ablation(rows: list[dict], split: str) -> tuple[Path, list[str]]:
    csv_path = REPORTS / f"ablation_{split}.csv"
    fields = ["strategy", "mode", "expansion", "n_scored", PRIMARY, "ci_low", "ci_high",
              "hit@1", "hit@3", "hit@10", "recall@5", "mrr", "ndcg@5", "context_hit",
              "chunk_hit@5", "refusal_rate_must_refuse", "false_refusal_rate",
              "median_latency_ms", "seconds"]
    with open(csv_path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, delimiter=";")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})
    md = ["| strategy | mode | expansion | " + PRIMARY + " (95% CI) | hit@1 | hit@10 | "
          "recall@5 | MRR | nDCG@5 | context hit | chunk hit@5 | median ms |",
          "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in sorted(rows, key=lambda r: -r[PRIMARY]):
        md.append(f"| {row['strategy']} | {row['mode']} | {row['expansion']} | "
                  f"{row[PRIMARY]:.3f} [{row['ci_low']:.3f}–{row['ci_high']:.3f}] | "
                  f"{row['hit@1']:.3f} | {row['hit@10']:.3f} | {row['recall@5']:.3f} | "
                  f"{row['mrr']:.3f} | {row['ndcg@5']:.3f} | {row['context_hit']:.3f} | "
                  f"{row['chunk_hit@5']:.3f} | {row['median_latency_ms']:.0f} |")
    return csv_path, md


# ======================================================================================
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--questions", default=str(QUESTIONS))
    ap.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    ap.add_argument("--config", default=None)
    ap.add_argument("--index-dir", default=None)
    ap.add_argument("--strategy", choices=GRID_STRATEGIES, default=None)
    ap.add_argument("--mode", choices=GRID_MODES, default=None)
    ap.add_argument("--no-expansion", action="store_true")
    ap.add_argument("--embedding-backend", choices=["onnx", "hash"], default=None)
    ap.add_argument("--rerank-backend", choices=["onnx", "lexical", "none"], default=None)
    ap.add_argument("--ablation", action="store_true", help="run the full switch grid")
    ap.add_argument("--allow-test-grid", action="store_true",
                    help="allow the grid on test (protocol violation, marked in the report)")
    ap.add_argument("--final", action="store_true",
                    help="label the report as the final (single) run on the chosen config")
    ap.add_argument("--rrf-top-n", type=int, default=None,
                    help="candidates handed to the cross-encoder (default 12)")
    ap.add_argument("--annexe-offset", type=float, default=None,
                    help="experimental: rank offset applied to annex hits in RRF (dev only)")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--types", nargs="*", default=None)
    ap.add_argument("--suffix", default="", help="suffix for the report file names")
    args = ap.parse_args(argv)

    # ---- dataset ---------------------------------------------------------------------
    with open(args.questions, encoding="utf-8") as fh:
        all_questions = [json.loads(line) for line in fh if line.strip()]
    validated = [q for q in all_questions if q.get("validated")]
    questions = [q for q in validated
                 if (args.split == "all" or q["split"] == args.split)
                 and (not args.types or q["type"] in args.types)]
    if args.limit:
        questions = questions[:args.limit]
    if not questions:
        print("no question selected")
        return 1
    print(f"{len(questions)} questions ({args.split}) out of {len(validated)} validated "
          f"/ {len(all_questions)} total; "
          f"human-reviewed: {sum(q.get('human_reviewed') for q in validated)}")

    # ---- retriever (one embedder / one memoising reranker for every configuration) ----
    settings = RetrievalSettings.load(args.config, **{
        "index.out_dir": args.index_dir,
        "index.embedding.backend": args.embedding_backend,
        "retrieval.rerank.backend": args.rerank_backend,
        "retrieval.strategy": args.strategy,
        "retrieval.mode": args.mode,
        "retrieval.expansion.enabled": False if args.no_expansion else None,
        "retrieval.rrf_top_n": args.rrf_top_n,
    })
    reranker = MemoReranker(make_reranker(settings.retrieval.rerank, settings.root))
    retriever = Retriever(settings, reranker=reranker)
    from src.retrieval.store import read_jsonl

    parents = {p["parent_id"]: p
               for p in read_jsonl(ROOT / "data" / "chunks" / "article" / "parents.jsonl")}

    extra: dict = {}
    if args.annexe_offset is not None:
        extra["corpus_rank_offset"] = {"cgi": 0, "annexe": args.annexe_offset, "table": 0}
    base = {"strategy": settings.retrieval.strategy, "mode": settings.retrieval.mode,
            "expansion": settings.retrieval.expansion.enabled}
    REPORTS.mkdir(parents=True, exist_ok=True)
    suffix = args.suffix or args.split

    # ---- default configuration -------------------------------------------------------
    print(f"default configuration: {base}")
    t0 = time.perf_counter()
    results = run_config(retriever, questions, strategy=base["strategy"], mode=base["mode"],
                         expansion=base["expansion"], extra=extra)
    overall = summarise(results, label="overall")
    print(f"  {PRIMARY} = {overall['primary']:.3f} "
          f"[{overall['primary_ci'][0]:.3f}-{overall['primary_ci'][1]:.3f}], "
          f"MRR = {overall['metrics'].get('mrr', 0):.3f}")

    # ---- ablation grid ---------------------------------------------------------------
    grid_rows: list[dict] = []
    grid_split_warning = ""
    if args.ablation:
        if args.split == "test" and not args.allow_test_grid:
            print("refusing to run the grid on test (use --allow-test-grid to override)")
            return 2
        if args.split != "dev":
            grid_split_warning = (f"**Protocol note: the grid was run on `{args.split}`, not on "
                                  f"`dev`.** Choosing a configuration on these numbers is tuning "
                                  f"on the evaluation split.")
        print("ablation grid:")
        for strategy in GRID_STRATEGIES:
            for mode in GRID_MODES:
                for expansion in GRID_EXPANSION:
                    t1 = time.perf_counter()
                    rs = run_config(retriever, questions, strategy=strategy, mode=mode,
                                    expansion=expansion, extra=extra)
                    s = summarise(rs)
                    m, c = s["metrics"], s["chunk_metrics"]
                    grid_rows.append({
                        "strategy": strategy, "mode": mode, "expansion": expansion,
                        "n_scored": s["n_scored"], PRIMARY: s["primary"],
                        "ci_low": s["primary_ci"][0], "ci_high": s["primary_ci"][1],
                        "hit@1": m.get("hit@1", 0), "hit@3": m.get("hit@3", 0),
                        "hit@10": m.get("hit@10", 0), "recall@5": m.get("recall@5", 0),
                        "mrr": m.get("mrr", 0), "ndcg@5": m.get("ndcg@5", 0),
                        "context_hit": s["context_hit"], "chunk_hit@5": c.get("hit@5", 0),
                        "refusal_rate_must_refuse": s["refusal_rate_on_must_refuse"],
                        "false_refusal_rate": s["false_refusal_rate"],
                        "median_latency_ms": s["latency_ms_total_median"],
                        "seconds": round(time.perf_counter() - t1, 1),
                        "_results": rs})

    # ---- report ----------------------------------------------------------------------
    report = REPORTS / f"retrieval_eval_{suffix}.md"
    w = [f"# Step 7a - retrieval evaluation ({args.split})", "",
         f"- run at: {time.strftime('%Y-%m-%d %H:%M:%S')}"
         + ("  — **final run on the frozen split**" if args.final else ""),
         f"- questions: {len(questions)} on `{args.split}` "
         f"(validated {len(validated)}/{len(all_questions)}, "
         f"human-reviewed {sum(q.get('human_reviewed') for q in validated)})",
         f"- configuration: strategy `{base['strategy']}`, mode `{base['mode']}`, "
         f"expansion `{base['expansion']}`, top_k {settings.retrieval.top_k}, "
         f"dense/bm25 top-N {settings.retrieval.dense_top_n}/{settings.retrieval.bm25_top_n}, "
         f"RRF k {settings.retrieval.rrf_k}, rerank candidates {settings.retrieval.rrf_top_n}"
         + (f", corpus_rank_offset {extra['corpus_rank_offset']}" if extra else ""),
         f"- embedder `{retriever._embedder.name if retriever._embedder else 'not loaded'}`, "
         f"reranker `{reranker.name}`",
         f"- metrics on article ids (binary relevance), bootstrap 95% CI, seed {BOOT_SEED}",
         f"- total runtime: {time.perf_counter() - t0:.1f} s", ""]
    if grid_split_warning:
        w += [grid_split_warning, ""]
    w += ["## Overall", ""] + md_metrics_table(overall, "all selected questions")
    w += ["## Per question type", ""]
    for type_, s in by_type(results).items():
        w += md_metrics_table(s, type_)
    w += md_refusal_scores(results)

    # latency per stage
    stages: dict[str, list[float]] = {}
    for r in results:
        for k, v in r.latency_ms.items():
            stages.setdefault(k, []).append(v)
    w += ["## Latency (ms, this configuration)", "",
          "| stage | n | median | mean | p90 | max |", "|---|---:|---:|---:|---:|---:|"]
    for name, vals in sorted(stages.items(), key=lambda kv: -statistics.mean(kv[1])):
        s = sorted(vals)
        w.append(f"| {name} | {len(s)} | {statistics.median(s):.0f} | "
                 f"{statistics.mean(s):.0f} | {s[int(0.9 * (len(s) - 1))]:.0f} | {max(s):.0f} |")
    w.append("")

    if grid_rows:
        csv_path, md_rows = write_ablation(grid_rows, suffix)
        w += ["## Ablation grid", "",
              f"Every configuration on the same {len(questions)} questions. "
              f"`{PRIMARY}` with its bootstrap 95 % CI; overlapping intervals mean the "
              f"difference is not resolved by this set.", "",
              "**The `median ms` column of this table is not a latency measurement.** Query "
              "embeddings are cached by content hash and cross-encoder scores are memoised per "
              "(query, chunk) inside one run, so every configuration after the first reuses them "
              "and reports a few milliseconds. Real latency is in the per-stage table above, "
              "measured on the default configuration with a cold memo.", ""] + md_rows + [""]
        w += [f"CSV: `{csv_path.relative_to(ROOT).as_posix()}`", ""]
        best = max(grid_rows, key=lambda r: (r[PRIMARY], r["mrr"]))
        ties = [r for r in grid_rows if r["ci_high"] >= best["ci_low"] and r is not best]
        w += ["### Reading of the grid", "",
              f"- best {PRIMARY}: **{best['strategy']} / {best['mode']} / "
              f"expansion={best['expansion']}** at {best[PRIMARY]:.3f} "
              f"[{best['ci_low']:.3f}–{best['ci_high']:.3f}], "
              f"median {best['median_latency_ms']:.0f} ms",
              f"- {len(ties)} configuration(s) have a CI overlapping the best one: not "
              f"separated by {len(questions)} questions",
              f"- cheapest configuration within the best CI (by the distorted column above, "
              f"read it as \"same candidate work\" rather than seconds): "
              + (lambda cands: f"**{cands[0]['strategy']} / {cands[0]['mode']} / "
                               f"expansion={cands[0]['expansion']}** at "
                               f"{cands[0][PRIMARY]:.3f}, median "
                               f"{cands[0]['median_latency_ms']:.0f} ms")(
                  sorted([r for r in grid_rows if r["ci_high"] >= best["ci_low"]],
                         key=lambda r: r["median_latency_ms"])),
              ""]

    # failures
    fails = failure_rows(results, parents, k=5)
    w += [f"## Failures (gold article not in the top 5) - {len(fails)} of "
          f"{overall['n_scored']} scored questions", ""]
    if fails:
        w += ["| id | type | status | gold | MRR | top 5 retrieved | tags |",
              "|---|---|---|---|---:|---|---|"]
        for row in fails:
            w.append(f"| {row['id']} | {row['type']} | `{row['status']}` | {row['gold']} | "
                     f"{row['mrr']} | {row['top_k'].replace('|', '/')} | {row['tags']} |")
        w.append("")
        tags: dict[str, int] = {}
        for row in fails:
            for tag in row["tags"].split(","):
                tags[tag] = tags.get(tag, 0) + 1
        w += ["Failure tags: " + ", ".join(f"`{k}` × {v}" for k, v in
                                           sorted(tags.items(), key=lambda kv: -kv[1])), ""]
    else:
        w += ["None.", ""]

    report.write_text("\n".join(w) + "\n", encoding="utf-8")
    csv_q = REPORTS / f"per_question_{suffix}.csv"
    write_per_question_csv(results, csv_q)
    print(f"-> {report}\n-> {csv_q}")
    if grid_rows:
        print(f"-> {REPORTS / f'ablation_{suffix}.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
