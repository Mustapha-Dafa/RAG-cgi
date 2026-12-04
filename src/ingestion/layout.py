"""Page-level extraction with PyMuPDF: visual lines, page furniture, footnotes, tables."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .config import FOLIO_RE, HEADER_TEXT_RE, Config
from .textutils import normalize, table_to_markdown


# --------------------------------------------------------------------------
# Data structures
# --------------------------------------------------------------------------
@dataclass
class Span:
    text: str
    size: float
    flags: int
    font: str
    bbox: tuple
    origin_y: float

    @property
    def bold(self) -> bool:
        return bool(self.flags & 16) or "bold" in self.font.lower()

    @property
    def superscript(self) -> bool:
        return bool(self.flags & 1)


@dataclass
class Line:
    page: int                     # 1-based page number in its PDF
    spans: list
    x0: float
    y0: float
    x1: float
    y1: float
    baseline: float
    text: str = ""                # footnote calls rendered as [^n]
    markers: list = field(default_factory=list)   # footnote numbers called in this line

    @property
    def raw(self) -> str:
        return normalize("".join(s.text for s in self.spans)).strip()

    @property
    def main_size(self) -> float:
        sp = [s for s in self.spans if s.text.strip() and not s.superscript]
        return max((s.size for s in sp), default=max(s.size for s in self.spans))

    @property
    def all_bold(self) -> bool:
        sp = [s for s in self.spans if s.text.strip() and not (s.superscript and s.text.strip().isdigit())]
        return bool(sp) and all(s.bold for s in sp)

    @property
    def first_bold(self) -> bool:
        sp = [s for s in self.spans if s.text.strip()]
        return bool(sp) and sp[0].bold

    def centre(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class Table:
    page: int
    bbox: tuple
    rows: list                     # list[list[str]] (cell text, footnote calls as [^n])
    header_rows: int = 1
    markers: list = field(default_factory=list)
    continued: bool = False        # continues a table of the previous page

    @property
    def y0(self):
        return self.bbox[1]

    def markdown(self) -> str:
        return table_to_markdown(self.rows, self.header_rows)


@dataclass
class Note:
    number: int
    page: int
    text: str
    continued_from_prev_page: bool = False
    parts: list = field(default_factory=list)    # raw physical lines (re-joined later)


@dataclass
class PageContent:
    page: int
    printed: int | None            # page number printed in the footer
    width: float
    height: float
    items: list                    # body Lines and Tables in reading order
    notes: list                    # Note objects found on this page
    note_continuation: str = ""    # footnote text without number at the top of the zone
    discarded: Counter = field(default_factory=Counter)   # chars removed, by reason
    anomalies: list = field(default_factory=list)
    has_separator: bool = False


INVISIBLE_COLORS = {0xFFFFFF}   # white glyphs = invisible spacers in this PDF ("2°-.la", "700.DH")


def make_span(s: dict) -> Span:
    text = s["text"]
    if s.get("color") in INVISIBLE_COLORS and text.strip():
        text = " "
        _INVISIBLE[0] += len(s["text"].strip())
    return Span(text, round(s["size"], 2), s["flags"], s["font"], tuple(s["bbox"]), s["origin"][1])


_INVISIBLE = [0]


# --------------------------------------------------------------------------
# Lines
# --------------------------------------------------------------------------
def raw_lines(page, pno: int) -> list[Line]:
    """PyMuPDF lines -> Line objects, with fragments sharing a baseline merged."""
    frags = []
    for block in page.get_text("dict", flags=0)["blocks"]:
        if block.get("type") != 0:
            continue
        for l in block["lines"]:
            if l.get("dir", (1, 0))[0] < 0.9:      # vertical text: not expected in the CGI
                continue
            spans = [make_span(s) for s in l["spans"] if s["text"]]
            if not "".join(s.text for s in spans).strip():
                continue
            main = max((s for s in spans if s.text.strip()), key=lambda s: (not s.superscript, s.size))
            x0, y0, x1, y1 = l["bbox"]
            frags.append(Line(pno, spans, x0, y0, x1, y1, main.origin_y))
    return frags


def merge_baselines(frags: list[Line], tol: float) -> list[Line]:
    frags = sorted(frags, key=lambda f: (round(f.baseline, 1), f.x0))
    out: list[Line] = []
    for f in frags:
        target = None
        for cand in reversed(out[-4:]):
            if abs(cand.baseline - f.baseline) <= tol and (f.x0 >= cand.x1 - 1 or f.x1 <= cand.x0 + 1):
                target = cand
                break
        if target is None:
            out.append(Line(f.page, list(f.spans), f.x0, f.y0, f.x1, f.y1, f.baseline))
            continue
        left, right = (target, f) if f.x0 >= target.x0 else (f, target)
        joiner = [] if (left.spans[-1].text.endswith(" ") or right.spans[0].text.startswith(" ")) else \
            [Span(" ", right.spans[0].size, 0, right.spans[0].font, right.spans[0].bbox, right.baseline)]
        target.spans = left.spans + joiner + right.spans
        target.x0, target.x1 = min(target.x0, f.x0), max(target.x1, f.x1)
        target.y0, target.y1 = min(target.y0, f.y0), max(target.y1, f.y1)
    out.sort(key=lambda l: (round(l.baseline, 1), l.x0))
    return out


_SUPER_DIGITS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
# superscript span content: optional exponent digit ("m" + "2 601"), the call, punctuation
_CALL_TEXT_RE = re.compile(r"^(?P<pre>\s*)(?:(?P<exp>\d)\s+)?(?P<num>\d{1,4})(?P<post>\s*[.,;:]?\s*)$")


def call_candidate(s: Span, cfg: Config):
    """Return the regex match if the span may be a footnote call: superscript (or
    printed at <= 7.5 pt without the flag) digits, possibly glued to punctuation."""
    if not s.text.strip() or s.size > cfg.call_max_size:
        return None
    if not (s.superscript or s.size <= cfg.call_unflagged_max_size):
        return None
    return _CALL_TEXT_RE.match(s.text)


def is_call_span(s: Span, cfg: Config, known_notes: set[int] | None = None) -> bool:
    m = call_candidate(s, cfg)
    return bool(m) and (known_notes is None or int(m.group("num")) in known_notes)


def render_line(line: Line, cfg: Config, known_notes: set[int], stats: Counter):
    """Build line.text with footnote calls as [^n]. A small/superscript number is a
    call only if a footnote with that number exists on the page. Other superscript
    digits (m², exponents) are rendered as Unicode superscripts."""
    parts, markers = [], []
    body_line = line.main_size >= cfg.body_size - 1.5
    for s in line.spans:
        m = call_candidate(s, cfg) if body_line or s.superscript else None
        if m and int(m.group("num")) in known_notes:
            n = int(m.group("num"))
            markers.append(n)
            exp = m.group("exp")
            if exp:
                stats["exposants_avant_appel"] += 1
            if not s.superscript:
                stats["appels_sans_drapeau_exposant"] += 1
            parts.append(m.group("pre") + (exp.translate(_SUPER_DIGITS) + " " if exp else "")
                         + f"[^{n}]" + m.group("post"))
            continue
        if s.superscript and s.text.strip().isdigit():
            stats["exposants_numeriques_non_appels"] += 1
            parts.append(s.text.translate(_SUPER_DIGITS))
            continue
        parts.append(s.text)
    line.text = normalize("".join(parts)).strip()
    line.markers = markers


# --------------------------------------------------------------------------
# Footnote separator and tables
# --------------------------------------------------------------------------
def separator_candidates(page, cfg: Config, table_bboxes, drawings=None) -> list[float]:
    H = page.rect.height
    cands = []
    for d in (drawings if drawings is not None else page.get_drawings()):
        r = d["rect"]
        if r.height > cfg.sep_max_height or not (cfg.sep_min_width <= r.width <= cfg.sep_max_width):
            continue
        if r.x0 > cfg.sep_max_x0 or r.y0 < H * cfg.sep_min_y:
            continue
        if any(b[1] - 3 <= r.y0 <= b[3] + 3 and b[0] - 3 <= r.x0 <= b[2] + 3 for b in table_bboxes):
            continue
        cands.append(r.y0)
    return sorted(cands, reverse=True)


def extract_tables(page, pno: int, cfg: Config, known_notes: set[int], stats: Counter,
                   found=None, drawings=None) -> list[Table]:
    """Ruled tables via find_tables. Cell text is rebuilt from spans (find_tables'
    own extract() reorders glyphs of decimal numbers: '7,421' -> '7421\\n,')."""
    if found is None:
        try:
            found = page.find_tables().tables
        except Exception:                          # pragma: no cover - defensive
            stats["find_tables_erreurs"] += 1
            return []
    if not found:
        return []
    spans = []
    for block in page.get_text("dict", flags=0)["blocks"]:
        for l in block.get("lines", []):
            for s in l["spans"]:
                if s["text"].strip():
                    spans.append(make_span(s))
    rulings = [d["rect"] for d in (drawings if drawings is not None else page.get_drawings())
               if d["rect"].height < 2.5 or d["rect"].width < 2.5 or d.get("color") is not None]
    out = []
    for t in found:
        bb = grow_bbox(tuple(t.bbox), rulings)
        if bb != tuple(t.bbox):
            stats["tableaux_bbox_etendue"] += 1
        inside_rules = [r for r in rulings if r.x0 >= bb[0] - 3 and r.x1 <= bb[2] + 3
                        and r.y0 >= bb[1] - 3 and r.y1 <= bb[3] + 3]
        if len(inside_rules) < cfg.min_table_rulings:
            stats["tableaux_rejetes_sans_filets"] += 1
            continue
        tspans = [s for s in spans if bb[0] - 1 <= (s.bbox[0] + s.bbox[2]) / 2 <= bb[2] + 1
                  and bb[1] - 1 <= (s.bbox[1] + s.bbox[3]) / 2 <= bb[3] + 1]
        cols, bands = grid_from_rules(bb, inside_rules)
        vrules = [r for r in inside_rules if r.width < 2.5 and r.height > 4]
        if len(cols) >= cfg.min_table_cols and len(bands) - 1 >= cfg.min_table_rows:
            stats["tableaux_grille_filets"] += 1
            cells_of = [[[] for _ in cols] for _ in bands]
            # cells merged horizontally: inside a band, only the vertical rules that
            # cross the band separate cells; a merged cell's text goes to every column.
            segs_of = []
            for (y0, y1) in bands:
                xs = _cluster([(r.x0 + r.x1) / 2 for r in vrules if r.y0 <= y0 + 2 and r.y1 >= y1 - 2]
                              + [cols[0][0], cols[-1][1]], 3)
                segs_of.append([(a, b) for a, b in zip(xs, xs[1:]) if b - a > 8])
            for s in tspans:
                cy = (s.bbox[1] + s.bbox[3]) / 2
                bi = next((k for k, (y0, y1) in enumerate(bands) if y0 - 0.5 <= cy <= y1 + 0.5), None)
                if bi is None:
                    continue
                cx = (s.bbox[0] + s.bbox[2]) / 2
                seg = next(((a, b) for a, b in segs_of[bi] if a - 1 <= cx <= b + 1), None)
                if seg is None:
                    hit = [j for j, (x0, x1) in enumerate(cols) if x0 - 1 <= cx <= x1 + 1][:1]
                else:
                    hit = [j for j, (x0, x1) in enumerate(cols)
                           if min(x1, seg[1]) - max(x0, seg[0]) >= 0.5 * (x1 - x0)]
                    if len(hit) > 1:
                        stats["cellules_fusionnees_propagees"] += 1
                for j in hit:
                    cells_of[bi][j].append(s)
            merge_vertical_cells(cells_of, cols, bands, inside_rules, stats)
            raw_rows = cells_of
        else:
            stats["tableaux_lignes_find_tables"] += 1
            raw_rows = []
            for row in t.rows:
                raw_rows.append([[s for s in tspans if cb is not None
                                  and cb[0] - 1 <= (s.bbox[0] + s.bbox[2]) / 2 <= cb[2] + 1
                                  and cb[1] - 1 <= (s.bbox[1] + s.bbox[3]) / 2 <= cb[3] + 1]
                                 for cb in row.cells])
        markers: list[int] = []
        rows = [[cell_text(c, cfg, known_notes, markers) for c in r] for r in raw_rows]
        rows = [r for r in rows if any(c for c in r)]
        if not rows:
            continue
        # drop columns that are empty everywhere
        keep = [j for j in range(max(len(r) for r in rows)) if any(j < len(r) and r[j] for r in rows)]
        rows = [[r[j] if j < len(r) else "" for j in keep] for r in rows]
        if len(rows) < cfg.min_table_rows or len(keep) < cfg.min_table_cols:
            stats["tableaux_ignores_trop_petits"] += 1
            continue
        markers = list(dict.fromkeys(markers))
        bold = [[all(sp.bold for sp in c) if c else None for c in r] for r in raw_rows]
        bold = [b for b, r in zip(bold, [[cell_text(c, cfg, known_notes, []) for c in r] for r in raw_rows])
                if any(r)]
        bold = [[b[j] if j < len(b) else None for j in keep] for b in bold]
        out.append(Table(pno, bb, rows, header_rows=guess_header_rows(rows, bold), markers=markers))
    return out


def merge_vertical_cells(cells_of, cols, bands, rules, stats):
    """Cells merged vertically (e.g. 'Commerce' spanning 5 rows): inside a column,
    only the horizontal rules that cross that column separate cells. If, between two
    such rules, a single contiguous block of rows holds text and the others are empty,
    the text belongs to every row of the group. Columns without any internal rule
    are left untouched (rules may simply be missing from the drawing)."""
    hr = [r for r in rules if r.height < 2.5 and r.width > 20]
    top, bottom = bands[0][0], bands[-1][1]
    for j, (x0, x1) in enumerate(cols):
        ys = [(r.y0 + r.y1) / 2 for r in hr
              if min(x1, r.x1) - max(x0, r.x0) >= 0.5 * (x1 - x0) and top + 2 < (r.y0 + r.y1) / 2 < bottom - 2]
        if not ys:
            continue
        cuts = _cluster(ys + [top, bottom], 2)
        for a, b in zip(cuts, cuts[1:]):
            idx = [k for k, (y0, y1) in enumerate(bands) if a - 1 <= (y0 + y1) / 2 <= b + 1]
            if len(idx) < 2:
                continue
            full = [k for k in idx if cells_of[k][j]]
            if not full or len(full) == len(idx) or full != list(range(full[0], full[-1] + 1)):
                continue
            merged = [s for k in full for s in cells_of[k][j]]
            for k in idx:
                cells_of[k][j] = merged
            stats["cellules_fusionnees_verticales"] += 1


def _cluster(values, tol=1.5):
    out = []
    for v in sorted(values):
        if out and v - out[-1] <= tol:
            continue
        out.append(v)
    return out


def grid_from_rules(bb, rules):
    """Columns from vertical rules, row bands from horizontal rules (bbox edges added)."""
    xs = _cluster([(r.x0 + r.x1) / 2 for r in rules if r.width < 2.5 and r.height > 4]
                  + [bb[0], bb[2]], 3)
    ys = _cluster([(r.y0 + r.y1) / 2 for r in rules if r.height < 2.5 and r.width > 20]
                  + [bb[1], bb[3]], 2)
    cols = [(a, b) for a, b in zip(xs, xs[1:]) if b - a > 8]
    bands = [(a, b) for a, b in zip(ys, ys[1:]) if b - a > 4]
    return cols, bands


def cell_text(spans: list, cfg: Config, known_notes: set[int], markers: list) -> str:
    spans = sorted(spans, key=lambda s: (round(s.origin_y / 3), s.bbox[0]))
    txt, prev = "", None
    for s in spans:
        piece = s.text
        m = call_candidate(s, cfg) if s.superscript else None
        if m and int(m.group("num")) in known_notes:
            markers.append(int(m.group("num")))
            piece = f"[^{int(m.group('num'))}]" + m.group("post").rstrip()
        if prev is not None and abs(s.origin_y - prev.origin_y) > 3 and not s.superscript \
                and not txt.endswith(" ") and not txt.endswith("-"):
            txt += " "
        txt += piece
        prev = s
    return re.sub(r"\s+", " ", normalize(txt)).strip()


_NUMERIC_CELL = re.compile(r"^[\d\s.,%+\-–/]+(DH|dh|MAD)?$|^$")


def grow_bbox(bb, rulings, tol: float = 3.0, max_iter: int = 50):
    """find_tables' bbox can miss header bands or the outer border of a ruled
    table: grow it over every thin rule connected to it (grid rules touch)."""
    thin = [r for r in rulings if r.height < 2.5 or r.width < 2.5]
    x0, y0, x1, y1 = bb
    conn: list = []
    for _ in range(max_iter):
        changed = False
        for r in thin:
            if any(r is c for c in conn):
                continue
            if r.x1 >= x0 - tol and r.x0 <= x1 + tol and r.y1 >= y0 - tol and r.y0 <= y1 + tol:
                conn.append(r)
                x0, y0, x1, y1 = min(x0, r.x0), min(y0, r.y0), max(x1, r.x1), max(y1, r.y1)
                changed = True
        if not changed:
            break
    if len(conn) < 4:
        return tuple(bb)
    # final bbox = extent of the ruling grid itself: a title printed above the grid
    # but inside find_tables' bbox stays an ordinary text line
    return (min(r.x0 for r in conn), min(r.y0 for r in conn),
            max(r.x1 for r in conn), max(r.y1 for r in conn))


def guess_header_rows(rows: list[list[str]], bold=None) -> int:
    """Header = leading rows whose cells are all bold and that are not numeric data
    rows; without style information, leading rows until the first numeric row."""
    def numeric_row(r):
        vals = [c for c in r[1:] if c]
        return bool(vals) and sum(bool(_NUMERIC_CELL.match(c)) for c in vals) >= max(1, len(vals) * 0.6)
    if bold:
        n = 0
        for r, b in zip(rows[:4], bold[:4]):
            flags = [x for x, c in zip(b, r) if c]
            if flags and all(flags) and not (n > 0 and numeric_row(r)):
                n += 1
            else:
                break
        if n:
            return n
    for i, r in enumerate(rows[:4]):
        vals = [c for c in r[1:] if c]
        if vals and sum(bool(_NUMERIC_CELL.match(c)) for c in vals) >= max(1, len(vals) * 0.6) and i > 0:
            return i
    return 1


def in_bbox(line: Line, bbox, tol: float = 2.0) -> bool:
    cx, cy = line.centre(), (line.y0 + line.y1) / 2
    return bbox[0] - tol <= cx <= bbox[2] + tol and bbox[1] - tol <= cy <= bbox[3] + tol


# --------------------------------------------------------------------------
# Page classification
# --------------------------------------------------------------------------
def note_start(line: Line, cfg: Config):
    sp = [s for s in line.spans if s.text.strip()]
    if sp and sp[0].size <= cfg.note_number_max_size and re.fullmatch(r"\d{1,4}", sp[0].text.strip()):
        rest = normalize("".join(s.text for s in line.spans[line.spans.index(sp[0]) + 1:])).strip()
        return int(sp[0].text.strip()), rest
    return None


def parse_notes(note_lines: list[Line], cfg: Config, joiner) -> tuple[list[Note], str]:
    """Footnote lines -> Note objects. Lines without a number continue the previous
    note; leading lines without a number continue a note of the previous page."""
    notes: list[list] = []
    leading: list[str] = []
    for ln in note_lines:
        st = note_start(ln, cfg)
        if st:
            notes.append([st[0], ln.page, [st[1]]])
        elif notes:
            notes[-1][2].append(ln.raw)
        else:
            leading.append(ln.raw)
    return ([Note(n, p, joiner.join(parts), parts=parts) for n, p, parts in notes], joiner.join(leading))


def read_page(doc, pno: int, cfg: Config, joiner, all_notes_numbers: set[int] | None = None,
              with_tables: bool = True) -> PageContent:
    """Classify the content of one page (1-based ``pno``)."""
    page = doc[pno - 1]
    W, H = page.rect.width, page.rect.height
    stats = Counter()
    lines = merge_baselines(raw_lines(page, pno), cfg.baseline_tol)

    # running header / folio
    printed = None
    kept = []
    for ln in lines:
        raw = ln.raw
        if ln.y1 <= H * cfg.header_band and HEADER_TEXT_RE.match(raw):
            stats["entete_courant"] += len(raw)
            continue
        if ln.y0 >= H * cfg.footer_band and FOLIO_RE.match(raw) and ln.main_size <= cfg.folio_max_size:
            printed = int(raw)
            stats["folio"] += len(raw)
            continue
        kept.append(ln)
    lines = kept

    # first pass on notes to know which superscripts are calls
    found = []
    drawings = page.get_drawings()
    n_thin = sum(1 for d in drawings if d["rect"].height < 2.5 or d["rect"].width < 2.5)
    if with_tables and n_thin >= cfg.min_table_rulings:
        try:
            found = page.find_tables().tables
        except Exception:
            stats["find_tables_erreurs"] += 1
    tables_bb = [tuple(t.bbox) for t in found]
    sep = None
    for y in separator_candidates(page, cfg, tables_bb, drawings):
        if any(ln.y0 >= y - 1 and note_start(ln, cfg) for ln in lines):
            sep = y
            break
        stats["filets_rejetes_sans_note"] += 1
    body, note_lines = [], []
    anomalies = []
    if sep is not None:
        for ln in lines:
            if ln.y0 >= sep - 1:
                if ln.main_size <= cfg.note_text_max_size:
                    note_lines.append(ln)
                else:
                    anomalies.append(f"p{pno}: texte de corps sous le filet des notes: {ln.raw[:60]!r}")
                    body.append(ln)
            else:
                body.append(ln)
    else:
        # fallback: notes = bottom lines starting with a tiny number, and their continuations
        zone = False
        for ln in lines:
            if not zone and ln.y0 > H * 0.5 and note_start(ln, cfg) and ln.main_size <= cfg.note_text_max_size:
                zone = True
                stats["pages_notes_sans_filet"] += 1
            (note_lines if zone and ln.main_size <= cfg.note_text_max_size else body).append(ln)

    notes, leading = parse_notes(note_lines, cfg, joiner)
    stats["notes"] += sum(len(ln.raw) for ln in note_lines)
    known = {n.number for n in notes} | (all_notes_numbers or set())
    for ln in body:
        render_line(ln, cfg, known, stats)

    tables = extract_tables(page, pno, cfg, known, stats, found, drawings) if found else []
    if tables:
        rest = []
        for ln in body:
            if any(in_bbox(ln, t.bbox) for t in tables):
                stats["lignes_dans_tableaux"] += 1
                continue
            rest.append(ln)
        body = rest
    items = sorted(body + tables, key=lambda it: (it.y0 if isinstance(it, Table) else it.baseline,
                                                  it.bbox[0] if isinstance(it, Table) else it.x0))
    if _INVISIBLE[0]:
        stats["texte_invisible_blanc"] += _INVISIBLE[0]
        _INVISIBLE[0] = 0
    pc = PageContent(pno, printed, W, H, items, notes, leading, stats, anomalies, sep is not None)
    return pc
