"""Step 4.5 - small-to-big expansion, under a token budget.

A hit is a *chunk*; what the generator needs is the *article*. Rules, in order:

* a short article is returned whole (``expansion.whole_article_max_tokens``);
* a long one is returned as the matched paragraphs only, plus the lead-in sentence
  ("Sont exonérés de l'impôt :", without which a numbered item means nothing) and
  paragraph I when it carries the definitions of the article;
* a reference-table hit stays a row (the row text repeats the table title, so a row is
  self-contained), never the whole table;
* articles cited in ``renvois`` can be appended, bounded by number and by token share.

Token counts come from step 2 (exact bge-m3 counts stored on each chunk and parent), so
no tokenizer is needed here. ``texte`` is copied verbatim - it is the citation source.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .config import ExpansionConfig
from .store import Corpus

# Cues that a paragraph carries definitions needed to read the rest of the article.
DEFINITION_CUES = re.compile(
    r"\b(on entend par|au sens (?:du|de la|des)|s'entend|est consid[ée]r[ée]|"
    r"sont consid[ée]r[ée]s|d[ée]finition|est d[ée]fini|par .{0,30}, il faut entendre)",
    re.IGNORECASE)


@dataclass
class ContextPiece:
    """One block of text handed to the generator, with everything needed to cite it."""

    kind: str                       # article | paragraphs | table_row | annexe | renvoi
    parent_id: str
    corpus: str
    texte: str
    n_tokens: int
    article: str | None = None
    intitule: str | None = None
    statut: str | None = None
    hierarchie: list[str] = field(default_factory=list)
    impot: list[str] = field(default_factory=list)
    pages: list = field(default_factory=list)
    paragraph_labels: list[str] = field(default_factory=list)
    chunk_ids: list[str] = field(default_factory=list)
    from_hit: str = ""
    score: float = 0.0
    rank: int = 0
    notes: list[dict] = field(default_factory=list)
    renvois: list[str] = field(default_factory=list)
    exceeds_budget: bool = False

    @property
    def label(self) -> str:
        if self.corpus == "cgi":
            base = f"article {self.article or self.parent_id}"
            return f"{base} ({', '.join(self.paragraph_labels)})" if self.paragraph_labels else base
        return f"{self.corpus}:{self.parent_id}"


@dataclass
class Expansion:
    pieces: list[ContextPiece] = field(default_factory=list)
    total_tokens: int = 0
    budget: int = 0
    dropped: list[dict] = field(default_factory=list)
    renvois_added: list[str] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)
    enabled: bool = True


# --------------------------------------------------------------------------------------
def _piece_from_parent(parent: dict, kind: str = "article") -> ContextPiece:
    return ContextPiece(
        kind=kind, parent_id=parent["parent_id"], corpus=parent.get("corpus", "cgi"),
        texte=parent.get("texte") or "", n_tokens=int(parent.get("n_tokens") or 0),
        article=parent.get("article"), intitule=parent.get("intitule"),
        statut=parent.get("statut"), hierarchie=parent.get("hierarchie") or [],
        impot=parent.get("impot") or [], notes=parent.get("notes") or [],
        renvois=parent.get("renvois") or [],
        chunk_ids=list(parent.get("chunk_ids") or []),     # traceability, even for a whole article
        pages=[parent.get("page_imprimee_debut"), parent.get("page_imprimee_fin")])


def _piece_from_chunks(parent: dict, chunks: list[dict], kind: str) -> ContextPiece:
    """Matched paragraphs of a long article, in document order, de-duplicated."""
    chunks = sorted({c["chunk_id"]: c for c in chunks}.values(),
                    key=lambda c: (c.get("char_start") or 0, c["chunk_id"]))
    labels: list[str] = []
    for c in chunks:
        for lab in (c.get("paragraph_labels") or
                    ([c["paragraph_label"]] if c.get("paragraph_label") else [])):
            if lab not in labels:
                labels.append(lab)
    piece = _piece_from_parent(parent, kind)
    piece.texte = "\n[...]\n".join(c["texte"] for c in chunks)
    piece.n_tokens = sum(int(c.get("n_tokens") or 0) for c in chunks)
    piece.paragraph_labels = labels
    piece.chunk_ids = [c["chunk_id"] for c in chunks]
    piece.notes = [n for c in chunks for n in (c.get("notes") or [])]
    return piece


def _lead_in_chunks(corpus: Corpus, parent_id: str) -> list[dict]:
    """The lead-in of an article, and paragraph I when it defines its terms."""
    out = []
    chunks = sorted(corpus.chunks_of(parent_id), key=lambda c: (c.get("char_start") or 0))
    for c in chunks:
        if c.get("chunk_type") == "lead_in":
            out.append(c)
        elif (c.get("paragraph_label") or "").upper().startswith("I") and \
                DEFINITION_CUES.search(c.get("texte") or ""):
            out.append(c)
    return out


# --------------------------------------------------------------------------------------
def expand(hits, corpus: Corpus, cfg: ExpansionConfig,
           table_chunk_ids: set[str] | None = None) -> Expansion:
    """Map ranked chunk hits to article-level context, within the token budget.

    ``hits`` is any sequence of objects with ``chunk_id``, ``score`` and ``rank``.
    """
    exp = Expansion(budget=cfg.context_token_budget, enabled=cfg.enabled)
    table_chunk_ids = table_chunk_ids or set()

    # ---- ablation: no expansion at all - one block per hit chunk, in rank order -------
    if not cfg.enabled:
        for hit in hits:
            chunk = corpus.by_chunk_id.get(hit.chunk_id)
            parent = corpus.parent(chunk["parent_id"]) if chunk else None
            if parent is None:
                exp.dropped.append({"chunk_id": hit.chunk_id, "reason": "chunk not in corpus"})
                continue
            piece = _piece_from_chunks(parent, [chunk], "chunk")
            piece.from_hit, piece.score, piece.rank = hit.chunk_id, hit.score, hit.rank
            if exp.pieces and exp.total_tokens + piece.n_tokens > cfg.context_token_budget:
                exp.dropped.append({"chunk_id": hit.chunk_id, "n_tokens": piece.n_tokens,
                                    "reason": "token budget exhausted"})
                continue
            exp.pieces.append(piece)
            exp.total_tokens += piece.n_tokens
        return exp

    # ---- group hits by parent, keeping the best rank ---------------------------------
    groups: dict[str, dict] = {}
    for hit in hits:
        chunk = corpus.by_chunk_id.get(hit.chunk_id)
        if chunk is None:
            exp.dropped.append({"chunk_id": hit.chunk_id, "reason": "chunk not in corpus"})
            continue
        g = groups.setdefault(chunk["parent_id"], {"chunks": [], "score": hit.score,
                                                   "rank": hit.rank or len(groups) + 1,
                                                   "first": hit.chunk_id})
        g["chunks"].append(chunk)
        g["score"] = max(g["score"], hit.score)
        g["rank"] = min(g["rank"], hit.rank or g["rank"])

    for parent_id, g in sorted(groups.items(), key=lambda kv: kv[1]["rank"]):
        parent = corpus.parent(parent_id)
        if parent is None:
            exp.dropped.append({"parent_id": parent_id, "reason": "parent not found"})
            continue
        chunks = g["chunks"]
        kind, piece_chunks = _choose(parent, chunks, corpus, cfg, table_chunk_ids)
        piece = (_piece_from_parent(parent, kind) if piece_chunks is None
                 else _piece_from_chunks(parent, piece_chunks, kind))
        piece.from_hit, piece.score, piece.rank = g["first"], g["score"], g["rank"]
        if exp.total_tokens + piece.n_tokens > cfg.context_token_budget:
            # try the cheaper form (matched paragraphs instead of the whole article)
            if piece.kind == "article" and len(chunks) < len(parent.get("chunk_ids") or []):
                reduced = list(chunks)
                if cfg.include_lead_in:
                    reduced += _lead_in_chunks(corpus, parent_id)
                smaller = _piece_from_chunks(parent, reduced, "paragraphs")
                smaller.from_hit, smaller.score, smaller.rank = piece.from_hit, piece.score, piece.rank
                if exp.total_tokens + smaller.n_tokens <= cfg.context_token_budget:
                    exp.trace.append(f"{parent_id}: whole article would overflow the budget "
                                     f"({piece.n_tokens} tokens) -> matched paragraphs "
                                     f"({smaller.n_tokens})")
                    piece = smaller
            if exp.total_tokens + piece.n_tokens > cfg.context_token_budget:
                if not exp.pieces:                            # always return the best hit
                    piece.exceeds_budget = True
                    exp.trace.append(f"{parent_id}: {piece.n_tokens} tokens alone exceed the "
                                     f"budget of {cfg.context_token_budget}; kept anyway "
                                     f"(top result)")
                else:
                    exp.dropped.append({"parent_id": parent_id, "rank": g["rank"],
                                        "n_tokens": piece.n_tokens,
                                        "reason": "token budget exhausted"})
                    continue
        exp.pieces.append(piece)
        exp.total_tokens += piece.n_tokens

    # ---- referenced articles ---------------------------------------------------------
    if cfg.enabled and cfg.follow_renvois and exp.pieces:
        allowance = int(cfg.context_token_budget * cfg.renvoi_token_share)
        spent, present = 0, {p.parent_id for p in exp.pieces}
        for piece in list(exp.pieces):
            for rid in piece.renvois:
                if len(exp.renvois_added) >= cfg.max_renvois:
                    break
                if rid in present:
                    continue
                target = corpus.article(rid)
                if target is None:
                    continue
                extra = _piece_from_parent(target, "renvoi")
                if (spent + extra.n_tokens > allowance or
                        exp.total_tokens + extra.n_tokens > cfg.context_token_budget):
                    exp.dropped.append({"parent_id": rid, "reason": "renvoi over its share",
                                        "n_tokens": extra.n_tokens})
                    continue
                extra.from_hit, extra.rank = piece.from_hit, 100 + len(exp.renvois_added)
                exp.pieces.append(extra)
                present.add(rid)
                exp.renvois_added.append(rid)
                spent += extra.n_tokens
                exp.total_tokens += extra.n_tokens
                exp.trace.append(f"renvoi {rid} added from {piece.label} "
                                 f"({extra.n_tokens} tokens)")
    return exp


def _choose(parent: dict, chunks: list[dict], corpus: Corpus, cfg: ExpansionConfig,
            table_chunk_ids: set[str]) -> tuple[str, list[dict] | None]:
    """Which form of the parent to use. ``None`` means: the whole parent record."""
    corpus_name = parent.get("corpus")
    if corpus_name == "table":
        rows = [c for c in chunks if c.get("chunk_type") == "table_row"] or chunks
        pinned = [c for c in rows if c["chunk_id"] in table_chunk_ids]
        return "table_row", (pinned or rows)
    n_tokens = int(parent.get("n_tokens") or 0)
    if n_tokens <= cfg.whole_article_max_tokens:
        return ("article" if corpus_name == "cgi" else "annexe"), None
    extra = _lead_in_chunks(corpus, parent["parent_id"]) if cfg.include_lead_in else []
    return "paragraphs", chunks + extra
