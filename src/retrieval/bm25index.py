"""BM25 index (``bm25s``) with the French legal preprocessing of :mod:`.textnorm`.

Documents are tokenised by us, not by bm25s, so a query and a document go through
exactly the same pipeline (article references, abbreviations, stemming).
Payload filtering and top-n selection are done here, on the full score vector, which is
cheap at this corpus size and keeps the behaviour identical to the dense side.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

import numpy as np

from .config import BM25Config
from .textnorm import chunk_extra_tokens, chunk_text_for_bm25, tokenize
from .vectorstore import Hit, matches


class BM25Index:
    name = "bm25s"

    def __init__(self, cfg: BM25Config):
        self.cfg = cfg
        self.ids: list[str] = []
        self.payloads: list[dict] = []
        self.doc_tokens: list[list[str]] = []
        self._bm25 = None
        self._pos: dict[str, int] = {}

    # ---- building --------------------------------------------------------------------
    def tokenize_chunk(self, chunk: dict) -> list[str]:
        return tokenize(
            chunk_text_for_bm25(chunk, index_header=self.cfg.index_header),
            stemming=self.cfg.stemmer == "snowball",
            stopwords=self.cfg.remove_stopwords,
            abbreviations=self.cfg.expand_abbreviations,
            extra=chunk_extra_tokens(chunk),
        )

    def tokenize_query(self, query: str, extra: list[str] | None = None) -> list[str]:
        return tokenize(query, stemming=self.cfg.stemmer == "snowball",
                        stopwords=self.cfg.remove_stopwords,
                        abbreviations=self.cfg.expand_abbreviations, extra=extra)

    def add(self, ids: Sequence[str], token_lists: Sequence[list[str]],
            payloads: Sequence[dict]) -> None:
        for cid, toks, pl in zip(ids, token_lists, payloads):
            if cid in self._pos:
                raise ValueError(f"duplicate chunk id: {cid}")
            self._pos[cid] = len(self.ids)
            self.ids.append(cid)
            self.doc_tokens.append(toks)
            self.payloads.append(pl)
        self._bm25 = None

    def remove(self, ids) -> int:
        drop = {self._pos[i] for i in ids if i in self._pos}
        if not drop:
            return 0
        keep = [i for i in range(len(self.ids)) if i not in drop]
        self.ids = [self.ids[i] for i in keep]
        self.doc_tokens = [self.doc_tokens[i] for i in keep]
        self.payloads = [self.payloads[i] for i in keep]
        self._pos = {cid: i for i, cid in enumerate(self.ids)}
        self._bm25 = None
        return len(drop)

    def build(self) -> None:
        """(Re)compute the bm25s structures from the current token lists."""
        import bm25s

        self._bm25 = bm25s.BM25(method=self.cfg.method, k1=self.cfg.k1, b=self.cfg.b)
        self._bm25.index(self.doc_tokens or [[""]], show_progress=False)

    @property
    def n_tokens(self) -> int:
        return sum(len(t) for t in self.doc_tokens)

    @property
    def vocabulary_size(self) -> int:
        return len({t for toks in self.doc_tokens for t in toks})

    def __len__(self) -> int:
        return len(self.ids)

    # ---- searching -------------------------------------------------------------------
    def search(self, query: str | list[str], top_n: int, filters: dict | None = None,
               extra: list[str] | None = None) -> list[Hit]:
        if not self.ids:
            return []
        if self._bm25 is None:
            self.build()
        tokens = query if isinstance(query, list) else self.tokenize_query(query, extra)
        if not tokens:
            return []
        scores = np.asarray(self._bm25.get_scores(tokens), dtype=np.float32)
        if filters:
            allowed = np.fromiter((matches(p, filters) for p in self.payloads), bool, len(self.payloads))
            scores = np.where(allowed, scores, -np.inf)
        k = min(top_n, int(np.isfinite(scores).sum()))
        if k <= 0:
            return []
        idx = np.argpartition(-scores, k - 1)[:k]
        idx = idx[np.argsort(-scores[idx], kind="stable")]
        return [Hit(self.ids[i], float(scores[i]), self.payloads[i], rank=r + 1, source="bm25")
                for r, i in enumerate(idx) if np.isfinite(scores[i]) and scores[i] > 0]

    # ---- persistence -----------------------------------------------------------------
    def save(self, path: Path) -> None:
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)
        if self._bm25 is None:
            self.build()
        self._bm25.save(str(path), show_progress=False)
        with open(path / "docs.jsonl", "w", encoding="utf-8") as fh:
            for cid, toks, pl in zip(self.ids, self.doc_tokens, self.payloads):
                fh.write(json.dumps({"chunk_id": cid, "tokens": toks, "payload": pl},
                                    ensure_ascii=False) + "\n")
        (path / "bm25_meta.json").write_text(json.dumps(
            {"backend": self.name, "config": {"method": self.cfg.method, "k1": self.cfg.k1,
                                              "b": self.cfg.b, "stemmer": self.cfg.stemmer,
                                              "remove_stopwords": self.cfg.remove_stopwords,
                                              "expand_abbreviations": self.cfg.expand_abbreviations,
                                              "index_header": self.cfg.index_header,
                                              "preprocessing_version": self.cfg.preprocessing_version},
             "n_docs": len(self.ids), "n_tokens": self.n_tokens,
             "vocabulary": self.vocabulary_size}, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path, cfg: BM25Config | None = None) -> "BM25Index":
        import bm25s

        path = Path(path)
        meta = json.loads((path / "bm25_meta.json").read_text(encoding="utf-8"))
        cfg = cfg or BM25Config(**meta["config"])
        idx = cls(cfg)
        with open(path / "docs.jsonl", encoding="utf-8") as fh:
            for line in fh:
                rec = json.loads(line)
                idx._pos[rec["chunk_id"]] = len(idx.ids)
                idx.ids.append(rec["chunk_id"])
                idx.doc_tokens.append(rec["tokens"])
                idx.payloads.append(rec["payload"])
        idx._bm25 = bm25s.BM25.load(str(path), load_corpus=False, show_progress=False, verbosity=0)
        return idx
