"""Pluggable embedder: ``encode(texts) -> (n, dim) float32``.

Backends
--------
``onnx``  the real model (default ``BAAI/bge-m3``), run with onnxruntime on CPU from
          the local files fetched by ``scripts/fetch_models.py``. No torch, no network.
``hash``  a deterministic hashing embedder: no model, no download. Used by the unit
          tests and as an explicit offline fallback; it is NOT a semantic model and the
          report always says which backend produced an index.

Determinism: same texts, same order, same ``batch_size`` -> same vectors (fp32 CPU).
Every vector is L2-normalised, so cosine similarity is a plain dot product.

Embeddings are cached by content hash (:class:`CachedEmbedder`), which makes a rebuild
of an unchanged corpus instant.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .config import EmbeddingConfig


@dataclass
class EncodeStats:
    n_texts: int = 0
    n_encoded: int = 0            # not served from the cache
    n_truncated: int = 0
    max_tokens_seen: int = 0
    seconds: float = 0.0
    cache_hits: int = 0


class Embedder:
    """Interface. ``name``/``dim`` are reported; ``encode`` returns normalised rows."""

    name: str = "abstract"
    dim: int = 0
    stats: EncodeStats

    def encode(self, texts: list[str], *, kind: str = "passage") -> np.ndarray:  # pragma: no cover
        raise NotImplementedError

    def encode_one(self, text: str, *, kind: str = "query") -> np.ndarray:
        return self.encode([text], kind=kind)[0]


# ======================================================================================
def _l2(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    return mat / np.maximum(norms, 1e-12)


class HashEmbedder(Embedder):
    """Deterministic bag-of-tokens hashing embedder (no model). Lexical, not semantic."""

    def __init__(self, cfg: EmbeddingConfig, dim: int = 256):
        self.cfg, self.dim = cfg, dim
        self.name = f"hash-{dim}"
        self.stats = EncodeStats()

    def encode(self, texts: list[str], *, kind: str = "passage") -> np.ndarray:
        from .textnorm import tokenize

        t0 = time.perf_counter()
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, text in enumerate(texts):
            for tok in tokenize(text):
                h = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=8).digest(), "big")
                out[i, h % self.dim] += 1.0
        self.stats.n_texts += len(texts)
        self.stats.n_encoded += len(texts)
        self.stats.seconds += time.perf_counter() - t0
        return _l2(out)


class OnnxEmbedder(Embedder):
    """bge-m3 (or any encoder exported to ONNX) with CLS or mean pooling."""

    def __init__(self, cfg: EmbeddingConfig, root: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.cfg = cfg
        model_dir = cfg.model_dir if Path(cfg.model_dir).is_absolute() else root / cfg.model_dir
        onnx_path = model_dir / cfg.onnx_file
        tok_path = model_dir / cfg.tokenizer_file
        for p in (onnx_path, tok_path):
            if not p.exists():
                raise FileNotFoundError(
                    f"{p} is missing - run `python scripts/fetch_models.py` once "
                    f"(or set index.embedding.backend = 'hash')")
        opts = ort.SessionOptions()
        if cfg.intra_op_threads:
            opts.intra_op_num_threads = cfg.intra_op_threads
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.sess = ort.InferenceSession(str(onnx_path), opts, providers=["CPUExecutionProvider"])
        self.input_names = [i.name for i in self.sess.get_inputs()]
        self.output_name = self._pick_output()
        self.tok = Tokenizer.from_file(str(tok_path))
        self.tok.enable_truncation(max_length=cfg.max_seq_length)
        self.name = f"{cfg.model_name} [{Path(cfg.onnx_file).name}, max_seq={cfg.max_seq_length}]"
        self.dim = cfg.dim
        self.stats = EncodeStats()

    def _pick_output(self) -> str:
        names = [o.name for o in self.sess.get_outputs()]
        for pref in ("dense_vecs", "sentence_embedding", "last_hidden_state"):
            if pref in names:
                return pref
        return names[0]

    def encode(self, texts: list[str], *, kind: str = "passage") -> np.ndarray:
        prefix = self.cfg.query_prefix if kind == "query" else self.cfg.passage_prefix
        t0 = time.perf_counter()
        vecs: list[np.ndarray] = []
        bs = max(1, self.cfg.batch_size)
        for start in range(0, len(texts), bs):
            batch = [prefix + t for t in texts[start:start + bs]]
            encs = self.tok.encode_batch(batch)
            width = max(len(e.ids) for e in encs)
            ids = np.zeros((len(encs), width), dtype=np.int64)
            mask = np.zeros((len(encs), width), dtype=np.int64)
            for i, e in enumerate(encs):
                n = len(e.ids)
                ids[i, :n] = e.ids
                mask[i, :n] = 1
                self.stats.max_tokens_seen = max(self.stats.max_tokens_seen, n)
                if n >= self.cfg.max_seq_length:
                    self.stats.n_truncated += 1
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.input_names:
                feed["token_type_ids"] = np.zeros_like(ids)
            feed = {k: v for k, v in feed.items() if k in self.input_names}
            out = self.sess.run([self.output_name], feed)[0]
            vecs.append(self._pool(np.asarray(out, dtype=np.float32), mask))
        self.stats.n_texts += len(texts)
        self.stats.n_encoded += len(texts)
        self.stats.seconds += time.perf_counter() - t0
        if not vecs:
            return np.zeros((0, self.dim), dtype=np.float32)
        mat = np.vstack(vecs)
        return _l2(mat) if self.cfg.normalize else mat

    def _pool(self, out: np.ndarray, mask: np.ndarray) -> np.ndarray:
        if out.ndim == 2:                                     # already pooled
            return out
        if self.cfg.pooling == "mean":
            m = mask[..., None].astype(np.float32)
            return (out * m).sum(axis=1) / np.maximum(m.sum(axis=1), 1e-9)
        return out[:, 0, :]                                   # CLS (bge-m3 dense vector)


# ======================================================================================
@dataclass
class CachedEmbedder(Embedder):
    """Content-hash cache around any embedder (append-only, two files on disk)."""

    inner: Embedder
    cache_dir: Path
    key_extra: str = ""
    _hashes: dict[str, int] = field(default_factory=dict)
    _vectors: list[np.ndarray] = field(default_factory=list)
    _dirty: bool = False

    def __post_init__(self) -> None:
        self.name, self.dim, self.stats = self.inner.name, self.inner.dim, self.inner.stats
        self.cache_dir = Path(self.cache_dir)
        self._load()

    # ---- disk ------------------------------------------------------------------------
    @property
    def _hash_file(self) -> Path:
        return self.cache_dir / "hashes.json"

    @property
    def _vec_file(self) -> Path:
        return self.cache_dir / "vectors.npy"

    def _load(self) -> None:
        if self._hash_file.exists() and self._vec_file.exists():
            meta = json.loads(self._hash_file.read_text(encoding="utf-8"))
            if meta.get("model") == self.name and meta.get("key_extra") == self.key_extra:
                mat = np.load(self._vec_file)
                self._hashes = meta["hashes"]
                self._vectors = [row for row in mat]

    def flush(self) -> None:
        if not self._dirty:
            return
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        np.save(self._vec_file, np.vstack(self._vectors) if self._vectors
                else np.zeros((0, self.dim), dtype=np.float32))
        self._hash_file.write_text(json.dumps(
            {"model": self.name, "key_extra": self.key_extra, "hashes": self._hashes},
            ensure_ascii=False), encoding="utf-8")
        self._dirty = False

    # ---- api -------------------------------------------------------------------------
    def key(self, text: str, kind: str) -> str:
        h = hashlib.sha256(f"{self.name}\x00{self.key_extra}\x00{kind}\x00{text}".encode())
        return h.hexdigest()[:32]

    def encode(self, texts: list[str], *, kind: str = "passage") -> np.ndarray:
        keys = [self.key(t, kind) for t in texts]
        missing = [i for i, k in enumerate(keys) if k not in self._hashes]
        if missing:
            fresh = self.inner.encode([texts[i] for i in missing], kind=kind)
            for i, vec in zip(missing, fresh):
                k = keys[i]
                if k not in self._hashes:
                    self._hashes[k] = len(self._vectors)
                    self._vectors.append(np.asarray(vec, dtype=np.float32))
            self._dirty = True
        self.stats.cache_hits += len(texts) - len(missing)
        self.stats.n_texts += len(texts)
        return np.vstack([self._vectors[self._hashes[k]] for k in keys]) if texts \
            else np.zeros((0, self.dim), dtype=np.float32)


# ======================================================================================
def make_embedder(cfg: EmbeddingConfig, root: Path, *, cached: bool = True) -> Embedder:
    """Build the embedder described by the config (falls back to nothing: it raises)."""
    base: Embedder
    if cfg.backend == "onnx":
        base = OnnxEmbedder(cfg, root)
    elif cfg.backend == "hash":
        base = HashEmbedder(cfg)
    else:
        raise ValueError(f"unknown embedding backend: {cfg.backend!r}")
    if not cached:
        return base
    cache_dir = Path(cfg.cache_dir)
    cache_dir = cache_dir if cache_dir.is_absolute() else root / cache_dir
    # one cache per model *file*: the fp32 and int8 exports of bge-m3 share `model_name`
    # but not their vectors, and they must not overwrite each other.
    variant = Path(cfg.onnx_file).stem if cfg.backend == "onnx" else cfg.backend
    return CachedEmbedder(base, cache_dir / f"{cfg.model_name.split('/')[-1]}-{variant}",
                          key_extra=f"{cfg.pooling}|{cfg.max_seq_length}|{cfg.normalize}")
