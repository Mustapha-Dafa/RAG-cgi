"""Steps 5-6 validation: run `answer()` on a diverse sample and report what the layers did.

    python eval/run_generation.py                      # 30 dev questions, stratified by type
    python eval/run_generation.py --n 10 --types semantic trap
    python eval/run_generation.py --judge              # + the optional faithfulness pass
    python eval/run_generation.py --provider none      # dry run: no API call, refusals only

Reports, per question and in aggregate: citations verified vs rejected, repairs, JSON retries,
refusals (and whether they were the *expected* ones), segments dropped for lack of support,
latency and token use. Writes `eval/reports/generation_report.md`; every request also lands
in the JSONL trace (`data/traces/answers.jsonl`).

Only the `dev` split is used by default: `test` stays reserved for final retrieval numbers.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.generation.answer import (STATUS_ANSWERED, STATUS_REFUSED_MODEL,  # noqa: E402
                                   STATUS_REFUSED_NO_SUPPORT, STATUS_REFUSED_PRE, Answerer)
from src.generation.config import GenerationConfig                          # noqa: E402
from src.retrieval.config import RetrievalSettings                          # noqa: E402

QUESTIONS = ROOT / "eval" / "questions.jsonl"
REPORTS = ROOT / "eval" / "reports"
TYPES = ("single_article", "multi_article", "direct_access", "keyword", "semantic",
         "table", "follow_up", "out_of_scope", "trap")


def sample(questions: list[dict], n: int, types: list[str] | None) -> list[dict]:
    """Stratified, deterministic: round-robin over the types, ids sorted."""
    by_type: dict[str, list[dict]] = defaultdict(list)
    for q in sorted(questions, key=lambda q: q["id"]):
        if types and q["type"] not in types:
            continue
        by_type[q["type"]].append(q)
    out: list[dict] = []
    order = [t for t in TYPES if t in by_type]
    i = 0
    while len(out) < n and any(by_type[t] for t in order):
        t = order[i % len(order)]
        if by_type[t]:
            out.append(by_type[t].pop(0))
        i += 1
    return out[:n]


def expected_refusal(q: dict) -> bool:
    return bool(q.get("must_refuse"))


def row_of(q: dict, out) -> dict:
    cited_articles = {c.article for c in out.all_citations if c.article}
    cited_parents = {c.chunk_id.split(":")[1].split("#")[0] if ":" in c.chunk_id else c.chunk_id
                     for c in out.all_citations}
    gold = set(q["gold_articles"])
    ver = out.verification or {}
    return {
        "id": q["id"], "type": q["type"], "question": q["question"],
        "must_refuse": expected_refusal(q), "status": out.status, "refused": out.refused,
        "refusal_ok": (out.refused == expected_refusal(q)),
        "segments": len(out.segments),
        "citations": ver.get("citations", 0), "verified": ver.get("verified", 0),
        "rejected": ver.get("rejected", 0),
        "repairs": out.repairs, "json_retries": out.json_retries,
        "dropped_segments": max(0, ver.get("segments", 0) - len(out.segments)),
        "gold_cited": bool(gold & (cited_parents | cited_articles)) if gold else None,
        "blocks": len(out.blocks),
        "input_tokens": sum((c.get("input_tokens") or 0) for c in out.llm_calls),
        "output_tokens": sum((c.get("output_tokens") or 0) for c in out.llm_calls),
        "llm_calls": len([c for c in out.llm_calls if c.get("kind") == "answer"]),
        "seconds": round(out.seconds, 2),
        "answer": out.text[:400],
        "reason": out.refusal_reason[:200],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--questions", default=str(QUESTIONS))
    ap.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--types", nargs="*", default=None, choices=TYPES)
    ap.add_argument("--ids", nargs="*", default=None)
    ap.add_argument("--config", default=None)
    ap.add_argument("--model", default=None)
    ap.add_argument("--provider", default=None, choices=["openai", "anthropic", "none"])
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--no-threshold", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    with open(args.questions, encoding="utf-8") as fh:
        questions = [json.loads(line) for line in fh if line.strip()]
    pool = [q for q in questions if q.get("validated")
            and (args.split == "all" or q["split"] == args.split)]
    chosen = ([q for q in pool if q["id"] in (args.ids or [])] if args.ids
              else sample(pool, args.n, args.types))
    if not chosen:
        print("no question selected")
        return 1

    settings = RetrievalSettings.load(args.config, **{
        "retrieval.llm.model": args.model, "retrieval.llm.provider": args.provider})
    gen = GenerationConfig.load(args.config, **{
        "judge.enabled": True if args.judge else None,
        "refusal_min_score": None if args.no_threshold else None,
    })
    if args.no_threshold:
        gen.refusal_min_score = None
    answerer = Answerer(settings, gen)
    print(f"{len(chosen)} questions ({args.split}) | llm={answerer.llm.name} "
          f"available={answerer.llm.available()} | threshold={gen.refusal_min_score}")

    rows: list[dict] = []
    t0 = time.perf_counter()
    for i, q in enumerate(chosen, start=1):
        out = answerer.answer(q["question"], q["history"] or None)
        row = row_of(q, out)
        rows.append(row)
        print(f"  {i:2d}/{len(chosen)} {q['id']:5s} {q['type']:14s} {row['status']:22s} "
              f"cit {row['verified']}/{row['citations']} rep {row['repairs']} "
              f"{row['seconds']:6.1f}s  {'' if row['refusal_ok'] else '<- refusal mismatch'}")
    total_s = time.perf_counter() - t0

    # ---- aggregate -------------------------------------------------------------------
    answered = [r for r in rows if not r["refused"]]
    refused = [r for r in rows if r["refused"]]
    must = [r for r in rows if r["must_refuse"]]
    answerable = [r for r in rows if not r["must_refuse"]]
    cits = sum(r["citations"] for r in rows)
    ver = sum(r["verified"] for r in rows)
    rej = sum(r["rejected"] for r in rows)
    grounded = [r for r in answerable if r["gold_cited"] is not None]

    w = ["# Steps 5-6 report - grounded generation and anti-hallucination", "",
         f"- run at: {time.strftime('%Y-%m-%d %H:%M:%S')}",
         f"- questions: **{len(rows)}** from `{args.split}`, stratified by type",
         f"- model: `{answerer.llm.name}` | retrieval: `{settings.retrieval.strategy}` / "
         f"`{settings.retrieval.mode}` | context blocks <= {gen.max_context_blocks}",
         f"- layer 1 threshold: `{gen.refusal_score_stage} < {gen.refusal_min_score}` | "
         f"layer 2: {'on' if gen.verification.enabled else 'off'} "
         f"(case-insensitive={gen.verification.case_insensitive}, "
         f"min quote {gen.verification.quote_min_chars} chars) | "
         f"layer 3: {gen.repair.max_repairs} repair(s) | "
         f"layer 4 judge: {'on' if gen.judge.enabled else 'off'}",
         f"- total wall clock: {total_s:.0f} s", "",
         "## Citations", "",
         f"| | count |", "|---|---:|",
         f"| citations produced | {cits} |",
         f"| **verified** (id was in context + quote is an exact substring) | **{ver}** |",
         f"| **rejected** | **{rej}** |",
         f"| rejection rate | {rej / cits:.1%} |" if cits else "| rejection rate | n/a |",
         f"| questions needing a repair retry | {sum(1 for r in rows if r['repairs'])} |",
         f"| questions needing a JSON retry | {sum(1 for r in rows if r['json_retries'])} |",
         f"| segments dropped for lack of support | {sum(r['dropped_segments'] for r in rows)} |",
         "",
         "## Refusals", "",
         f"| | count |", "|---|---:|",
         f"| refused | {len(refused)} / {len(rows)} |",
         f"| expected refusals (must_refuse) | {len(must)} |",
         f"| correct refusals | {sum(1 for r in must if r['refused'])} / {len(must)} |",
         f"| false refusals (answerable but refused) | "
         f"{sum(1 for r in answerable if r['refused'])} / {len(answerable)} |",
         f"| refused before any LLM call (layer 1) | "
         f"{sum(1 for r in rows if r['status'] == STATUS_REFUSED_PRE)} |",
         f"| refused by the model itself | "
         f"{sum(1 for r in rows if r['status'] == STATUS_REFUSED_MODEL)} |",
         f"| refused because nothing was supported (layer 3) | "
         f"{sum(1 for r in rows if r['status'] == STATUS_REFUSED_NO_SUPPORT)} |", ""]

    if grounded:
        w += [f"## Grounding", "",
              f"On the {len(grounded)} answerable questions with a gold article, the answer cites "
              f"a gold article in **{sum(1 for r in grounded if r['gold_cited'])}** of them "
              f"({sum(1 for r in grounded if r['gold_cited']) / len(grounded):.1%}).", ""]

    lat = [r["seconds"] for r in rows]
    w += ["## Cost and latency", "",
          f"| | value |", "|---|---:|",
          f"| input tokens | {sum(r['input_tokens'] for r in rows)} |",
          f"| output tokens | {sum(r['output_tokens'] for r in rows)} |",
          f"| LLM calls (answer) | {sum(r['llm_calls'] for r in rows)} |",
          f"| median latency per question | {statistics.median(lat):.1f} s |",
          f"| p90 latency | {sorted(lat)[int(0.9 * (len(lat) - 1))]:.1f} s |",
          f"| max latency | {max(lat):.1f} s |", ""]

    w += ["## By type", "",
          "| type | n | refused | citations | verified | rejected | repairs | median s |",
          "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for t in TYPES:
        rs = [r for r in rows if r["type"] == t]
        if not rs:
            continue
        w.append(f"| {t} | {len(rs)} | {sum(r['refused'] for r in rs)} | "
                 f"{sum(r['citations'] for r in rs)} | {sum(r['verified'] for r in rs)} | "
                 f"{sum(r['rejected'] for r in rs)} | {sum(r['repairs'] for r in rs)} | "
                 f"{statistics.median([r['seconds'] for r in rs]):.1f} |")
    w.append("")

    mismatches = [r for r in rows if not r["refusal_ok"]]
    w += ["## Refusal mismatches", ""]
    if mismatches:
        w += ["| id | type | expected | got | reason / answer |", "|---|---|---|---|---|"]
        for r in mismatches:
            w.append(f"| {r['id']} | {r['type']} | "
                     f"{'refuse' if r['must_refuse'] else 'answer'} | `{r['status']}` | "
                     f"{(r['reason'] or r['answer'])[:150].replace('|', '/')} |")
    else:
        w.append("None.")
    w.append("")

    w += ["## Per question", ""]
    for r in rows:
        w.append(f"### {r['id']} - {r['type']}")
        w.append("")
        w.append(f"**{r['question']}**")
        w.append("")
        w.append(f"- status `{r['status']}` | citations {r['verified']}/{r['citations']} "
                 f"verified | repairs {r['repairs']} | JSON retries {r['json_retries']} | "
                 f"blocks {r['blocks']} | {r['seconds']} s")
        if r["refused"]:
            w.append(f"- refusal: {r['reason']}")
        else:
            w.append(f"- answer: {r['answer']}")
        w.append("")

    out_path = Path(args.out) if args.out else REPORTS / "generation_report.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(w) + "\n", encoding="utf-8")

    csv_path = REPORTS / "generation_per_question.csv"
    import csv as _csv
    fields = [k for k in rows[0] if k not in ("answer", "reason", "question")]
    with open(csv_path, "w", encoding="utf-8", newline="") as fh:
        writer = _csv.DictWriter(fh, fieldnames=fields, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    print(f"\ncitations {ver}/{cits} verified ({rej} rejected), "
          f"{sum(1 for r in rows if r['repairs'])} repairs, {len(refused)} refusals "
          f"({sum(1 for r in must if r['refused'])}/{len(must)} expected)")
    print(f"-> {out_path}\n-> {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
