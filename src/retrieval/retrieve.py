"""Step 4 - ``retrieve(query, history, config) -> RetrievalResult``, with a full trace.

Pipeline (each stage can be switched off from the config, for ablations):

    query understanding -> direct article access -> exact table lookup
      -> dense top-N + BM25 top-N -> RRF -> cross-encoder rerank -> top-k
      -> small-to-big expansion (token budget)

Guarantees that matter for a legal assistant:

* a direct article request is answered from ``parents.jsonl``, never by similarity;
* an article that does not exist gives ``status = "not_found"`` - never a near miss;
* a repealed article is returned **with** its status and the note naming the law;
* every stage records its inputs, outputs, scores and latency in ``result.trace``.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any

from .articleref import ArticleRef
from .bm25index import BM25Index
from .config import RetrievalConfig, RetrievalSettings
from .embeddings import Embedder, make_embedder
from .expand import ContextPiece, Expansion, _lead_in_chunks, _piece_from_chunks, _piece_from_parent, expand
from .fusion import FusedHit, reciprocal_rank_fusion
from .llm import LLM, make_llm
from .query import QueryAnalysis, analyse
from .rerank import Reranker, make_reranker
from .store import Corpus
from .tables import TableLookup, lookup as table_lookup
from .vectorstore import Hit, NumpyVectorStore

MODES = ("dense", "bm25", "hybrid", "hybrid_rerank")
STATUSES = ("direct", "mixed", "search", "not_found", "empty")


# ======================================================================================
@dataclass
class Stage:
    name: str
    seconds: float = 0.0
    n_in: int = 0
    n_out: int = 0
    detail: str = ""
    results: list[dict] = field(default_factory=list)       # top results, with scores

    def __repr__(self) -> str:
        return f"Stage({self.name}, {self.seconds * 1000:.0f}ms, {self.n_in}->{self.n_out})"


@dataclass
class Trace:
    strategy: str = ""
    mode: str = ""
    embedder: str = ""
    reranker: str = ""
    llm: str = ""
    filters: dict = field(default_factory=dict)
    stages: list[Stage] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    config: dict = field(default_factory=dict)

    @property
    def total_seconds(self) -> float:
        return sum(s.seconds for s in self.stages)

    def stage(self, name: str) -> Stage | None:
        return next((s for s in self.stages if s.name == name), None)

    def timings_ms(self) -> dict[str, float]:
        out = {s.name: round(s.seconds * 1000, 1) for s in self.stages}
        out["total"] = round(self.total_seconds * 1000, 1)
        return out


@dataclass
class RetrievalResult:
    query: str
    query_used: str
    status: str = "search"
    found: bool = True
    message: str = ""
    article_ids: list[str] = field(default_factory=list)
    pieces: list[ContextPiece] = field(default_factory=list)
    hits: list[FusedHit] = field(default_factory=list)
    analysis: QueryAnalysis | None = None
    expansion: Expansion | None = None
    table: TableLookup | None = None
    trace: Trace = field(default_factory=Trace)

    @property
    def context(self) -> str:
        """The assembled context, each block headed by its citation label."""
        blocks = []
        for p in self.pieces:
            head = f"[{p.label}]"
            if p.intitule:
                head += f" {p.intitule}"
            if p.statut and p.statut != "en vigueur":
                head += f" (statut : {p.statut})"
            blocks.append(f"{head}\n{p.texte}".strip())
        return "\n\n".join(blocks)

    @property
    def citations(self) -> list[dict]:
        return [{"label": p.label, "parent_id": p.parent_id, "corpus": p.corpus,
                 "article": p.article, "paragraphes": p.paragraph_labels,
                 "pages": p.pages, "statut": p.statut, "chunk_ids": p.chunk_ids,
                 "n_tokens": p.n_tokens} for p in self.pieces]


# ======================================================================================
class Retriever:
    """Holds the indexes of one or several strategies; ``retrieve`` is stateless."""

    def __init__(self, settings: RetrievalSettings | None = None, *,
                 embedder: Embedder | None = None, reranker: Reranker | None = None,
                 llm: LLM | None = None, strategies: tuple[str, ...] | None = None):
        self.settings = settings or RetrievalSettings()
        self._embedder = embedder
        self._reranker = reranker
        self._llm = llm
        self._loaded: dict[str, tuple[Corpus, NumpyVectorStore, BM25Index]] = {}
        for strategy in strategies or ():
            self.load(strategy)

    # ---- lazy resources --------------------------------------------------------------
    def load(self, strategy: str):
        if strategy not in self._loaded:
            index_dir = self.settings.index_dir(strategy)
            if not (index_dir / "manifest.json").exists():
                raise FileNotFoundError(
                    f"no index for strategy {strategy!r} in {index_dir} - run "
                    f"`python src/retrieval/build_index.py` first")
            corpus = Corpus.load(self.settings.chunks_path(strategy),
                                 self.settings.parents_path(strategy), strategy)
            store = NumpyVectorStore.load(index_dir / "dense")
            bm25 = BM25Index.load(index_dir / "bm25", self.settings.index.bm25)
            self._loaded[strategy] = (corpus, store, bm25)
        return self._loaded[strategy]

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = make_embedder(self.settings.index.embedding, self.settings.root)
        return self._embedder

    def reranker(self, cfg: RetrievalConfig) -> Reranker:
        if self._reranker is None:
            self._reranker = make_reranker(cfg.rerank, self.settings.root)
        return self._reranker

    @property
    def llm(self) -> LLM:
        if self._llm is None:
            self._llm = make_llm(self.settings.retrieval.llm)
        return self._llm

    # ---- main entry point ------------------------------------------------------------
    def retrieve(self, query: str, history: list[dict] | None = None,
                 config: RetrievalConfig | None = None, **overrides: Any) -> RetrievalResult:
        cfg = config or self.settings.retrieval
        if overrides:
            cfg = _with_overrides(cfg, overrides)
        if cfg.mode not in MODES:
            raise ValueError(f"unknown mode {cfg.mode!r} (expected one of {MODES})")
        corpus, store, bm25 = self.load(cfg.strategy)

        result = RetrievalResult(query=query, query_used=query)
        trace = result.trace
        trace.strategy, trace.mode = cfg.strategy, cfg.mode
        trace.embedder = store.model or self.settings.index.embedding.model_name
        trace.config = _config_summary(cfg)

        # ---- 1. query understanding --------------------------------------------------
        t0 = time.perf_counter()
        analysis = analyse(query, history, cfg.query, self.llm if cfg.query.rewrite != "off" else None)
        trace.llm = getattr(self.llm, "name", "none")
        result.analysis = analysis
        result.query_used = analysis.text
        stage = Stage("query_understanding", time.perf_counter() - t0, 1, 1,
                      detail=f"kind={analysis.kind}; refs="
                             f"{[r.article_id for r in analysis.direct_refs] or 'none'}; "
                             f"follow_up={analysis.is_follow_up}; "
                             f"rewrite={analysis.rewrite.method} ({analysis.rewrite.reason})")
        trace.stages.append(stage)
        if analysis.external_refs:
            trace.notes.append(
                "reference(s) to another text ignored for direct access: "
                + ", ".join(f"{r.raw!r}" for r in analysis.external_refs))

        # ---- 2. direct access --------------------------------------------------------
        direct_pieces: list[ContextPiece] = []
        if cfg.direct_access and analysis.direct_refs:
            t0 = time.perf_counter()
            direct_pieces, status, message = self._direct(analysis.direct_refs, corpus, cfg)
            trace.stages.append(Stage("direct_access", time.perf_counter() - t0,
                                      len(analysis.direct_refs), len(direct_pieces),
                                      detail=message,
                                      results=[_piece_row(p) for p in direct_pieces]))
            result.status, result.message = status, message
            result.article_ids = [r.article_id for r in analysis.direct_refs]
            if status == "not_found":
                result.found, result.pieces = False, []
                return result
            result.pieces = direct_pieces
            if analysis.kind == "direct" or not cfg.mixed_request_context:
                result.expansion = Expansion(pieces=direct_pieces, budget=cfg.expansion.context_token_budget,
                                             total_tokens=sum(p.n_tokens for p in direct_pieces),
                                             enabled=cfg.expansion.enabled)
                return result
            result.status = "mixed"
            trace.notes.append("mixed request: the article is returned with search context")

        # ---- 3. exact table lookup ---------------------------------------------------
        pinned: list[str] = []
        if cfg.prefer_table_lookup and "table" in (cfg.corpus_filter or cfg.include_corpora):
            t0 = time.perf_counter()
            tl = table_lookup(analysis.text, corpus.tables())
            result.table = tl
            pinned = [cid for cid in tl.chunk_ids if cid in corpus.by_chunk_id]
            trace.stages.append(Stage("table_lookup", time.perf_counter() - t0, 1, len(pinned),
                                      detail=tl.reason,
                                      results=[{"chunk_id": r.chunk_id, "row": r.row_index,
                                                "label": r.label, "column": r.column,
                                                "value": r.value, "matched": r.matched}
                                               for r in tl.rows]))

        # ---- 4/5. dense + lexical ----------------------------------------------------
        filters = _filters(cfg)
        trace.filters = filters
        lists: dict[str, list[Hit]] = {}
        if cfg.mode in ("dense", "hybrid", "hybrid_rerank"):
            t0 = time.perf_counter()
            vector = self.embedder.encode_one(analysis.text, kind="query")
            dense = store.search(vector, cfg.dense_top_n, filters)
            lists["dense"] = dense
            trace.stages.append(Stage("dense", time.perf_counter() - t0, len(store.ids),
                                      len(dense), detail=f"top_n={cfg.dense_top_n}, "
                                                         f"embedder={self.embedder.name}",
                                      results=[_hit_row(h) for h in dense[:10]]))
        if cfg.mode in ("bm25", "hybrid", "hybrid_rerank"):
            t0 = time.perf_counter()
            tokens = bm25.tokenize_query(analysis.text)
            lex = bm25.search(tokens, cfg.bm25_top_n, filters)
            lists["bm25"] = lex
            trace.stages.append(Stage("bm25", time.perf_counter() - t0, len(bm25.ids), len(lex),
                                      detail=f"top_n={cfg.bm25_top_n}, tokens={tokens}",
                                      results=[_hit_row(h) for h in lex[:10]]))

        # ---- 6. fusion ---------------------------------------------------------------
        t0 = time.perf_counter()
        offsets = {c: float(v) for c, v in (cfg.corpus_rank_offset or {}).items() if v}
        rank_offset = ((lambda hit: offsets.get((hit.payload or {}).get("corpus", ""), 0.0))
                       if offsets else None)
        if len(lists) > 1:
            fused = reciprocal_rank_fusion(lists, k=cfg.rrf_k, top_n=cfg.rrf_top_n,
                                           rank_offset=rank_offset)
            detail = (f"rrf k={cfg.rrf_k}, lists={ {k: len(v) for k, v in lists.items()} }"
                      + (f", corpus_rank_offset={offsets}" if offsets else ""))
        else:
            source, hits = next(iter(lists.items()))
            fused = [FusedHit(h.chunk_id, h.score, h.payload, rank=h.rank,
                              ranks={source: h.rank}, scores={source: h.score}, source=source)
                     for h in hits]
            if rank_offset:          # single list: the prior is applied in rank space too
                fused = reciprocal_rank_fusion({source: hits}, k=cfg.rrf_k,
                                               rank_offset=rank_offset)
            fused = fused[:cfg.rrf_top_n]
            detail = (f"single list ({source}), no fusion"
                      + (f", corpus_rank_offset={offsets}" if offsets else ""))
        trace.stages.append(Stage("fusion", time.perf_counter() - t0,
                                  sum(len(v) for v in lists.values()), len(fused), detail=detail,
                                  results=[_hit_row(h) for h in fused[:10]]))

        # ---- 7. rerank ---------------------------------------------------------------
        if cfg.mode == "hybrid_rerank" and cfg.rerank.enabled and fused:
            reranker = self.reranker(cfg)        # loaded on first use only
            trace.reranker = reranker.name
            t0 = time.perf_counter()
            docs = [(corpus.by_chunk_id.get(h.chunk_id) or {}).get("texte_contextuel", "")
                    for h in fused]            # same length as `fused`: keeps the zip aligned
            scores = reranker.scores(analysis.text, docs)
            for hit, score in zip(fused, scores):
                hit.rerank_score = score
                hit.scores["rerank"] = score
            fused = sorted(fused, key=lambda h: (-(h.rerank_score if h.rerank_score is not None
                                                   else -1e9), h.rank, h.chunk_id))
            for i, hit in enumerate(fused, start=1):
                hit.rank = i
            trace.stages.append(Stage("rerank", time.perf_counter() - t0, len(docs), len(fused),
                                      detail=f"model={reranker.name}",
                                      results=[_hit_row(h) for h in fused[:10]]))
        elif cfg.mode == "hybrid_rerank":
            trace.notes.append("rerank stage skipped (disabled or empty candidate list)")

        # ---- pinned table rows go first ----------------------------------------------
        if pinned:
            by_id = {h.chunk_id: h for h in fused}
            head: list[FusedHit] = []
            for cid in pinned:
                hit = by_id.pop(cid, None) or FusedHit(
                    cid, 0.0, _payload_of_chunk(corpus, cid), source="table_lookup")
                hit.pinned = "exact table lookup"
                head.append(hit)
            fused = head + [h for h in fused if h.chunk_id in by_id]
            for i, hit in enumerate(fused, start=1):
                hit.rank = i
            trace.notes.append(f"{len(head)} table row(s) pinned ahead of the search results")

        top = fused[:cfg.top_k]
        result.hits = top

        # ---- 9. expansion ------------------------------------------------------------
        t0 = time.perf_counter()
        exp_cfg = cfg.expansion
        if direct_pieces:          # the articles already returned spend part of the budget
            import copy as _copy

            exp_cfg = _copy.copy(cfg.expansion)
            exp_cfg.context_token_budget = max(
                0, cfg.expansion.context_token_budget - sum(p.n_tokens for p in direct_pieces))
        exp = expand(top, corpus, exp_cfg, table_chunk_ids=set(pinned))
        if direct_pieces:                                     # mixed request: article first
            known = {p.parent_id for p in direct_pieces}
            exp.pieces = direct_pieces + [p for p in exp.pieces if p.parent_id not in known]
            exp.total_tokens = sum(p.n_tokens for p in exp.pieces)
            exp.budget = cfg.expansion.context_token_budget
            exp.trace.append(f"mixed request: {sum(p.n_tokens for p in direct_pieces)} of the "
                             f"{cfg.expansion.context_token_budget}-token budget went to the "
                             f"article(s) asked for")
        result.expansion = exp
        result.pieces = exp.pieces
        trace.stages.append(Stage("expansion", time.perf_counter() - t0, len(top),
                                  len(exp.pieces),
                                  detail=f"enabled={cfg.expansion.enabled}, "
                                         f"{exp.total_tokens}/{exp.budget} tokens, "
                                         f"dropped={len(exp.dropped)}, "
                                         f"renvois={exp.renvois_added or 'none'}",
                                  results=[_piece_row(p) for p in exp.pieces]))
        trace.notes.extend(exp.trace)

        if not result.pieces:
            result.status, result.found = "empty", False
            result.message = result.message or "no result passed the filters"
        elif result.status in ("search", "mixed"):
            extra = f"{len(result.pieces)} context block(s) from {cfg.mode} search"
            result.message = f"{result.message}; {extra}" if result.message else extra
        return result

    # ---- direct access ---------------------------------------------------------------
    def _direct(self, refs: list[ArticleRef], corpus: Corpus,
                cfg: RetrievalConfig) -> tuple[list[ContextPiece], str, str]:
        pieces: list[ContextPiece] = []
        missing: list[str] = []
        notes: list[str] = []
        for ref in refs[:5]:
            parent = corpus.article(ref.article_id)
            if parent is None:
                missing.append(ref.label)
                continue
            statut = parent.get("statut")
            if statut and statut != "en vigueur":
                piece = _piece_from_parent(parent, "article")
                piece.from_hit = "direct"
                pieces.append(piece)
                law = "; ".join(n.get("texte", "") for n in (parent.get("notes") or []))
                notes.append(f"article {piece.label.split()[-1]} is {statut}"
                             + (f" ({law})" if law else ""))
                continue
            piece = self._article_piece(parent, ref, corpus, cfg)
            piece.from_hit = "direct"
            pieces.append(piece)
        if missing and not pieces:
            return [], "not_found", (
                f"article(s) {', '.join(missing)}: no such article in "
                f"{self.settings.index.edition} (parents.jsonl lists "
                f"{len(corpus.ordered_article_ids)} CGI articles); no approximate "
                f"result is returned")
        if missing:
            notes.append(f"not found: {', '.join(missing)}")
        for piece in pieces:          # the user asked for this article: it is returned whole
            piece.exceeds_budget = piece.n_tokens > cfg.expansion.context_token_budget
        if any(p.exceeds_budget for p in pieces):
            notes.append(f"longer than the context budget of "
                         f"{cfg.expansion.context_token_budget} tokens, returned in full "
                         f"because it was asked for by number")
        message = "; ".join(notes) or f"direct access to {', '.join(p.label for p in pieces)}"
        return pieces, "direct", message

    @staticmethod
    def _article_piece(parent: dict, ref: ArticleRef, corpus: Corpus,
                       cfg: RetrievalConfig) -> ContextPiece:
        """The requested paragraph when there is one, the whole article otherwise."""
        wanted = ref.paragraph
        if wanted:
            chunks = [c for c in corpus.chunks_of(parent["parent_id"])
                      if _covers_paragraph(c, wanted)]
            if chunks:
                extra = (_lead_in_chunks(corpus, parent["parent_id"])
                         if cfg.expansion.include_lead_in else [])
                piece = _piece_from_chunks(parent, chunks + extra, "paragraphs")
                piece.paragraph_labels = piece.paragraph_labels or [wanted]
                return piece
            para = corpus.paragraph(parent["parent_id"], wanted)
            if para:
                piece = _piece_from_parent(parent, "paragraphs")
                piece.texte = para["texte"]
                piece.paragraph_labels = [para.get("chemin") or para.get("label") or wanted]
                # paragraph taken straight from parents.jsonl (no chunk carries it, which is
                # the normal case for the `article` strategy): step 2 measured 3.89 characters
                # per bge-m3 token on this corpus, which is accurate enough for the budget.
                piece.n_tokens = max(1, round(len(para["texte"]) / 3.9))
                return piece
        # no paragraph asked for, or the label is unknown: the whole article, as asked
        return _piece_from_parent(parent, "article")


# ======================================================================================
def _covers_paragraph(chunk: dict, wanted: str) -> bool:
    want = wanted.upper().replace(" ", "")
    labels = [(chunk.get("paragraph_label") or "").upper().replace(" ", ""),
              *[(x or "").upper().replace(" ", "") for x in (chunk.get("paragraph_labels") or [])]]
    return any(lab == want or lab.startswith(want + "-") for lab in labels if lab)


def _payload_of_chunk(corpus: Corpus, chunk_id: str) -> dict:
    from .vectorstore import payload_of

    chunk = corpus.by_chunk_id.get(chunk_id)
    return payload_of(chunk) if chunk else {}


def _normalize_article_filter(value: str) -> str:
    """Accept "9 bis", "9-bis", "article 9 bis" or "premier" - store ids as step 1 writes them."""
    from .articleref import parse_article_refs
    from ..ingestion.textutils import article_id

    refs = parse_article_refs(value if "article" in value.lower() or "art" in value.lower()
                              else f"article {value}")
    if refs:
        return refs[0].article_id
    try:
        return article_id(value)
    except (ValueError, AttributeError):
        return value


def _filters(cfg: RetrievalConfig) -> dict:
    filters: dict[str, Any] = {}
    corpora = cfg.corpus_filter or cfg.include_corpora
    if corpora and set(corpora) != {"cgi", "annexe", "table"}:
        filters["corpus"] = list(corpora)
    if cfg.impot_filter:
        filters["impot"] = [c.upper() for c in cfg.impot_filter]
    if cfg.article_filter:
        filters["parent_id"] = [_normalize_article_filter(a) for a in cfg.article_filter]
    return filters


def _hit_row(hit) -> dict:
    row = {"chunk_id": hit.chunk_id, "rank": hit.rank,
           "article": (hit.payload or {}).get("article"),
           "corpus": (hit.payload or {}).get("corpus"),
           "paragraph": (hit.payload or {}).get("paragraph_label")}
    if isinstance(getattr(hit, "scores", None), dict) and hit.scores:
        row["scores"] = {k: round(v, 5) for k, v in hit.scores.items()}
        row["ranks"] = dict(hit.ranks)
        if hit.source == "rrf":                 # otherwise `score` is the single list's score
            row["rrf"] = round(hit.score, 6)
    else:
        row["score"] = round(hit.score, 5)
    if getattr(hit, "rerank_score", None) is not None:
        row["rerank"] = round(hit.rerank_score, 5)
    if getattr(hit, "pinned", ""):
        row["pinned"] = hit.pinned
    return row


def _piece_row(piece: ContextPiece) -> dict:
    return {"label": piece.label, "kind": piece.kind, "parent_id": piece.parent_id,
            "corpus": piece.corpus, "statut": piece.statut, "n_tokens": piece.n_tokens,
            "paragraphs": piece.paragraph_labels, "chunks": piece.chunk_ids,
            "pages": piece.pages, "exceeds_budget": piece.exceeds_budget}


def _config_summary(cfg: RetrievalConfig) -> dict:
    d = asdict(cfg)
    d["rerank"] = {k: v for k, v in d["rerank"].items() if k in ("enabled", "backend", "model_name")}
    d["llm"] = {k: v for k, v in d["llm"].items() if k in ("provider", "model")}
    d.pop("expansion", None)
    d["expansion"] = asdict(cfg.expansion)
    return d


def _with_overrides(cfg: RetrievalConfig, overrides: dict[str, Any]) -> RetrievalConfig:
    """``retrieve(q, mode="bm25", expansion__enabled=False)`` - never mutates the config."""
    import copy

    cfg = copy.deepcopy(cfg)
    for key, value in overrides.items():
        if value is None:
            continue
        target, _, leaf = key.replace("__", ".").rpartition(".")
        obj = cfg
        for part in filter(None, target.split(".")):
            obj = getattr(obj, part)
        if not hasattr(obj, leaf):
            raise KeyError(f"unknown retrieval setting: {key}")
        setattr(obj, leaf, value)
    return cfg


# --------------------------------------------------------------------------------------
_DEFAULT: Retriever | None = None


def retrieve(query: str, history: list[dict] | None = None,
             config: RetrievalConfig | RetrievalSettings | None = None,
             **overrides: Any) -> RetrievalResult:
    """Module-level convenience: keeps one :class:`Retriever` (and its indexes) loaded."""
    global _DEFAULT
    settings, retrieval_cfg = None, None
    if isinstance(config, RetrievalSettings):
        settings = config
    elif isinstance(config, RetrievalConfig):
        retrieval_cfg = config
    if _DEFAULT is None or (settings is not None and _DEFAULT.settings is not settings):
        _DEFAULT = Retriever(settings or RetrievalSettings())
    return _DEFAULT.retrieve(query, history, retrieval_cfg, **overrides)


def reset() -> None:
    """Drop the cached retriever (used by the tests)."""
    global _DEFAULT
    _DEFAULT = None
