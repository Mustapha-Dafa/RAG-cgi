"""Pluggable vector store. Default backend: exact numpy (brute force).

The CGI 2026 has 585 chunks with the `article` strategy and 1505 with `parent_child`.
At that size a dense matrix multiplication is exact, instant and perfectly reproducible,
so the default store is a normalised float32 matrix plus a payload list (see NOTES.md
for why Qdrant is not used on this machine). The interface below is all retrieval uses,
so another backend only has to provide ``add`` / ``search`` / ``save`` / ``load``.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np

# Payload fields kept for filtering and for the answer's citations.
PAYLOAD_FIELDS = ("chunk_id", "parent_id", "corpus", "chunk_type", "article", "hierarchie",
                  "impot", "statut", "pages", "paragraph_label", "paragraph_labels",
                  "intitule", "n_tokens", "chunk_index", "n_chunks_in_parent")

# Filterable payload fields -> is the payload value a list?
FILTERABLE = {"corpus": False, "impot": True, "article": False, "parent_id": False,
              "chunk_type": False, "statut": False}


@dataclass
class Hit:
    chunk_id: str
    score: float
    payload: dict[str, Any]
    rank: int = 0
    source: str = "dense"

    def __repr__(self) -> str:                                   # compact trace output
        return f"Hit({self.chunk_id}, {self.score:.4f}, {self.source})"


def payload_of(chunk: dict) -> dict[str, Any]:
    """Chunk record -> payload stored next to the vector."""
    p = {k: chunk.get(k) for k in PAYLOAD_FIELDS if k != "pages"}
    p["pages"] = [chunk.get("page_imprimee_debut"), chunk.get("page_imprimee_fin")]
    p["pages_pdf"] = [chunk.get("page_debut"), chunk.get("page_fin")]
    return p


def matches(payload: dict, filters: dict[str, Sequence[str] | None] | None) -> bool:
    """Payload filter: ``{"corpus": ["cgi"], "impot": ["TVA"]}`` (AND between fields)."""
    if not filters:
        return True
    for field, wanted in filters.items():
        if not wanted:
            continue
        wanted = [wanted] if isinstance(wanted, str) else list(wanted)
        value = payload.get(field)
        if FILTERABLE.get(field, False) or isinstance(value, list):
            if not set(value or []) & set(wanted):
                return False
        elif value not in wanted:
            return False
    return True


class VectorStore:
    """Interface."""

    name = "abstract"

    def add(self, ids: Sequence[str], vectors: np.ndarray, payloads: Sequence[dict]) -> None:
        raise NotImplementedError

    def search(self, query: np.ndarray, top_n: int,
               filters: dict | None = None) -> list[Hit]:
        raise NotImplementedError

    def save(self, path: Path) -> None:
        raise NotImplementedError

    @classmethod
    def load(cls, path: Path) -> "VectorStore":
        raise NotImplementedError


class NumpyVectorStore(VectorStore):
    """Exact cosine search over L2-normalised vectors."""

    name = "numpy-exact"

    def __init__(self, dim: int, model: str = "", ids: list[str] | None = None,
                 vectors: np.ndarray | None = None, payloads: list[dict] | None = None):
        self.dim, self.model = dim, model
        self.ids: list[str] = ids or []
        self.vectors: np.ndarray = (vectors if vectors is not None
                                    else np.zeros((0, dim), dtype=np.float32))
        self.payloads: list[dict] = payloads or []
        self._pos = {cid: i for i, cid in enumerate(self.ids)}

    # ---- writing ---------------------------------------------------------------------
    def add(self, ids: Sequence[str], vectors: np.ndarray, payloads: Sequence[dict]) -> None:
        if len(ids) != len(vectors) or len(ids) != len(payloads):
            raise ValueError("ids / vectors / payloads must have the same length")
        keep = [i for i, cid in enumerate(ids) if cid not in self._pos]
        if len(keep) != len(ids):
            dup = [ids[i] for i in range(len(ids)) if i not in set(keep)]
            raise ValueError(f"duplicate chunk ids: {dup[:5]}")
        self.vectors = np.vstack([self.vectors, np.asarray(vectors, dtype=np.float32)])
        for cid, pl in zip(ids, payloads):
            self._pos[cid] = len(self.ids)
            self.ids.append(cid)
            self.payloads.append(pl)

    def remove(self, ids: Iterable[str]) -> int:
        drop = {self._pos[i] for i in ids if i in self._pos}
        if not drop:
            return 0
        keep = [i for i in range(len(self.ids)) if i not in drop]
        self.ids = [self.ids[i] for i in keep]
        self.payloads = [self.payloads[i] for i in keep]
        self.vectors = self.vectors[keep] if keep else np.zeros((0, self.dim), dtype=np.float32)
        self._pos = {cid: i for i, cid in enumerate(self.ids)}
        return len(drop)

    def get(self, chunk_id: str) -> dict | None:
        i = self._pos.get(chunk_id)
        return self.payloads[i] if i is not None else None

    def vector_of(self, chunk_id: str) -> np.ndarray | None:
        i = self._pos.get(chunk_id)
        return self.vectors[i] if i is not None else None

    def __len__(self) -> int:
        return len(self.ids)

    # ---- reading ---------------------------------------------------------------------
    def search(self, query: np.ndarray, top_n: int, filters: dict | None = None) -> list[Hit]:
        if not len(self.ids):
            return []
        q = np.asarray(query, dtype=np.float32).reshape(-1)
        scores = self.vectors @ q
        allowed = (np.fromiter((matches(p, filters) for p in self.payloads), bool, len(self.payloads))
                   if filters else None)
        if allowed is not None:
            scores = np.where(allowed, scores, -np.inf)
            n_ok = int(allowed.sum())
        else:
            n_ok = len(self.ids)
        k = min(top_n, n_ok)
        if k <= 0:
            return []
        idx = np.argpartition(-scores, k - 1)[:k]
        idx = idx[np.argsort(-scores[idx], kind="stable")]
        return [Hit(self.ids[i], float(scores[i]), self.payloads[i], rank=r + 1, source="dense")
                for r, i in enumerate(idx)]

    # ---- persistence -----------------------------------------------------------------
    def save(self, path: Path) -> None:
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)
        np.save(path / "vectors.npy", self.vectors)
        with open(path / "payloads.jsonl", "w", encoding="utf-8") as fh:
            for cid, pl in zip(self.ids, self.payloads):
                fh.write(json.dumps({"chunk_id": cid, **pl}, ensure_ascii=False) + "\n")
        (path / "meta.json").write_text(json.dumps(
            {"backend": self.name, "model": self.model, "dim": self.dim,
             "n_vectors": len(self.ids)}, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "NumpyVectorStore":
        path = Path(path)
        meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
        vectors = np.load(path / "vectors.npy")
        ids, payloads = [], []
        with open(path / "payloads.jsonl", encoding="utf-8") as fh:
            for line in fh:
                rec = json.loads(line)
                ids.append(rec.pop("chunk_id"))
                payloads.append(rec)
        return cls(meta["dim"], meta.get("model", ""), ids, vectors, payloads)


def make_store(dim: int, model: str = "", backend: str = "numpy") -> VectorStore:
    if backend == "numpy":
        return NumpyVectorStore(dim, model)
    raise ValueError(f"unknown vector store backend: {backend!r}")
