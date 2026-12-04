"""Article references in *queries* (and in text, for BM25 normalisation).

Step 1 already parses references found inside the corpus
(:func:`src.ingestion.textutils.extract_renvois`, which expects the "article(s) N"
wording of the code). Queries are written by humans and are much freer:

    "article 6 bis"            "art. 247-XXIV"            "l'article 89, II"
    "ART 19"                   "article premier"          "art.92 (I-23°)"
    "le 2e alinéa de l'article 10"                        "articles 33 à 37"

Everything here is pure text logic: no corpus, no index, no model.
The canonical id convention is the one of step 1 (``6-bis``, ``premier`` -> ``1``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..ingestion.config import REF_EXTERNAL_RE, SUFFIX_ALT
from ..ingestion.textutils import article_id, article_label, normalize, strip_accents

# --------------------------------------------------------------------------------------
# Grammar
# --------------------------------------------------------------------------------------
# "article", "articles", "art.", "art", "ART." - a bare "art" is only accepted when a
# number follows (so "l'art de ..." never matches).
_INTRO = r"(?:articles?|arts?\.?)"
_NUM = r"(?P<num>\d{1,3}|premier|1er|1ere)"
_SUF = rf"(?:[\s\-]*(?P<suf>{SUFFIX_ALT})\b)?"

# One segment of a paragraph path: "29°", "a)", a roman numeral or a capital letter.
# The lookahead keeps the title of an article heading out of the path:
# in "Article 6 bis - Exonérations", the "E" is a word, not a paragraph label.
# `(?-i:...)` keeps the "a)" branch case-sensitive although the reference regex is
# case-insensitive: in "article 247 (XII-A)" the "A)" is the letter segment A, not "a)".
_SEG = r"(?:\d{1,3}\s*°(?:\s*bis)?|(?-i:[a-z]\))|(?:[IVXL]{1,6}|[A-H])(?![A-Za-zÀ-ÿ]))"
# What may follow the number: "-XXIV", " (XII-A)", ", II", "-I-A-2°", " II"
_DETAIL = rf"""(?P<detail>
      \s*\(\s*{_SEG}(?:\s*[-.]\s*{_SEG})*\s*\)        # (I-A-29°)
    | \s*[-,]\s*{_SEG}(?:\s*[-.]\s*{_SEG})*            # -XXIV   , II   -I-A-2°
    | \s+(?:[IVXL]{{1,6}}|\d{{1,3}}\s*°)\b             # " II"  " 29°"
)?"""

ARTICLE_REF_RE = re.compile(
    rf"\b{_INTRO}\s*{_NUM}(?![\d.,]\d){_SUF}{_DETAIL}",
    re.IGNORECASE | re.VERBOSE,
)
# A second id in a list / range: "articles 33 à 37", "articles 6, 7 et 8"
_MORE_RE = re.compile(rf"\s*(?P<sep>,|et|ou|à|au)\s+{_NUM}(?![\d.,]\d){_SUF}{_DETAIL}",
                      re.IGNORECASE | re.VERBOSE)

_SEG_RE = re.compile(rf"{_SEG}", re.IGNORECASE)

# "alinéa 2", "2e alinéa", "deuxième alinéa", "dernier alinéa"
_ORDINALS = {"premier": 1, "première": 1, "1er": 1, "1ere": 1, "1er.": 1, "deuxieme": 2, "second": 2,
             "seconde": 2, "2e": 2, "2eme": 2, "troisieme": 3, "3e": 3, "3eme": 3, "quatrieme": 4,
             "4e": 4, "4eme": 4, "cinquieme": 5, "5e": 5, "5eme": 5, "dernier": -1, "derniere": -1}
ALINEA_RE = re.compile(
    r"(?:(?P<ord>premier|premiere|1er|1ere|deuxieme|second|seconde|2e|2eme|troisieme|3e|3eme|"
    r"quatrieme|4e|4eme|cinquieme|5e|5eme|dernier|derniere)\s+)?"
    r"alin[ée]as?\.?\s*(?P<num>\d{1,2}|premier|dernier)?",
    re.IGNORECASE)


@dataclass(frozen=True)
class ArticleRef:
    """One article reference found in a text."""

    raw: str                        # the matched substring
    article_id: str                 # canonical id, step-1 convention ("1", "9-bis")
    label: str                      # display form ("9 bis", "premier" for article 1)
    paragraph: str | None = None    # normalised paragraph path ("XXIV", "I-A-2°")
    alinea: int | None = None       # 1-based, -1 = "dernier"
    external: bool = False          # "article 8 de la loi de finances ..." -> not a CGI article
    span: tuple[int, int] = (0, 0)
    siblings: tuple[str, ...] = field(default_factory=tuple)   # other ids of the same list/range

    @property
    def is_range(self) -> bool:
        return bool(self.siblings)


# --------------------------------------------------------------------------------------
def normalize_paragraph(detail: str | None) -> str | None:
    """``" (I-A-29°)"`` -> ``"I-A-29°"``; ``", II"`` -> ``"II"``; ``" 29 °"`` -> ``"29°"``.

    The result uses the same spelling as ``paragraph_label`` in the chunks
    (roman upper case, letters upper case, ``N°`` without space).
    """
    if not detail:
        return None
    segs = []
    for m in _SEG_RE.finditer(detail):
        s = re.sub(r"\s+", "", m.group(0))
        if re.fullmatch(r"\d{1,3}°(?:bis)?", s, re.I):
            segs.append(s.lower().replace("bis", "bis"))
        elif re.fullmatch(r"[a-z]\)", s, re.I):
            segs.append(s.lower())
        else:
            segs.append(s.upper())
    return "-".join(segs) or None


def _alinea_near(text: str, start: int, end: int) -> int | None:
    """An "alinéa" mention just before or just after an article reference."""
    for window in (text[max(0, start - 40):start], text[end:end + 40]):
        m = ALINEA_RE.search(strip_accents(window).lower())
        if not m:
            continue
        num, o = m.group("num"), m.group("ord")
        if num:
            return -1 if num.lower() == "dernier" else (1 if num.lower() == "premier" else int(num))
        if o:
            return _ORDINALS.get(o.lower())
        return 0            # "alinéa" alone: the user cares about alineas, number unknown
    return None


def parse_article_refs(text: str) -> list[ArticleRef]:
    """All article references of ``text``, left to right.

    A reference followed by "de la loi", "du décret"... is returned with
    ``external=True`` (it designates an article of another text, not of the CGI).
    """
    text = normalize(text or "")
    out: list[ArticleRef] = []
    pos = 0
    while True:
        m = ARTICLE_REF_RE.search(text, pos)
        if not m:
            break
        group: list[tuple[re.Match, str | None]] = [(m, None)]
        end = m.end()
        while True:                                    # "articles 33 à 37", "6, 7 et 8"
            mm = _MORE_RE.match(text, end)
            if not mm:
                break
            group.append((mm, (mm.group("sep") or "").lower()))
            end = mm.end()
        external = bool(REF_EXTERNAL_RE.match(text[end:end + 80]))
        ids = [article_id(g.group("num"), g.group("suf")) for g, _ in group]
        for i, (g, sep) in enumerate(group):
            aid = ids[i]
            sibs = tuple(x for x in ids if x != aid)
            out.append(ArticleRef(
                raw=g.group(0).strip(),
                article_id=aid,
                label=article_label(aid),
                paragraph=normalize_paragraph(g.group("detail")),
                alinea=_alinea_near(text, m.start(), end),
                external=external,
                span=(g.start(), g.end()),
                siblings=sibs,
            ))
        pos = end
    return out


def expand_range(ref: ArticleRef, ordered_ids: list[str], max_span: int = 40) -> list[str]:
    """"articles 33 à 37" -> every known id between the two bounds."""
    if not ref.siblings:
        return [ref.article_id]
    pos = {a: i for i, a in enumerate(ordered_ids)}
    bounds = [ref.article_id, *ref.siblings]
    known = [b for b in bounds if b in pos]
    if len(known) < 2:
        return bounds
    lo, hi = min(pos[b] for b in known), max(pos[b] for b in known)
    if hi - lo > max_span:
        return bounds
    return ordered_ids[lo:hi + 1]


# --------------------------------------------------------------------------------------
# BM25 side: one single token per reference, so that "art. 6 bis", "article 6-bis" and
# the heading "Article 6 bis" all produce the same token.
# --------------------------------------------------------------------------------------
ARTICLE_TOKEN_PREFIX = "art§"


def article_token(article_id_: str) -> str:
    return f"{ARTICLE_TOKEN_PREFIX}{article_id_}"


def paragraph_token(article_id_: str, paragraph: str) -> str:
    return f"{ARTICLE_TOKEN_PREFIX}{article_id_}§{paragraph.lower()}"


def replace_article_refs(text: str) -> tuple[str, list[str]]:
    """Replace every reference by its canonical token, return (text, tokens).

    Used by the BM25 preprocessing on both documents and queries.
    """
    refs = parse_article_refs(text)
    if not refs:
        return text, []
    tokens: list[str] = []
    pieces, last = [], 0
    norm = normalize(text or "")
    for r in refs:
        toks = [article_token(r.article_id)]
        if r.paragraph:
            toks.append(paragraph_token(r.article_id, r.paragraph))
        tokens.extend(toks)
        s, e = r.span
        if s < last:                                   # overlapping ids of a list
            continue
        pieces.append(norm[last:s])
        pieces.append(" " + " ".join(toks) + " ")
        last = e
    pieces.append(norm[last:])
    return "".join(pieces), tokens
