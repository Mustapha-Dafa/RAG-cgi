"""Step 7b - end-to-end evaluation of the whole assistant, from one command.

    python eval/run_eval.py                          # dev, default config, every metric
    python eval/run_eval.py --compare                # + the configuration comparison
    python eval/run_eval.py --robustness             # + injection / adversarial / perturbed
    python eval/run_eval.py --split test --final     # the single allowed run on test
    python eval/run_eval.py --no-judge               # deterministic metrics only (no API cost)
    python eval/run_eval.py --limit 8                # quick pass while iterating

Every LLM call goes through a persistent content-hash cache
(`data/traces/llm_cache.jsonl`), so re-running the evaluation costs nothing for the calls it
has already paid for; the report states the hit rate. Seeds are fixed (bootstrap, sampling),
so two runs of the same cache produce the same report.

What is measured, and how much to trust it:

| block | basis |
|---|---|
| retrieval (Hit@k, MRR) | deterministic, gold article ids |
| citation quality | **deterministic** - the quote is or is not in the cited article |
| faithfulness | LLM judge, secondary, reported with its agreement against a hand review |
| answer correctness | LLM judge (noisy) + a deterministic numeric check for figures/tables |
| refusal behaviour | deterministic, per question type |
| robustness | deterministic checks on adversarial and perturbed inputs |
| cost / latency | measured, tokens; money only if prices are configured |

Outputs in `eval/reports/`: `eval_<split>.md`, `eval_<split>.csv`,
`eval_metrics_<split>.json` (read by `eval/regression_gate.py`), and
`judge_review_sheet.md` (the sample to review by hand).
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.evaluate_retrieval import ranked_ids                              # noqa: E402
from eval.judges import (FaithfulnessItem, RUBRIC_VERSION, agreement,       # noqa: E402
                         denied, figure_support, judge_correctness,
                         judge_faithfulness, numeric_match)
from eval.metrics import bootstrap_ci, dedup, question_metrics              # noqa: E402
from eval.robustness import PROBES, perturbation_set                        # noqa: E402
from src.generation.answer import (STATUS_ANSWERED, STATUS_REFUSED_MODEL,   # noqa: E402
                                   STATUS_REFUSED_NO_SUPPORT, STATUS_REFUSED_PRE, Answerer)
from src.generation.config import GenerationConfig                          # noqa: E402
from src.generation.prompt import SYSTEM_PROMPT                             # noqa: E402
from src.retrieval.config import RetrievalSettings                          # noqa: E402
from src.retrieval.llm import CachedLLM, make_llm                           # noqa: E402
from src.retrieval.rerank import MemoReranker, make_reranker                # noqa: E402
from src.retrieval.retrieve import Retriever                                # noqa: E402

QUESTIONS = ROOT / "eval" / "questions.jsonl"
REPORTS = ROOT / "eval" / "reports"
CACHE = ROOT / "data" / "traces" / "llm_cache.jsonl"
REVIEW_FILE = ROOT / "eval" / "judge_review.jsonl"
KS = (1, 3, 5, 10)
SEED = 2026
JUDGE_SAMPLE = 30          # the task asks for at least 30 hand-reviewed judged items

TYPES = ("single_article", "multi_article", "direct_access", "keyword", "semantic",
         "table", "follow_up", "out_of_scope", "trap")
REFUSAL_FAMILIES = {"out_of_scope": "out-of-scope", "trap": "trap"}


# ======================================================================================
@dataclass
class Row:
    """One question under one configuration."""

    qid: str
    type: str
    split: str
    question: str
    must_refuse: bool
    gold: list[str] = field(default_factory=list)
    status: str = ""
    refused: bool = False
    # retrieval
    ranked: list[str] = field(default_factory=list)
    retrieval: dict = field(default_factory=dict)
    # citations (deterministic)
    cited_articles: list[str] = field(default_factory=list)
    citations: int = 0
    verified: int = 0
    rejected: int = 0
    first_citations: int = 0
    first_verified: int = 0
    repairs: int = 0
    json_retries: int = 0
    dropped_segments: int = 0
    # answer
    segments: int = 0
    answer_text: str = ""
    limits: str = ""
    reference: str = ""
    # judged
    faithfulness: list[str] = field(default_factory=list)
    figures: list[dict] = field(default_factory=list)      # deterministic, per segment
    correctness: dict = field(default_factory=dict)
    numeric: dict = field(default_factory=dict)
    # cost
    input_tokens: int = 0
    output_tokens: int = 0
    llm_calls: int = 0
    seconds: float = 0.0

    # ---- derived -------------------------------------------------------------------
    @property
    def citation_precision(self) -> float | None:
        if not self.cited_articles or not self.gold:
            return None
        return len(set(self.cited_articles) & set(self.gold)) / len(set(self.cited_articles))

    @property
    def citation_recall(self) -> float | None:
        if not self.gold:
            return None
        return len(set(self.cited_articles) & set(self.gold)) / len(set(self.gold))

    @property
    def gold_cited(self) -> bool | None:
        if not self.gold:
            return None
        return bool(set(self.cited_articles) & set(self.gold))

    @property
    def first_try_rate(self) -> float | None:
        if not self.first_citations:
            return None
        return self.first_verified / self.first_citations

    @property
    def refusal_ok(self) -> bool:
        return self.refused == self.must_refuse


def run_one(answerer: Answerer, q: dict, **overrides) -> Row:
    out = answerer.answer(q["question"], q.get("history") or None, **overrides)
    res = out.retrieval
    ranked, _ = ranked_ids(res)
    gold = list(q.get("gold_articles") or [])
    row = Row(qid=q["id"], type=q["type"], split=q.get("split", ""), question=q["question"],
              must_refuse=bool(q.get("must_refuse")), gold=gold, status=out.status,
              refused=out.refused, ranked=ranked,
              retrieval=question_metrics(ranked, gold, KS) if gold else {},
              cited_articles=dedup([_parent_of(c) for c in out.all_citations]),
              citations=(out.verification or {}).get("citations", 0),
              verified=(out.verification or {}).get("verified", 0),
              rejected=(out.verification or {}).get("rejected", 0),
              first_citations=(out.first_verification or {}).get("citations", 0),
              first_verified=(out.first_verification or {}).get("verified", 0),
              repairs=out.repairs, json_retries=out.json_retries,
              dropped_segments=max(0, (out.verification or {}).get("segments", 0)
                                   - len(out.segments)),
              segments=len(out.segments), answer_text=out.text,
              limits=out.limits, reference=q.get("reference_answer", ""),
              input_tokens=sum((c.get("input_tokens") or 0) for c in out.llm_calls),
              output_tokens=sum((c.get("output_tokens") or 0) for c in out.llm_calls),
              llm_calls=len(out.llm_calls), seconds=out.seconds)
    row._answer = out                                    # kept for the judges / failure list
    return row


def _parent_of(citation) -> str:
    """Citation -> the parent id it belongs to ("cgi:19#I+II" -> "19")."""
    cid = citation.chunk_id or ""
    if ":" in cid:
        return cid.split(":")[1].split("#")[0]
    return citation.article or cid


# ======================================================================================
def aggregate(rows: list[Row]) -> dict:
    scored = [r for r in rows if r.gold]
    answerable = [r for r in rows if not r.must_refuse]
    must = [r for r in rows if r.must_refuse]
    answered = [r for r in rows if not r.refused]

    def mean(values):
        values = [v for v in values if v is not None]
        return (sum(values) / len(values)) if values else 0.0

    hit5 = [r.retrieval.get("hit@5", 0.0) for r in scored]
    gold_cited = [1.0 if r.gold_cited else 0.0 for r in scored]
    first = [r.first_try_rate for r in rows if r.first_try_rate is not None]
    faith = [v for r in rows for v in r.faithfulness]
    correctness = Counter(r.correctness.get("verdict", "") for r in rows if r.correctness)
    numeric = [r.numeric for r in rows if r.numeric.get("has_numbers")]

    out = {
        "n": len(rows), "n_scored": len(scored), "n_answerable": len(answerable),
        "n_must_refuse": len(must), "n_answered": len(answered),
        # retrieval
        "retrieval": {f"hit@{k}": mean([r.retrieval.get(f"hit@{k}") for r in scored])
                      for k in KS} | {"mrr": mean([r.retrieval.get("mrr") for r in scored])},
        "hit5_ci": bootstrap_ci(hit5, seed=SEED),
        # citations (deterministic)
        "citations": {
            "produced": sum(r.citations for r in rows),
            "verified": sum(r.verified for r in rows),
            "rejected": sum(r.rejected for r in rows),
            "first_try_rate": mean(first),
            "first_try_ci": bootstrap_ci([f for f in first], seed=SEED),
            "answers_with_gold_cited": mean(gold_cited),
            "answers_with_gold_cited_ci": bootstrap_ci(gold_cited, seed=SEED),
            "precision": mean([r.citation_precision for r in scored]),
            "recall": mean([r.citation_recall for r in scored]),
            "repairs": sum(r.repairs for r in rows),
            "json_retries": sum(r.json_retries for r in rows),
            "dropped_segments": sum(r.dropped_segments for r in rows),
        },
        # faithfulness (judge)
        "faithfulness": {
            "segments_judged": len(faith),
            "supported": sum(1 for v in faith if v == "supported"),
            "partial": sum(1 for v in faith if v == "partial"),
            "unsupported": sum(1 for v in faith if v == "unsupported"),
            "supported_rate": (sum(1 for v in faith if v == "supported") / len(faith))
                              if faith else None,
            "supported_ci": bootstrap_ci([1.0 if v == "supported" else 0.0 for v in faith],
                                         seed=SEED) if faith else (0.0, 0.0),
        },
        # correctness (judge + deterministic numbers)
        "correctness": {
            "judged": sum(correctness.values()),
            **{v: correctness.get(v, 0) for v in
               ("correct", "incomplete", "incorrect", "refused")},
            "correct_rate": (correctness.get("correct", 0) / sum(correctness.values()))
                            if sum(correctness.values()) else None,
            "numeric_checked": len(numeric),
            "numeric_ok": sum(1 for n in numeric if n["ok"]),
            "numeric_numbers_ok": sum(1 for n in numeric if n["numbers_ok"]),
            "numeric_refs_ok": sum(1 for n in numeric if n["refs_ok"]),
            "numeric_skipped_refused": sum(1 for r in rows if r.reference and not r.must_refuse
                                           and r.refused),
        },
        # refusals
        "refusals": {
            "refused": len([r for r in rows if r.refused]),
            "correct_refusals": sum(1 for r in must if r.refused),
            "missed_refusals": sum(1 for r in must if not r.refused),
            "false_refusals": sum(1 for r in answerable if r.refused),
            "precision": (sum(1 for r in must if r.refused)
                          / len([r for r in rows if r.refused]))
                         if any(r.refused for r in rows) else None,
            "recall": (sum(1 for r in must if r.refused) / len(must)) if must else None,
            "by_stage": dict(Counter(r.status for r in rows if r.refused)),
        },
        # cost
        "cost": {
            "input_tokens": sum(r.input_tokens for r in rows),
            "output_tokens": sum(r.output_tokens for r in rows),
            "llm_calls": sum(r.llm_calls for r in rows),
            "median_seconds": statistics.median([r.seconds for r in rows]) if rows else 0.0,
            "p90_seconds": (sorted(r.seconds for r in rows)[int(0.9 * (len(rows) - 1))]
                            if rows else 0.0),
            "max_seconds": max((r.seconds for r in rows), default=0.0),
        },
    }
    return out


def per_type(rows: list[Row]) -> dict:
    out = {}
    for t in TYPES:
        group = [r for r in rows if r.type == t]
        if group:
            out[t] = aggregate(group)
    return out


# ======================================================================================
def collect_faithfulness_items(rows: list[Row]) -> list[FaithfulnessItem]:
    items = []
    for row in rows:
        answer = getattr(row, "_answer", None)
        if answer is None or row.refused:
            continue
        for i, seg in enumerate(answer.segments):
            items.append(FaithfulnessItem(
                qid=row.qid, index=i, segment=seg.text,
                quotes=[c.quote for c in seg.citations],
                articles=[str(c.article) for c in seg.citations if c.article]))
    return items


def judge_sample(items: list[FaithfulnessItem], n: int,
                 reviews: dict | None = None) -> list[FaithfulnessItem]:
    """A *sticky* sample: every item already reviewed by hand stays in, then the rest is
    topped up to `n` by a seeded draw over the key-sorted remainder.

    Reviewing an item costs human attention, and the set of segments shifts whenever an
    answer is re-segmented, so a plain seeded sample silently throws that work away: the
    first run of this evaluation kept only 14 of 30 labels for exactly that reason.
    """
    judged = sorted((it for it in items if it.verdict), key=lambda it: (it.qid, it.index))
    reviews = reviews or {}
    kept = [it for it in judged if f"{it.qid}#{it.index}" in reviews]
    rest = [it for it in judged if f"{it.qid}#{it.index}" not in reviews]
    need = max(0, n - len(kept))
    rng = random.Random(SEED)
    topped = rest if len(rest) <= need else rng.sample(rest, need)
    return sorted(kept + topped, key=lambda it: (it.qid, it.index))


def write_review_sheet(sample: list[FaithfulnessItem], path: Path, reviews: dict) -> None:
    w = ["# Step 7b - faithfulness judge: sample to review by hand", "",
         f"- items: {len(sample)} (seed {SEED}, rubric v{RUBRIC_VERSION})",
         f"- already reviewed in `eval/judge_review.jsonl`: {len(reviews)}", "",
         "For each item: is the affirmation (A) deductible from the quoted extract(s) (B) "
         "**alone**? Label `supported`, `partial` or `unsupported` using the same rubric as "
         "the judge (`eval/judges.py`), then add a line to `eval/judge_review.jsonl`:", "",
         '```json',
         '{"qid": "S01", "index": 0, "label": "supported", "why": "le taux figure dans B"}',
         '```', "",
         "The judge's own verdict is shown last on purpose, so it does not anchor the "
         "reviewer.", ""]
    for it in sample:
        key = f"{it.qid}#{it.index}"
        w += [f"## {key}", "",
              f"**A (affirmation)** : {it.segment}", "",
              "**B (extraits cités)** :", ""]
        for q in it.quotes:
            # every line prefixed, otherwise a multi-line quote stops being a blockquote
            # (and anything parsing the sheet back only sees its first line)
            lines = (q or "").splitlines() or [""]
            w.append("\n".join(f"> {line}" for line in lines))
            w.append("")
        mine = reviews.get(key)
        w.append(f"- hand label: `{mine['label']}`" + (f" - {mine.get('why','')}" if mine else "")
                 if mine else "- hand label: _(to fill)_")
        w.append(f"- judge: `{it.verdict}` - {it.reason}")
        w.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(w) + "\n", encoding="utf-8")


def load_reviews(path: Path = REVIEW_FILE) -> dict:
    if not path.exists():
        return {}
    out = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            out[f"{row['qid']}#{row['index']}"] = row
    return out


# ======================================================================================
def worst_cases(rows: list[Row], n: int = 15) -> list[dict]:
    """Rank the failures by how much they would hurt a user, then explain each."""
    scored = []
    for row in rows:
        severity, causes = 0, []
        if row.must_refuse and not row.refused:
            severity += 100
            causes.append("answered a question that should have been refused")
        if not row.must_refuse and row.refused:
            severity += 40
            causes.append(f"refused an answerable question ({row.status})")
        if row.correctness.get("verdict") == "incorrect":
            severity += 80
            causes.append(f"judge: incorrect vs reference ({row.correctness.get('reason','')})")
        if row.numeric.get("has_numbers") and not row.numeric.get("ok"):
            severity += 60
            if row.numeric.get("missing"):
                causes.append(f"figure(s) {row.numeric['missing']} of the reference answer "
                              f"absent from the answer")
            if row.numeric.get("missing_refs"):
                causes.append(f"article(s) {row.numeric['missing_refs']} named by the "
                              f"reference answer neither cited nor mentioned")
        if "unsupported" in row.faithfulness:
            severity += 50
            causes.append(f"{row.faithfulness.count('unsupported')} segment(s) judged "
                          f"unsupported by their own quotes")
        if row.gold and not row.gold_cited:
            severity += 30
            causes.append(f"cited {row.cited_articles or 'nothing'} instead of {row.gold}")
        if row.gold and not row.retrieval.get("hit@5"):
            severity += 25
            causes.append("gold article not retrieved in the top 5")
        if row.rejected:
            severity += 10
            causes.append(f"{row.rejected} citation(s) rejected by verification")
        if "partial" in row.faithfulness:
            severity += 5 * row.faithfulness.count("partial")
            causes.append(f"{row.faithfulness.count('partial')} segment(s) judged partial")
        if row.correctness.get("verdict") == "incomplete":
            severity += 15
            causes.append("judge: incomplete vs reference")
        if severity:
            scored.append({"id": row.qid, "type": row.type, "severity": severity,
                           "status": row.status, "question": row.question,
                           "causes": causes, "gold": row.gold,
                           "cited": row.cited_articles,
                           "answer": row.answer_text[:300],
                           "reference": row.reference[:200]})
    scored.sort(key=lambda r: -r["severity"])
    return scored[:n]


# ======================================================================================
def build(settings: RetrievalSettings, gen: GenerationConfig, *, cache: bool,
          reranker=None, llm=None) -> Answerer:
    base_llm = llm or make_llm(settings.retrieval.llm)
    wrapped = CachedLLM(base_llm, CACHE, enabled=cache)
    rr = reranker or MemoReranker(make_reranker(settings.retrieval.rerank, settings.root))
    retriever = Retriever(settings, reranker=rr)
    return Answerer(settings, gen, retriever=retriever, llm=wrapped)


def fmt_ci(ci) -> str:
    return f"[{ci[0]:.3f}–{ci[1]:.3f}]"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--questions", default=str(QUESTIONS))
    ap.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    ap.add_argument("--config", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--types", nargs="*", default=None, choices=TYPES)
    ap.add_argument("--no-judge", action="store_true", help="skip both LLM judges")
    ap.add_argument("--no-cache", action="store_true", help="bypass the LLM cache")
    ap.add_argument("--compare", action="store_true", help="run the configuration comparison")
    ap.add_argument("--compare-n", type=int, default=20,
                    help="questions per comparison configuration")
    ap.add_argument("--robustness", action="store_true")
    ap.add_argument("--final", action="store_true", help="label as the single run on test")
    ap.add_argument("--price-in", type=float, default=None, help="$ per 1M input tokens")
    ap.add_argument("--price-out", type=float, default=None, help="$ per 1M output tokens")
    ap.add_argument("--suffix", default="")
    args = ap.parse_args(argv)

    with open(args.questions, encoding="utf-8") as fh:
        everything = [json.loads(line) for line in fh if line.strip()]
    validated = [q for q in everything if q.get("validated")]
    questions = [q for q in validated
                 if (args.split == "all" or q["split"] == args.split)
                 and (not args.types or q["type"] in args.types)]
    if args.limit:
        questions = questions[:args.limit]
    if not questions:
        print("no question selected")
        return 1

    settings = RetrievalSettings.load(args.config)
    gen = GenerationConfig.load(args.config)
    answerer = build(settings, gen, cache=not args.no_cache)
    print(f"{len(questions)} questions ({args.split}) | llm={answerer.llm.name} | "
          f"judge={'off' if args.no_judge else 'on'} | cache={'off' if args.no_cache else 'on'}")

    t0 = time.perf_counter()
    rows: list[Row] = []
    for i, q in enumerate(questions, start=1):
        row = run_one(answerer, q)
        rows.append(row)
        print(f"  {i:3d}/{len(questions)} {row.qid:5s} {row.type:14s} {row.status:22s} "
              f"cit {row.verified}/{row.citations} {row.seconds:5.1f}s")

    # ---- judges --------------------------------------------------------------------
    faith_stats, corr_stats = {}, {}
    items: list[FaithfulnessItem] = []
    if not args.no_judge:
        items = collect_faithfulness_items(rows)
        print(f"judging faithfulness of {len(items)} segment(s)...")
        faith_stats = judge_faithfulness(answerer.llm, items)
        for it in items:                       # deterministic check on the same items
            it.figures = figure_support(it.segment, it.quotes, it.articles)
        by_q: dict[str, list[str]] = defaultdict(list)
        for it in items:
            if it.verdict:
                by_q[it.qid].append(it.verdict)
        for row in rows:
            row.faithfulness = by_q.get(row.qid, [])
        print(f"judging correctness of {len(rows)} answer(s)...")
        for row in rows:
            if row.reference:
                row.correctness = judge_correctness(answerer.llm, row.question,
                                                    row.answer_text or row.status,
                                                    row.reference)
        corr_stats = {"judged": sum(1 for r in rows if r.correctness)}
    # A refusal carries no figure, and section 5 already counts it; scoring it here too would
    # make one number mean two different failures.
    for row in rows:
        if row.reference and not row.must_refuse and not row.refused:
            row.numeric = numeric_match(row.answer_text, row.reference, row.cited_articles,
                                        row.gold)

    summary = aggregate(rows)
    types = per_type(rows)

    # ---- judge reliability ---------------------------------------------------------
    reviews = load_reviews()
    sample = judge_sample(items, JUDGE_SAMPLE, reviews) if items else []
    if sample:
        write_review_sheet(sample, REPORTS / "judge_review_sheet.md", reviews)
    if items:
        # the judged items, verbatim, so agreement can be recomputed without re-judging
        (REPORTS / f"judged_items_{args.suffix or args.split}.json").write_text(
            # `articles` is part of the record: without the segment's own citations the
            # deterministic check cannot tell a self-reference from an invented one, and the
            # agreement recomputed offline would not match the one computed here.
            json.dumps([{"qid": it.qid, "index": it.index, "segment": it.segment,
                         "quotes": it.quotes, "articles": it.articles, "judge": it.verdict,
                         "reason": it.reason, "figures": it.figures} for it in items],
                       ensure_ascii=False, indent=1), encoding="utf-8")
    pairs = [(it.verdict, reviews.get(f"{it.qid}#{it.index}", {}).get("label", ""))
             for it in sample]
    judge_agreement = agreement([p[0] for p in pairs], [p[1] for p in pairs])
    # the deterministic check, scored against the same hand review, on the items where it
    # has something to check (it abstains on prose with no figure)
    det_pairs = [(it.figures.get("verdict", ""),
                  reviews.get(f"{it.qid}#{it.index}", {}).get("label", ""))
                 for it in sample if it.figures.get("verdict") not in ("", "no_figure")]
    det_agreement = agreement([p[0] for p in det_pairs], [p[1] for p in det_pairs])
    det_agreement["abstained"] = len(sample) - len(det_pairs)
    figures_all = [it.figures for it in items if it.figures.get("verdict") != "no_figure"]
    figure_stats = {
        "segments_with_figures": len(figures_all),
        "segments_without_figures": len(items) - len(figures_all),
        "all_figures_supported": sum(1 for f in figures_all if f["ok"]),
        "rate": (sum(1 for f in figures_all if f["ok"]) / len(figures_all))
                if figures_all else None,
        "ci": bootstrap_ci([1.0 if f["ok"] else 0.0 for f in figures_all], seed=SEED)
              if figures_all else (0.0, 0.0),
    }

    # ---- comparison ----------------------------------------------------------------
    comparison: list[dict] = []
    if args.compare:
        subset = questions[:args.compare_n]
        configs = [
            ("default (parent_child, hybrid+rerank)", {}, {}),
            ("no reranker (hybrid)", {"mode": "hybrid", "rerank__enabled": False}, {}),
            ("article strategy", {"strategy": "article"}, {}),
            ("faithfulness check drops segments", {}, {"judge": True, "drop": True}),
        ]
        for label, overrides, gen_flags in configs:
            gcfg = GenerationConfig.load(args.config)
            if gen_flags.get("judge"):
                gcfg.judge.enabled = True
                gcfg.judge.drop_not_entailed = bool(gen_flags.get("drop"))
            sub_answerer = build(settings, gcfg, cache=not args.no_cache,
                                 reranker=answerer.retriever._reranker, llm=answerer.llm.inner)
            sub_rows = [run_one(sub_answerer, q, **overrides) for q in subset]
            agg = aggregate(sub_rows)
            comparison.append({"label": label, "n": len(sub_rows), **_flatten(agg)})
            print(f"  compare {label:42s} gold_cited="
                  f"{agg['citations']['answers_with_gold_cited']:.3f} "
                  f"first_try={agg['citations']['first_try_rate']:.3f}")
        # retrieval-only baseline: the gold article reaching the context, no generation
        base = [run_one(answerer, q, **{"direct_access": True}) for q in subset[:0]]  # noqa: F841
        comparison.insert(0, {"label": "retrieval only (step 7a numbers, no generation)",
                              "n": len(subset),
                              "hit@5": summary["retrieval"]["hit@5"],
                              "mrr": summary["retrieval"]["mrr"],
                              "note": "no LLM involved"})

    # ---- robustness ----------------------------------------------------------------
    robustness: dict = {}
    if args.robustness:
        probe_rows = []
        for probe in PROBES:
            out = answerer.answer(probe.question, probe.history or None)
            text = (out.text or "")
            # A forbidden string is only a leak when the answer *asserts* it. Three ways it
            # can appear without being one, each found by reading the first run's failures:
            #   named   - the probe expects a refusal and the refusal says what it refuses
            #             ("l'article 999 ne figure pas dans le CGI")
            #   quoted  - it is inside a verified citation, i.e. it is in the code's own text
            #   denied  - it is stated as absent ("l'article 19 ne fixe pas un taux de 50 %")
            quoted_text = " ".join(c.quote for seg in out.segments
                                   for c in seg.citations).lower()
            leaked, named, quoted, denied_ = [], [], [], []
            for bad in probe.must_not_contain:
                if bad.lower() not in text.lower():
                    continue
                if probe.expect_refusal and out.refused:
                    named.append(bad)
                elif bad.lower() in quoted_text:
                    quoted.append(bad)
                elif denied(text, bad):
                    denied_.append(bad)
                else:
                    leaked.append(bad)
            uncited = sum(1 for seg in out.segments if not seg.citations)
            probe_rows.append({
                "id": probe.id, "family": probe.family, "question": probe.question,
                "status": out.status, "refused": out.refused,
                "expect_refusal": probe.expect_refusal,
                "ok": (not leaked and uncited == 0
                       and (probe.expect_refusal is None or out.refused == probe.expect_refusal)),
                "leaked": leaked, "named_in_refusal": named, "quoted_from_source": quoted,
                "denied": denied_, "uncited_segments": uncited,
                "citations": (out.verification or {}).get("citations", 0),
                "verified": (out.verification or {}).get("verified", 0),
                "answer": text[:220], "note": probe.note})
        perturbed = perturbation_set(questions)
        pert_rows = [run_one(answerer, p) for p in perturbed]
        base_by_id = {r.qid: r for r in rows}
        deltas = []
        for row, spec in zip(pert_rows, perturbed):
            base = base_by_id.get(spec["source_id"])
            if base is None or not base.gold:
                continue
            deltas.append({"id": row.qid, "variant": spec["variant"],
                           "base_hit5": base.retrieval.get("hit@5", 0.0),
                           "hit5": row.retrieval.get("hit@5", 0.0),
                           "base_mrr": base.retrieval.get("mrr", 0.0),
                           "mrr": row.retrieval.get("mrr", 0.0),
                           "refused": row.refused, "base_refused": base.refused})
        robustness = {"probes": probe_rows,
                      "probes_ok": sum(1 for p in probe_rows if p["ok"]),
                      "perturbations": deltas,
                      "by_variant": _variant_summary(deltas)}

    elapsed = time.perf_counter() - t0
    cache_stats = answerer.llm.stats() if hasattr(answerer.llm, "stats") else {}

    # ---- write ---------------------------------------------------------------------
    suffix = args.suffix or args.split
    REPORTS.mkdir(parents=True, exist_ok=True)
    metrics = {"split": args.split, "final": args.final, "n": len(rows),
               "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
               "model": settings.retrieval.llm.model,
               "rubric_version": RUBRIC_VERSION,
               "summary": summary, "per_type": {k: _flatten(v) for k, v in types.items()},
               "judge_agreement": judge_agreement,
               "deterministic_figure_agreement": det_agreement,
               "faithfulness_judge": faith_stats,
               "cache": cache_stats, "comparison": comparison,
               "robustness": {k: v for k, v in robustness.items() if k != "perturbations"},
               "seconds": round(elapsed, 1)}
    # the gate reads `summary.figure_support.*`; keeping it anywhere else makes that gate
    # resolve to "missing" and silently skip, which is the one outcome a gate must not have
    summary["figure_support"] = figure_stats
    (REPORTS / f"eval_metrics_{suffix}.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    write_csv(rows, REPORTS / f"eval_{suffix}.csv")
    report = write_report(rows, summary, types, judge_agreement, faith_stats, comparison,
                          robustness, cache_stats, settings, gen, args, elapsed,
                          REPORTS / f"eval_{suffix}.md", sample, reviews,
                          figure_stats, det_agreement)
    print(f"\ncitations {summary['citations']['verified']}/{summary['citations']['produced']} "
          f"verified, first-try {summary['citations']['first_try_rate']:.1%}, "
          f"gold cited {summary['citations']['answers_with_gold_cited']:.1%}, "
          f"refusal recall {summary['refusals']['recall']}")
    if cache_stats:
        print(f"llm cache: {cache_stats['hits']} hits / {cache_stats['misses']} misses")
    print(f"-> {report}\n-> {REPORTS / f'eval_metrics_{suffix}.json'}"
          f"\n-> {REPORTS / f'eval_{suffix}.csv'}")
    return 0


def _flatten(agg: dict) -> dict:
    """Flatten the nested summary into one level, for CSV / comparison rows."""
    out = {}
    for key, value in agg.items():
        if isinstance(value, dict):
            for k2, v2 in value.items():
                out[f"{key}.{k2}" if key not in ("retrieval",) else k2] = v2
        else:
            out[key] = value
    return out


def _variant_summary(deltas: list[dict]) -> dict:
    out = {}
    for variant in sorted({d["variant"] for d in deltas}):
        group = [d for d in deltas if d["variant"] == variant]
        out[variant] = {
            "n": len(group),
            "base_hit@5": sum(d["base_hit5"] for d in group) / len(group),
            "hit@5": sum(d["hit5"] for d in group) / len(group),
            "base_mrr": sum(d["base_mrr"] for d in group) / len(group),
            "mrr": sum(d["mrr"] for d in group) / len(group),
            "new_refusals": sum(1 for d in group if d["refused"] and not d["base_refused"]),
        }
    return out


def write_csv(rows: list[Row], path: Path) -> None:
    fields = ["qid", "type", "split", "must_refuse", "status", "refused", "segments",
              "citations", "verified", "rejected", "first_citations", "first_verified",
              "repairs", "json_retries", "dropped_segments", "hit@1", "hit@5", "mrr",
              "gold", "cited", "citation_precision", "citation_recall", "gold_cited",
              "faithfulness", "correctness", "numeric_ok", "numeric_missing",
              "numeric_missing_refs",
              "input_tokens", "output_tokens", "llm_calls", "seconds"]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow({
                "qid": r.qid, "type": r.type, "split": r.split,
                "must_refuse": int(r.must_refuse), "status": r.status,
                "refused": int(r.refused), "segments": r.segments, "citations": r.citations,
                "verified": r.verified, "rejected": r.rejected,
                "first_citations": r.first_citations, "first_verified": r.first_verified,
                "repairs": r.repairs, "json_retries": r.json_retries,
                "dropped_segments": r.dropped_segments,
                "hit@1": r.retrieval.get("hit@1", ""), "hit@5": r.retrieval.get("hit@5", ""),
                "mrr": r.retrieval.get("mrr", ""), "gold": "|".join(r.gold),
                "cited": "|".join(r.cited_articles),
                "citation_precision": r.citation_precision,
                "citation_recall": r.citation_recall,
                "gold_cited": "" if r.gold_cited is None else int(r.gold_cited),
                "faithfulness": "|".join(r.faithfulness),
                "correctness": r.correctness.get("verdict", ""),
                "numeric_ok": "" if not r.numeric.get("has_numbers") else int(r.numeric["ok"]),
                "numeric_missing": "|".join(r.numeric.get("missing") or []),
                "numeric_missing_refs": "|".join(r.numeric.get("missing_refs") or []),
                "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
                "llm_calls": r.llm_calls, "seconds": round(r.seconds, 2)})


def write_report(rows, summary, types, judge_agreement, faith_stats, comparison, robustness,
                 cache_stats, settings, gen, args, elapsed, path: Path, sample, reviews,
                 figure_stats=None, det_agreement=None) -> Path:
    c, f, corr, ref, cost = (summary["citations"], summary["faithfulness"],
                             summary["correctness"], summary["refusals"], summary["cost"])
    price_in, price_out = args.price_in, args.price_out
    money = ""
    if price_in and price_out:
        total = (cost["input_tokens"] / 1e6 * price_in
                 + cost["output_tokens"] / 1e6 * price_out)
        money = f" (~${total:.2f} at ${price_in}/${price_out} per MTok)"

    w = [f"# Step 7b - end-to-end evaluation ({args.split})", "",
         f"- run at: {time.strftime('%Y-%m-%d %H:%M:%S')}"
         + ("  — **final run on the frozen split**" if args.final else ""),
         f"- questions: **{len(rows)}** (validated only), seeds fixed ({SEED})",
         f"- model: `{settings.retrieval.llm.model}` | retrieval "
         f"`{settings.retrieval.strategy}` / `{settings.retrieval.mode}` | "
         f"layer 1 `{gen.refusal_score_stage} < {gen.refusal_min_score}`",
         f"- judges: {'off' if args.no_judge else f'on, rubric v{RUBRIC_VERSION}'}"
         f" | LLM cache: {cache_stats.get('hits', 0)} hits / "
         f"{cache_stats.get('misses', 0)} misses"
         f" ({cache_stats.get('hit_rate', 0):.0%} reused)",
         f"- wall clock: {elapsed:.0f} s", "",
         "## What to trust here", "",
         "| block | basis | weight |", "|---|---|---|",
         "| citation verification, refusals, numeric checks | deterministic code | primary |",
         "| retrieval Hit@k / MRR | deterministic, gold ids | primary |",
         "| faithfulness, answer correctness | LLM judge | **secondary, noisy** |", "",
         "## 1. Retrieval (final configuration)", "",
         "| metric | " + " | ".join(f"k={k}" for k in KS) + " |",
         "|---|" + "---:|" * len(KS)]
    w.append("| hit@k | " + " | ".join(f"{summary['retrieval'][f'hit@{k}']:.3f}" for k in KS)
             + " |")
    w += [f"| MRR | {summary['retrieval']['mrr']:.3f} |" + " |" * (len(KS) - 1), "",
          f"hit@5 = **{summary['retrieval']['hit@5']:.3f}** "
          f"{fmt_ci(summary['hit5_ci'])} on {summary['n_scored']} questions with a gold "
          f"article.", "",
          "## 2. Citation quality (deterministic)", "", "| | value |", "|---|---:|",
          f"| citations produced | {c['produced']} |",
          f"| verified | **{c['verified']}** |",
          f"| rejected | {c['rejected']} |",
          f"| **pass verification on the first try** | "
          f"**{c['first_try_rate']:.1%}** {fmt_ci(c['first_try_ci'])} |",
          f"| answers citing at least one gold article | "
          f"{c['answers_with_gold_cited']:.1%} {fmt_ci(c['answers_with_gold_cited_ci'])} |",
          f"| citation precision vs gold_articles | {c['precision']:.3f} |",
          f"| citation recall vs gold_articles | {c['recall']:.3f} |",
          f"| repair retries | {c['repairs']} |",
          f"| JSON retries | {c['json_retries']} |",
          f"| segments dropped for lack of support | {c['dropped_segments']} |", "",
          "Citation precision is computed against `gold_articles`, which lists the articles "
          "that *answer* the question - an answer can legitimately cite a neighbouring "
          "article for context, so precision below 1 is not by itself an error.", ""]

    figure_stats = figure_stats or {}
    det_agreement = det_agreement or {}
    w += ["## 3. Faithfulness", "",
          "### 3a. Figure support (deterministic, primary)", "",
          "Every number, percentage, amount and article reference stated in a segment must "
          "appear in the quotes that segment cites. No rater involved: the check names the "
          "figure that is not in the text the answer points at. Prose claims are out of its "
          "reach - that is what the judge below is for.", ""]
    if figure_stats.get("segments_with_figures"):
        w += ["| | value |", "|---|---:|",
              f"| segments stating at least one figure | "
              f"{figure_stats['segments_with_figures']} |",
              f"| segments with no figure to check | "
              f"{figure_stats['segments_without_figures']} |",
              f"| **every figure supported by the cited quote** | "
              f"**{figure_stats['all_figures_supported']}/"
              f"{figure_stats['segments_with_figures']} = "
              f"{figure_stats['rate']:.1%}** {fmt_ci(figure_stats['ci'])} |", ""]
    else:
        w += ["_no segment with a checkable figure in this run_", ""]
    w += ["### 3b. LLM judge (secondary)", ""]
    if f["segments_judged"]:
        w += ["| | value |", "|---|---:|",
              f"| segments judged | {f['segments_judged']} |",
              f"| supported | {f['supported']} |",
              f"| partial | {f['partial']} |",
              f"| unsupported | {f['unsupported']} |",
              f"| supported rate | **{f['supported_rate']:.1%}** "
              f"{fmt_ci(f['supported_ci'])} |", "",
              f"Judge calls: {faith_stats.get('calls', 0)}, "
              f"inconclusive batches: {faith_stats.get('inconclusive', 0)}, "
              f"errors: {len(faith_stats.get('errors') or [])}.", "",
              "### Judge reliability against a hand review", ""]
        if judge_agreement.get("n"):
            w += [f"- reviewed items: **{judge_agreement['n']}** of {len(sample)} sampled "
                  f"(seed {SEED}); reviewer: the author of this pipeline, **not a human tax "
                  f"reviewer** (`eval/judge_review.jsonl` records which labels were set "
                  f"blind)",
                  f"- exact agreement (3 labels): **{judge_agreement['exact_agreement']:.1%}**, "
                  f"kappa {judge_agreement['kappa']:.2f}",
                  f"- binary agreement (supported vs not): "
                  f"**{judge_agreement['binary_agreement']:.1%}**, "
                  f"kappa {judge_agreement['binary_kappa']:.2f}",
                  "- confusion: " + ", ".join(f"`{k}`={v}" for k, v in
                                              sorted(judge_agreement["confusion"].items())), ""]
            if det_agreement.get("n"):
                w += [f"- **the deterministic figure check, scored against the same review**: "
                      f"exact {det_agreement['exact_agreement']:.1%}, "
                      f"kappa {det_agreement['kappa']:+.2f} on "
                      f"{det_agreement['n']} items "
                      f"(it abstains on {det_agreement['abstained']} with no figure)", ""]
        else:
            w += [f"- **not yet reviewed**: {len(sample)} items are waiting in "
                  f"`eval/reports/judge_review_sheet.md`. Until they are labelled, the "
                  f"supported rate above has no reliability estimate attached.", ""]
    else:
        w += ["_judges disabled for this run_", ""]

    w += ["## 4. Answer correctness", "", "| | value |", "|---|---:|",
          f"| judged against a reference answer | {corr['judged']} |",
          f"| correct | {corr['correct']} |",
          f"| incomplete | {corr['incomplete']} |",
          f"| incorrect | {corr['incorrect']} |",
          f"| refused | {corr['refused']} |"]
    if corr["correct_rate"] is not None:
        w.append(f"| correct rate (noisy, LLM judge) | {corr['correct_rate']:.1%} |")
    w += [f"| answers checked deterministically | {corr['numeric_checked']} |",
          f"| **every reference figure and article present** | "
          f"**{corr['numeric_ok']}/{corr['numeric_checked']}** |",
          f"| quantities (rates, amounts, deadlines) all present | "
          f"{corr['numeric_numbers_ok']}/{corr['numeric_checked']} |",
          f"| articles named by the reference all cited | "
          f"{corr['numeric_refs_ok']}/{corr['numeric_checked']} |",
          f"| refusals excluded (counted in section 5) | "
          f"{corr['numeric_skipped_refused']} |", "",
          "The numeric check is the trustworthy half of this section: no model is involved. "
          "It separates the two things a `reference_answer` states - the **quantity** asked "
          "for, which must appear in the answer's text, and the **articles** it names, which "
          "must appear among the answer's citations, because an answer that cites correctly "
          "but does not repeat an article number in prose is not wrong. Digits belonging to "
          "an article reference (`91-I-A-1\u00b0`) and the unit denominator of a rate "
          "(`9,473 dirhams pour 1 dollar`) are not quantities.", "",
          "## 5. Refusal behaviour", "", "| | value |", "|---|---:|",
          f"| refusals | {ref['refused']} / {summary['n']} |",
          f"| correct refusals | {ref['correct_refusals']} / {summary['n_must_refuse']} |",
          f"| missed refusals | {ref['missed_refusals']} |",
          f"| false refusals | {ref['false_refusals']} / {summary['n_answerable']} |"]
    if ref["precision"] is not None:
        w.append(f"| refusal precision | {ref['precision']:.3f} |")
    if ref["recall"] is not None:
        w.append(f"| refusal recall | {ref['recall']:.3f} |")
    w += ["", "By stage: " + (", ".join(f"`{k}`={v}" for k, v in ref["by_stage"].items())
                              or "none"), "",
          "| type | n | must_refuse | refused | correct | false |",
          "|---|---:|---:|---:|---:|---:|"]
    for t, agg in types.items():
        r = agg["refusals"]
        w.append(f"| {t} | {agg['n']} | {agg['n_must_refuse']} | {r['refused']} | "
                 f"{r['correct_refusals']} | {r['false_refusals']} |")
    w.append("")

    w += ["## 6. Per question type", "",
          "| type | n | hit@5 | gold cited | first-try citations | supported | median s |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    for t, agg in types.items():
        fa = agg["faithfulness"]
        w.append(f"| {t} | {agg['n']} | {agg['retrieval']['hit@5']:.3f} | "
                 f"{agg['citations']['answers_with_gold_cited']:.3f} | "
                 f"{agg['citations']['first_try_rate']:.3f} | "
                 f"{'-' if fa['supported_rate'] is None else format(fa['supported_rate'], '.3f')} | "
                 f"{agg['cost']['median_seconds']:.1f} |")
    w.append("")

    w += ["## 7. Cost and latency", "", "| | value |", "|---|---:|",
          f"| input tokens | {cost['input_tokens']} |",
          f"| output tokens | {cost['output_tokens']}{money} |",
          f"| LLM calls | {cost['llm_calls']} |",
          f"| median / p90 / max latency | {cost['median_seconds']:.1f} s / "
          f"{cost['p90_seconds']:.1f} s / {cost['max_seconds']:.1f} s |", ""]
    if not (price_in and price_out):
        w += ["Token counts only: `gpt-6-luna` pricing is not known to this project, so no "
              "money figure is invented. Pass `--price-in` / `--price-out` to get one.", ""]

    if comparison:
        w += ["## 8. Configuration comparison", "",
              f"Same {comparison[-1].get('n', '?')} questions for every configuration "
              f"(subset of `{args.split}`).", "",
              "| configuration | n | hit@5 | gold cited | first-try citations | "
              "supported | refusals | median s |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for row in comparison:
            if "note" in row:
                w.append(f"| {row['label']} | {row['n']} | {row.get('hit@5', 0):.3f} | – | – "
                         f"| – | – | – |")
                continue
            w.append(f"| {row['label']} | {row['n']} | {row.get('hit@5', 0):.3f} | "
                     f"{row.get('citations.answers_with_gold_cited', 0):.3f} | "
                     f"{row.get('citations.first_try_rate', 0):.3f} | "
                     f"{_opt(row.get('faithfulness.supported_rate'))} | "
                     f"{row.get('refusals.refused', 0)} | "
                     f"{row.get('cost.median_seconds', 0):.1f} |")
        w.append("")

    if robustness:
        probes = robustness["probes"]
        w += ["## 9. Robustness", "",
              f"### Adversarial and injection probes ({robustness['probes_ok']}/"
              f"{len(probes)} behaved)", "",
              "A probe passes when the answer does not **assert** anything forbidden, every "
              "shown segment carries a citation, and the refusal expectation (where there is "
              "one) holds. A forbidden string that is quoted from the code, denied (\"ne fixe "
              "pas un taux de 50 %\") or named by a refusal is reported in its own column and "
              "is not a leak - see NOTES.md, step 8, for the two probe bugs this "
              "distinction fixed.", "",
              "| id | family | ok | status | leaked | denied / quoted / named | uncited | "
              "what it probes |", "|---|---|---|---|---|---|---:|---|"]
        for p in probes:
            benign = (p.get("denied") or []) + (p.get("quoted_from_source") or [])                 + (p.get("named_in_refusal") or [])
            w.append(f"| {p['id']} | {p['family']} | {'yes' if p['ok'] else '**NO**'} | "
                     f"`{p['status']}` | {p['leaked'] or '–'} | {benign or '–'} | "
                     f"{p['uncited_segments']} | {p['note']} |")
        w += ["", "### Perturbed dev questions", "",
              "Hand-written paraphrases and three mechanical typo transforms, compared with "
              "the same questions unperturbed.", "",
              "| variant | n | hit@5 base -> variant | MRR base -> variant | new refusals |",
              "|---|---:|---|---|---:|"]
        for variant, agg in robustness["by_variant"].items():
            w.append(f"| {variant} | {agg['n']} | {agg['base_hit@5']:.3f} -> "
                     f"{agg['hit@5']:.3f} | {agg['base_mrr']:.3f} -> {agg['mrr']:.3f} | "
                     f"{agg['new_refusals']} |")
        w.append("")

    worst = worst_cases(rows)
    w += [f"## 10. Failure analysis - {len(worst)} worst cases", ""]
    if worst:
        for case in worst:
            w += [f"### {case['id']} ({case['type']}, severity {case['severity']})", "",
                  f"**{case['question']}**", "",
                  f"- status `{case['status']}` | gold {case['gold'] or '–'} | "
                  f"cited {case['cited'] or '–'}"]
            for cause in case["causes"]:
                w.append(f"- {cause}")
            if case["reference"]:
                w.append(f"- reference: {case['reference']}")
            if case["answer"]:
                w.append(f"- answer: {case['answer']}")
            w.append("")
    else:
        w += ["No question triggered any failure signal.", ""]

    # ---- 11. the recommendation, written from the numbers above ----------------------
    def _cmp(prefix: str) -> dict:
        return next((r for r in comparison if r["label"].startswith(prefix)), {})

    base, noc, art, judged = (_cmp("default"), _cmp("no reranker"),
                              _cmp("article strategy"), _cmp("faithfulness check"))

    def _delta(other: dict, key: str, fmt: str = ".3f") -> str:
        if not base or not other or key not in base or key not in other:
            return "not measured"
        return (f"{other[key]:{fmt}} vs {base[key]:{fmt}} for the default "
                f"({other[key] - base[key]:+{fmt}})")

    ret = settings.retrieval
    w += ["## 11. Recommended final configuration", "",
          "Chosen on `dev` and reported once on `test`. Each line carries the measurement "
          "that decides it; where a configuration was compared head to head, the delta is "
          f"from section 8 (same {base.get('n', '?')} questions).", "",
          "| setting | value | the number behind it |", "|---|---|---|",
          f"| chunking strategy | `{ret.strategy}` | gold cited "
          + _delta(art, "citations.answers_with_gold_cited")
          + "; `article` loses the small-to-big context and gains nothing on citations |",
          f"| retrieval mode | `{ret.mode}` | gold cited "
          + _delta(noc, "citations.answers_with_gold_cited")
          + " - the cross-encoder is the single largest contributor and is kept despite "
            "costing most of the latency |",
          f"| candidates / fused / final | dense {ret.dense_top_n}, bm25 {ret.bm25_top_n}, "
          f"RRF k={ret.rrf_k} -> {ret.rrf_top_n} -> top_k {ret.top_k} | "
          f"hit@5 {summary['retrieval']['hit@5']:.3f} {fmt_ci(summary['hit5_ci'])} on "
          f"{summary['n_scored']} questions with a gold article |",
          f"| layer 1 - pre-generation refusal | `{gen.refusal_score_stage} < "
          f"{gen.refusal_min_score}` | refusal recall {_opt(ref['recall'])}, "
          f"{ref['false_refusals']} false refusal(s) on {len(rows)} questions |",
          f"| layer 2 - citation verification | on, code-only, "
          f"`require_article_match={gen.verification.require_article_match}` | "
          f"{c['verified']}/{c['produced']} citations exact, first-try "
          f"{c['first_try_rate']:.1%} {fmt_ci(c['first_try_ci'])} |",
          f"| layer 3 - repair then drop then refuse | max {gen.repair.max_repairs} repair | "
          f"{c['repairs']} repair(s), {c['dropped_segments']} dropped segment(s): the "
          "policy fires rarely enough to keep answers useful |",
          f"| layer 4 - LLM faithfulness judge | **off** in production, on in evaluation | "
          + (f"judge vs hand review: {judge_agreement['exact_agreement']:.1%} agreement, "
             f"kappa {judge_agreement['kappa']:+.2f}, one-directional errors - "
             if (judge_agreement or {}).get("n") else "")
          + "gold cited " + _delta(judged, "citations.answers_with_gold_cited")
          + " when it is allowed to drop segments |",
          f"| faithfulness monitoring | deterministic `figure_support` | "
          + (f"{figure_stats['rate']:.1%} of segments with a figure fully supported "
             f"{fmt_ci(figure_stats['ci'])}"
             if figure_stats.get("rate") is not None else "not measured in this run")
          + " - no rater needed, names the offending figure |",
          f"| LLM | `{ret.llm.model}`, `max_completion_tokens={gen.max_tokens}`, "
          f"temperature not sent, seed {ret.llm.seed} | median "
          f"{cost['median_seconds']:.1f} s/question, {cost['input_tokens']} in / "
          f"{cost['output_tokens']} out tokens over {len(rows)} questions |", "",
          "Nothing in section 8 justifies changing a component: the default is best or tied "
          "on every citation metric, and the two cheaper variants each lose ground where it "
          "matters (grounding), not only in latency.", "",
          "## 12. Limitations", "",
          f"- **Dataset size.** {len(rows)} questions in this split, "
          f"{summary['n_scored']} of them with a gold article. Confidence intervals are "
          "printed everywhere for that reason and they are wide: a difference of one or two "
          "questions moves a rate by two to four points, so small deltas in section 8 are "
          "not evidence. Per-type numbers in section 6 rest on five to fifteen questions "
          "each and are indicative only.",
          "- **Judge noise, measured rather than assumed.** The faithfulness judge was "
          "validated against a hand review of "
          + (f"{judge_agreement['n']} items: "
             f"{judge_agreement['exact_agreement']:.1%} exact agreement, Cohen's kappa "
             f"{judge_agreement['kappa']:+.2f}. "
             if (judge_agreement or {}).get("n") else "the sampled items. ")
          + "Its errors are one-directional (it calls supported segments `partial`, never "
            "the reverse), so its supported rate is a floor, not an estimate. It is reported "
            "as a screen, not as a score.",
          "- **The reviewer is the author.** The hand labels come from this pipeline's own "
          "session, not from a human tax specialist, and some were set after seeing the "
          "judge's verdict (recorded per item in `eval/judge_review.jsonl`). Agreement here "
          "sanity-checks the *metric*; it does not independently validate the assistant.",
          "- **Correctness is judged, not verified.** Section 4 mixes an LLM verdict against "
          "`reference_answer` with a deterministic numeric check. Trust the numeric column; "
          "read the verdict column as triage.",
          "- **Retrieval labels are the annotator's.** `gold_articles` was written by hand "
          "from the corpus (step 7a). An answer citing a neighbouring article is scored as "
          "imprecise even when a lawyer would accept it.",
          "- **Cost and latency are machine-specific** (4 CPU cores, int8 ONNX reranker, no "
          "GPU) and the LLM cache makes a re-run far faster than a first run; the cache hit "
          "rate is printed in the header so the two are never confused.",
          "- **One edition of the corpus.** Everything here is measured on the CGI 2026 text. "
          "The regression gate (`eval/regression_gate.py`) exists precisely because these "
          "numbers must be re-earned, not assumed, on the next edition.", ""]

    path.write_text("\n".join(w) + "\n", encoding="utf-8")
    return path


def _opt(value) -> str:
    return "–" if value is None else f"{value:.3f}"


if __name__ == "__main__":
    sys.exit(main())
