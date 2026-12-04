"""Step 4 by hand: run one query and print every stage with its scores.

    python scripts/search.py "Quel est le taux de l'impot sur les societes ?"
    python scripts/search.py "article 6 bis"                       # direct access
    python scripts/search.py "et pour les societes agricoles ?" --turn "Quel est le taux de l'IS ?"
    python scripts/search.py "exoneration des cooperatives" --mode bm25 --strategy article
    python scripts/search.py "taux de change du dollar en 2020" --impot TVA --corpus table
    python scripts/search.py "article 19" --no-direct --mode dense --no-expansion --text
    python scripts/search.py "majoration de retard" --json

Ablation switches: --mode {dense,bm25,hybrid,hybrid_rerank}, --strategy {article,parent_child},
--no-rerank, --no-expansion, --no-direct, --no-table, --rewrite {auto,llm,rules,off},
--renvois, --embedding-backend hash (no model needed), --rerank-backend lexical.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path

# ---- variables for a plain "Run" in the editor ---------------------------------------
QUESTION = "Quel est le taux de l'impôt sur les sociétés ?"
CONFIG_FILE: str | None = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.retrieval.config import RetrievalSettings            # noqa: E402
from src.retrieval.retrieve import Retriever                  # noqa: E402

BAR = "=" * 100


def build_settings(args) -> RetrievalSettings:
    return RetrievalSettings.load(args.config, **{
        "index.out_dir": args.index_dir,
        "index.embedding.backend": args.embedding_backend,
        "retrieval.strategy": args.strategy,
        "retrieval.mode": args.mode,
        "retrieval.top_k": args.top_k,
        "retrieval.dense_top_n": args.top_n,
        "retrieval.bm25_top_n": args.top_n,
        "retrieval.rrf_k": args.rrf_k,
        "retrieval.direct_access": False if args.no_direct else None,
        "retrieval.prefer_table_lookup": False if args.no_table else None,
        "retrieval.corpus_filter": tuple(args.corpus) if args.corpus else None,
        "retrieval.impot_filter": tuple(args.impot) if args.impot else None,
        "retrieval.article_filter": tuple(args.article) if args.article else None,
        "retrieval.rerank.enabled": False if args.no_rerank else None,
        "retrieval.rerank.backend": args.rerank_backend,
        "retrieval.query.rewrite": args.rewrite,
        "retrieval.expansion.enabled": False if args.no_expansion else None,
        "retrieval.expansion.follow_renvois": True if args.renvois else None,
        "retrieval.expansion.context_token_budget": args.budget,
    })


def print_result(res, show_text: bool, width: int = 100) -> None:
    print(BAR)
    print(f"QUERY      : {res.query}")
    if res.query_used != res.query:
        print(f"REWRITTEN  : {res.query_used}   [{res.analysis.rewrite.method}]")
    print(f"STATUS     : {res.status}  (found={res.found})")
    print(f"MESSAGE    : {res.message}")
    t = res.trace
    print(f"SETUP      : strategy={t.strategy} mode={t.mode} embedder={t.embedder}")
    print(f"             reranker={t.reranker or 'n/a'} llm={t.llm} filters={t.filters or 'none'}")

    for stage in t.stages:
        print(f"\n--- {stage.name.upper()}  {stage.seconds * 1000:.1f} ms  "
              f"({stage.n_in} -> {stage.n_out})")
        if stage.detail:
            print(f"    {stage.detail[:width * 2]}")
        for row in stage.results:
            print("    " + json.dumps(row, ensure_ascii=False)[:width * 2])
    if t.notes:
        print("\n--- NOTES")
        for note in t.notes:
            print(f"    - {note}")

    print("\n--- CONTEXT")
    exp = res.expansion
    if exp:
        print(f"    {exp.total_tokens}/{exp.budget} tokens, {len(exp.pieces)} blocks, "
              f"{len(exp.dropped)} dropped, renvois={exp.renvois_added or 'none'}")
        for d in exp.dropped:
            print(f"    dropped: {d}")
    for piece in res.pieces:
        head = (f"    [{piece.label}] {piece.intitule or ''} | {piece.kind} | "
                f"{piece.n_tokens} tok | p.{piece.pages} | statut={piece.statut} | "
                f"score={piece.score:.4f}")
        print(head[:width * 2])
        if show_text:
            body = piece.texte if len(piece.texte) < 2500 else piece.texte[:2500] + " [...]"
            print("        " + body.replace("\n", "\n        "))
    print(f"\n--- TIMINGS (ms): {json.dumps(t.timings_ms())}")
    print(BAR)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question", nargs="?", default=QUESTION)
    ap.add_argument("--config", default=CONFIG_FILE)
    ap.add_argument("--index-dir", default=None)
    ap.add_argument("--strategy", choices=["article", "parent_child"], default=None)
    ap.add_argument("--mode", choices=["dense", "bm25", "hybrid", "hybrid_rerank"], default=None)
    ap.add_argument("--top-k", type=int, default=None)
    ap.add_argument("--top-n", type=int, default=None, help="dense and bm25 top-N")
    ap.add_argument("--rrf-k", type=int, default=None)
    ap.add_argument("--budget", type=int, default=None, help="context token budget")
    ap.add_argument("--turn", action="append", default=[],
                    help="previous user turn (repeatable, oldest first)")
    ap.add_argument("--corpus", action="append", default=[], help="cgi | annexe | table")
    ap.add_argument("--impot", action="append", default=[], help="IS, IR, TVA, DE ...")
    ap.add_argument("--article", action="append", default=[], help="restrict to article ids")
    ap.add_argument("--rewrite", choices=["auto", "llm", "rules", "off"], default=None)
    ap.add_argument("--embedding-backend", choices=["onnx", "hash"], default=None)
    ap.add_argument("--rerank-backend", choices=["onnx", "lexical", "none"], default=None)
    ap.add_argument("--no-rerank", action="store_true")
    ap.add_argument("--no-expansion", action="store_true")
    ap.add_argument("--no-direct", action="store_true")
    ap.add_argument("--no-table", action="store_true")
    ap.add_argument("--renvois", action="store_true", help="follow `renvois` (bounded)")
    ap.add_argument("--text", action="store_true", help="print the text of each block")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args(argv)

    settings = build_settings(args)
    retriever = Retriever(settings)
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": turn}
               for i, turn in enumerate(args.turn)]
    res = retriever.retrieve(args.question, history or None)
    if args.json:
        print(json.dumps({
            "query": res.query, "query_used": res.query_used, "status": res.status,
            "found": res.found, "message": res.message, "citations": res.citations,
            "hits": [dataclasses.asdict(h) for h in res.hits],
            "stages": [dataclasses.asdict(s) for s in res.trace.stages],
            "notes": res.trace.notes, "timings_ms": res.trace.timings_ms(),
        }, ensure_ascii=False, indent=1))
    else:
        print_result(res, show_text=args.text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
