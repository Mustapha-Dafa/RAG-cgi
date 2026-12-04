"""Step 6, layer 2 - citation verification. Deterministic code, no LLM, no judgement.

A citation is accepted only if **all** of these hold:

1. its ``chunk_id`` is one of the blocks that were actually in the prompt (not merely a real
   id in the corpus: a real id the model never saw is still a fabrication);
2. the cited ``article`` matches that block's article (switchable);
3. its ``quote`` is an exact substring of the block's raw ``texte`` **after normalisation**,
   and long enough to be evidence.

The normalisation is deliberately narrow, and documented in :func:`normalize_for_match`:
it folds the things typography does to a copied string (whitespace, apostrophes, dashes,
footnote markers) and nothing that changes meaning. Case is **kept** by default: in a tax
code the case distinguishes a heading from a reference, and a quote whose case does not match
was not copied from the text.

Every accepted citation carries the offsets of the match **in the raw text**, so the UI can
highlight the exact extract later.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# Characters a model (or a copy-paste) routinely substitutes, mapped to one canonical form.
_APOSTROPHES = "’‘ʼ′`´"
_QUOTES = "“”«»"
_DASHES = "‐‑‒–—―−"
_SPACES = "          \t\r\n"

_MARKER_RE = re.compile(r"\[\^\d+\]")
_WS_RE = re.compile(r"\s+")


def normalize_for_match(text: str, *, case_insensitive: bool = False) -> str:
    """Canonical form used on both sides of the substring test.

    Applied, in order: NFC; footnote markers ``[^12]`` removed (they are an artifact of
    step 1 and never typed by a model); every apostrophe variant -> ``'``; curly and
    angle quotes -> ``"``; every dash variant -> ``-``; every space variant (including
    NBSP and newlines) -> a single space; outer whitespace stripped.

    Not applied: accent folding, case folding (unless asked), punctuation removal, digit
    or number reformatting. A quote that needs any of those to match was not copied.
    """
    if not text:
        return ""
    out = unicodedata.normalize("NFC", text)
    out = _MARKER_RE.sub("", out)
    out = out.translate({ord(c): "'" for c in _APOSTROPHES})
    out = out.translate({ord(c): '"' for c in _QUOTES})
    out = out.translate({ord(c): "-" for c in _DASHES})
    out = out.translate({ord(c): " " for c in _SPACES})
    out = _WS_RE.sub(" ", out).strip()
    return out.casefold() if case_insensitive else out


def _offsets_in_raw(raw: str, needle_norm: str, *, case_insensitive: bool) -> tuple[int, int] | None:
    """Map a match in normalised space back to offsets in the raw text.

    Done by walking the raw string once and recording, for every character kept by the
    normalisation, where it came from - so the returned span can be highlighted as-is.
    """
    kept: list[int] = []
    buf: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        if raw[i] == "[" and (m := _MARKER_RE.match(raw, i)):
            i = m.end()
            continue
        ch = unicodedata.normalize("NFC", raw[i])
        if ch in _APOSTROPHES:
            ch = "'"
        elif ch in _QUOTES:
            ch = '"'
        elif ch in _DASHES:
            ch = "-"
        elif ch in _SPACES or ch == " ":
            ch = " "
        if ch == " ":
            if buf and buf[-1] == " ":
                i += 1
                continue
            buf.append(" ")
            kept.append(i)
        else:
            buf.append(ch.casefold() if case_insensitive else ch)
            kept.append(i)
        i += 1
    flat = "".join(buf)
    stripped = flat.lstrip()
    shift = len(flat) - len(stripped)
    pos = flat.find(needle_norm, 0)
    if pos < 0:
        pos = stripped.find(needle_norm)
        if pos < 0:
            return None
        pos += shift
    end = pos + len(needle_norm) - 1
    if end >= len(kept):
        return None
    return (kept[pos], kept[end] + 1)


def locate_in(raw: str, quote: str, *, case_insensitive: bool = False) -> tuple[int, int] | None:
    """Offsets of ``quote`` inside ``raw``, or ``None``.

    The web app needs the span of a verified extract inside the *article* text it serves,
    while verification works on the block text that was in the prompt - which, after
    small-to-big expansion, is sometimes a selection of paragraphs rather than the whole
    article. Re-anchoring with the same normalisation is what keeps the highlight exact
    instead of approximately right.
    """
    needle = normalize_for_match(quote, case_insensitive=case_insensitive)
    if not raw or not needle:
        return None
    return _offsets_in_raw(raw, needle, case_insensitive=case_insensitive)


# ======================================================================================
@dataclass
class CitationCheck:
    chunk_id: str
    article: str
    quote: str
    ok: bool = False
    reason: str = ""
    offsets: tuple[int, int] | None = None
    matched_text: str = ""              # the raw text actually spanned (for highlighting)
    block_label: str = ""
    source: str = "texte"               # texte | intitule | note:N - the stored field matched

    def problem(self) -> str:
        return f"citation [{self.chunk_id}] {self.reason}: {self.quote[:70]!r}"


@dataclass
class SegmentCheck:
    index: int
    text: str
    citations: list[CitationCheck] = field(default_factory=list)

    @property
    def supported(self) -> bool:
        return any(c.ok for c in self.citations)

    @property
    def problems(self) -> list[str]:
        return [c.problem() for c in self.citations if not c.ok]


@dataclass
class VerificationReport:
    segments: list[SegmentCheck] = field(default_factory=list)
    n_citations: int = 0
    n_verified: int = 0
    n_rejected: int = 0
    unsupported_segments: list[int] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.n_rejected == 0 and not self.unsupported_segments

    @property
    def problems(self) -> list[str]:
        out: list[str] = []
        for seg in self.segments:
            out.extend(seg.problems)
            if not seg.supported and seg.citations == []:
                out.append(f"segment {seg.index + 1} has no citation at all: "
                           f"{seg.text[:70]!r}")
        return out

    def summary(self) -> dict:
        return {"citations": self.n_citations, "verified": self.n_verified,
                "rejected": self.n_rejected,
                "unsupported_segments": list(self.unsupported_segments),
                "segments": len(self.segments)}


# ======================================================================================
def verify_answer(parsed: dict, blocks, cfg) -> VerificationReport:
    """Check every citation of a parsed answer against the blocks that were in the prompt."""
    by_id = {b.block_id: b for b in blocks}
    report = VerificationReport()
    for i, raw_segment in enumerate(parsed.get("answer_segments") or []):
        text = (raw_segment or {}).get("text") or ""
        seg = SegmentCheck(index=i, text=text)
        citations = (raw_segment or {}).get("citations") or []
        for citation in citations[:cfg.max_citations_per_segment]:
            seg.citations.append(_check_one(citation, by_id, cfg))
        report.segments.append(seg)
    report.n_citations = sum(len(s.citations) for s in report.segments)
    report.n_verified = sum(1 for s in report.segments for c in s.citations if c.ok)
    report.n_rejected = report.n_citations - report.n_verified
    report.unsupported_segments = [s.index for s in report.segments
                                   if s.text.strip() and not s.supported]
    return report


def _check_one(citation: dict, by_id: dict, cfg) -> CitationCheck:
    chunk_id = str((citation or {}).get("chunk_id") or "").strip()
    article = str((citation or {}).get("article") or "").strip()
    quote = str((citation or {}).get("quote") or "")
    check = CitationCheck(chunk_id=chunk_id, article=article, quote=quote)

    block = by_id.get(chunk_id)
    if block is None:
        known = ", ".join(sorted(by_id)[:4])
        check.reason = (f"unknown block id (it was not in the context; context ids start "
                        f"with: {known})")
        return check
    check.block_label = block.label

    if cfg.require_article_match and block.corpus == "cgi":
        expected = str(block.article or block.parent_id)
        if _norm_article(article) and _norm_article(article) != _norm_article(expected):
            check.reason = f"article mismatch (block {chunk_id} is article {expected})"
            return check

    normalized_quote = normalize_for_match(quote)
    has_digit = any(ch.isdigit() for ch in normalized_quote)
    floor = (getattr(cfg, "quote_min_chars_numeric", 4) if has_digit else cfg.quote_min_chars)
    if len(normalized_quote) < floor:
        check.reason = (f"quote shorter than {floor} characters"
                        + (" (numeric floor)" if has_digit else ""))
        return check

    needle = normalize_for_match(quote, case_insensitive=cfg.case_insensitive)
    # The quote must come from one of the record's stored fields: the body first, then the
    # title (which *is* the body of a repealed article), then the footnotes (which name the
    # amending law). Offsets refer to whichever field matched.
    candidates = [("texte", block.texte), ("intitule", block.intitule or "")]
    candidates += [(f"note:{i}", n) for i, n in enumerate(block.notes or [])]
    for source, field_text in candidates:
        if not field_text:
            continue
        if needle in normalize_for_match(field_text, case_insensitive=cfg.case_insensitive):
            offsets = _offsets_in_raw(field_text, needle,
                                      case_insensitive=cfg.case_insensitive)
            check.ok, check.source, check.offsets = True, source, offsets
            if offsets:
                check.matched_text = field_text[offsets[0]:offsets[1]]
            return check
    check.reason = "quote is not an exact substring of the cited block"
    return check


def _norm_article(value: str) -> str:
    """"9 bis", "9-bis", "Article 9 bis" -> "9-bis"; "premier" -> "1"."""
    out = re.sub(r"(?i)\barticles?\b", " ", value or "")
    out = out.strip().lower().replace("’", "'")
    out = re.sub(r"\s*[-\s]\s*", "-", out.strip())
    out = re.sub(r"^(premier|1er)$", "1", out)
    return out.strip("-")
