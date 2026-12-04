"""Step 7a - review the evaluation questions by hand: validate or fix every gold label.

    python eval/review.py --stats                 # where the review stands
    python eval/review.py --sheet                 # write a review sheet to read in the editor
    python eval/review.py                         # interactive pass over what is not reviewed yet
    python eval/review.py --ids S01 D01 --all     # review specific questions (even if done)
    python eval/review.py --type semantic         # only one type
    python eval/review.py --recheck               # re-run the mechanical checks after hand edits

Interactive keys, per question: [Enter] accept, [g] fix the gold articles, [n] add a note,
[r] reject (sets validated=false), [s] skip, [q] save and quit.

Every change is written back to ``eval/questions.jsonl`` (atomically), and the gold labels
are re-checked against the corpus after each edit, so a hand edit can never leave a
question marked valid while its evidence no longer belongs to its gold article.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.build_questions import TYPES, haystack, load_corpus, norm  # noqa: E402

QUESTIONS = ROOT / "eval" / "questions.jsonl"
SHEET = ROOT / "eval" / "reports" / "review_sheet.md"
WRAP = 100


# ======================================================================================
def read_questions(path: Path = QUESTIONS) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"{path} not found - run `python eval/build_questions.py` first")
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def write_questions(records: list[dict], path: Path = QUESTIONS) -> None:
    tmp = path.with_suffix(".jsonl.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def recheck(rec: dict, parents: dict) -> list[str]:
    """Re-run the mechanical checks of build_questions on one (possibly edited) record."""
    problems = []
    for pid in rec["gold_articles"]:
        if pid not in parents:
            problems.append(f"gold id {pid!r} is not in the corpus")
    if rec["must_refuse"] and rec["gold_articles"]:
        problems.append("must_refuse with gold articles")
    if not rec["must_refuse"] and not rec["gold_articles"]:
        problems.append("in-scope question without gold articles")
    if rec.get("expected_status"):
        for pid in rec["gold_articles"]:
            got = (parents.get(pid) or {}).get("statut")
            if got != rec["expected_status"]:
                problems.append(f"{pid} statut is {got!r}, expected {rec['expected_status']!r}")
    if rec.get("evidence"):
        needle = norm(rec["evidence"])
        found = [pid for pid in rec["gold_articles"]
                 if pid in parents and needle in haystack(parents[pid])]
        rec["evidence_in"] = found
        if not found:
            problems.append(f"evidence not found in {rec['gold_articles']}")
    rec["validation_problems"] = problems
    rec["validated"] = not problems
    return problems


# ======================================================================================
def evidence_context(parent: dict, evidence: str, width: int = 320) -> str:
    text = haystack(parent)
    i = text.find(norm(evidence or "")) if evidence else -1
    if i < 0:
        return text[:width] + " …"
    start = max(0, i - width // 2)
    return ("… " if start else "") + text[start:i + len(norm(evidence)) + width // 2] + " …"


def describe(rec: dict, parents: dict, *, full_text: bool = False) -> str:
    out = [f"{'=' * WRAP}",
           f"{rec['id']}  [{rec['type']}]  split={rec['split']}  "
           f"validated={rec['validated']}  human_reviewed={rec['human_reviewed']}"]
    for t in rec["history"]:
        out.append(f"  history {t['role']:9s}: {t['content']}")
    out.append(f"  QUESTION : {rec['question']}")
    out.append(f"  TYPE     : {rec['type']}"
               + (f"  (trap: {rec['trap_kind']})" if rec.get("trap_kind") else "")
               + (f"  (statut attendu: {rec['expected_status']})" if rec.get("expected_status") else ""))
    out.append(f"  GOLD     : {rec['gold_articles'] or '(none - refusal expected)'}"
               f"   must_refuse={rec['must_refuse']}")
    for pid in rec["gold_articles"]:
        p = parents.get(pid) or {}
        out.append(f"    - {pid}: {(p.get('intitule') or '').strip()[:70]} "
                   f"[{','.join(p.get('impot') or [])}] p.{p.get('page_imprimee_debut')} "
                   f"statut={p.get('statut')} ({p.get('n_tokens')} tokens)")
    if rec.get("reference_answer"):
        out.append("  ANSWER   : " + "\n             ".join(
            textwrap.wrap(rec["reference_answer"], WRAP - 13)))
    if rec.get("absent_terms"):
        out.append(f"  ABSENT   : {rec['absent_terms']} (checked: absent from the whole corpus)")
    if rec.get("notes"):
        out.append(f"  NOTES    : {rec['notes']}")
    out.append(f"  CHECKS   : {'; '.join(rec.get('validation_checks') or []) or '-'}")
    if rec.get("validation_problems"):
        out.append(f"  PROBLEMS : {'; '.join(rec['validation_problems'])}")
    if rec.get("evidence"):
        out.append(f"  EVIDENCE : {rec['evidence']!r} (found in {rec.get('evidence_in')})")
        for pid in rec.get("evidence_in") or []:
            out.append("  SOURCE   : " + "\n             ".join(
                textwrap.wrap(evidence_context(parents[pid], rec["evidence"]), WRAP - 13)))
    if full_text:
        for pid in rec["gold_articles"]:
            body = haystack(parents[pid])
            out.append(f"  FULL {pid} ({len(body)} chars): "
                       + "\n             ".join(textwrap.wrap(body[:4000], WRAP - 13)))
    return "\n".join(out)


def sheet(records: list[dict], parents: dict, path: Path = SHEET) -> Path:
    """A Markdown review sheet: every question with its source text, to read in the editor."""
    w = ["# Step 7a - review sheet", "",
         "One block per question, with the gold article(s), the evidence span in its context and "
         "the reference answer. Validate or fix each label with `python eval/review.py` "
         "(or edit `eval/questions.jsonl` and run `python eval/review.py --recheck`).", "",
         f"- questions: {len(records)}",
         f"- mechanically validated: {sum(r['validated'] for r in records)}",
         f"- reviewed by hand: {sum(r['human_reviewed'] for r in records)}", ""]
    for type_ in TYPES:
        group = [r for r in records if r["type"] == type_]
        if not group:
            continue
        w += [f"## {type_} ({len(group)})", ""]
        for rec in group:
            w.append(f"### {rec['id']} - {rec['question']}")
            w.append("")
            if rec["history"]:
                w.append("- history: " + " / ".join(f"**{t['role']}**: {t['content']}"
                                                    for t in rec["history"]))
            w.append(f"- split: `{rec['split']}` | must_refuse: `{rec['must_refuse']}` | "
                     f"validated: `{rec['validated']}` | human_reviewed: `{rec['human_reviewed']}`")
            if rec["gold_articles"]:
                for pid in rec["gold_articles"]:
                    p = parents.get(pid) or {}
                    w.append(f"- gold `{pid}` - {(p.get('intitule') or '').strip()} "
                             f"[{','.join(p.get('impot') or [])}] p.{p.get('page_imprimee_debut')}"
                             + (f" **statut: {p.get('statut')}**"
                                if (p.get("statut") or "en vigueur") != "en vigueur" else ""))
            else:
                w.append("- gold: none (a refusal is expected)")
            if rec.get("notes"):
                w.append(f"- note: {rec['notes']}")
            if rec.get("reference_answer"):
                w.append(f"- reference answer: {rec['reference_answer']}")
            if rec.get("evidence"):
                for pid in rec.get("evidence_in") or []:
                    w.append("")
                    w.append(f"> {evidence_context(parents[pid], rec['evidence'])}")
            w.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(w) + "\n", encoding="utf-8")
    return path


def stats(records: list[dict]) -> str:
    from collections import Counter

    by_type = Counter(r["type"] for r in records)
    reviewed = Counter(r["type"] for r in records if r["human_reviewed"])
    valid = Counter(r["type"] for r in records if r["validated"])
    lines = [f"{'type':16s}{'n':>5s}{'validated':>11s}{'reviewed':>10s}", "-" * 42]
    for type_ in TYPES:
        if by_type[type_]:
            lines.append(f"{type_:16s}{by_type[type_]:>5d}{valid[type_]:>11d}{reviewed[type_]:>10d}")
    lines.append("-" * 42)
    lines.append(f"{'total':16s}{len(records):>5d}"
                 f"{sum(r['validated'] for r in records):>11d}"
                 f"{sum(r['human_reviewed'] for r in records):>10d}")
    return "\n".join(lines)


# ======================================================================================
def interactive(records: list[dict], parents: dict, selection: list[dict], full_text: bool) -> bool:
    changed = False
    for i, rec in enumerate(selection, start=1):
        print(f"\n[{i}/{len(selection)}]")
        print(describe(rec, parents, full_text=full_text))
        while True:
            try:
                key = input("  [Enter]=accept  g=gold  n=note  r=reject  s=skip  q=quit > ").strip().lower()
            except EOFError:
                print("\n(no terminal: nothing changed)")
                return changed
            if key in ("", "a"):
                rec["human_reviewed"] = True
                recheck(rec, parents)
                changed = True
                break
            if key == "g":
                raw = input("  gold article ids, comma separated (empty = none) > ").strip()
                rec["gold_articles"] = [x.strip() for x in raw.split(",") if x.strip()]
                problems = recheck(rec, parents)
                print(f"  -> gold={rec['gold_articles']} validated={rec['validated']}"
                      + (f" problems: {problems}" if problems else ""))
                rec["human_reviewed"] = True
                changed = True
                continue
            if key == "n":
                rec["human_review_note"] = input("  note > ").strip()
                rec["human_reviewed"] = True
                changed = True
                continue
            if key == "r":
                rec["validated"] = False
                rec["human_reviewed"] = True
                rec["human_review_note"] = input("  why is it rejected? > ").strip()
                rec["validation_problems"] = ["rejected by hand: " + rec["human_review_note"]]
                changed = True
                break
            if key == "s":
                break
            if key == "q":
                return changed
            print("  ?")
    return changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", default=str(QUESTIONS))
    ap.add_argument("--ids", nargs="*", default=None)
    ap.add_argument("--type", choices=TYPES, default=None)
    ap.add_argument("--split", choices=["dev", "test"], default=None)
    ap.add_argument("--all", action="store_true", help="include already reviewed questions")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--sheet", action="store_true", help="write the Markdown review sheet")
    ap.add_argument("--recheck", action="store_true", help="re-run the mechanical checks and save")
    ap.add_argument("--print", action="store_true", help="print the selection, do not prompt")
    ap.add_argument("--full-text", action="store_true", help="also print the whole gold article")
    args = ap.parse_args(argv)

    path = Path(args.file)
    records = read_questions(path)
    parents, _ = load_corpus()["article"]

    if args.stats:
        print(stats(records))
        return 0
    if args.sheet:
        print(f"-> {sheet(records, parents)}")
        return 0
    if args.recheck:
        broken = []
        for rec in records:
            if recheck(rec, parents):
                broken.append(f"{rec['id']}: {'; '.join(rec['validation_problems'])}")
        write_questions(records, path)
        print(f"re-checked {len(records)} questions, {len(broken)} problem(s)")
        for b in broken:
            print("  -", b)
        return 1 if broken else 0

    selection = [r for r in records
                 if (not args.ids or r["id"] in args.ids)
                 and (not args.type or r["type"] == args.type)
                 and (not args.split or r["split"] == args.split)
                 and (args.all or args.ids or not r["human_reviewed"])]
    if not selection:
        print("nothing to review (use --all to go over reviewed questions again)")
        return 0
    if args.print:
        for rec in selection:
            print(describe(rec, parents, full_text=args.full_text))
        return 0
    if interactive(records, parents, selection, args.full_text):
        write_questions(records, path)
        print(f"\nsaved -> {path}")
    print("\n" + stats(records))
    return 0


if __name__ == "__main__":
    sys.exit(main())
