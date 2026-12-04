"""Table of contents parsing (used only for validation)."""
from __future__ import annotations

import re

from .config import TOC_ARTICLE_RE, TOC_PAGE_RE, TOC_START_RE, Config
from .layout import Line, read_page
from .textutils import article_id, fold


def toc_lines(doc, pages: tuple[int, int], cfg: Config, joiner) -> list[str]:
    out = []
    for p in range(pages[0], pages[1] + 1):
        pc = read_page(doc, p, cfg, joiner, with_tables=False)
        out += [it.raw for it in pc.items if isinstance(it, Line)]
    return out


def parse_toc_lines(lines: list[str], max_page: int = 2000) -> list[dict]:
    """Group physical lines into entries ending with a page number."""
    entries: list[dict] = []
    cur = None
    for raw in lines:
        t = re.sub(r"\s+", " ", raw).strip()
        if not t or fold(t) in ("TABLE DES MATIERES",):
            continue
        starter = TOC_START_RE.match(fold(t))
        if cur is None or cur["closed"] or (starter and cur["texte"]):
            if cur is not None and not cur["closed"] and starter and cur["texte"]:
                cur["closed"] = True            # entry without page number
            cur = {"texte": t, "page_imprimee": None, "closed": False}
            entries.append(cur)
        else:
            cur["texte"] = (cur["texte"] + " " + t).strip()
        m = TOC_PAGE_RE.search(cur["texte"])
        if m and int(m.group("page")) <= max_page:
            cur["page_imprimee"] = int(m.group("page"))
            cur["texte"] = re.sub(r"[\s.]*\d+\s*$", "", cur["texte"]).strip(" .")
            cur["closed"] = True
    out = []
    for e in entries:
        f = fold(e["texte"])
        m = TOC_ARTICLE_RE.match(f)
        rec = {"texte": e["texte"], "page_imprimee": e["page_imprimee"]}
        if m:
            rec["kind"] = "article"
            rec["id"] = article_id(m.group("num"), m.group("suf"))
            rec["titre"] = m.group("titre").strip(" .-–")
        elif out and out[-1]["kind"] == "article" and not TOC_START_RE.match(f) \
                and out[-1]["page_imprimee"] == e["page_imprimee"]:
            # wrapped article title whose page number is printed on both lines
            out[-1]["titre"] = (out[-1]["titre"] + " " + e["texte"]).strip()
            out[-1]["texte"] = (out[-1]["texte"] + " " + e["texte"]).strip()
            continue
        else:
            rec["kind"] = "autre"
        out.append(rec)
    return out


def parse_toc(doc, pages, cfg: Config, joiner) -> list[dict]:
    return parse_toc_lines(toc_lines(doc, pages, cfg, joiner))


def code_articles_from_toc(entries: list[dict]) -> list[dict]:
    """Article entries of the code itself: from LIVRE PREMIER (the preamble lists
    "ARTICLE 5" of finance law 43-06) to the annexes."""
    out, started = [], False
    for e in entries:
        f = fold(e["texte"])
        if e["kind"] == "autre" and f.startswith("LIVRE"):
            started = True
        if e["kind"] == "autre" and f.startswith("ANNEXES AU CODE"):
            break
        if started and e["kind"] == "article":
            out.append(e)
    return out


def annex_entries_from_toc(entries: list[dict]) -> list[dict]:
    out, on = [], False
    for e in entries:
        f = fold(e["texte"])
        if f.startswith("ANNEXES AU CODE"):
            on = True
            continue
        if on and (f.startswith("TABLEAU RELATIF") or f.startswith("TABLE DES MATIERES")):
            break
        if on and re.match(r"^(DISPOSITIONS FISCALES|DECRET|ARRETE|DECISION|ANNEXE)", f):
            out.append(e)
    return out


def code_headings_from_toc(entries: list[dict]) -> list[dict]:
    """Non-article entries between LIVRE PREMIER and the annexes."""
    out, started = [], False
    for e in entries:
        f = fold(e["texte"])
        if e["kind"] == "autre" and f.startswith("LIVRE"):
            started = True
        if e["kind"] == "autre" and f.startswith("ANNEXES AU CODE"):
            break
        if started and e["kind"] == "autre":
            out.append(e)
    return out
