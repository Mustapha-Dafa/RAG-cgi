"""Reference tables (separate PDF or zone): CSV + JSONL with a text rendering per row."""
from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path

from .config import LEADER_LINE_RE, YEAR_LINE_RE, Config
from .layout import Line, Table, read_page
from .textutils import fold, strip_markers


def _title_lines(items, before_y: float) -> list[str]:
    return [it.raw for it in items if isinstance(it, Line) and it.all_bold and it.baseline < before_y]


def _split_title_rows(t: Table) -> list[str]:
    """find_tables sometimes includes the title above the grid as rows with a single cell."""
    titles = []
    while t.rows and len({c for c in t.rows[0] if c}) == 1 and len(t.rows[0]) > 2 and \
            not re.match(r"^\d", t.rows[0][0] or "") and fold(t.rows[0][0] or "") not in ("ANNEE", "ANNEES"):
        titles.append(next(c for c in t.rows[0] if c))
        t.rows.pop(0)
    while t.rows and not any(t.rows[0]):
        t.rows.pop(0)
    return titles


def _merge_header(rows: list[list[str]], n: int) -> list[str]:
    width = max(len(r) for r in rows)
    return [re.sub(r"\s+", " ", " ".join(dict.fromkeys(rows[i][j] for i in range(n)
                                                       if j < len(rows[i]) and rows[i][j]))).strip()
            for j in range(width)]


def extract_reference_tables(doc, pages: list[int], cfg: Config, joiner, source_name: str,
                             out_dir: Path, stats: Counter, unparsed: list) -> list[dict]:
    logical: list[dict] = []
    for p in pages:
        plain = read_page(doc, p, cfg, joiner, with_tables=False)
        lines = [it for it in plain.items if isinstance(it, Line)]
        leader = [ln for ln in lines if LEADER_LINE_RE.match(ln.raw)]
        if len(leader) >= 3:
            # ---- leader-line list ("- 1 Euro -------- 10, 640 DH") -------------
            first_y = min(ln.baseline for ln in leader)
            title = " ".join(_title_lines(lines, first_y - 0.5))
            year = None
            rows = []
            for ln in lines:
                if ln.baseline < first_y - 0.5:
                    continue
                m = LEADER_LINE_RE.match(ln.raw)
                y = YEAR_LINE_RE.match(ln.raw)
                if m:
                    year = m.group("annee") or year
                    val = re.sub(r"\s+", "", m.group("valeur"))
                    rows.append([year or "", re.sub(r"\s+", " ", m.group("libelle")).strip(),
                                 val])
                elif y:
                    year = y.group("annee")
                elif ln.raw.strip(" -"):
                    stats["lignes_non_reconnues_tableaux_ref"] += 1
                    unparsed.append(f"p{p}: {ln.raw[:100]}")
            frag = {"titre": title, "page": p, "printed": plain.printed,
                    "entetes": ["Année", "Devise", "Cours en dirhams (DH)"], "lignes": rows, "mode": "liste"}
        else:
            pc = read_page(doc, p, cfg, joiner, with_tables=True)
            tables = [it for it in pc.items if isinstance(it, Table)]
            if not tables:
                stats["pages_ref_sans_tableau"] += 1
                continue
            t = tables[0]
            if len(tables) > 1:
                stats["pages_ref_plusieurs_tableaux"] += 1
            inner_titles = _split_title_rows(t)
            title = " ".join(_title_lines(pc.items, t.y0) + inner_titles)
            h = t.header_rows if title else 0
            frag = {"titre": title, "page": p, "printed": pc.printed,
                    "entetes": _merge_header(t.rows, h) if h else None,
                    "lignes": t.rows[h:], "mode": "grille"}
            # rest of the page below the table (comments) must not be lost
            below = [it.raw for it in pc.items if isinstance(it, Line) and it.baseline > t.bbox[3]]
            if below:
                frag["commentaires"] = " ".join(below)
        # ---- continuation of the previous page? -----------------------------
        prev = logical[-1] if logical else None
        if not frag["titre"] and prev and prev["mode"] == frag["mode"] and \
                (frag["entetes"] is None or frag["entetes"] == prev["entetes"]):
            ncol = len(prev["entetes"])
            for r in frag["lignes"]:
                prev["lignes"].append((r + [""] * ncol)[:ncol] if len(r) != ncol else r)
                if len(r) != ncol:
                    stats["lignes_ref_largeur_ajustee"] += 1
            prev["pages"].append(frag["page"])
            prev["pages_imprimees"].append(frag["printed"])
            if frag.get("commentaires"):
                prev["commentaires"] = (prev.get("commentaires", "") + " " + frag["commentaires"]).strip()
            continue
        if not frag["titre"]:
            stats["tableaux_ref_sans_titre"] += 1
        if frag["entetes"] is None:
            frag["entetes"] = [f"col{j + 1}" for j in range(len(frag["lignes"][0]))]
        logical.append({"titre": frag["titre"], "pages": [frag["page"]], "pages_imprimees": [frag["printed"]],
                        "entetes": frag["entetes"], "lignes": frag["lignes"], "mode": frag["mode"],
                        **({"commentaires": frag["commentaires"]} if frag.get("commentaires") else {})})

    (out_dir / "tables").mkdir(parents=True, exist_ok=True)
    out = []
    for k, t in enumerate(logical, 1):
        tid = f"ref-{k:02d}"
        csv_rel = f"tables/{tid}.csv"
        with open(out_dir / csv_rel, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(t["entetes"])
            w.writerows(t["lignes"])
        texte_lignes = []
        for r in t["lignes"]:
            cells = [f"{h}: {v}" for h, v in zip(t["entetes"], r) if v]
            texte_lignes.append(f"{t['titre']} — " + "; ".join(cells))
        out.append({"id": tid, "type": "table_reference", "titre": t["titre"], "source": source_name,
                    "pages": t["pages"], "pages_imprimees": t["pages_imprimees"],
                    "multi_pages": len(t["pages"]) > 1, "mode_extraction": t["mode"],
                    "entetes": t["entetes"], "nb_lignes": len(t["lignes"]), "lignes": t["lignes"],
                    "texte_lignes": texte_lignes, "csv": csv_rel,
                    **({"commentaires": t["commentaires"]} if t.get("commentaires") else {})})
    return out
