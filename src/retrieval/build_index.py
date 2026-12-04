"""Step 3 - build the dense + BM25 indexes, one pair per chunking strategy.

Run (paths and models come from :mod:`src.retrieval.config`; the variables just below
are what VS Code's "Run" uses):

    python src/retrieval/build_index.py                      # everything, from scratch
    python src/retrieval/build_index.py --incremental        # only what changed
    python src/retrieval/build_index.py --strategy article --backend hash
    python src/retrieval/build_index.py --config config/retrieval.yaml

Output, per strategy, under ``data/index/<strategy>/``::

    dense/vectors.npy        float32 (n, 1024), L2-normalised
    dense/payloads.jsonl     one payload per vector, same order
    dense/meta.json
    bm25/...                 bm25s index + docs.jsonl (tokens + payload)
    manifest.json            config fingerprint, per-chunk content hashes, counts, timings

and a human-readable report in ``data/index/index_report.txt``.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path

# ---- variables for a plain "Run" in the editor ---------------------------------------
CONFIG_FILE: str | None = None          # e.g. "config/retrieval.yaml"
STRATEGIES: tuple[str, ...] | None = None   # None -> config (article, parent_child)
INCREMENTAL = False
EMBEDDING_BACKEND: str | None = None    # "onnx" (default) or "hash" (no model needed)

if __package__ in (None, ""):           # allow `python src/retrieval/build_index.py`
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "src.retrieval"

from .bm25index import BM25Index                                           # noqa: E402
from .config import RetrievalSettings                                      # noqa: E402
from .embeddings import make_embedder                                      # noqa: E402
from .store import Corpus, chunk_hash                                      # noqa: E402
from .vectorstore import NumpyVectorStore, payload_of                      # noqa: E402

REPORT_NAME = "index_report.txt"


# ======================================================================================
def fingerprint(settings: RetrievalSettings) -> dict:
    """What an index depends on. A change here forces a full rebuild."""
    idx = settings.index
    return {"embed_field": idx.embed_field,
            "embedding": {k: v for k, v in settings.to_dict()["index"]["embedding"].items()
                          if k not in ("cache_dir", "batch_size", "intra_op_threads")},
            "bm25": settings.to_dict()["index"]["bm25"]}


def dir_size(path: Path) -> int:
    return sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file())


def human(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{n / 1e3:.0f} kB"


# ======================================================================================
def build_strategy(settings: RetrievalSettings, strategy: str, *, incremental: bool,
                   log=print) -> dict:
    """Build (or update) both indexes of one strategy. Returns the manifest."""
    t_start = time.perf_counter()
    out_dir = settings.index_dir(strategy)
    corpus = Corpus.load(settings.chunks_path(strategy), settings.parents_path(strategy), strategy)
    log(f"[{strategy}] {len(corpus.chunks)} chunks, {len(corpus.parents)} parents")

    fp = fingerprint(settings)
    manifest_path = out_dir / "manifest.json"
    old: dict = {}
    if incremental and manifest_path.exists():
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("fingerprint") != fp:
            log(f"[{strategy}] index config changed -> full rebuild")
            old = {}

    # ---- which chunks need work ------------------------------------------------------
    field = settings.index.embed_field
    skipped: list[dict] = []
    wanted: dict[str, dict] = {}
    for ch in corpus.chunks:
        text = (ch.get(field) or "").strip()
        if not text:
            skipped.append({"chunk_id": ch["chunk_id"], "reason": f"empty {field}"})
            continue
        if ch["chunk_id"] in wanted:
            skipped.append({"chunk_id": ch["chunk_id"], "reason": "duplicate chunk_id"})
            continue
        wanted[ch["chunk_id"]] = ch
    hashes = {cid: chunk_hash(ch) for cid, ch in wanted.items()}
    old_hashes: dict[str, str] = old.get("chunk_hashes", {}) if old else {}
    added = [cid for cid in hashes if cid not in old_hashes]
    changed = [cid for cid in hashes if cid in old_hashes and old_hashes[cid] != hashes[cid]]
    removed = [cid for cid in old_hashes if cid not in hashes]
    reused = len(hashes) - len(added) - len(changed)

    # ---- dense -----------------------------------------------------------------------
    embedder = make_embedder(settings.index.embedding, settings.root)
    t0 = time.perf_counter()
    dense_dir, bm25_dir = out_dir / "dense", out_dir / "bm25"
    store = None
    if old and (dense_dir / "meta.json").exists():
        try:
            store = NumpyVectorStore.load(dense_dir)
        except Exception as exc:                                 # noqa: BLE001
            log(f"[{strategy}] could not reuse the dense index ({exc}) -> full rebuild")
            store, old = None, {}
    if store is None:
        store = NumpyVectorStore(embedder.dim, embedder.name)
        todo = list(hashes)
    else:
        store.remove(removed + changed)
        todo = added + changed
    if todo:
        texts = [wanted[cid][field] for cid in todo]
        log(f"[{strategy}] encoding {len(todo)} chunks with {embedder.name}")
        vectors = embedder.encode(texts, kind="passage")
        store.add(todo, vectors, [payload_of(wanted[cid]) for cid in todo])
    if hasattr(embedder, "flush"):
        embedder.flush()
    # keep the on-disk order stable (sorted by chunk_id) for reproducible files
    order = sorted(range(len(store.ids)), key=lambda i: store.ids[i])
    store = NumpyVectorStore(store.dim, store.model, [store.ids[i] for i in order],
                             store.vectors[order] if len(store.ids) else store.vectors,
                             [store.payloads[i] for i in order])
    dense_seconds = time.perf_counter() - t0

    # ---- bm25 ------------------------------------------------------------------------
    t0 = time.perf_counter()
    bm25 = BM25Index(settings.index.bm25)
    reused_tokens = 0
    if old and (bm25_dir / "bm25_meta.json").exists():
        try:
            prev = BM25Index.load(bm25_dir, settings.index.bm25)
            keep = [cid for cid in prev.ids if cid in hashes and cid not in set(changed)]
            pos = {cid: i for i, cid in enumerate(prev.ids)}
            bm25.add(keep, [prev.doc_tokens[pos[c]] for c in keep],
                     [prev.payloads[pos[c]] for c in keep])
            reused_tokens = len(keep)
        except Exception as exc:                                 # noqa: BLE001
            log(f"[{strategy}] could not reuse the BM25 index ({exc}) -> full retokenise")
            bm25 = BM25Index(settings.index.bm25)
    fresh = [cid for cid in sorted(hashes) if cid not in set(bm25.ids)]
    if fresh:
        bm25.add(fresh, [bm25.tokenize_chunk(wanted[cid]) for cid in fresh],
                 [payload_of(wanted[cid]) for cid in fresh])
    bm25.build()
    bm25_seconds = time.perf_counter() - t0

    # ---- persist ---------------------------------------------------------------------
    store.save(dense_dir)
    bm25.save(bm25_dir)
    manifest = {
        "strategy": strategy,
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "fingerprint": fp,
        "embedder": embedder.name,
        "embedding_backend": settings.index.embedding.backend,
        "vector_store": store.name,
        "dim": store.dim,
        "counts": {"chunks_in_file": len(corpus.chunks), "indexed": len(store.ids),
                   "bm25_docs": len(bm25), "parents": len(corpus.parents),
                   "parents_cgi": sum(1 for p in corpus.parents.values() if p.get("corpus") == "cgi"),
                   "skipped": len(skipped), "added": len(added), "changed": len(changed),
                   "removed": len(removed), "reused_vectors": max(0, reused),
                   "reused_bm25_docs": reused_tokens,
                   "bm25_tokens": bm25.n_tokens, "bm25_vocabulary": bm25.vocabulary_size,
                   "embedded_now": embedder.stats.n_encoded,
                   "embedding_cache_hits": embedder.stats.cache_hits,
                   "truncated": embedder.stats.n_truncated,
                   "max_tokens_seen": embedder.stats.max_tokens_seen},
        "timings_s": {"dense": round(dense_seconds, 2), "bm25": round(bm25_seconds, 2),
                      "total": round(time.perf_counter() - t_start, 2),
                      "encode": round(embedder.stats.seconds, 2)},
        "sizes_bytes": {"dense": dir_size(dense_dir), "bm25": dir_size(bm25_dir)},
        "skipped_chunks": skipped,
        "chunk_hashes": hashes,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"[{strategy}] {len(store.ids)} vectors ({human(manifest['sizes_bytes']['dense'])}), "
        f"{len(bm25)} bm25 docs ({human(manifest['sizes_bytes']['bm25'])}), "
        f"{manifest['timings_s']['total']}s")
    return manifest


# ======================================================================================
def write_report(settings: RetrievalSettings, manifests: list[dict], path: Path,
                 incremental: bool) -> None:
    w = []
    w.append("=" * 86)
    w.append("STEP 3 REPORT - indexing (dense + BM25) - CGI 2026")
    w.append("=" * 86)
    w.append(f"built_at        : {time.strftime('%Y-%m-%d %H:%M:%S')}  "
             f"({'incremental' if incremental else 'from scratch'})")
    w.append(f"machine         : {platform.python_version()} / {platform.platform()}")
    emb = settings.index.embedding
    w.append(f"embedder        : {manifests[0]['embedder']} (backend={emb.backend}, "
             f"pooling={emb.pooling}, normalised={emb.normalize}, batch={emb.batch_size})")
    w.append(f"vector store    : {manifests[0]['vector_store']}, dim={manifests[0]['dim']}")
    b = settings.index.bm25
    w.append(f"bm25            : bm25s method={b.method} k1={b.k1} b={b.b} "
             f"stemmer={b.stemmer} stopwords={b.remove_stopwords} "
             f"abbreviations={b.expand_abbreviations} header_indexed={b.index_header}")
    w.append(f"embedded field  : {settings.index.embed_field}")
    w.append("")
    w.append("## Per strategy")
    head = (f"{'strategy':14s}{'vectors':>9s}{'bm25 docs':>11s}{'skipped':>9s}"
            f"{'vocab':>8s}{'tokens':>9s}{'dense MB':>10s}{'bm25 MB':>9s}"
            f"{'encode s':>10s}{'total s':>9s}")
    w.append(head)
    for m in manifests:
        c, t, s = m["counts"], m["timings_s"], m["sizes_bytes"]
        w.append(f"{m['strategy']:14s}{c['indexed']:>9d}{c['bm25_docs']:>11d}{c['skipped']:>9d}"
                 f"{c['bm25_vocabulary']:>8d}{c['bm25_tokens']:>9d}"
                 f"{s['dense'] / 1e6:>10.1f}{s['bm25'] / 1e6:>9.1f}"
                 f"{t['encode']:>10.1f}{t['total']:>9.1f}")
    w.append("")
    for m in manifests:
        c = m["counts"]
        w.append(f"## {m['strategy']}")
        w.append(f"  chunks in file {c['chunks_in_file']}, indexed {c['indexed']}, "
                 f"skipped {c['skipped']}")
        w.append(f"  parents {c['parents']} (CGI articles {c['parents_cgi']}, direct access "
                 f"reads parents.jsonl, so repealed articles stay reachable)")
        w.append(f"  this run: added {c['added']}, changed {c['changed']}, removed {c['removed']}, "
                 f"reused {c['reused_vectors']} vectors / {c['reused_bm25_docs']} bm25 docs")
        w.append(f"  embeddings computed now {c['embedded_now']}, served from cache "
                 f"{c['embedding_cache_hits']}")
        w.append(f"  sequences truncated at max_seq_length={emb.max_seq_length}: {c['truncated']} "
                 f"(longest sequence seen {c['max_tokens_seen']} tokens)")
        w.append(f"  timings: dense {m['timings_s']['dense']}s (encode "
                 f"{m['timings_s']['encode']}s), bm25 {m['timings_s']['bm25']}s, "
                 f"total {m['timings_s']['total']}s")
        if m["skipped_chunks"]:
            w.append("  skipped chunks:")
            for s in m["skipped_chunks"][:20]:
                w.append(f"    - {s['chunk_id']}: {s['reason']}")
        else:
            w.append("  skipped chunks: none")
        w.append("")
    path.write_text("\n".join(w) + "\n", encoding="utf-8")


# ======================================================================================
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=CONFIG_FILE, help="YAML file overriding the defaults")
    ap.add_argument("--strategy", action="append", default=None,
                    help="repeatable; default = both strategies")
    ap.add_argument("--incremental", action="store_true", default=INCREMENTAL,
                    help="reuse vectors / tokens of unchanged chunks")
    ap.add_argument("--backend", default=EMBEDDING_BACKEND, choices=["onnx", "hash"],
                    help="embedding backend (hash = no model, for offline smoke tests)")
    ap.add_argument("--max-seq-length", type=int, default=None)
    ap.add_argument("--batch-size", type=int, default=None)
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args(argv)

    settings = RetrievalSettings.load(args.config, **{
        "index.embedding.backend": args.backend,
        "index.embedding.max_seq_length": args.max_seq_length,
        "index.embedding.batch_size": args.batch_size,
        "index.out_dir": args.out_dir,
    })
    strategies = tuple(args.strategy or STRATEGIES or settings.index.strategies)

    manifests = []
    t0 = time.perf_counter()
    for strategy in strategies:
        if not settings.chunks_path(strategy).exists():
            print(f"[{strategy}] SKIPPED: {settings.chunks_path(strategy)} not found")
            continue
        manifests.append(build_strategy(settings, strategy, incremental=args.incremental))
    if not manifests:
        print("nothing built")
        return 1
    report = settings.abspath(settings.index.out_dir) / REPORT_NAME
    write_report(settings, manifests, report, args.incremental)
    print(f"total {time.perf_counter() - t0:.1f}s -> {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
