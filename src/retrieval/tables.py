"""Exact lookup in the reference tables (step 4.6).

The 2026 edition has three reference tables (``ref-01`` revaluation coefficients for
land profits, ``ref-02`` exchange rates, ``ref-03`` credit-interest rates). A numeric
question ("taux de change du dollar en 2020") must not be answered by free-text
similarity: the row is looked up exactly, and the matched row chunks are then pinned in
front of the search results.

Nothing is hard-coded about the three tables: titles, headers and rows come from
``parents.jsonl``, so a new edition works without a code change.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .textnorm import fold, tokenize

YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
NUMBER_RE = re.compile(r"\b\d+(?:[.,]\d+)?\s*%?")
# Tokens too common to count as evidence that a question is about a table.
# These are *stems* (the output of textnorm.tokenize): "cours" -> "cour", "année" -> "anne".
_WEAK = {"anne", "taux", "tableau", "cour", "dirham", "dh", "bas", "devis", "valeur", "mont"}


@dataclass
class RowMatch:
    chunk_id: str
    row_index: int
    label: str
    matched: list[str] = field(default_factory=list)      # what matched in the row
    column: str | None = None                             # header of the matched column
    value: str | None = None                              # exact cell value


@dataclass
class TableLookup:
    is_table_question: bool = False
    table_id: str | None = None
    title: str = ""
    score: float = 0.0
    evidence: list[str] = field(default_factory=list)      # distinctive tokens that matched
    years: list[str] = field(default_factory=list)
    rows: list[RowMatch] = field(default_factory=list)
    reason: str = ""

    @property
    def chunk_ids(self) -> list[str]:
        return [r.chunk_id for r in self.rows]


def _is_numeric(token: str) -> bool:
    return bool(token) and (token[0].isdigit() or token.endswith("%"))


_TOKEN_CACHE: dict[tuple[str, int], set[str]] = {}


def _table_tokens(table: dict) -> set[str]:
    """Title + headers + every cell: years alone are not distinctive (every table has
    a year column), so numeric tokens are weighted far lower in :func:`lookup`.

    Cached per table (tokenising ~1000 cells costs ~30 ms and never changes).
    """
    key = (table.get("parent_id", ""), len(table.get("lignes") or []))
    cached = _TOKEN_CACHE.get(key)
    if cached is None:
        text = " ".join([table.get("intitule") or "", *(table.get("entetes") or []),
                         *(str(c or "") for row in (table.get("lignes") or []) for c in row)])
        cached = _TOKEN_CACHE[key] = set(tokenize(text))
    return cached


def lookup(query: str, tables: list[dict], *, min_evidence: int = 1,
           max_rows: int = 6) -> TableLookup:
    """Find the reference table and the rows a numeric question is about."""
    q_tokens = set(tokenize(query))
    years = YEAR_RE.findall(query)
    best: tuple[float, dict, set[str]] | None = None
    for table in tables:
        shared = q_tokens & _table_tokens(table)
        strong = {t for t in shared - _WEAK if not _is_numeric(t)}
        score = len(strong) + 0.25 * len(shared & _WEAK) + 0.1 * len(
            {t for t in shared if _is_numeric(t)})
        if score and (best is None or score > best[0]):
            best = (score, table, shared)
    if best is None:
        return TableLookup(reason="no reference table shares a token with the query")
    score, table, shared = best
    strong = sorted(t for t in shared - _WEAK if not _is_numeric(t))
    asked_for_table = bool(q_tokens & {"tabl", "tableau"})
    if len(strong) < min_evidence and not (asked_for_table and years):
        return TableLookup(reason=f"not enough evidence for a table question "
                                  f"(distinctive tokens matched: {strong or 'none'})",
                           score=score)

    out = TableLookup(is_table_question=True, table_id=table["parent_id"],
                      title=table.get("intitule") or "", score=score,
                      evidence=strong, years=years,
                      reason=f"matches reference table {table['parent_id']} on {strong or shared}")
    headers = table.get("entetes") or []
    rows = table.get("lignes") or []
    wanted = {fold(y) for y in years}
    # non-numeric words of the question that may name a row ("dollar", "euro", "sterling")
    label_words = {t for t in q_tokens if t not in _WEAK and not _is_numeric(t)}
    candidates: list[tuple[int, RowMatch, bool, bool]] = []
    for i, row in enumerate(rows, start=1):
        cells = [str(c or "") for c in row]
        label = cells[0] if cells else ""
        folded_row = [fold(c) for c in cells]
        row_tokens = set(tokenize(" ".join(cells)))
        year_hits = [y for y in years if any(fold(y) in cell for cell in folded_row)]
        label_hits = sorted(label_words & row_tokens)
        if not year_hits and not label_hits:
            continue
        match = RowMatch(chunk_id=f"table:{table['parent_id']}:r{i}", row_index=i,
                         label=label, matched=sorted({*year_hits, *label_hits}))
        # a second year may designate a column ("coefficient 1990 pour l'année 2020")
        remaining = set(years) - set(YEAR_RE.findall(label))
        for col, header in enumerate(headers):
            if col and set(YEAR_RE.findall(header)) & remaining:
                match.column = header
                match.value = cells[col] if col < len(cells) else None
                break
        if match.column is None and len(cells) > 1:        # last column = the value column
            match.column = headers[len(cells) - 1] if len(headers) >= len(cells) else None
            match.value = cells[-1]
        candidates.append((i, match, bool(year_hits), bool(label_hits)))

    # when the question gives both a year and a label, keep only the rows matching both
    both = [c for c in candidates if c[2] and c[3]]
    kept = both if (years and label_words and both) else candidates
    out.rows = [c[1] for c in kept][:max_rows]
    if not out.rows:
        out.reason += " (no row matched the numbers / labels of the question)"
    return out
