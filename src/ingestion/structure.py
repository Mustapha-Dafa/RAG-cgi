"""Code zone -> articles (hierarchy, articles, paragraphs, notes, tables, references)."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .config import (ANNEX_DOC_RE, ANNEX_START_RE, ARTICLE_HEADING_RE, DOMAINE_RULES,
                     HEADING_RES, IMPOT_LABELS, IMPOT_RULES, LEVELS, REF_TABLES_START_RE,
                     SUBHEADING_RE, TOC_TITLE_RE, Config)
from .layout import Line, PageContent, Table
from .textutils import (article_id, article_label, detect_statut, expand_ranges, extract_renvois,
                        fold, split_paragraphs, starts_paragraph, strip_markers)


# --------------------------------------------------------------------------
# Zones
# --------------------------------------------------------------------------
def _page_lines(doc, pno: int) -> list[str]:
    return [l.strip() for l in doc[pno - 1].get_text("text").splitlines() if l.strip()]


def detect_zones(doc, cfg: Config, toc_doc=None) -> dict:
    """Return 1-based inclusive ranges for preamble, code, annexes, reference
    tables (in source_pdf) and toc (in toc_pdf). Explicit config values win."""
    n = doc.page_count
    zones = {}
    tdoc = toc_doc or doc
    # TOC: page whose lines contain the title "TABLE DES MATIÈRES" + following leader pages
    toc = cfg.toc_pages
    if toc is None:
        start = None
        for p in range(1, tdoc.page_count + 1):
            if any(TOC_TITLE_RE.match(l) for l in _page_lines(tdoc, p)[:6]):
                start = p
                break
        if start:
            end = start
            while end + 1 <= tdoc.page_count and \
                    sum(bool(re.search(r"\.{5,}\s*\d+\s*$", l)) for l in _page_lines(tdoc, end + 1)) >= 3:
                end += 1
            toc = (start, end)
    zones["toc"] = toc
    toc_in_source = toc if (toc and tdoc is doc) else None

    def skip(p):
        return toc_in_source and toc_in_source[0] <= p <= toc_in_source[1]

    code_start = cfg.code_pages[0] if cfg.code_pages else None
    if code_start is None:
        for p in range(1, n + 1):
            if not skip(p) and any(re.match(r"^Article\s+premier\b", l) for l in _page_lines(doc, p)):
                code_start = p
                break
    annex_start = cfg.annex_pages[0] if cfg.annex_pages else None
    if annex_start is None:
        for p in range(code_start + 1, n + 1):
            if not skip(p) and any(ANNEX_START_RE.match(fold(l)) for l in _page_lines(doc, p)[:6]):
                annex_start = p
                break
    ref_start = cfg.ref_pages[0] if cfg.ref_pages else None
    if ref_start is None:
        for p in range((annex_start or code_start) + 1, n + 1):
            if not skip(p) and any(REF_TABLES_START_RE.match(fold(l)) for l in _page_lines(doc, p)[:4]):
                ref_start = p
                break
    last = (toc_in_source[0] - 1) if (toc_in_source and toc_in_source[0] > code_start) else n
    zones["preamble"] = cfg.preamble_pages or ((1, code_start - 1) if code_start > 1 else None)
    zones["code"] = cfg.code_pages or (code_start, (annex_start or ref_start or last + 1) - 1)
    zones["annexes"] = cfg.annex_pages or ((annex_start, (ref_start or last + 1) - 1) if annex_start else None)
    zones["ref"] = cfg.ref_pages or ((ref_start, last) if ref_start else None)
    return zones


# --------------------------------------------------------------------------
# Article builder
# --------------------------------------------------------------------------
@dataclass
class ArticleBuilder:
    id: str
    label: str
    intitule: str
    hierarchie: list                       # [(level, label)]
    page_debut: int
    page_fin: int
    blocks: list = field(default_factory=list)       # ("para", [Line]) | ("table", Table)
    markers: list = field(default_factory=list)      # (n, page, where)
    heading_raw: str = ""

    def add_line(self, ln: Line, cfg: Config):
        self.page_fin = max(self.page_fin, ln.page)
        for n in ln.markers:
            self.markers.append((n, ln.page, "texte"))
        if self.blocks and self.blocks[-1][0] == "para":
            prev = self.blocks[-1][1][-1]
            if ln.page == prev.page:
                new = (ln.y0 - prev.y1) > cfg.paragraph_gap or starts_paragraph(ln.text)
            else:
                new = starts_paragraph(ln.text) or (
                    re.search(r"[.;:!?»]\s*$", prev.text) is not None and ln.text[:1].isupper())
            if not new:
                self.blocks[-1][1].append(ln)
                return
        self.blocks.append(("para", [ln]))

    def add_table(self, t: Table, cfg: Config, page_height: float):
        self.page_fin = max(self.page_fin, t.page)
        for n in t.markers:
            self.markers.append((n, t.page, "tableau"))
        if self.blocks and self.blocks[-1][0] == "table":
            prev: Table = self.blocks[-1][1]
            if prev.page == t.page - 1 and t.y0 < page_height * cfg.table_top_continuation \
                    and len(prev.rows[0]) == len(t.rows[0]):
                rows = t.rows
                if rows[:t.header_rows] == prev.rows[:prev.header_rows]:
                    rows = rows[t.header_rows:]
                prev.rows.extend(rows)
                prev.continued = True
                prev.pages = sorted(set(getattr(prev, "pages", [prev.page]) + [t.page]))
                return
        self.blocks.append(("table", t))


# --------------------------------------------------------------------------
# Heading / article detection on lines
# --------------------------------------------------------------------------
def heading_level(ln: Line) -> str | None:
    if not ln.all_bold:
        return None
    t = fold(strip_markers(ln.text))
    for level, rx in HEADING_RES:
        if rx.match(t):
            return level
    return None


def article_match(ln: Line, cfg: Config):
    if ln.x0 > cfg.article_max_x0 or not ln.first_bold:
        return None
    m = ARTICLE_HEADING_RE.match(strip_markers(ln.text))
    if not m:
        return None
    titre = m.group("titre").strip()
    if m.group("sep") is None and titre and not (titre[0].isupper() or titre.startswith("(")):
        return None                    # "Article 2 de la loi ..." is not a heading
    return m


def is_centered(ln: Line, page_width: float, cfg: Config) -> bool:
    return abs(ln.centre() - page_width / 2) <= cfg.centered_tol


# --------------------------------------------------------------------------
# Assembly of the code zone
# --------------------------------------------------------------------------
class CodeAssembler:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.hier: dict[str, str | None] = {lv: None for lv in LEVELS}
        self.articles: list[ArticleBuilder] = []
        self.current: ArticleBuilder | None = None
        self.started = False
        self.preamble_lines: list[Line] = []
        self.orphans: list[tuple[int, str]] = []
        self.orphan_tables: list[Table] = []
        self.pending_markers: list[tuple[int, int]] = []     # calls found in hierarchy headings
        self.headings: list[dict] = []
        self.last_article_on_page: dict[int, ArticleBuilder] = {}
        self.stats = Counter()

    def hier_list(self):
        return [(lv, self.hier[lv]) for lv in LEVELS if self.hier[lv]]

    def run(self, pages: list[PageContent]):
        stream = []
        for pc in pages:
            for it in pc.items:
                stream.append((pc, it))
        i = 0
        while i < len(stream):
            pc, it = stream[i]
            i = self.step(stream, i, pc, it)
            if self.current is not None:
                self.last_article_on_page[pc.page] = self.current
        return self

    def _set_heading(self, level: str, label: str, page: int, markers):
        self.hier[level] = label
        for lower in LEVELS[LEVELS.index(level) + 1:]:
            self.hier[lower] = None
        self.headings.append({"niveau": level, "libelle": label, "page": page})
        self.pending_markers.extend((n, page) for n in markers)
        self.current = None
        self.started = True

    def step(self, stream, i, pc: PageContent, it) -> int:
        cfg = self.cfg
        if isinstance(it, Table):
            if self.current is not None:
                self.current.add_table(it, cfg, pc.height)
            else:
                self.orphan_tables.append(it)
            return i + 1
        ln: Line = it
        # ---- structural heading (LIVRE ... PARAGRAPHE) ----------------------
        level = heading_level(ln)
        if level and not article_match(ln, cfg):
            parts, markers, j, prev = [strip_markers(ln.text).strip()], list(ln.markers), i + 1, ln
            centred_level = level in ("livre", "partie", "titre", "sous_titre", "chapitre")
            while j < len(stream) and j - i <= cfg.heading_cont_max_lines:
                pc2, nx = stream[j]
                if not isinstance(nx, Line) or nx.page != prev.page or not nx.all_bold:
                    break
                if heading_level(nx) or article_match(nx, cfg):
                    break
                gap = nx.y0 - prev.y1
                if centred_level:
                    if not is_centered(nx, pc2.width, cfg) or gap > cfg.heading_cont_max_gap:
                        break
                elif gap > cfg.title_cont_max_gap:
                    break
                parts.append(strip_markers(nx.text).strip())
                markers += nx.markers
                prev = nx
                j += 1
            self.stats["car_titres_hierarchie"] += sum(len(stream[k][1].raw) for k in range(i, j))
            label = parts[0] if len(parts) == 1 else parts[0] + " – " + " ".join(parts[1:])
            self._set_heading(level, re.sub(r"\s+", " ", label), ln.page, markers)
            return j
        # ---- article heading -------------------------------------------------
        m = article_match(ln, cfg)
        if m:
            return self._start_article(stream, i, ln, m)
        # ---- unnumbered sub-heading right before an article ------------------
        if ln.all_bold and self.started:
            j, parts, prev = i, [], None
            while j < len(stream) and isinstance(stream[j][1], Line) and stream[j][1].all_bold \
                    and not article_match(stream[j][1], cfg) and not heading_level(stream[j][1]) \
                    and len(parts) < 3:
                parts.append(stream[j][1])
                j += 1
            nxt = stream[j][1] if j < len(stream) else None
            if parts and isinstance(nxt, Line) and article_match(nxt, cfg) and \
                    (SUBHEADING_RE.match(strip_markers(parts[0].text)) or is_centered(parts[0], pc.width, cfg)):
                label = " ".join(strip_markers(p.text).strip() for p in parts)
                markers = [n for p in parts for n in p.markers]
                self.stats["car_titres_hierarchie"] += sum(len(p.raw) for p in parts)
                self._set_heading("sous_paragraphe", label, ln.page, markers)
                self.stats["sous_titres_non_numerotes"] += 1
                return j
        # ---- ordinary line ----------------------------------------------------
        if self.current is not None:
            self.current.add_line(ln, cfg)
        elif not self.started:
            self.preamble_lines.append(ln)
        else:
            self.orphans.append((ln.page, ln.text))
            for n in ln.markers:
                self.pending_markers.append((n, ln.page))
        return i + 1

    def _start_article(self, stream, i, ln: Line, m) -> int:
        cfg = self.cfg
        self.started = True
        aid = article_id(m.group("num"), m.group("suf"), m.group("rom"))
        titre = m.group("titre").strip()
        markers = [(n, ln.page, "intitule") for n in ln.markers]
        j, prev = i + 1, ln
        while j < len(stream):
            _, nx = stream[j]
            if not isinstance(nx, Line) or nx.page != prev.page or not nx.all_bold:
                break
            if heading_level(nx) or article_match(nx, cfg):
                break
            gap = nx.y0 - prev.y1
            if gap > cfg.title_cont_max_gap:
                break
            if titre and nx.x0 < cfg.title_cont_min_x0:
                break
            titre = (titre + " " + strip_markers(nx.text).strip()).strip()
            markers += [(n, nx.page, "intitule") for n in nx.markers]
            prev = nx
            j += 1
        self.stats["car_intitules_articles"] += sum(len(stream[k][1].raw) for k in range(i, j))
        if any(a.id == aid for a in self.articles):
            self.stats["doublons_id"] += 1
            aid = f"{aid}__doublon{self.stats['doublons_id']}"
        art = ArticleBuilder(aid, "premier" if aid == "1" else article_label(aid), titre,
                             self.hier_list(), ln.page, prev.page, heading_raw=ln.text)
        art.markers.extend(markers)
        for n, p in self.pending_markers:
            art.markers.append((n, p, "intitule_hierarchie"))
        self.pending_markers = []
        self.articles.append(art)
        self.current = art
        return j


# --------------------------------------------------------------------------
# Tax / domain tagging
# --------------------------------------------------------------------------
_IMPOT_RXS = [(code, re.compile(kw)) for code, kw in IMPOT_RULES]
_DOMAINE_RXS = [(d, re.compile(kw)) for d, kw in DOMAINE_RULES]


def detect_impots(hier_labels: list[str]) -> list[str]:
    for label in reversed(hier_labels):
        t = fold(label)
        hits = []
        for code, rx in _IMPOT_RXS:
            for m in rx.finditer(t):
                # a specific CSS rule shadows the generic words it contains
                if not any(s <= m.start() < e for s, e, _ in hits):
                    hits.append((m.start(), m.end(), code))
        if hits:
            out = []
            for _, _, c in sorted(hits):
                if c not in out:
                    out.append(c)
            return out
    return []


def detect_domaine(hier_labels: list[str]) -> str | None:
    for label in hier_labels[:2][::-1]:
        t = fold(label)
        for d, rx in _DOMAINE_RXS:
            if rx.search(t):
                return d
    return None


# --------------------------------------------------------------------------
# Records
# --------------------------------------------------------------------------
def blocks_to_text(blocks, joiner) -> tuple[str, list]:
    parts, tables = [], []
    for kind, payload in blocks:
        if kind == "para":
            parts.append(("p", joiner.join([l.text for l in payload])))
        else:
            t: Table = payload
            parts.append(("t", t.markdown()))
            tables.append({"page": t.page, "pages": getattr(t, "pages", [t.page]),
                           "multi_pages": t.continued, "lignes_entete": t.header_rows,
                           "lignes": t.rows, "markdown": t.markdown()})
    out = ""
    for k, (kind, txt) in enumerate(parts):
        if not txt:
            continue
        if not out:
            out = txt
        elif kind == "t" or parts[k - 1][0] == "t":
            out += "\n\n" + txt
        else:
            out += "\n" + txt
    return out.strip(), tables


def build_records(asm: CodeAssembler, notes_by_num: dict, page_offset: int, cfg: Config, joiner,
                  stats: Counter) -> list[dict]:
    """Attach notes, build the final article dicts (schema of articles.jsonl)."""
    # 1. notes called by a marker
    owner: dict[int, tuple[ArticleBuilder, str]] = {}
    for art in asm.articles:
        for n, page, where in art.markers:
            if n not in notes_by_num:
                stats["appels_sans_note"] += 1
                continue
            if n in owner:
                stats["appels_multiples_meme_note"] += 1
                continue
            owner[n] = (art, "marqueur" if where != "intitule_hierarchie" else "marqueur_titre_hierarchie")
            if notes_by_num[n].page != page:
                stats["appels_note_autre_page"] += 1
    # 2. remaining notes -> last article present on the note page (fallback, flagged)
    unattached = []
    for n, note in notes_by_num.items():
        if n in owner:
            continue
        art = asm.last_article_on_page.get(note.page)
        if art is not None:
            owner[n] = (art, "par_defaut_dernier_article_page")
            stats["notes_par_defaut"] += 1
        else:
            unattached.append(n)
    notes_of: dict[str, list] = {a.id: [] for a in asm.articles}
    for n in sorted(owner):
        art, how = owner[n]
        note = notes_by_num[n]
        notes_of[art.id].append({"marqueur": str(n), "page": note.page,
                                 "page_imprimee": note.page - page_offset, "texte": note.text,
                                 "rattachement": how})
    stats["notes_par_marqueur"] = sum(1 for _, (a, h) in owner.items() if h.startswith("marqueur"))

    ordered_ids = [a.id for a in asm.articles]
    records = []
    for art in asm.articles:
        texte, tables = blocks_to_text(art.blocks, joiner)
        labels = [lab for _, lab in art.hierarchie]
        impots = detect_impots(labels)
        domaine = detect_domaine(labels)
        if not impots:
            impots = ["COMMUN"]
        ids, ranges = extract_renvois(texte, art.id)
        renvois = expand_ranges(ids, ranges, ordered_ids, art.id)
        statut = detect_statut(art.intitule, texte)
        impot_txt = ", ".join(impots)
        head = " > ".join(labels)
        art_name = f"Article {art.label}" + (f" - {art.intitule}" if art.intitule else "")
        ctx = [f"{cfg.edition} | {impot_txt} | {head} | {art_name}", texte]
        if notes_of[art.id]:
            ctx.append("Notes :\n" + "\n".join(f"[^{n['marqueur']}] {n['texte']}" for n in notes_of[art.id]))
        records.append({
            "id": art.id,
            "article": art.label,
            "intitule": art.intitule,
            "hierarchie": labels,
            "hierarchie_detail": [{"niveau": lv, "libelle": lab} for lv, lab in art.hierarchie],
            "impot": impots,
            "domaine": domaine,
            "page_debut": art.page_debut,
            "page_fin": art.page_fin,
            "page_imprimee_debut": art.page_debut - page_offset,
            "page_imprimee_fin": art.page_fin - page_offset,
            "statut": statut,
            "texte": texte,
            "paragraphes": split_paragraphs(texte),
            "tableaux": tables,
            "notes": notes_of[art.id],
            "renvois": renvois,
            "texte_contextuel": "\n\n".join(c for c in ctx if c),
        })
    stats["notes_non_rattachees"] = len(unattached)
    return records, unattached


# --------------------------------------------------------------------------
# Annexes (finance-law provisions, decrees, orders) and preamble
# --------------------------------------------------------------------------
def assemble_annexes(pages: list[PageContent], cfg: Config, joiner, notes_by_num: dict,
                     page_offset: int, preamble_lines: list[Line], preamble_pages: list[PageContent]):
    """Split the annex zone into documents (one per finance law / decree / order).
    Not CGI articles: kept in annexes.jsonl so that no text is dropped."""
    docs = []
    cur = None

    def new_doc(title_lines, page, kind):
        return {"titre_lines": title_lines, "page_debut": page, "page_fin": page, "blocks": [],
                "markers": [], "type": kind}

    # preamble = pages before the code + lines of the first code page before Livre I
    pre = new_doc([], preamble_pages[0].page if preamble_pages else 1, "preambule")
    for pc in preamble_pages:
        for it in pc.items:
            _add(pre, it, cfg, pc)
    for ln in preamble_lines:
        _add(pre, ln, cfg, None)
    docs.append(pre)

    stream = [(pc, it) for pc in pages for it in pc.items]
    i = 0
    while i < len(stream):
        pc, it = stream[i]
        if isinstance(it, Line) and it.all_bold and is_centered(it, pc.width, cfg) \
                and ANNEX_DOC_RE.match(fold(strip_markers(it.text))) and \
                not (cur and cur["blocks"] == [] and cur["page_debut"] == it.page):
            title, j, prev = [it], i + 1, it
            while j < len(stream) and isinstance(stream[j][1], Line) and stream[j][1].all_bold \
                    and stream[j][1].page == prev.page and stream[j][1].y0 - prev.y1 < cfg.heading_cont_max_gap \
                    and is_centered(stream[j][1], stream[j][0].width, cfg) and len(title) < 8:
                prev = stream[j][1]
                title.append(prev)
                j += 1
            t = fold(strip_markers(it.text))
            kind = ("loi_de_finances" if t.startswith("DISPOSITIONS") else "decret" if t.startswith("DECRET")
                    else "arrete" if t.startswith("ARRETE") else "decision" if t.startswith("DECISION")
                    else "annexe")
            cur = new_doc(title, it.page, kind)
            for ln in title:
                cur["markers"] += [(n, ln.page) for n in ln.markers]
            docs.append(cur)
            i = j
            continue
        if cur is None:
            cur = new_doc([], it.page, "annexe")
            docs.append(cur)
        _add(cur, it, cfg, pc)
        i += 1

    out, owner = [], {}
    for k, d in enumerate(docs):
        texte, tables = blocks_to_text(d["blocks"], joiner)
        titre = " ".join(strip_markers(l.text).strip() for l in d["titre_lines"])
        did = "preambule" if d["type"] == "preambule" else f"annexe-{k:03d}"
        rec = {"id": did, "type": d["type"], "titre": titre or ("Préambule" if did == "preambule" else ""),
               "page_debut": d["page_debut"], "page_fin": d["page_fin"],
               "page_imprimee_debut": d["page_debut"] - page_offset,
               "page_imprimee_fin": d["page_fin"] - page_offset,
               "texte": texte, "tableaux": tables, "notes": [],
               "renvois_cgi": extract_renvois(texte)[0]}
        for n, p in d["markers"]:
            if n in notes_by_num and n not in owner:
                owner[n] = rec
        out.append(rec)
    # fallback for notes of annex pages without a call: document covering the page
    for n, note in notes_by_num.items():
        if n in owner:
            continue
        for rec in reversed(out):
            if rec["page_debut"] <= note.page <= rec["page_fin"]:
                owner[n] = rec
                rec.setdefault("_defaut", set()).add(n)
                break
    for n in sorted(owner):
        rec = owner[n]
        how = "par_defaut_document_page" if n in rec.get("_defaut", set()) else "marqueur"
        note = notes_by_num[n]
        rec["notes"].append({"marqueur": str(n), "page": note.page, "page_imprimee": note.page - page_offset,
                             "texte": note.text, "rattachement": how})
    for rec in out:
        rec.pop("_defaut", None)
        rec["texte_contextuel"] = f"{cfg.edition} | Annexe | {rec['titre']}\n\n{rec['texte']}"
    unattached = [n for n in notes_by_num if n not in owner]
    return out, unattached


def _add(doc, it, cfg, pc):
    if isinstance(it, Table):
        doc["blocks"].append(("table", it))
        doc["markers"] += [(n, it.page) for n in it.markers]
        doc["page_fin"] = max(doc["page_fin"], it.page)
        return
    ln: Line = it
    doc["markers"] += [(n, ln.page) for n in ln.markers]
    doc["page_fin"] = max(doc["page_fin"], ln.page)
    if doc["blocks"] and doc["blocks"][-1][0] == "para":
        prev = doc["blocks"][-1][1][-1]
        if ln.page == prev.page and (ln.y0 - prev.y1) <= cfg.paragraph_gap and not starts_paragraph(ln.text):
            doc["blocks"][-1][1].append(ln)
            return
    doc["blocks"].append(("para", [ln]))
