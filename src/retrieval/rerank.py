"""Pluggable cross-encoder reranker: ``rerank(query, docs) -> scores``.

Backends
--------
``onnx``     ``BAAI/bge-reranker-v2-m3`` exported to ONNX (int8 by default: 570 MB
             instead of 2.3 GB, see NOTES.md), run on CPU. Score = the single logit of
             the (query, document) pair, higher is better.
``lexical``  no model: a deterministic token-overlap score (IDF-free Jaccard on the
             BM25 tokens). Used when the model is absent, and by the unit tests.
``none``     disabled (``RerankConfig.enabled = False`` also skips the stage).
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .config import RerankConfig


@dataclass
class RerankStats:
    n_pairs: int = 0
    n_truncated: int = 0
    seconds: float = 0.0


class Reranker:
    name = "none"
    stats: RerankStats

    def scores(self, query: str, docs: list[str]) -> list[float]:  # pragma: no cover
        raise NotImplementedError


class NoopReranker(Reranker):
    name = "none"

    def __init__(self) -> None:
        self.stats = RerankStats()

    def scores(self, query: str, docs: list[str]) -> list[float]:
        return [0.0] * len(docs)


class LexicalReranker(Reranker):
    """Token overlap between query and document (no model, fully deterministic)."""

    name = "lexical-overlap"

    def __init__(self) -> None:
        self.stats = RerankStats()

    def scores(self, query: str, docs: list[str]) -> list[float]:
        from .textnorm import tokenize

        t0 = time.perf_counter()
        q = set(tokenize(query))
        out = []
        for doc in docs:
            d = set(tokenize(doc))
            out.append(len(q & d) / len(q | d) if q and d else 0.0)
        self.stats.n_pairs += len(docs)
        self.stats.seconds += time.perf_counter() - t0
        return out


class OnnxCrossEncoder(Reranker):
    """Sequence-classification cross-encoder (bge-reranker family) via onnxruntime."""

    def __init__(self, cfg: RerankConfig, root: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.cfg = cfg
        model_dir = cfg.model_dir if Path(cfg.model_dir).is_absolute() else root / cfg.model_dir
        onnx_path, tok_path = model_dir / cfg.onnx_file, model_dir / cfg.tokenizer_file
        for p in (onnx_path, tok_path):
            if not p.exists():
                raise FileNotFoundError(
                    f"{p} is missing - run `python scripts/fetch_models.py` once "
                    f"(or set retrieval.rerank.backend = 'lexical')")
        opts = ort.SessionOptions()
        if cfg.intra_op_threads:
            opts.intra_op_num_threads = cfg.intra_op_threads
        self.sess = ort.InferenceSession(str(onnx_path), opts, providers=["CPUExecutionProvider"])
        self.input_names = [i.name for i in self.sess.get_inputs()]
        self.tok = Tokenizer.from_file(str(tok_path))
        self.tok.enable_truncation(max_length=cfg.max_seq_length)
        self.name = f"{cfg.model_name} [{Path(cfg.onnx_file).name}, max_seq={cfg.max_seq_length}]"
        self.stats = RerankStats()

    def scores(self, query: str, docs: list[str]) -> list[float]:
        if not docs:
            return []
        t0 = time.perf_counter()
        out: list[float] = []
        bs = max(1, self.cfg.batch_size)
        for start in range(0, len(docs), bs):
            batch = docs[start:start + bs]
            encs = self.tok.encode_batch([(query, d) for d in batch])
            width = max(len(e.ids) for e in encs)
            ids = np.zeros((len(encs), width), dtype=np.int64)
            mask = np.zeros((len(encs), width), dtype=np.int64)
            for i, e in enumerate(encs):
                n = len(e.ids)
                ids[i, :n], mask[i, :n] = e.ids, 1
                if n >= self.cfg.max_seq_length:
                    self.stats.n_truncated += 1
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.input_names:
                feed["token_type_ids"] = np.zeros_like(ids)
            feed = {k: v for k, v in feed.items() if k in self.input_names}
            logits = np.asarray(self.sess.run(None, feed)[0], dtype=np.float32).reshape(len(batch), -1)
            out.extend(float(x) for x in (logits[:, 0] if logits.shape[1] == 1 else logits[:, -1]))
        self.stats.n_pairs += len(docs)
        self.stats.seconds += time.perf_counter() - t0
        return out


class MemoReranker(Reranker):
    """In-memory memo around any reranker: one score per (query, document) pair.

    The ablation grid of step 7a runs the same (query, chunk) pairs several times
    (expansion on/off never changes the candidate list), and a cross-encoder pass costs
    ~0.9 s per pair on CPU. Scores are deterministic, so memoising them changes nothing
    but the runtime.
    """

    def __init__(self, inner: Reranker):
        self.inner = inner
        self.name = f"{inner.name} [memo]"
        self.stats = inner.stats
        self._memo: dict[tuple[str, str], float] = {}
        self.hits = 0

    def scores(self, query: str, docs: list[str]) -> list[float]:
        keys = [(query, hashlib.sha256(d.encode()).hexdigest()[:24]) for d in docs]
        missing = [i for i, k in enumerate(keys) if k not in self._memo]
        if missing:
            fresh = self.inner.scores(query, [docs[i] for i in missing])
            for i, score in zip(missing, fresh):
                self._memo[keys[i]] = score
        self.hits += len(docs) - len(missing)
        return [self._memo[k] for k in keys]


def make_reranker(cfg: RerankConfig, root: Path, *, strict: bool = False) -> Reranker:
    """Build the reranker; falls back to ``lexical`` if the ONNX model is missing.

    The fallback is reported (``name``) and logged in the retrieval trace: nothing
    silently degrades.
    """
    if not cfg.enabled or cfg.backend == "none":
        return NoopReranker()
    if cfg.backend == "lexical":
        return LexicalReranker()
    if cfg.backend != "onnx":
        raise ValueError(f"unknown reranker backend: {cfg.backend!r}")
    try:
        return OnnxCrossEncoder(cfg, root)
    except (FileNotFoundError, ImportError):
        if strict:
            raise
        fb = LexicalReranker()
        fb.name = "lexical-overlap (FALLBACK: ONNX reranker not available)"
        return fb
