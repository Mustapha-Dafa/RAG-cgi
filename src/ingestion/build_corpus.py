#!/usr/bin/env python3
"""Step 1 of the CGI RAG: PDF -> validated, article-level structured corpus.

Run from VS Code (edit the variables just below, then "Run Python File") or from
a terminal:

    python src/ingestion/build_corpus.py
    python src/ingestion/build_corpus.py --source data/raw/CGI-2026.pdf --out data/processed
    python src/ingestion/build_corpus.py --inspect 5 6 119      # layout dump of pages

Outputs (in OUT_DIR): articles.jsonl, annexes.jsonl, reference_tables.jsonl,
tables/*.csv, toc.jsonl, validation_report.txt, corpus_review.md
Deterministic: no OCR, no LLM, no randomness except the seeded review sample.
"""
from __future__ import annotations

# ============================================================================
# Settings for running from VS Code (paths relative to the project root).
# All other tunables live in src/ingestion/config.py.
# ============================================================================
SOURCE_PDF = "data/raw/CGI-2026.pdf"                         # code (+ table of contents)
TOC_PDF = None                                                # None = table of contents inside SOURCE_PDF
TABLES_PDF = "data/raw/CGI-2026-Tableaux de référence.pdf"   # None = reference tables inside SOURCE_PDF
OUT_DIR = "data/processed"
EDITION = "CGI 2026"
# ============================================================================

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import pymupdf  # noqa: E402

from ingestion.config import Config  # noqa: E402
from ingestion.layout import Line, Table, read_page  # noqa: E402
from ingestion.reftables import extract_reference_tables  # noqa: E402
from ingestion.structure import (CodeAssembler, assemble_annexes, build_records,  # noqa: E402
                                 detect_zones)
from ingestion.textutils import Joiner, build_vocabulary  # noqa: E402
from ingestion.toc import (annex_entries_from_toc, code_articles_from_toc, code_headings_from_toc,
                           parse_toc)  # noqa: E402
from ingestion.validation import validate, write_review  # noqa: E402


def _abs(p):
    if p is None:
        return None
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def _rng(z):
    return list(range(z[0], z[1] + 1)) if z else []


def write_jsonl(path: Path, records):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def build(cfg: Config) -> dict:
    t0 = time.time()
    out = cfg.out_dir
    out.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(cfg.source_pdf)
    toc_doc = pymupdf.open(cfg.resolved_toc_pdf()) if cfg.toc_pdf else doc
    zones = detect_zones(doc, cfg, toc_doc)
    print(f"[zones] {zones}")

    # ---- pass 1: read pages (lines, notes, tables) -------------------------
    joiner0 = Joiner()
    pages = {}
    for p in _rng(zones["preamble"]) + _rng(zones["code"]) + _rng(zones["annexes"]):
        pages[p] = read_page(doc, p, cfg, joiner0)
    print(f"[read] {len(pages)} pages in {time.time() - t0:.0f}s")

    # vocabulary for de-hyphenation, final joiner, notes re-joined
    all_lines = [it.raw for pc in pages.values() for it in pc.items if isinstance(it, Line)]
    all_lines += [part for pc in pages.values() for n in pc.notes for part in n.parts]
    joiner = Joiner(build_vocabulary(all_lines))
    notes_all, dups, conts = {}, [], 0
    for pc in pages.values():
        if pc.note_continuation:
            conts += 1
            prev = max((n for n in notes_all.values() if n.page < pc.page), key=lambda n: n.number, default=None)
            if prev:
                prev.parts.append(pc.note_continuation)
                prev.continued_from_prev_page = True
            pc.anomalies.append(f"p{pc.page}: suite de note sans numéro rattachée à la note {prev.number if prev else None}")
        for n in pc.notes:
            if n.number in notes_all:
                dups.append(n.number)
            notes_all[n.number] = n
    for n in notes_all.values():
        n.text = joiner.join(n.parts)
    nums_sorted = sorted(notes_all)
    seq_breaks = sum(1 for a, b in zip(nums_sorted, nums_sorted[1:]) if b != a + 1)
    note_stats = {"total": len(notes_all), "min": nums_sorted[0] if nums_sorted else None,
                  "max": nums_sorted[-1] if nums_sorted else None, "seq_breaks": seq_breaks,
                  "dups": dups, "continuations": conts}

    # ---- code zone -> articles ------------------------------------------------
    code_pages = [pages[p] for p in _rng(zones["code"])]
    asm = CodeAssembler(cfg).run(code_pages)
    code_note_nums = {n.number for pc in code_pages for n in pc.notes}
    stats = Counter()
    for pc in pages.values():
        stats.update(pc.discarded)
    stats.update(asm.stats)
    folio_offsets = {pc.page: pc.page - pc.printed for pc in pages.values() if pc.printed is not None}
    offset = Counter(folio_offsets.values()).most_common(1)[0][0] if folio_offsets else cfg.expected_page_offset
    records, unattached_code = build_records(asm, {k: notes_all[k] for k in code_note_nums},
                                             offset, cfg, joiner, stats)

    # ---- preamble + annexes ---------------------------------------------------
    annex_pages = [pages[p] for p in _rng(zones["annexes"])]
    pre_pages = [pages[p] for p in _rng(zones["preamble"])]
    other_note_nums = {n.number for pc in annex_pages + pre_pages for n in pc.notes} | set(unattached_code)
    annexes, unattached_other = assemble_annexes(annex_pages, cfg, joiner,
                                                 {k: notes_all[k] for k in other_note_nums},
                                                 offset, asm.preamble_lines, pre_pages)
    annex_notes = sum(len(a["notes"]) for a in annexes)

    # ---- table of contents ------------------------------------------------------
    toc_entries = parse_toc(toc_doc, zones["toc"], cfg, joiner) if zones["toc"] else []
    toc_articles = code_articles_from_toc(toc_entries)

    # ---- reference tables ---------------------------------------------------------
    ref_unparsed: list = []
    ref_check = None
    if cfg.tables_pdf:
        tdoc = pymupdf.open(cfg.tables_pdf)
        tpages = list(range(1, tdoc.page_count + 1))
        tsrc = cfg.tables_pdf.name
        if zones["ref"]:
            same = [tdoc[i - 1].get_text() == doc[p - 1].get_text()
                    for i, p in zip(tpages, _rng(zones["ref"]))]
            ref_check = (f"{sum(same)}/{len(tpages)} pages du PDF des tableaux identiques aux pages "
                         f"{zones['ref']} de la source")
    else:
        tdoc, tpages, tsrc = doc, _rng(zones["ref"]), cfg.source_pdf.name
    ref_tables = extract_reference_tables(tdoc, tpages, cfg, joiner, tsrc, out, stats, ref_unparsed)

    # ---- accounting -----------------------------------------------------------------
    def line_chars(pcs):
        return sum(len(it.raw) for pc in pcs for it in pc.items if isinstance(it, Line))

    def table_chars(tables):
        return sum(len(c) for t in tables for r in t.rows for c in r)
    art_line_chars = sum(len(l.raw) for a in asm.articles for k, b in a.blocks if k == "para" for l in b)
    art_table_chars = table_chars([b for a in asm.articles for k, b in a.blocks if k == "table"])
    code_tables = [it for pc in code_pages for it in pc.items if isinstance(it, Table)]
    accounting = {
        "code: lignes de corps extraites": line_chars(code_pages),
        "code: -> texte des articles": art_line_chars,
        "code: -> intitulés d'articles": stats["car_intitules_articles"],
        "code: -> titres de hiérarchie": stats["car_titres_hierarchie"],
        "code: -> préambule (annexes.jsonl)": sum(len(l.raw) for l in asm.preamble_lines),
        "code: -> lignes hors article (signalées §9)": sum(len(t) for _, t in asm.orphans),
        "code: écart non expliqué": line_chars(code_pages) - art_line_chars - stats["car_intitules_articles"]
        - stats["car_titres_hierarchie"] - sum(len(l.raw) for l in asm.preamble_lines)
        - sum(len(t) for _, t in asm.orphans),
        "code: cellules de tableaux extraites": table_chars(code_tables),
        "code: -> tableaux dans les articles": art_table_chars,
        "toutes zones: notes de bas de page (texte brut)": stats["notes"],
        "toutes zones: en-têtes courants supprimés": stats["entete_courant"],
        "toutes zones: folios supprimés": stats["folio"],
        "annexes+préambule: lignes extraites": line_chars(annex_pages + pre_pages),
    }

    # ---- validation + outputs ------------------------------------------------------
    anomalies = [a for pc in pages.values() for a in pc.anomalies]
    ctx = {
        "articles": records, "toc_articles": toc_articles, "zones": zones,
        "source": cfg.source_pdf.name, "n_pages": doc.page_count,
        "toc_source": cfg.resolved_toc_pdf().name, "tables_source": tsrc,
        "folio_offsets": {p: o for p, o in folio_offsets.items()},
        "pages_without_folio": [p for p, pc in pages.items() if pc.printed is None],
        "accounting": accounting, "note_stats": note_stats, "stats": stats,
        "annex_notes": annex_notes, "unattached_notes": sorted(unattached_other),
        "orphan_tables": len(asm.orphan_tables),
        "annex_tables": sum(len(a["tableaux"]) for a in annexes),
        "ref_tables": ref_tables, "ref_unparsed": ref_unparsed, "ref_tables_check": ref_check,
        "orphans": asm.orphans, "preamble_lines": len(asm.preamble_lines), "anomalies": anomalies,
        "joiner_stats": dict(joiner.stats), "annexes": annexes,
        "toc_annex_count": len(annex_entries_from_toc(toc_entries)),
        "headings": asm.headings, "toc_headings": code_headings_from_toc(toc_entries),
    }
    report, numbers = validate(ctx, cfg)
    write_jsonl(out / "articles.jsonl", records)
    write_jsonl(out / "annexes.jsonl", annexes)
    write_jsonl(out / "reference_tables.jsonl", ref_tables)
    write_jsonl(out / "toc.jsonl", toc_entries)
    (out / "validation_report.txt").write_text(report, encoding="utf-8")
    write_review(records, out / "corpus_review.md", cfg)
    print(report)
    print(f"[done] {len(records)} articles, {len(annexes)} annex documents, {len(ref_tables)} reference tables "
          f"-> {out}  ({time.time() - t0:.0f}s)")
    return {"records": records, "annexes": annexes, "ref_tables": ref_tables, "numbers": numbers}


def inspect(cfg: Config, pages: list[int]):
    """Layout dump used to calibrate config.py on a new edition."""
    doc = pymupdf.open(cfg.source_pdf)
    joiner = Joiner()
    for p in pages:
        pc = read_page(doc, p, cfg, joiner)
        print(f"===== page {p} (folio {pc.printed}, filet de notes: {pc.has_separator}) =====")
        for it in pc.items:
            if isinstance(it, Table):
                print(f"  [TABLE {len(it.rows)}x{len(it.rows[0])} y={it.y0:.0f}]\n" + it.markdown())
                continue
            f = it.spans[0]
            print(f"  y={it.baseline:6.1f} x={it.x0:6.1f} {f.font[:16]:16} {it.main_size:4.1f} "
                  f"{'B' if it.all_bold else ('b' if it.first_bold else '-')} | {it.text[:100]}")
        for n in pc.notes:
            print(f"  NOTE {n.number}: {n.text[:100]}")
        for k, v in pc.discarded.items():
            print(f"  discarded {k}: {v} chars")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default=SOURCE_PDF)
    ap.add_argument("--toc", default=TOC_PDF)
    ap.add_argument("--tables", default=TABLES_PDF, help="'none' = reference tables inside the source PDF")
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--edition", default=EDITION)
    ap.add_argument("--inspect", nargs="*", type=int, help="dump the layout of these pages and exit")
    a = ap.parse_args(argv)
    cfg = Config(source_pdf=_abs(a.source), toc_pdf=_abs(a.toc),
                 tables_pdf=None if str(a.tables).lower() == "none" else _abs(a.tables),
                 out_dir=_abs(a.out), edition=a.edition)
    if a.inspect:
        inspect(cfg, a.inspect)
    else:
        build(cfg)


if __name__ == "__main__":
    main()
