"""Pure text helpers (no PDF access) - unit-tested in tests/test_textutils.py."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

from .config import (ABROGE_RE, PARA_LABEL_RES, PARA_START_RE, REF_EXTERNAL_RE,
                     REF_INTRO_RE, RESERVE_RE, SUFFIX_ALT, SUFFIXES)

# --------------------------------------------------------------------------
# Normalisation
# --------------------------------------------------------------------------
_CHAR_MAP = {
    "ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st",
    "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u2007": " ", "\u2002": " ", "\u2003": " ",
    "\u00ad": "", "\u200b": "", "\ufeff": "",
    "\u2019": "'", "\u2018": "'", "\u02bc": "'", "\u2032": "'",
    "\u201c": '"', "\u201d": '"',
    "\u00ba": "\u00b0",   # masculine ordinal printed instead of the degree sign ("1\u00ba-")
    # private-use bullets of the Symbol / Wingdings fonts
    "\uf0b7": "•", "\uf0a7": "▪", "\uf0d8": "▪", "\uf0fc": "✓", "\uf02d": "-",
}
_TRANS = str.maketrans(_CHAR_MAP)


def normalize(text: str) -> str:
    """NFC + ligatures + spaces + apostrophes. Keeps legal characters (°, «», €, %)."""
    text = unicodedata.normalize("NFC", text).translate(_TRANS)
    return re.sub(r"[ \t]+", " ", text)


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def fold(text: str) -> str:
    """Accent-free upper case with normalised apostrophes / spaces (for matching)."""
    t = strip_accents(normalize(text)).upper().replace("Œ", "OE")
    return re.sub(r"\s+", " ", t).strip()


MARKER_RE = re.compile(r"\[\^(\d+)\]")


def strip_markers(text: str) -> str:
    """Remove footnote calls ``[^12]`` (used for matching / titles)."""
    return re.sub(r"\s*\[\^\d+\]", "", text)


# --------------------------------------------------------------------------
# Article ids
# --------------------------------------------------------------------------
def article_id(num: str, suf: str | None = None, rom: str | None = None) -> str:
    """'6', 'bis' -> '6-bis' ; 'premier' -> '1' ; '247','', 'XXIV' -> '247-XXIV'."""
    n = num.strip().lower()
    base = "1" if n in ("premier", "1er") else str(int(n))
    parts = [base]
    if suf:
        parts.append(suf.strip().lower())
    if rom:
        parts.append(rom.strip().upper())
    return "-".join(parts)


def article_label(aid: str) -> str:
    """'6-bis' -> '6 bis' (display form)."""
    return aid.replace("-", " ")


def article_sort_key(aid: str):
    m = re.match(r"(\d+)(?:-([a-z]+))?(?:-([IVXL]+))?", aid)
    if not m:
        return (10 ** 6, 0, aid)
    suf = m.group(2)
    rank = SUFFIXES.index(suf) + 1 if suf in SUFFIXES else (0 if not suf else 99)
    return (int(m.group(1)), rank, m.group(3) or "")


# --------------------------------------------------------------------------
# Joining lines into paragraphs
# --------------------------------------------------------------------------
_WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿŒœ]+(?:-[A-Za-zÀ-ÖØ-öø-ÿŒœ]+)*")
_LABEL_TOKEN_RE = re.compile(r"(?:^|\s)(?:[A-H]|[IVXL]{1,6}|\d{1,3}°?)$")


def build_vocabulary(lines) -> Counter:
    """Word counts observed *inside* lines (used to decide de-hyphenation)."""
    vocab = Counter()
    for line in lines:
        for w in _WORD_RE.findall(line):
            vocab[w.lower()] += 1
    return vocab


class Joiner:
    """Joins physical lines. Line-final hyphens are kept (``ci-dessus``) unless the
    corpus shows the joined word without hyphen and never the hyphenated form."""

    def __init__(self, vocab: Counter | None = None):
        self.vocab = vocab or Counter()
        self.stats = Counter()

    def join_pair(self, left: str, right: str) -> str:
        left = left.rstrip()
        right = right.lstrip()
        if not left:
            return right
        if not right:
            return left
        if left.endswith("-") and not left.endswith(" -") and not left.endswith("--"):
            pre = re.search(r"([A-Za-zÀ-ÿŒœ]+)-$", left)
            post = re.match(r"([A-Za-zÀ-ÿŒœ]+)", right)
            # label at the end of a line ("A-" + "Le ...") -> keep a space
            if _LABEL_TOKEN_RE.search(left[:-1]) and right[:1].isupper():
                self.stats["cesure_label_espace"] += 1
                return left + " " + right
            if pre and post and right[:1].islower():
                joined = (pre.group(1) + post.group(1)).lower()
                hyph = (pre.group(1) + "-" + post.group(1)).lower()
                if self.vocab.get(joined, 0) > 0 and self.vocab.get(hyph, 0) == 0:
                    self.stats["cesure_supprimee"] += 1
                    return left[:-1] + right
            self.stats["tiret_conserve"] += 1
            return left + right
        return left + " " + right

    def join(self, lines) -> str:
        out = ""
        for ln in lines:
            out = self.join_pair(out, ln) if out else ln.strip()
        return out


def starts_paragraph(text: str) -> bool:
    return bool(PARA_START_RE.match(strip_markers(text).lstrip()))


# --------------------------------------------------------------------------
# Inner paragraphs (I., A-, 1°-, a))
# --------------------------------------------------------------------------
def paragraph_labels(text: str) -> list[tuple[int, str]]:
    """Structural labels at the start of a paragraph, outermost first.
    Compound labels are split: "I.-A- Pour ..." -> [(1, 'I'), (2, 'A')]."""
    t = strip_markers(text).lstrip()
    out: list[tuple[int, str]] = []
    while len(out) < 4:
        for level, rx in PARA_LABEL_RES:
            if out and level <= out[-1][0]:
                continue
            m = rx.match(t)
            if m:
                out.append((level, re.sub(r"\s+", "", m.group("label"))))
                t = t[m.end():]
                break
        else:
            break
    return out


def paragraph_label(text: str):
    """Return (innermost level, joined label e.g. 'I-A') or None."""
    labs = paragraph_labels(text)
    if not labs:
        return None
    return labs[-1][0], "-".join(l for _, l in labs)


def split_paragraphs(texte: str) -> list[dict]:
    """Split article text (paragraphs separated by \\n) into labelled paragraphs.

    Each paragraph text is an exact substring of ``texte``. ``chemin`` is the
    hierarchical path (e.g. ``I-A-1°``) used in legal citations ("article 6 (I-A-1°)").
    """
    out = []
    path: dict[int, str] = {}
    cur = None
    pos = 0
    for raw in texte.split("\n"):
        start = texte.find(raw, pos)
        pos = start + len(raw)
        if not raw.strip():
            continue
        labs = paragraph_labels(raw) if not raw.startswith("|") else []
        if labs:
            path = {k: v for k, v in path.items() if k < labs[0][0]}
            for level, label in labs:
                path[level] = label
            cur = {"label": "-".join(l for _, l in labs), "niveau": labs[-1][0],
                   "chemin": "-".join(path[k] for k in sorted(path)),
                   "start": start, "end": pos}
            out.append(cur)
        elif cur is None:
            cur = {"label": None, "niveau": 0, "chemin": "", "start": start, "end": pos}
            out.append(cur)
        else:
            cur["end"] = pos
    for p in out:
        p["texte"] = texte[p.pop("start"):p.pop("end")]
    return out


# --------------------------------------------------------------------------
# Status (in force / repealed / reserved)
# --------------------------------------------------------------------------
def detect_statut(intitule: str, texte: str) -> str:
    t = strip_markers(intitule).strip()
    body = strip_markers(texte).strip()
    if ABROGE_RE.match(t) or (not t and ABROGE_RE.match(body)) or ABROGE_RE.match(body):
        return "abrogé"
    if RESERVE_RE.match(t) or RESERVE_RE.match(body):
        return "réservé"
    return "en vigueur"


# --------------------------------------------------------------------------
# Cross references
# --------------------------------------------------------------------------
_REF_ID_RE = re.compile(
    rf"(?P<num>\d{{1,3}}|premier)(?![\d.,])(?:\s*(?P<suf>{SUFFIX_ALT})\b)?"
)
# what may follow an id inside a reference: "-I-A-1°", " (I-A-29°)", "-XXIV"
_REF_DETAIL_RE = re.compile(r"(?:\s*-\s*[IVXL]+\b|\s*-\s*[A-H]\b|\s*-\s*\d{1,3}\s*°|\s*-\s*[a-z]\)|"
                            r"\s*\([^()]{0,60}\)|\s*°)*")
_REF_SEP_RE = re.compile(r"^\s*(,|et|ou|à|au)\s+", re.I)


def extract_renvois(texte: str, own_id: str | None = None) -> tuple[list[str], list[tuple[str, str]]]:
    """Return (ids, ranges). ids: normalised ids of CGI articles referenced in texte.
    ranges: (start_id, end_id) pairs for "articles X à Y" (expanded later with the
    list of known ids). References followed by "de la loi", "du dahir"... are
    external and ignored."""
    clean = strip_markers(texte)
    ids: list[str] = []
    ranges: list[tuple[str, str]] = []
    for m in REF_INTRO_RE.finditer(clean):
        pos = m.end()
        found: list[tuple[str, str | None]] = []   # (id, separator before it)
        sep = None
        while True:
            mm = _REF_ID_RE.match(clean, pos)
            if not mm:
                break
            aid = article_id(mm.group("num"), mm.group("suf"))
            found.append((aid, sep))
            pos = mm.end()
            det = _REF_DETAIL_RE.match(clean, pos)
            pos = det.end()
            ms = _REF_SEP_RE.match(clean[pos:])
            if not ms or not _REF_ID_RE.match(clean, pos + ms.end()):
                break
            sep = ms.group(1).lower()
            pos += ms.end()
        if not found:
            continue
        if REF_EXTERNAL_RE.match(clean[pos:pos + 80]):
            continue
        for k, (aid, s) in enumerate(found):
            if s in ("à", "au") and k > 0:
                ranges.append((found[k - 1][0], aid))
            if aid != own_id and aid not in ids:
                ids.append(aid)
    return ids, ranges


def expand_ranges(ids: list[str], ranges, ordered_ids: list[str], own_id: str | None, max_span: int = 40):
    pos = {a: i for i, a in enumerate(ordered_ids)}
    out = list(ids)
    for a, b in ranges:
        if a in pos and b in pos and 0 < pos[b] - pos[a] <= max_span:
            for x in ordered_ids[pos[a]:pos[b] + 1]:
                if x != own_id and x not in out:
                    out.append(x)
    return out


def table_to_markdown(rows: list[list[str]], header_rows: int = 1) -> str:
    def esc(c):
        return str(c or "").replace("|", "\\|").replace("\n", " ").strip()
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [list(r) + [""] * (width - len(r)) for r in rows]
    h = max(1, header_rows)
    header = [" ".join(dict.fromkeys(esc(rows[i][j]) for i in range(min(h, len(rows))) if esc(rows[i][j]))).strip()
              for j in range(width)]          # dict.fromkeys: a cell merged over 2 header rows appears once
    md = ["| " + " | ".join(header) + " |", "|" + "---|" * width]
    md += ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows[h:]]
    return "\n".join(md)
