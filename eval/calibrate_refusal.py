"""Step 6, layer 1 - calibrate the pre-generation refusal threshold on `dev`.

    python eval/calibrate_refusal.py                      # from the dev per-question CSV
    python eval/calibrate_refusal.py --score top_dense    # calibrate another stage's score
    python eval/calibrate_refusal.py --max-false-refusal 0.02

Reads `eval/reports/per_question_<split>.csv` (produced by `eval/evaluate_retrieval.py`),
sweeps a threshold over the top-1 score of one stage and prints, for each value:

* **caught**   - must_refuse questions whose score falls below the threshold (good);
* **false**    - answerable questions refused although their gold article was retrieved (bad);
* **salvaged** - answerable questions refused *and* whose gold article was NOT retrieved
  (also good: refusing beats answering from the wrong article).

The recommended threshold is the one catching the most must_refuse questions while keeping
`false` at or below the budget (default 5 %). Questions that direct access already settles
(`status: direct`/`not_found`, no stage score) are excluded from the sweep and counted
separately - they never reach the LLM anyway.

Writes `eval/reports/refusal_threshold_<split>.md`.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

REPORTS = ROOT / "eval" / "reports"
SCORES = ("top_rerank", "top_dense", "top_bm25", "top_rrf")


def load_rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


def to_float(value: str | None):
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def sweep(rows: list[dict], score_key: str, steps: int = 24):
    scored = [r for r in rows if to_float(r.get(score_key)) is not None]
    must = [r for r in scored if r["must_refuse"] == "1"]
    answerable = [r for r in scored if r["must_refuse"] != "1"]
    hit = [r for r in answerable if to_float(r.get("hit@5")) == 1.0]
    missed = [r for r in answerable if to_float(r.get("hit@5")) == 0.0]
    values = sorted({to_float(r[score_key]) for r in scored})
    if not values:
        return [], {}
    lo, hi = values[0], values[-1]
    grid = [lo + (hi - lo) * i / steps for i in range(steps + 1)]
    table = []
    for t in grid:
        table.append({
            "threshold": t,
            "caught": sum(to_float(r[score_key]) < t for r in must),
            "n_must": len(must),
            "false": sum(to_float(r[score_key]) < t for r in hit),
            "n_hit": len(hit),
            "salvaged": sum(to_float(r[score_key]) < t for r in missed),
            "n_missed": len(missed),
        })
    stats = {"n_scored": len(scored), "n_must": len(must), "n_hit": len(hit),
             "n_missed": len(missed), "min": lo, "max": hi}
    return table, stats


def recommend(table: list[dict], max_false_rate: float):
    best = None
    for row in table:
        false_rate = row["false"] / row["n_hit"] if row["n_hit"] else 0.0
        if false_rate > max_false_rate:
            continue
        key = (row["caught"] + row["salvaged"], -row["false"], row["threshold"])
        if best is None or key > best[0]:
            best = (key, row)
    return best[1] if best else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="dev")
    ap.add_argument("--csv", default=None)
    ap.add_argument("--score", choices=SCORES, default="top_rerank")
    ap.add_argument("--max-false-refusal", type=float, default=0.05)
    ap.add_argument("--steps", type=int, default=24)
    args = ap.parse_args(argv)

    path = Path(args.csv) if args.csv else REPORTS / f"per_question_{args.split}.csv"
    if not path.exists():
        print(f"{path} not found - run eval/evaluate_retrieval.py --split {args.split} first")
        return 1
    rows = load_rows(path)
    settled = [r for r in rows if to_float(r.get(args.score)) is None]

    w = [f"# Step 6 layer 1 - refusal threshold on `{args.split}`", "",
         f"- source: `{path.relative_to(ROOT).as_posix()}` ({len(rows)} questions)",
         f"- score swept: **{args.score}** (top-1 of that stage)",
         f"- false-refusal budget: {args.max_false_refusal:.0%}", ""]

    if settled:
        kinds: dict[str, int] = {}
        for r in settled:
            kinds[r["status"]] = kinds.get(r["status"], 0) + 1
        w += [f"{len(settled)} question(s) never reach the threshold because direct access "
              f"settles them before any search: "
              + ", ".join(f"`{k}` × {v}" for k, v in sorted(kinds.items())),
              "", f"Of those, {sum(1 for r in settled if r['must_refuse'] == '1')} are "
                  f"must_refuse questions already refused deterministically "
                  f"(a non-existent article id), and "
                  f"{sum(1 for r in settled if r['must_refuse'] != '1')} are answered from "
                  f"`parents.jsonl` with no LLM call at all.", ""]

    all_tables = {}
    for score in SCORES:
        table, stats = sweep(rows, score, args.steps)
        if table:
            all_tables[score] = (table, stats)

    table, stats = all_tables.get(args.score, ([], {}))
    if not table:
        print(f"no {args.score} values in {path}")
        return 1

    w += [f"## Sweep on `{args.score}`", "",
          f"{stats['n_scored']} questions reach the search stages: {stats['n_must']} must_refuse, "
          f"{stats['n_hit']} answerable with the gold article retrieved, "
          f"{stats['n_missed']} answerable with the gold article missed.", "",
          "| threshold | caught (must_refuse) | false refusals | salvaged (missed gold) |",
          "|---:|---:|---:|---:|"]
    for row in table:
        w.append(f"| {row['threshold']:.2f} | {row['caught']}/{row['n_must']} | "
                 f"{row['false']}/{row['n_hit']} | {row['salvaged']}/{row['n_missed']} |")
    w.append("")

    best = recommend(table, args.max_false_refusal)
    if best:
        w += ["## Recommended threshold", "",
              f"**{args.score} < {best['threshold']:.2f} -> refuse before calling the LLM.**", "",
              f"- catches {best['caught']} of {best['n_must']} must_refuse questions that reach "
              f"the search stages",
              f"- refuses {best['false']} of {best['n_hit']} answerable questions whose gold "
              f"article *was* retrieved "
              f"({best['false'] / best['n_hit']:.1%}, budget {args.max_false_refusal:.0%})",
              f"- also refuses {best['salvaged']} of {best['n_missed']} answerable questions whose "
              f"gold article was missed, where refusing is the better outcome", ""]
    else:
        w += ["## Recommended threshold", "",
              f"No threshold stays inside the {args.max_false_refusal:.0%} false-refusal budget: "
              f"the two score distributions overlap too much on this split. Keep layer 1 off "
              f"(`refusal_min_score: null`) and rely on citation verification.", ""]

    w += ["## Separation of the other stage scores", "",
          "| score | must_refuse median | answerable median | overlap |", "|---|---:|---:|---|"]
    for score, (tbl, st) in all_tables.items():
        must_vals = sorted(to_float(r[score]) for r in rows
                           if r["must_refuse"] == "1" and to_float(r.get(score)) is not None)
        ans_vals = sorted(to_float(r[score]) for r in rows
                          if r["must_refuse"] != "1" and to_float(r.get(score)) is not None)
        if not must_vals or not ans_vals:
            continue
        med = lambda v: v[len(v) // 2]                              # noqa: E731
        overlap = "yes" if max(must_vals) >= med(ans_vals) else "no"
        w.append(f"| {score} | {med(must_vals):.3f} | {med(ans_vals):.3f} | "
                 f"{overlap} (must_refuse max {max(must_vals):.3f} vs answerable p50 "
                 f"{med(ans_vals):.3f}) |")
    w.append("")

    out = REPORTS / f"refusal_threshold_{args.split}.md"
    out.write_text("\n".join(w) + "\n", encoding="utf-8")
    print("\n".join(w[-14:]))
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
