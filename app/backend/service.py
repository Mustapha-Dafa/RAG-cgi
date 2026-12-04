"""What the HTTP layer is allowed to know about the pipeline.

Everything expensive (indexes, ONNX models, the LLM client) lives in one :class:`Assistant`
built once per process. The routes never touch ``Retriever`` or ``Answerer`` directly: they
ask for an answer, an article or a health snapshot, and get plain dictionaries that are safe
to serialise - no configuration object, no key name, no file path.

The payload an answer produces is the unit of truth for the whole app: it is what the API
returns, what the SQLite history stores, and what the front end renders. It contains only
**verified** citations, each with the offsets of the extract inside the article's raw text, so
the source panel can highlight it without re-deriving anything.
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from src.generation.answer import Answer, Answerer
from src.generation.config import GenerationConfig
from src.generation.verify import locate_in
from src.retrieval.articleref import parse_article_refs
from src.retrieval.config import RetrievalSettings

from .config import AppConfig

# Corpora the article endpoint can serve, with the French label the UI shows.
KINDS = {"cgi": "article", "annexe": "annexe", "table": "tableau", "preambule": "préambule"}


# ======================================================================================
@dataclass
class Assistant:
    """One loaded pipeline, shared by every request of the process."""

    app: AppConfig = field(default_factory=AppConfig)
    settings: RetrievalSettings = field(default_factory=RetrievalSettings)
    gen: GenerationConfig = field(default_factory=GenerationConfig)
    answerer: Answerer | None = None
    started_at: float = field(default_factory=time.time)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    # One question at a time per process: the cross-encoder and the ONNX session are CPU
    # bound and a second concurrent answer would make both slower, not faster.
    _answer_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _corpus: object | None = field(default=None, repr=False)
    _warm: bool = False
    _warm_error: str = ""

    # ---- lifecycle -------------------------------------------------------------------
    @classmethod
    def build(cls, config_path: str | Path | None = None, *, app: AppConfig | None = None,
              settings: RetrievalSettings | None = None, gen: GenerationConfig | None = None,
              answerer: Answerer | None = None) -> "Assistant":
        return cls(app=app or AppConfig.load(config_path),
                   settings=settings or RetrievalSettings.load(config_path),
                   gen=gen or GenerationConfig.load(config_path),
                   answerer=answerer)

    def warm_up(self) -> dict:
        """Load the indexes and the models now, so the first question is not the slow one."""
        t0 = time.perf_counter()
        try:
            _ = self.corpus                                    # indexes + parents
            self._engine.retriever.embedder.encode(["réchauffement"])
            self._warm, self._warm_error = True, ""
        except Exception as exc:                               # noqa: BLE001
            self._warm, self._warm_error = False, f"{type(exc).__name__}: {exc}"
        return {"warm": self._warm, "error": self._warm_error,
                "seconds": round(time.perf_counter() - t0, 2)}

    @property
    def _engine(self) -> Answerer:
        with self._lock:
            if self.answerer is None:
                self.answerer = Answerer(self.settings, self.gen)
            return self.answerer

    @property
    def corpus(self):
        """The parent records of the configured strategy (articles, annexes, tables)."""
        if self._corpus is None:
            corpus, _store, _bm25 = self._engine.retriever.load(self.settings.retrieval.strategy)
            self._corpus = corpus
        return self._corpus

    # ---- answering -------------------------------------------------------------------
    def answer(self, question: str, history: list[dict] | None = None, *,
               on_delta=None, on_stage=None) -> Answer:
        with self._answer_lock:
            return self._engine.answer(question, history or None,
                                       on_delta=on_delta, on_stage=on_stage)

    # ---- article lookup --------------------------------------------------------------
    def resolve_article_id(self, raw: str) -> str | None:
        """``"Art. 6 bis"``, ``"6 bis"``, ``"6bis"``, ``"6-bis"`` -> the stored id ``"6-bis"``.

        Uses the same parser as retrieval (``src/retrieval/articleref``) so the web app and
        the search path can never disagree about what "article 6 bis" means.
        """
        want = (raw or "").strip()
        if not want:
            return None
        if self.corpus.parent(want):                           # an exact stored id
            return want
        refs = parse_article_refs(want if want.lower().startswith(("art", "article"))
                                  else f"article {want}")
        for ref in refs:
            if not ref.external and self.corpus.parent(ref.article_id):
                return ref.article_id
        squashed = want.lower().replace(" ", "-").replace(".", "")
        return squashed if self.corpus.parent(squashed) else None

    def article(self, raw_id: str) -> dict | None:
        """The full record behind a citation chip, ready to render."""
        resolved = self.resolve_article_id(raw_id)
        if not resolved:
            return None
        rec = self.corpus.parent(resolved)
        return self._article_payload(rec) if rec else None

    def _article_payload(self, rec: dict) -> dict:
        corpus = rec.get("corpus") or "cgi"
        renvois = []
        for ref in rec.get("renvois") or []:
            target = self.corpus.parent(str(ref))
            renvois.append({"id": str(ref), "label": _article_label(str(ref)),
                            "exists": target is not None,
                            "intitule": (target or {}).get("intitule") or ""})
        return {
            "id": rec.get("id") or rec.get("parent_id"),
            "kind": KINDS.get(corpus, corpus),
            "corpus": corpus,
            "article": rec.get("article") or rec.get("id"),
            "label": _article_label(str(rec.get("id") or ""), corpus, rec.get("intitule") or ""),
            "intitule": rec.get("intitule") or "",
            "statut": rec.get("statut") or "en vigueur",
            "hierarchie": list(rec.get("hierarchie") or []),
            "impot": list(rec.get("impot") or []),
            "domaine": rec.get("domaine") or "",
            "pages": {"debut": rec.get("page_debut"), "fin": rec.get("page_fin"),
                      "imprimee_debut": rec.get("page_imprimee_debut"),
                      "imprimee_fin": rec.get("page_imprimee_fin")},
            # `texte` is the citation source and is returned byte for byte: the offsets of a
            # verified citation index into exactly this string.
            "texte": rec.get("texte") or "",
            "paragraphes": [{"label": p.get("label"), "chemin": p.get("chemin"),
                             "niveau": p.get("niveau"), "texte": p.get("texte") or ""}
                            for p in (rec.get("paragraphes") or [])],
            "tableaux": [_table_payload(t) for t in (rec.get("tableaux") or [])],
            "lignes": rec.get("lignes") or [],          # reference tables (corpus = table)
            "entetes": rec.get("entetes") or [],
            "notes": [{"marqueur": n.get("marqueur"), "texte": n.get("texte") or "",
                       "page": n.get("page")} for n in (rec.get("notes") or [])],
            "renvois": renvois,
            "chunk_ids": list(rec.get("chunk_ids") or []),
            "n_tokens": rec.get("n_tokens"),
        }

    def locate_quote(self, article_id: str | None, quote: str) -> tuple[list[int] | None, str]:
        """Where a verified extract sits in the article text this API serves.

        The offsets produced by verification are relative to the *block* that was in the
        prompt, and after small-to-big expansion a block is sometimes a selection of
        paragraphs. The panel highlights inside the full article, so the span is recomputed
        here against exactly the string ``/api/articles/{id}`` returns. The order of the
        candidate fields is the one verification itself uses: texte, then the title, then the
        footnotes.
        """
        if not article_id or not quote:
            return None, ""
        rec = self.corpus.parent(self.resolve_article_id(article_id) or article_id)
        if not rec:
            return None, ""
        found = locate_in(rec.get("texte") or "", quote)
        if found:
            return [found[0], found[1]], "texte"
        if locate_in(rec.get("intitule") or "", quote):
            return None, "intitule"
        for i, note in enumerate(rec.get("notes") or []):
            if locate_in(note.get("texte") or "", quote):
                return None, f"note:{i}"
        return None, ""

    def search_articles(self, prefix: str, limit: int = 8) -> list[dict]:
        """Ids that start like what was typed - used for "did you mean" on a 404."""
        want = (prefix or "").strip().lower().replace(" ", "-")
        if not want:
            return []
        out = []
        for pid in self.corpus.ordered_article_ids:
            if pid.startswith(want):
                rec = self.corpus.parent(pid) or {}
                out.append({"id": pid, "label": _article_label(pid),
                            "intitule": rec.get("intitule") or ""})
            if len(out) >= limit:
                break
        return out

    # ---- health ----------------------------------------------------------------------
    def health(self) -> dict:
        strategy = self.settings.retrieval.strategy
        index_dir = self.settings.index_dir(strategy)
        manifest = index_dir / "manifest.json"
        # a path relative to the project root: enough to tell which index is loaded, without
        # publishing the server's filesystem layout
        try:
            shown = str(index_dir.relative_to(self.settings.root))
        except ValueError:
            shown = index_dir.name
        info: dict = {"index": shown, "exists": manifest.exists()}
        if manifest.exists():
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                counts = data.get("counts") or {}
                info["vectors"] = counts.get("indexed")
                info["parents"] = counts.get("parents")
                info["built_at"] = data.get("built_at")
                info["embedder"] = data.get("embedder")
            except (OSError, json.JSONDecodeError):
                pass
        llm = self.settings.retrieval.llm
        return {
            "status": "ok" if (manifest.exists() and not self._warm_error) else "degraded",
            "uptime_s": round(time.time() - self.started_at, 1),
            "corpus": {"articles": len(self.corpus.ordered_article_ids) if info["exists"] else 0,
                       "parents": len(self.corpus.parents) if info["exists"] else 0,
                       "chunks": len(self.corpus.chunks) if info["exists"] else 0},
            "retrieval": {"strategy": strategy, "mode": self.settings.retrieval.mode,
                          "top_k": self.settings.retrieval.top_k, "index": info},
            # the model *name* is useful to a user; the key, its variable and the paths are not
            "generation": {"provider": llm.provider, "model": llm.model,
                           "llm_available": self._engine.llm.available(),
                           "refusal_threshold": self.gen.refusal_min_score,
                           "verification": self.gen.verification.enabled,
                           "judge": self.gen.judge.enabled},
            "warm": self._warm, "warm_error": self._warm_error,
            "disclaimer": self.app.disclaimer,
        }


# ======================================================================================
def _article_label(article_id: str, corpus: str = "cgi", intitule: str = "") -> str:
    """"9-bis" -> "Article 9 bis"; a reference table keeps its title."""
    if corpus == "table":
        return intitule or f"Tableau {article_id}"
    if corpus == "annexe":
        return intitule or f"Annexe {article_id.replace('annexe-', '')}"
    if corpus == "preambule" or article_id == "preambule":
        return "Préambule"
    return f"Article {article_id.replace('-', ' ')}"


def _table_payload(table: dict) -> dict:
    rows = [list(map(_cell, row)) for row in (table.get("lignes") or [])]
    head = int(table.get("lignes_entete") or 0)
    return {"page": table.get("page"), "pages": table.get("pages") or [],
            "header_rows": head, "head": rows[:head], "rows": rows[head:],
            "multi_pages": bool(table.get("multi_pages"))}


def _cell(value) -> str:
    return "" if value is None else str(value)


# ======================================================================================
def answer_payload(out: Answer, *, message_id: str = "", conversation_id: str = "",
                   locate=None) -> dict:
    """The one JSON shape the API returns, the database stores and the UI renders.

    Only verified citations are in it: ``Answerer`` has already dropped the rest, and the
    front end has no way to display an unverified one because none is ever sent.

    ``locate`` (``Assistant.locate_quote``) re-anchors each extract in the article text the
    article endpoint serves. ``offsets`` is therefore always an index into
    ``/api/articles/{article}.texte`` - or ``null``, with ``source_field`` saying that the
    extract was verified against the title or a footnote instead, which the panel shows as a
    quotation rather than a highlight. The offsets verification produced are kept under
    ``block_offsets`` for the trace.
    """
    sources: dict[str, dict] = {}
    segments = []
    for seg in out.segments:
        cits = []
        for c in seg.citations:
            block_offsets = list(c.offsets) if c.offsets else None
            offsets, field = (locate(c.article, c.quote) if callable(locate)
                              else (block_offsets, "texte"))
            cits.append({"chunk_id": c.chunk_id, "article": c.article, "quote": c.quote,
                         "label": c.label, "offsets": offsets, "source_field": field,
                         "block_offsets": block_offsets,
                         "pages": list(c.pages or []), "statut": c.statut,
                         "corpus": c.corpus, "chip": _chip(c.article, c.corpus, c.label)})
            key = str(c.article or c.chunk_id)
            sources.setdefault(key, {"article": c.article, "chunk_id": c.chunk_id,
                                     "label": c.label, "corpus": c.corpus,
                                     "statut": c.statut, "pages": list(c.pages or []),
                                     "chip": _chip(c.article, c.corpus, c.label),
                                     "quotes": []})
            sources[key]["quotes"].append(c.quote)
        segments.append({"text": seg.text, "citations": cits})

    result = out.retrieval
    return {
        "id": message_id,
        "conversation_id": conversation_id,
        "question": out.question,
        "query_used": out.query_used,
        "status": out.status,
        "refused": out.refused,
        "refusal_reason": out.refusal_reason,
        "segments": segments,
        "limits": out.limits,
        "sources": list(sources.values()),
        "repealed": sorted({s["chip"] for s in sources.values()
                            if (s.get("statut") or "") not in ("", "en vigueur")}),
        "retrieval": {
            "status": getattr(result, "status", ""),
            "found": bool(getattr(result, "found", True)),
            "message": getattr(result, "message", ""),
            "articles": list(getattr(result, "article_ids", []) or []),
            "rewritten": out.query_used != out.question,
        },
        "verification": {"proposed": out.verification.get("citations", 0),
                         "verified": out.verification.get("verified", 0),
                         "rejected": out.verification.get("rejected", 0),
                         "first_try_verified": out.first_verification.get("verified", 0),
                         "repairs": out.repairs, "json_retries": out.json_retries},
        "seconds": round(out.seconds, 2),
    }


def _chip(article: str | None, corpus: str = "", label: str = "") -> str:
    """The short text of a citation chip: "Art. 6 bis", "Tableau ...", "Annexe 18"."""
    if article:
        return f"Art. {str(article).replace('-', ' ')}"
    if corpus == "table":
        return label or "Tableau"
    if corpus == "annexe":
        return label or "Annexe"
    return label or "Source"
