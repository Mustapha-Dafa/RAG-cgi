#!/usr/bin/env python3
"""Step 2 of the CGI RAG: chunking. Reads data/processed/ (step 1), writes data/chunks/<strategy>/.

    python src/chunking/build_chunks.py                       # both strategies
    python src/chunking/build_chunks.py --max-tokens 512 --min-tokens 60
    python src/chunking/build_chunks.py --tokenizer intfloat/multilingual-e5-large

Outputs per strategy: chunks.jsonl, parents.jsonl, chunking_report.txt, chunks_review.md.
Deterministic: no network, no LLM, no randomness (the review sample uses a fixed seed).
"""
from __future__ import annotations

# ============================================================================
# Settings for running from VS Code (all other tunables: src/chunking/config.py)
# ============================================================================
PROCESSED_DIR = "data/processed"
OUT_DIR = "data/chunks"
TOKENIZER = "BAAI/bge-m3"          # or "intfloat/multilingual-e5-large"
MAX_TOKENS = 800
MIN_TOKENS = 60
STRATEGIES = ("article", "parent_child")
# ============================================================================

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from chunking.assemble import build_parents, chunk_all  # noqa: E402
from chunking.config import ChunkConfig  # noqa: E402
from chunking.tokens import make_counter  # noqa: E402
from chunking.validate import input_analysis, run_checks, stats_of, write_report, write_review  # noqa: E402


def _abs(p):
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def write_jsonl(path, records):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def run(cfg: ChunkConfig, ntok=None, root: Path = ROOT, verbose: bool = True) -> dict:
    """Run every strategy. ``ntok`` can be injected (tests); default = tokenizer from cfg."""
    ntok = ntok or make_counter(cfg, root)
    proc = _abs(cfg.processed_dir)
    articles = read_jsonl(proc / "articles.jsonl")
    annexes = read_jsonl(proc / "annexes.jsonl")
    tables = read_jsonl(proc / "reference_tables.jsonl")
    base_parents = build_parents(articles, annexes, tables, cfg, ntok)
    analysis = input_analysis(base_parents, cfg, ntok)
    if verbose:
        print(f"[tokenizer] {ntok.name} (exact={ntok.exact})")
        print("\n".join(analysis))

    results = {}
    for strategy in cfg.strategies:
        parents = [dict(p) for p in base_parents]              # chunk_ids differ per strategy
        chunks, stats, anomalies = chunk_all(parents, strategy, cfg, ntok)
        results[strategy] = {"chunks": chunks, "parents": parents, "stats": stats, "anomalies": anomalies}
    allstats = {s: stats_of(r["chunks"], r["parents"]) for s, r in results.items()}

    out_root = _abs(cfg.out_dir)
    for strategy, r in results.items():
        out = out_root / strategy
        out.mkdir(parents=True, exist_ok=True)
        checks = run_checks(r["chunks"], r["parents"], cfg, strategy)
        r["checks"] = checks
        write_jsonl(out / "chunks.jsonl", r["chunks"])
        write_jsonl(out / "parents.jsonl", r["parents"])
        extra = dict(r["stats"])
        report = write_report(out / "chunking_report.txt", strategy, cfg, ntok, r["chunks"], r["parents"], checks,
                              allstats, r["anomalies"], extra, analysis)
        write_review(out / "chunks_review.md", r["chunks"], r["parents"], cfg, strategy)
        if verbose:
            print(f"\n[{strategy}] {len(r['chunks'])} chunks -> {out}")
    if verbose:
        print("\n" + (out_root / cfg.strategies[-1] / "chunking_report.txt").read_text(encoding="utf-8"))
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--processed", default=PROCESSED_DIR)
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--tokenizer", default=TOKENIZER)
    ap.add_argument("--max-tokens", type=int, default=MAX_TOKENS)
    ap.add_argument("--min-tokens", type=int, default=MIN_TOKENS)
    ap.add_argument("--strategies", nargs="+", default=list(STRATEGIES), choices=["article", "parent_child"])
    a = ap.parse_args(argv)
    cfg = ChunkConfig(processed_dir=Path(a.processed), out_dir=Path(a.out), tokenizer_name=a.tokenizer,
                      max_tokens=a.max_tokens, min_tokens=a.min_tokens, strategies=tuple(a.strategies))
    run(cfg)


if __name__ == "__main__":
    main()
