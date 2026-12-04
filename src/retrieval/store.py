"""Access to the step-2 output: chunks, parents, and direct access by article id.

``parents.jsonl`` holds every article of the code, **including the 14 repealed ones**
(which have no chunk at all). Direct access therefore reads the parent store, never the
index: that is what makes "what does article 42 say?" answerable with "repealed by ..."
instead of a nearest neighbour.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from ..ingestion.textutils import article_sort_key


def read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def chunk_hash(chunk: dict) -> str:
    """Identity of a chunk's *content* (what the indexes depend on)."""
    payload = json.dumps(
        {k: chunk.get(k) for k in ("texte_contextuel", "texte", "corpus", "chunk_type", "article",
                                   "parent_id", "impot", "statut", "hierarchie", "paragraph_label",
                                   "paragraph_labels", "intitule", "page_debut", "page_fin")},
        ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


@dataclass
class Corpus:
    """One chunking strategy, in memory."""

    strategy: str
    chunks: list[dict] = field(default_factory=list)
    parents: dict[str, dict] = field(default_factory=dict)

    by_chunk_id: dict[str, dict] = field(default_factory=dict, repr=False)
    chunks_by_parent: dict[str, list[dict]] = field(default_factory=dict, repr=False)
    ordered_article_ids: list[str] = field(default_factory=list, repr=False)

    # ---- loading ---------------------------------------------------------------------
    @classmethod
    def load(cls, chunks_path: Path, parents_path: Path, strategy: str = "") -> "Corpus":
        chunks = read_jsonl(Path(chunks_path))
        parents = {p["parent_id"]: p for p in read_jsonl(Path(parents_path))}
        c = cls(strategy=strategy, chunks=chunks, parents=parents)
        c.by_chunk_id = {ch["chunk_id"]: ch for ch in chunks}
        for ch in chunks:
            c.chunks_by_parent.setdefault(ch["parent_id"], []).append(ch)
        c.ordered_article_ids = sorted(
            (pid for pid, p in parents.items() if p.get("corpus") == "cgi"), key=article_sort_key)
        return c

    # ---- direct access ---------------------------------------------------------------
    def article(self, article_id: str) -> dict | None:
        p = self.parents.get(article_id)
        return p if p and p.get("corpus") == "cgi" else None

    def has_article(self, article_id: str) -> bool:
        return self.article(article_id) is not None

    def parent(self, parent_id: str) -> dict | None:
        return self.parents.get(parent_id)

    def chunks_of(self, parent_id: str) -> list[dict]:
        return self.chunks_by_parent.get(parent_id, [])

    def paragraph(self, article_id: str, label: str) -> dict | None:
        """One ``paragraphes`` entry of an article, by label or by label path prefix."""
        art = self.article(article_id)
        if not art:
            return None
        want = (label or "").upper().replace(" ", "")
        for para in art.get("paragraphes") or []:
            lab = (para.get("label") or "").upper().replace(" ", "")
            chemin = (para.get("chemin") or "").upper().replace(" ", "")
            if want and (lab == want or chemin == want or chemin.startswith(want + "-")):
                return para
        return None

    def paragraphs_under(self, article_id: str, label: str) -> list[dict]:
        art = self.article(article_id)
        if not art or not label:
            return []
        want = label.upper().replace(" ", "")
        out = []
        for para in art.get("paragraphes") or []:
            chemin = (para.get("chemin") or para.get("label") or "").upper().replace(" ", "")
            if chemin == want or chemin.startswith(want + "-"):
                out.append(para)
        return out

    # ---- misc ------------------------------------------------------------------------
    @property
    def hashes(self) -> dict[str, str]:
        return {ch["chunk_id"]: chunk_hash(ch) for ch in self.chunks}

    def tables(self) -> list[dict]:
        return [p for p in self.parents.values() if p.get("corpus") == "table"]
