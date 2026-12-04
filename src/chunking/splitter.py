"""Text splitting for the parent/child model. Pure functions: no I/O.

Everything is expressed as spans [start, end) of the parent's ``texte`` so that
``parent.texte[start:end]`` is the chunk text (offsets exact by construction).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .config import ANNEX_ARTICLE_RE, ANNEX_LEVEL_RES, ChunkConfig

# ----------------------------------------------------------------------------------
# Data structures
# ----------------------------------------------------------------------------------


@dataclass
class Node:
    """A labelled paragraph found in the text (I., A-, 1°-, a), annex article...)."""
    start: int
    end: int
    level: int          # nesting level of the label (smaller = shallower)
    label: str
    chemin: str         # full path, e.g. "I-A-1°"
    top: str            # root key the node belongs to ("I", "1°", "Article 8"...)
    toplevel: int       # level of that root key


@dataclass
class Piece:
    start: int          # slice of the parent text (includes the overlap, if any)
    end: int
    core_start: int     # part of the slice that is NOT overlap (owner of footnote markers)
    core_end: int
    kind: str           # article | lead_in | paragraph | sub_paragraph | table
    group: int          # ordinal of the root paragraph (0 = lead-in / whole article)
    parent_key: int     # pieces with the same key are siblings (merge candidates)
    labels: list = field(default_factory=list)
    header: str | None = None      # synthetic table header repeated in front of the slice
    overlap: bool = False
    method: str = "whole"          # whole | paragraph | sub_structure | sentence | table_rows | merged
    unsplittable: bool = False
    merged: bool = False


@dataclass
class Unit:
    start: int
    end: int
    tok: int
    kind: str           # line | sent | clause | table
    line_id: int


# ----------------------------------------------------------------------------------
# Building the node list
# ----------------------------------------------------------------------------------
_ROOT_TOKEN_RE = re.compile(r"^(?:(?P<rom>[IVXL]{1,6})|(?P<let>[A-H](?:-bis)?)|(?P<num>\d{1,3}°(?:-bis)?)|(?P<low>[a-z]))")
_TOKEN_LEVEL = {"rom": 1, "let": 2, "num": 3, "low": 4}


def nodes_from_cgi(texte: str, paragraphes: list[dict]) -> list[Node] | None:
    """Step-1 ``paragraphes`` (flat list in reading order) -> positioned nodes.
    Returns None if a paragraph cannot be located (reported by the caller)."""
    nodes, pos = [], 0
    for p in paragraphes:
        k = texte.find(p["texte"], pos)
        if k < 0:
            return None
        pos = k + len(p["texte"])
        if not p.get("label"):
            continue
        m = _ROOT_TOKEN_RE.match(p["chemin"])
        if not m:
            return None
        kind = m.lastgroup
        nodes.append(Node(k, pos, p["niveau"], p["label"], p["chemin"], m.group(kind), _TOKEN_LEVEL[kind]))
    return nodes


# Step 1 sometimes reads a *reference* that the PDF wrapped to the start of a line as a
# paragraph label ("C) ci-dessous", "28°) ci-dessus", "I-B-2° du présent article").
_FALSE_A = re.compile(r"^(?:[A-H]|\d{1,3}\s*°(?:\s*-\s*[a-z]\))?)\s*\)+\s*[a-zà-ÿ,;]")
_FALSE_B = re.compile(r"^[IVXL]{1,6}\s*-\s*[A-H](?:\s*-\s*\d{1,3}\s*°)?\s*[,;]?\s+[a-zà-ÿ0-9]")
_TERMINAL = ".;:!?»)]…"


def drop_false_labels(texte: str, nodes: list[Node]) -> tuple[list[Node], list[Node]]:
    """Remove nodes that start in the middle of a sentence and look like a wrapped
    reference. Returns (kept, dropped)."""
    kept, dropped = [], []
    for n in nodes:
        line = texte[n.start:n.end].split("\n")[0]
        pre = texte[:n.start].rstrip()
        if pre and pre[-1] not in _TERMINAL and (_FALSE_A.match(line) or _FALSE_B.match(line)):
            dropped.append(n)
        else:
            kept.append(n)
    return kept, dropped


def nodes_from_annex(texte: str) -> tuple[list[Node], list[str]]:
    """Derive structure from the text lines of an annex document. Returns (nodes, anomalies)."""
    nodes: list[Node] = []
    anomalies: list[str] = []
    cur_art: str | None = None
    last_num = 0
    pos = 0
    for line in texte.split("\n"):
        s = pos
        pos += len(line) + 1
        st = line.strip()
        if not st or st.startswith("|"):
            continue
        s += len(line) - len(line.lstrip())
        e = s + len(st)
        m = ANNEX_ARTICLE_RE.match(st)
        if m:
            num = m.group("num").lower()
            n = 1 if num in ("premier", "1er") else int(num)
            label = f"Article {n}{(m.group('suf') or '').strip() and ' ' + m.group('suf').strip() or ''}"
            if n < last_num and not m.group("suf"):
                anomalies.append(f"numéro d'article annexe décroissant: {label} après {last_num}")
            last_num = max(last_num, n)
            cur_art = label
            nodes.append(Node(s, e, 1, label, label, label, 1))
            continue
        for level, rx in ANNEX_LEVEL_RES:
            mm = rx.match(st)
            if mm:
                lab = re.sub(r"\s+", "", mm.group("label"))
                chemin = (cur_art + " > " if cur_art else "") + lab
                nodes.append(Node(s, e, level, lab, chemin, cur_art or lab, 1 if cur_art else level))
                break
    return nodes, anomalies


# ----------------------------------------------------------------------------------
# Splitter
# ----------------------------------------------------------------------------------
_SENT_RE = re.compile(r"(?<=[.;!?])\s+(?=[A-ZÀ-ÖØ-Þ«\"'(\d-])")
_CLAUSE_RE = re.compile(r"(?<=[,;:])\s+")
_TABLE_SEP_RE = re.compile(r"^\|[\s:|-]+\|$")


class Splitter:
    def __init__(self, text: str, nodes: list[Node], cfg: ChunkConfig, ntok):
        self.T, self.nodes, self.cfg, self.ntok = text, nodes, cfg, ntok

    # ---- helpers --------------------------------------------------------------------
    def trim(self, lo: int, hi: int) -> tuple[int, int]:
        T = self.T
        while lo < hi and T[lo].isspace():
            lo += 1
        while hi > lo and T[hi - 1].isspace():
            hi -= 1
        return lo, hi

    def tok(self, lo: int, hi: int, header: str | None = None) -> int:
        s = self.T[lo:hi]
        return self.ntok((header + "\n" + s) if header else s)

    def _piece(self, lo, hi, kind, group, pk, labels, method, **kw) -> Piece:
        return Piece(lo, hi, lo, hi, kind, group, pk, list(labels), method=method, **kw)

    # ---- entry point ------------------------------------------------------------------
    def whole(self) -> list[Piece]:
        lo, hi = self.trim(0, len(self.T))
        return [self._piece(lo, hi, "article", 0, -1, [], "whole", unsplittable=self.tok(lo, hi) > self.cfg.max_tokens)]

    def segment(self) -> list[Piece]:
        """Parent/child segmentation + merge of small siblings."""
        lo, hi = self.trim(0, len(self.T))
        if lo >= hi:
            return []
        if self.tok(lo, hi) <= self.cfg.max_tokens:
            return self.whole()
        pieces: list[Piece] = []
        if not self.nodes:
            pieces = self.split_text(lo, hi, "paragraph", 0, -1, [], 0)
        else:
            l0 = min(n.toplevel for n in self.nodes)
            starts, cur = [], None
            for n in self.nodes:                      # root groups = changes of the root key
                if n.toplevel == l0 and n.top != cur:
                    starts.append(n)
                    cur = n.top
            first = starts[0].start
            h_lo, h_hi = self.trim(lo, first)
            if h_hi > h_lo:
                pieces += self.split_span(h_lo, h_hi, -1, "lead_in", 0, -1, 0)
            for i, r in enumerate(starts):
                end = starts[i + 1].start if i + 1 < len(starts) else hi
                pieces += self.split_span(r.start, end, l0, "paragraph", i + 1, -1, 0)
        return self.merge_small(pieces)

    # ---- structural split ------------------------------------------------------------
    def split_span(self, lo, hi, own_level, kind, group, pk, depth) -> list[Piece]:
        lo, hi = self.trim(lo, hi)
        if hi <= lo:
            return []
        first = next((n for n in self.nodes if n.start == lo), None)
        labels = [first.chemin] if first else []
        if self.tok(lo, hi) <= self.cfg.max_tokens:
            method = "paragraph" if depth == 0 else "sub_structure"
            return [self._piece(lo, hi, "sub_paragraph" if depth else kind, group, pk, labels, method)]
        kids = [n for n in self.nodes if lo <= n.start < hi and n.level > own_level]
        if not kids:
            return self.split_text(lo, hi, "sub_paragraph" if depth else kind, group, pk, labels, depth)
        lvl = min(k.level for k in kids)
        ch = [k for k in kids if k.level == lvl]
        out: list[Piece] = []
        h_lo, h_hi = self.trim(lo, ch[0].start)
        if h_hi > h_lo:
            if (h_lo, h_hi) == (lo, hi):          # defensive: no progress possible
                return self.split_text(lo, hi, kind, group, pk, labels, depth)
            out += self.split_span(h_lo, h_hi, own_level, kind, group, lo, depth)
        for i, c in enumerate(ch):
            end = ch[i + 1].start if i + 1 < len(ch) else hi
            out += self.split_span(c.start, end, c.level, "sub_paragraph", group, lo, depth + 1)
        return out

    # ---- sentence-level split (+ tables) -----------------------------------------------
    def units(self, lo: int, hi: int) -> list[Unit]:
        T, cfg = self.T, self.cfg
        lines = []
        for m in re.finditer(r"[^\n]+", T[lo:hi]):
            s, e = self.trim(lo + m.start(), lo + m.end())
            if e > s:
                lines.append((s, e))
        out: list[Unit] = []
        i, lid = 0, 0
        while i < len(lines):
            s, e = lines[i]
            if T[s] == "|":                                # table block = consecutive "|" lines
                j = i
                while j + 1 < len(lines) and T[lines[j + 1][0]] == "|" and T[lines[j][1]:lines[j + 1][0]].strip() == "":
                    j += 1
                e = lines[j][1]
                out.append(Unit(s, e, self.tok(s, e), "table", lid))
                i = j + 1
                lid += 1
                continue
            t = self.tok(s, e)
            if t <= cfg.max_tokens:
                out.append(Unit(s, e, t, "line", lid))
            else:
                for (a, b), kind in self._sentences(s, e):
                    out.append(Unit(a, b, self.tok(a, b), kind, lid))
            i += 1
            lid += 1
        return out

    def _split_at(self, s, e, rx):
        parts, last = [], s
        for m in rx.finditer(self.T[s:e]):
            parts.append((last, s + m.start()))
            last = s + m.end()
        parts.append((last, e))
        return [(a, b) for a, b in parts if b > a]

    def _sentences(self, s, e):
        res = []
        for a, b in self._split_at(s, e, _SENT_RE):
            if self.tok(a, b) > self.cfg.max_tokens:       # very long sentence: clauses, no overlap
                res += [((x, y), "clause") for x, y in self._split_at(a, b, _CLAUSE_RE)]
            else:
                res.append(((a, b), "sent"))
        return res

    def split_text(self, lo, hi, kind, group, pk, labels, depth) -> list[Piece]:
        cfg = self.cfg
        units = self.units(lo, hi)
        if not units:
            return []
        total = sum(u.tok for u in units)
        k = max(1, math.ceil(total / cfg.max_tokens))
        target = total / k
        pieces: list[Piece] = []
        i, n = 0, len(units)
        while i < n:
            u = units[i]
            if u.kind == "table" and u.tok > cfg.max_tokens:
                pieces += self.table_pieces(u, group, pk, labels)
                i += 1
                continue
            ostart, ov = u.start, False
            # overlap: carry back the last unit(s) of the previous piece. Only inside this
            # last-resort splitter, never across a table, and only if they stay small.
            if pieces and i > 0 and cfg.overlap_sentences > 0 and u.kind != "table":
                back = 0
                for p in reversed(units[max(0, i - cfg.overlap_sentences):i]):
                    if p.kind == "table" or self.tok(p.start, u.start) > cfg.overlap_max_tokens \
                            or self.tok(p.start, u.end) > cfg.max_tokens:
                        break
                    back, ostart, ov = back + 1, p.start, True
            j, last = i, i
            while j < n:
                v = units[j]
                if j > i and ((v.kind == "table" and v.tok > cfg.max_tokens) or self.tok(ostart, v.end) > cfg.max_tokens):
                    break
                last = j
                j += 1
                if j < n and self.tok(u.start, v.end) >= target and (k - len(pieces) - 1) > 0:
                    break
            end = units[last].end
            pc = self._piece(ostart, end, kind, group, pk, labels, "sentence", overlap=ov)
            pc.core_start = u.start
            pc.unsplittable = self.tok(ostart, end) > cfg.max_tokens
            pieces.append(pc)
            i = last + 1
        return pieces

    def table_pieces(self, u: Unit, group, pk, labels, first_start: int | None = None) -> list[Piece]:
        """Split an oversized Markdown table by rows; the header (+ separator row) is
        repeated in front of every piece but the first (synthetic_header)."""
        T, cfg = self.T, self.cfg
        lines, pos = [], u.start
        for ln in T[u.start:u.end].split("\n"):
            lines.append((pos, pos + len(ln)))
            pos += len(ln) + 1
        nh = 2 if len(lines) > 1 and _TABLE_SEP_RE.match(T[lines[1][0]:lines[1][1]].strip()) else 1
        header = T[lines[0][0]:lines[nh - 1][1]]
        rows = lines[nh:]
        out: list[Piece] = []
        first = True
        i = 0
        while i < len(rows) or first:
            if first:
                start, hdr, j = (u.start if first_start is None else first_start), None, i
                end = lines[nh - 1][1]
            else:
                start, hdr, j = rows[i][0], header, i
                end = rows[i][1]
            added = 0
            while j < len(rows):
                if added and self.tok(start, rows[j][1], hdr) > cfg.max_tokens:
                    break
                end = rows[j][1]
                j += 1
                added += 1
            pc = self._piece(start, end, "table", group, pk, labels, "table_rows", header=hdr)
            pc.unsplittable = self.tok(start, end, hdr) > cfg.max_tokens
            out.append(pc)
            first = False
            if j >= len(rows):
                break
            i = j
        return out

    # ---- merge of small siblings --------------------------------------------------------
    def merge_small(self, pieces: list[Piece]) -> list[Piece]:
        cfg = self.cfg
        pieces = list(pieces)
        changed = True
        while changed:
            changed = False
            for idx, p in enumerate(pieces):
                if p.kind == "table" or p.header is not None or self.tok(p.start, p.end) >= cfg.min_tokens:
                    continue
                cands = []
                for d in (-1, 1):
                    q_i = idx + d
                    if not (0 <= q_i < len(pieces)):
                        continue
                    q = pieces[q_i]
                    if q.kind == "table":
                        continue
                    a, b = (q, p) if d == -1 else (p, q)
                    if self.tok(a.start, b.end) > cfg.max_tokens:
                        continue
                    sibling = 0 if q.parent_key == p.parent_key else 1
                    prefer_next = 0 if (p.kind == "lead_in" and d == 1) else 1
                    cands.append((sibling, prefer_next, self.tok(q.start, q.end), d, q_i))
                if not cands:
                    continue
                _, _, _, d, q_i = min(cands)
                a, b = (pieces[q_i], p) if d == -1 else (p, pieces[q_i])
                pieces[min(idx, q_i):max(idx, q_i) + 1] = [self._merge(a, b)]
                changed = True
                break
        return pieces

    def _merge(self, a: Piece, b: Piece) -> Piece:
        base = b if a.kind == "lead_in" else a          # a lead-in takes the identity of its first paragraph
        labels = [x for x in a.labels + b.labels if x]
        labels = list(dict.fromkeys(labels))
        return Piece(a.start, max(a.end, b.end), a.core_start, b.core_end, base.kind, base.group, base.parent_key,
                     labels, overlap=a.overlap, method="merged", merged=True)
