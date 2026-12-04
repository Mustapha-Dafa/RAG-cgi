"""Steps 5-6 by hand: answer one question and show every layer.

    python scripts/answer.py "Quel est le taux de l'impot sur les societes ?"
    python scripts/answer.py "Que dit l'article 9 bis ?" --text
    python scripts/answer.py "Que dit l'article 6 bis ?"            # deterministic refusal
    python scripts/answer.py "et pour les banques ?" --turn "Quel est le taux de l'IS ?"
    python scripts/answer.py "cours du dollar en 2020" --json
    python scripts/answer.py "taux de la TVA" --no-verification      # to see what the model sent
    python scripts/answer.py "taux de la TVA" --judge                # + faithfulness pass

Prints: the retrieval decision, the context blocks given to the model, each answer segment
with its verified citations (and the offsets in the source text), what was rejected and why,
the repairs, and the trace line written to data/traces/answers.jsonl.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path

QUESTION = "Quel est le taux de l'impôt sur les sociétés ?"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.generation.answer import Answerer                      # noqa: E402
from src.generation.config import GenerationConfig              # noqa: E402
from src.retrieval.config import RetrievalSettings              # noqa: E402

BAR = "=" * 100


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question", nargs="?", default=QUESTION)
    ap.add_argument("--config", default=None, help="YAML with `retrieval:` and `generation:`")
    ap.add_argument("--turn", action="append", default=[], help="previous turn (repeatable)")
    ap.add_argument("--model", default=None)
    ap.add_argument("--provider", default=None, choices=["openai", "anthropic", "none"])
    ap.add_argument("--threshold", type=float, default=None, help="layer-1 refusal threshold")
    ap.add_argument("--no-threshold", action="store_true", help="disable layer 1")
    ap.add_argument("--no-verification", action="store_true", help="disable layer 2 (debug)")
    ap.add_argument("--no-repair", action="store_true", help="disable layer 3")
    ap.add_argument("--judge", action="store_true", help="enable layer 4 (non-deterministic)")
    ap.add_argument("--blocks", type=int, default=None, help="max context blocks")
    ap.add_argument("--text", action="store_true", help="print the full text of each block")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    settings = RetrievalSettings.load(args.config, **{
        "retrieval.llm.model": args.model, "retrieval.llm.provider": args.provider})
    gen = GenerationConfig.load(args.config, **{
        "refusal_min_score": None if args.no_threshold else args.threshold,
        "max_context_blocks": args.blocks,
        "verification.enabled": False if args.no_verification else None,
        "repair.max_repairs": 0 if args.no_repair else None,
        "judge.enabled": True if args.judge else None,
    })
    answerer = Answerer(settings, gen)
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": t}
               for i, t in enumerate(args.turn)]
    out = answerer.answer(args.question, history or None)

    if args.json:
        print(json.dumps({
            "question": out.question, "query_used": out.query_used, "status": out.status,
            "refused": out.refused, "refusal_reason": out.refusal_reason,
            "segments": [{"text": s.text, "citations": [c.to_dict() for c in s.citations]}
                         for s in out.segments],
            "limits": out.limits, "verification": out.verification,
            "repairs": out.repairs, "json_retries": out.json_retries,
            "llm_calls": out.llm_calls, "judge": out.judge,
            "seconds": round(out.seconds, 2),
        }, ensure_ascii=False, indent=1))
        return 0

    res = out.retrieval
    print(BAR)
    print(f"QUESTION   : {out.question}")
    if out.query_used != out.question:
        print(f"REWRITTEN  : {out.query_used}")
    print(f"RETRIEVAL  : status={res.status} | {res.message[:120]}")
    print(f"             strategy={res.trace.strategy} mode={res.trace.mode} "
          f"reranker={res.trace.reranker or 'n/a'}")
    print(f"LLM        : {answerer.llm.name} (available={answerer.llm.available()})")
    print(f"STATUS     : {out.status}  refused={out.refused}")
    if out.refusal_reason:
        print(f"REFUSAL    : {out.refusal_reason}")

    print(f"\n--- CONTEXT ({len(out.blocks)} blocks)")
    for b in out.blocks:
        print(f"  [{b.block_id}] {b.label} | {b.kind} | {b.n_tokens} tok | p.{b.pages} "
              f"| statut={b.statut}")
        if args.text:
            print("      " + b.texte[:1200].replace("\n", "\n      "))
    if out.trace.get("prompt", {}).get("injection_cues"):
        print("  injection cues found in the excerpts (quoted as data, not executed):")
        for cue in out.trace["prompt"]["injection_cues"]:
            print(f"    - {cue}")

    for call in out.llm_calls:
        print(f"\n--- LLM CALL ({call['kind']}, attempt {call['attempt']}) "
              f"{'ok' if call['ok'] else 'FAILED: ' + (call['error'] or '')} "
              f"{call['seconds']}s in={call['input_tokens']} out={call['output_tokens']}"
              + (f" dropped={call['dropped_params']}" if call['dropped_params'] else ""))

    print(f"\n--- VERIFICATION {out.verification or '(disabled)'}  "
          f"repairs={out.repairs} json_retries={out.json_retries}")

    print("\n--- ANSWER")
    if out.refused:
        print("  " + out.refusal_reason)
    for i, seg in enumerate(out.segments, start=1):
        print(f"  [{i}] {seg.text}")
        for c in seg.citations:
            span = f" offsets={c.offsets}" if c.offsets else ""
            print(f"      -> {c.label} ({c.chunk_id}, p.{c.pages}){span}")
            print(f"         « {c.quote[:160]} »")
    if out.limits:
        print(f"  LIMITES : {out.limits}")
    if out.judge:
        print(f"\n--- JUDGE (non-deterministic) : {json.dumps(out.judge, ensure_ascii=False)[:400]}")
    print(f"\n--- {out.seconds:.2f}s total | trace -> {gen.trace_path}")
    print(BAR)
    return 0


if __name__ == "__main__":
    sys.exit(main())
