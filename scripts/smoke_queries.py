"""Step 4 validation: ~30 hand-written queries, every stage reported.

    python scripts/smoke_queries.py                       # default config, full trace report
    python scripts/smoke_queries.py --ablation            # + one pass per ablation switch
    python scripts/smoke_queries.py --mode bm25 --strategy article
    python scripts/smoke_queries.py --limit 5 --embedding-backend hash   # quick dry run

Writes ``data/index/smoke_report.md``: per query, what each stage returned (with scores),
the assembled context, the latency of every stage, and whether the expectation held.

Expectations were written by reading the corpus (article titles in
``data/chunks/*/parents.jsonl``), never from memory: e.g. article 19 is "Taux
d'imposition" (IS), 73 "Taux de l'impôt" (IR), 99 "Taux normal de la taxe" (TVA),
144 "Cotisation minimale", 184 "Sanctions pour défaut ou retard dans le dépôt des
déclarations", 232 "délais de prescription", 5 "Territorialité".
Article 6 bis does **not** exist in the 2026 edition (the bis articles are 9 bis,
14 bis, 15 bis...), which makes it the "not found" case; article 42 is repealed.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.retrieval.config import RetrievalSettings            # noqa: E402
from src.retrieval.retrieve import Retriever                   # noqa: E402

OUT_NAME = "smoke_report.md"


@dataclass
class Case:
    id: str
    category: str
    query: str
    history: list[dict] = field(default_factory=list)
    expect_status: str | None = None          # direct | mixed | search | not_found
    expect_any: tuple[str, ...] = ()          # parent ids, one of which must be retrieved
    expect_corpus: str | None = None
    expect_statut: str | None = None
    expect_rewrite: bool | None = None
    note: str = ""


H_IS = [{"role": "user", "content": "Quel est le taux de l'impôt sur les sociétés ?"},
        {"role": "assistant", "content": "L'article 19 fixe les taux de l'IS."}]
H_TVA = [{"role": "user", "content": "Quelles sont les exonérations de la TVA ?"},
         {"role": "assistant", "content": "Les articles 91 et 92 listent les exonérations."}]

CASES: list[Case] = [
    # ---- direct access ---------------------------------------------------------------
    Case("D1", "direct bis", "Que dit l'article 9 bis ?", expect_status="direct",
         expect_any=("9-bis",)),
    Case("D2", "direct bis (spelling)", "art. 9-bis", expect_status="direct",
         expect_any=("9-bis",), note="same article, different spelling as D1"),
    Case("D3", "direct ter", "l'article 15 ter du CGI", expect_status="direct",
         expect_any=("15-ter",)),
    Case("D4", "direct quinquies", "art 161 quinquies", expect_status="direct",
         expect_any=("161-quinquies",)),
    Case("D5", "non-existent article", "Que dit l'article 6 bis ?", expect_status="not_found",
         note="the 2026 edition has no article 6 bis"),
    Case("D6", "non-existent article", "article 999", expect_status="not_found"),
    Case("D7", "repealed article", "Que dit l'article 42 ?", expect_status="direct",
         expect_any=("42",), expect_statut="abrogé"),
    Case("D8", "repealed article", "article 212 bis", expect_status="direct",
         expect_any=("212-bis",), expect_statut="abrogé"),
    Case("D9", "article premier", "article premier", expect_status="direct", expect_any=("1",)),
    Case("D10", "paragraph of an article", "l'article 247-XXIV", expect_status="direct",
         expect_any=("247",), note="XXIV is a paragraph of article 247, not an article id"),
    Case("D11", "paragraph of an article", "article 89, II", expect_status="direct",
         expect_any=("89",)),
    Case("D12", "alinéa", "le dernier alinéa de l'article 20", expect_status="direct",
         expect_any=("20",)),
    Case("D13", "range", "articles 33 à 37", expect_status="direct", expect_any=("33", "37")),
    Case("D14", "mixed request", "Explique l'article 19", expect_status="mixed",
         expect_any=("19",), note="article + explanation context"),
    Case("D15", "external reference", "article 8 de la loi de finances n° 38-07",
         expect_status="search", note="must NOT return CGI article 8 by direct access"),
    # ---- keyword queries -------------------------------------------------------------
    Case("K1", "keyword", "cotisation minimale", expect_any=("144",)),
    Case("K2", "keyword", "télédéclaration obligatoire", expect_any=("155", "187-bis")),
    Case("K3", "keyword", "sanctions pour défaut ou retard de déclaration", expect_any=("184",)),
    Case("K4", "keyword", "taux normal de la taxe sur la valeur ajoutée", expect_any=("99",)),
    Case("K5", "keyword", "exonérations sans droit à déduction", expect_any=("91",)),
    Case("K6", "keyword + acronym", "Quel est le taux de l'IS ?", expect_any=("19",),
         note="acronym only; the code writes «impôt sur les sociétés»"),
    Case("K7", "keyword", "taux de l'impôt sur le revenu", expect_any=("73",)),
    Case("K8", "keyword", "vérification de comptabilité", expect_any=("212",)),
    # ---- semantic queries ------------------------------------------------------------
    Case("S1", "semantic",
         "Une société marocaine doit-elle payer l'impôt sur les bénéfices réalisés à l'étranger ?",
         expect_any=("5",), note="article 5 = Territorialité (IS)"),
    Case("S2", "semantic",
         "Combien de temps l'administration peut-elle revenir sur mes déclarations passées ?",
         expect_any=("232",), note="article 232 = délais de prescription"),
    Case("S3", "semantic", "Que risque-t-on si on paie ses impôts en retard ?",
         expect_any=("208",)),
    Case("S4", "semantic", "Je vends mon appartement, quel impôt sur le gain réalisé ?",
         expect_any=("61", "65", "83", "224")),
    Case("S5", "semantic", "Comment contester un redressement ?", expect_any=("235", "243")),
    Case("S6", "semantic", "Quelles obligations déclaratives pour un auto-entrepreneur ?",
         expect_any=("82-bis",)),
    # ---- tables ----------------------------------------------------------------------
    Case("T1", "table", "taux de change du dollar en 2020", expect_corpus="table",
         expect_any=("ref-02",)),
    Case("T2", "table", "taux des intérêts créditeurs en 2019", expect_corpus="table",
         expect_any=("ref-03",)),
    Case("T3", "table",
         "coefficient de réévaluation pour un bien acquis en 1990 et cédé en 2024",
         expect_corpus="table", expect_any=("ref-01",)),
    # ---- conversational --------------------------------------------------------------
    Case("C1", "follow-up", "et pour les sociétés agricoles ?", history=H_IS,
         expect_rewrite=True, expect_any=("19", "6", "7")),
    Case("C2", "follow-up", "dans ce cas, quelles conditions ?", history=H_TVA,
         expect_rewrite=True, expect_any=("93", "91", "92", "124")),
    Case("C3", "follow-up with an explicit article", "et l'article 73 ?", history=H_IS,
         expect_status="direct", expect_any=("73",), expect_rewrite=False,
         note="an explicit reference wins over the follow-up heuristic"),
    # ---- annexes ---------------------------------------------------------------------
    Case("A1", "annexe", "quels biens d'équipement sont exonérés par décret ?",
         note="annexes must be retrievable and marked"),
]


# ======================================================================================
def evaluate(case: Case, res) -> tuple[bool, list[str]]:
    """Check the case's expectations; returns (ok, list of failures)."""
    problems: list[str] = []
    got_ids = {p.parent_id for p in res.pieces} | {
        (h.payload or {}).get("parent_id") for h in res.hits}
    if case.expect_status and res.status != case.expect_status:
        problems.append(f"status={res.status} (expected {case.expect_status})")
    if case.expect_any and not (set(case.expect_any) & got_ids):
        problems.append(f"none of {case.expect_any} retrieved")
    if case.expect_corpus and not any(p.corpus == case.expect_corpus for p in res.pieces):
        problems.append(f"no {case.expect_corpus} block in the context")
    if case.expect_statut and not any(p.statut == case.expect_statut for p in res.pieces):
        problems.append(f"statut {case.expect_statut!r} not reported")
    if case.expect_rewrite is not None and bool(res.analysis.rewrite.applied) != case.expect_rewrite:
        problems.append(f"rewrite applied={res.analysis.rewrite.applied} "
                        f"(expected {case.expect_rewrite})")
    return not problems, problems


def run_case(retriever: Retriever, case: Case, **overrides):
    t0 = time.perf_counter()
    res = retriever.retrieve(case.query, case.history or None, **overrides)
    return res, time.perf_counter() - t0


def md_case(case: Case, res, wall: float, ok: bool, problems: list[str]) -> list[str]:
    w = [f"### {case.id} - {case.category}", "",
         f"**Query** : `{case.query}`  ", ]
    if case.history:
        w.append("**History** : " + " / ".join(f"{t['role']}: {t['content']}"
                                               for t in case.history) + "  ")
    if case.note:
        w.append(f"**Note** : {case.note}  ")
    if res.query_used != case.query:
        w.append(f"**Rewritten** : `{res.query_used}` "
                 f"[{res.analysis.rewrite.method}: {res.analysis.rewrite.reason}]  ")
    w.append(f"**Status** : `{res.status}` - {res.message}  ")
    w.append(f"**Verdict** : {'OK' if ok else 'FAILED - ' + '; '.join(problems)}  ")
    w.append("")
    w.append("| stage | ms | in -> out | detail |")
    w.append("|---|---:|---|---|")
    for st in res.trace.stages:
        detail = (st.detail or "").replace("|", "\\|")[:150]
        w.append(f"| {st.name} | {st.seconds * 1000:.0f} | {st.n_in} -> {st.n_out} | {detail} |")
    w.append(f"| **total** | **{res.trace.total_seconds * 1000:.0f}** | | "
             f"wall {wall * 1000:.0f} ms |")
    w.append("")
    for st in res.trace.stages:
        if not st.results:
            continue
        w.append(f"<details><summary>{st.name}: top {min(5, len(st.results))}</summary>")
        w.append("")
        w.append("```")
        for row in st.results[:5]:
            w.append(json.dumps(row, ensure_ascii=False))
        w.append("```")
        w.append("</details>")
        w.append("")
    if res.trace.notes:
        w.append("Notes: " + "; ".join(res.trace.notes))
        w.append("")
    w.append("Context blocks: " + (", ".join(
        f"`{p.label}`({p.kind}, {p.n_tokens} tok"
        + (f", statut={p.statut}" if p.statut and p.statut != "en vigueur" else "") + ")"
        for p in res.pieces) or "_none_"))
    w.append("")
    return w


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--index-dir", default=None)
    ap.add_argument("--strategy", choices=["article", "parent_child"], default=None)
    ap.add_argument("--mode", choices=["dense", "bm25", "hybrid", "hybrid_rerank"], default=None)
    ap.add_argument("--embedding-backend", choices=["onnx", "hash"], default=None)
    ap.add_argument("--rerank-backend", choices=["onnx", "lexical", "none"], default=None)
    ap.add_argument("--limit", type=int, default=None, help="first N cases only")
    ap.add_argument("--only", action="append", default=[], help="case ids to run")
    ap.add_argument("--ablation", action="store_true", help="also run the switch matrix")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    settings = RetrievalSettings.load(args.config, **{
        "index.out_dir": args.index_dir,
        "index.embedding.backend": args.embedding_backend,
        "retrieval.strategy": args.strategy,
        "retrieval.mode": args.mode,
        "retrieval.rerank.backend": args.rerank_backend,
    })
    retriever = Retriever(settings)
    cases = [c for c in CASES if not args.only or c.id in args.only]
    if args.limit:
        cases = cases[:args.limit]

    if not cases:
        print("no case selected (check --only / --limit)")
        return 1
    rows, details, timings = [], [], []
    print(f"running {len(cases)} smoke queries "
          f"(strategy={settings.retrieval.strategy}, mode={settings.retrieval.mode})")
    for case in cases:
        res, wall = run_case(retriever, case)
        ok, problems = evaluate(case, res)
        rows.append((case, res, wall, ok, problems))
        timings.append({"id": case.id, "wall_ms": wall * 1000, **res.trace.timings_ms()})
        details += md_case(case, res, wall, ok, problems)
        print(f"  {case.id:4s} {'OK  ' if ok else 'FAIL'} {wall * 1000:7.0f} ms  "
              f"{case.query[:58]:60s} {'' if ok else '; '.join(problems)}")

    # ---- ablation matrix -------------------------------------------------------------
    ablation: list[dict] = []
    if args.ablation:
        combos = [{"strategy": s, "mode": m, "rerank__enabled": m == "hybrid_rerank"}
                  for s in ("article", "parent_child")
                  for m in ("dense", "bm25", "hybrid", "hybrid_rerank")]
        combos += [{"strategy": "parent_child", "mode": "hybrid",
                    "expansion__enabled": False, "label": "hybrid, no expansion"},
                   {"strategy": "parent_child", "mode": "hybrid", "direct_access": False,
                    "label": "hybrid, no direct access"}]
        for combo in combos:
            label = combo.pop("label", f"{combo['strategy']} / {combo['mode']}"
                                       + (" + rerank" if combo.get("rerank__enabled") else ""))
            t0, hits, oks = time.perf_counter(), 0, 0
            checked = [c for c in cases if c.expect_any]
            for case in checked:
                res, _ = run_case(retriever, case, **combo)
                ok, _ = evaluate(case, res)
                got = {p.parent_id for p in res.pieces} | {
                    (h.payload or {}).get("parent_id") for h in res.hits}
                hits += bool(set(case.expect_any) & got)
                oks += ok
            ablation.append({"label": label, "checked": len(checked), "retrieved": hits,
                             "expectations_met": oks,
                             "seconds": round(time.perf_counter() - t0, 1)})
            print(f"  ablation {label:34s} {hits}/{len(checked)} retrieved, "
                  f"{ablation[-1]['seconds']}s")

    # ---- report ----------------------------------------------------------------------
    out = Path(args.out) if args.out else settings.abspath(settings.index.out_dir) / OUT_NAME
    ok_count = sum(1 for r in rows if r[3])
    w = ["# Step 4 report - retrieval smoke queries (CGI 2026)", "",
         f"- run at: {time.strftime('%Y-%m-%d %H:%M:%S')}",
         f"- strategy: `{settings.retrieval.strategy}`, mode: `{settings.retrieval.mode}`, "
         f"top_k={settings.retrieval.top_k}, dense/bm25 top-N="
         f"{settings.retrieval.dense_top_n}/{settings.retrieval.bm25_top_n}, "
         f"RRF k={settings.retrieval.rrf_k}",
         f"- embedder: `{rows[0][1].trace.embedder}`, reranker: "
         f"`{next((r[1].trace.reranker for r in rows if r[1].trace.reranker), 'not used')}`, "
         f"rewrite LLM: `{rows[0][1].trace.llm}`",
         f"- context budget: {settings.retrieval.expansion.context_token_budget} tokens, "
         f"expansion={settings.retrieval.expansion.enabled}, "
         f"renvois={settings.retrieval.expansion.follow_renvois}",
         f"- **{ok_count}/{len(rows)} expectations met**", ""]

    lat = [t["total"] for t in timings]
    per_stage: dict[str, list[float]] = {}
    for t in timings:
        for k, v in t.items():
            if k not in ("id", "wall_ms", "total"):
                per_stage.setdefault(k, []).append(v)
    w += ["## Latency (ms)", "", "| stage | n | median | mean | p90 | max |", "|---|---:|---:|---:|---:|---:|"]
    for name, values in sorted(per_stage.items(), key=lambda kv: -statistics.mean(kv[1])):
        s = sorted(values)
        w.append(f"| {name} | {len(s)} | {statistics.median(s):.0f} | "
                 f"{statistics.mean(s):.0f} | {s[int(0.9 * (len(s) - 1))]:.0f} | {max(s):.0f} |")
    s = sorted(lat)
    w.append(f"| **total** | {len(s)} | {statistics.median(s):.0f} | {statistics.mean(s):.0f} | "
             f"{s[int(0.9 * (len(s) - 1))]:.0f} | {max(s):.0f} |")
    w.append("")

    w += ["## Summary", "", "| id | category | query | status | verdict | ms |",
          "|---|---|---|---|---|---:|"]
    for case, res, wall, ok, problems in rows:
        q = case.query.replace("|", "\\|")
        w.append(f"| {case.id} | {case.category} | {q[:60]} | `{res.status}` | "
                 f"{'OK' if ok else 'FAILED: ' + '; '.join(problems)} | {wall * 1000:.0f} |")
    w.append("")

    if ablation:
        w += ["## Ablations (cases with an expected article / table)", "",
              "| configuration | expected item retrieved | all expectations met | seconds |",
              "|---|---:|---:|---:|"]
        for a in ablation:
            w.append(f"| {a['label']} | {a['retrieved']}/{a['checked']} | "
                     f"{a['expectations_met']}/{a['checked']} | {a['seconds']} |")
        w.append("")

    w += ["## Per query", ""] + details
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(w) + "\n", encoding="utf-8")
    print(f"\n{ok_count}/{len(rows)} expectations met -> {out}")
    return 0 if ok_count == len(rows) else 2


if __name__ == "__main__":
    sys.exit(main())
