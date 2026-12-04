"""Validation checks, statistics, reports and review sample for the chunks."""
from __future__ import annotations

import random
import statistics
from collections import Counter

from .config import ChunkConfig


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(q * (len(v) - 1)))] if v else 0


def tok_stats(values) -> dict:
    v = list(values)
    if not v:
        return {"n": 0, "mean": 0, "median": 0, "p95": 0, "max": 0, "min": 0}
    return {"n": len(v), "min": min(v), "mean": round(statistics.mean(v), 1), "median": int(statistics.median(v)),
            "p95": pct(v, .95), "max": max(v)}


# ----------------------------------------------------------------------------------
# Checks
# ----------------------------------------------------------------------------------
def run_checks(chunks: list[dict], parents: list[dict], cfg: ChunkConfig, strategy: str) -> dict:
    by_parent: dict[tuple, list[dict]] = {}
    for c in chunks:
        by_parent.setdefault((c["corpus"], c["parent_id"]), []).append(c)
    pmap = {(p["corpus"], p["parent_id"]): p for p in parents}
    r: dict = {}

    # offsets + losslessness
    bad_off, not_lossless = [], []
    for key, cs in by_parent.items():
        T = pmap[key]["texte"]
        cover = bytearray(len(T))
        for c in cs:
            body = c["texte"][c["synthetic_header_chars"]:]
            if T[c["char_start"]:c["char_end"]] != body:
                bad_off.append(c["chunk_id"])
            for i in range(c["char_start"], c["char_end"]):
                cover[i] = 1
        missing = sum(1 for i, ch in enumerate(T) if not cover[i] and not ch.isspace())
        if missing:
            not_lossless.append((key[1], missing))
    r["offsets_ko"], r["lossless_ko"] = bad_off, not_lossless

    # empty / size
    r["empty"] = [c["chunk_id"] for c in chunks if not c["texte"].strip()]
    r["over_max"] = [(c["chunk_id"], c["n_tokens"], c["oversize_unsplittable"]) for c in chunks
                     if c["n_tokens"] > cfg.max_tokens]
    r["over_max_ctx"] = sum(1 for c in chunks if c["n_tokens_contextuel"] > cfg.max_tokens)
    r["ctx_over_512"] = sum(1 for c in chunks if c["n_tokens_contextuel"] > 512)
    r["under_min_in_split"] = [(c["chunk_id"], c["n_tokens"]) for c in chunks
                               if c["n_tokens"] < cfg.min_tokens and c["n_chunks_in_parent"] > 1
                               and c["chunk_type"] != "table_row" and c["corpus"] != "table"]
    r["under_min_single"] = sum(1 for c in chunks if c["n_tokens"] < cfg.min_tokens
                                and c["n_chunks_in_parent"] == 1)

    # notes
    unattached, multi = [], []
    for key, cs in by_parent.items():
        p = pmap[key]
        seen = Counter(n["marqueur"] for c in cs for n in c["notes"])
        for n in p["notes"]:
            k = seen.get(n["marqueur"], 0)
            if k == 0:
                unattached.append((key[1], n["marqueur"]))
            elif k > 1:
                multi.append((key[1], n["marqueur"]))
    r["notes_unattached"], r["notes_multi"] = unattached, multi
    r["notes_total"] = sum(len(pmap[k]["notes"]) for k in by_parent)
    r["notes_article_level"] = sum(1 for c in chunks for n in c["notes"] if n["rattachement_chunk"] == "article_level")

    # ids / chain
    ids = [c["chunk_id"] for c in chunks]
    r["dup_ids"] = [i for i, k in Counter(ids).items() if k > 1]
    chain_ko, count_ko = [], []
    for key, cs in by_parent.items():
        for i, c in enumerate(cs):
            if c["chunk_index"] != i or c["n_chunks_in_parent"] != len(cs):
                count_ko.append(c["chunk_id"])
            if c["prev_chunk_id"] != (cs[i - 1]["chunk_id"] if i else None) or \
                    c["next_chunk_id"] != (cs[i + 1]["chunk_id"] if i + 1 < len(cs) else None):
                chain_ko.append(c["chunk_id"])
    r["chain_ko"], r["count_ko"] = chain_ko, count_ko
    # every indexed parent has chunks
    r["indexed_without_chunks"] = [k[1] for k, p in pmap.items() if p["indexed"] and k not in by_parent]
    return r


# ----------------------------------------------------------------------------------
# Statistics
# ----------------------------------------------------------------------------------
def stats_of(chunks: list[dict], parents: list[dict]) -> dict:
    cg = [c for c in chunks if c["corpus"] == "cgi"]
    per_parent = Counter(c["parent_id"] for c in cg)
    split = {k: v for k, v in per_parent.items() if v > 1}
    return {
        "n_chunks": len(chunks), "tok_all": tok_stats(c["n_tokens"] for c in chunks),
        "tok_cgi": tok_stats(c["n_tokens"] for c in cg),
        "ctx_cgi": tok_stats(c["n_tokens_contextuel"] for c in cg),
        "n_cgi": len(cg), "n_split": len(split), "split": split,
        "by_corpus": Counter(c["corpus"] for c in chunks),
        "by_type": Counter(c["chunk_type"] for c in chunks),
        "by_impot": Counter(i for c in chunks for i in (c["impot"] or ["(aucun)"])),
        "by_method": Counter(c["split_method"] for c in chunks),
    }


def _fmt(v):
    return ", ".join(f"{k}={n}" for k, n in sorted(v.items(), key=lambda kv: (-kv[1], str(kv[0]))))


def input_analysis(parents: list[dict], cfg: ChunkConfig, ntok) -> list[str]:
    L = []
    live = [p for p in parents if p["corpus"] == "cgi" and p["indexed"]]
    t = [p["n_tokens"] for p in live]
    s = tok_stats(t)
    L.append(f"Articles CGI en vigueur : {len(live)} ; tokens min={s['min']} médiane={s['median']} "
             f"moyenne={s['mean']} p95={s['p95']} max={s['max']}")
    L.append("Articles au-dessus de chaque seuil : " + ", ".join(f"> {x}: {sum(v > x for v in t)}"
                                                                 for x in (400, 512, 600, 800, 1000, 1200)))
    pt = [ntok(q["texte"]) for p in live for q in p["paragraphes"]]
    s = tok_stats(pt)
    L.append(f"Paragraphes (entrées plates de l'étape 1) : {len(pt)} ; tokens médiane={s['median']} "
             f"p95={s['p95']} max={s['max']}")
    L.append(f"Articles avec paragraphes étiquetés : {sum(1 for p in live if any(q['label'] for q in p['paragraphes']))}"
             f" ; avec tableaux : {sum(1 for p in live if p['tableaux'])} ; avec notes : "
             f"{sum(1 for p in live if p['notes'])}")
    ann = [p for p in parents if p["corpus"] == "annexe"]
    L.append(f"Annexes : {len(ann)} documents ({sum(1 for p in ann if p['indexed'])} indexés) ; tokens médiane="
             f"{tok_stats(p['n_tokens'] for p in ann if p['indexed'])['median']} max="
             f"{tok_stats(p['n_tokens'] for p in ann if p['indexed'])['max']} ; documents avec structure détectée : "
             f"{sum(1 for p in ann if p.get('structure_detectee'))}")
    return L


def write_report(path, strategy, cfg, counter, chunks, parents, checks, allstats, anomalies, stats_extra,
                 analysis_lines):
    st = allstats[strategy]
    L = []
    add = L.append
    add("=" * 78)
    add(f"RAPPORT DE DÉCOUPAGE - stratégie « {strategy} » - {cfg.edition}")
    add("=" * 78)
    add(f"MAX_TOKENS={cfg.max_tokens}  MIN_TOKENS={cfg.min_tokens}  overlap={cfg.overlap_sentences} phrase "
        f"(≤ {cfg.overlap_max_tokens} tokens, découpes par phrases uniquement)")
    add(f"Tokenizer : {counter.name}")
    add("Tokenizer EXACT : " + ("oui" if counter.exact else "NON -> " + counter.note))

    add("\n## 1. Entrées (étape 1)")
    L.extend(analysis_lines)

    add("\n## 2. Résultat")
    add(f"Chunks : {st['n_chunks']}  ({_fmt(st['by_corpus'])})")
    add(f"Par type : {_fmt(st['by_type'])}")
    add(f"Par méthode : {_fmt(st['by_method'])}")
    add(f"Par impôt (un chunk peut en compter plusieurs) : {_fmt(st['by_impot'])}")
    t = st["tok_all"]
    add(f"Tokens du texte brut (tous) : min={t['min']} moyenne={t['mean']} médiane={t['median']} p95={t['p95']} max={t['max']}")
    t = st["tok_cgi"]
    add(f"Tokens du texte brut (CGI)  : min={t['min']} moyenne={t['mean']} médiane={t['median']} p95={t['p95']} max={t['max']}")
    t = st["ctx_cgi"]
    add(f"Tokens du texte contextuel (CGI, ce qui sera embeddé) : moyenne={t['mean']} médiane={t['median']} "
        f"p95={t['p95']} max={t['max']} ; chunks dont le contextuel dépasse MAX_TOKENS : {checks['over_max_ctx']}")
    add(f"  (le contextuel ajoute l'en-tête de hiérarchie et les notes. Fenêtre du modèle d'embedding : "
        f"bge-m3 = 8192 tokens -> aucun problème ; multilingual-e5-large = 512 tokens -> "
        f"{checks['ctx_over_512']} chunks seraient tronqués, relancer avec --max-tokens 350 si ce modèle est retenu)")
    live = [p for p in parents if p["corpus"] == "cgi" and p["indexed"]]
    add(f"Articles CGI indexés : {len(live)} ; scindés : {st['n_split']} ; chunks issus d'articles scindés : "
        f"{sum(st['split'].values())}")

    add("\n## 3. Contrôles")
    def ok(flag): return "OK " if flag else "KO "
    add(f"{ok(not checks['offsets_ko'])}Offsets parent.texte[char_start:char_end] == texte : "
        f"{len(chunks) - len(checks['offsets_ko'])}/{len(chunks)} ; écarts : {checks['offsets_ko'][:20]}")
    add(f"{ok(not checks['lossless_ko'])}Sans perte (couverture de 100 % du texte non blanc) : "
        f"articles en échec : {checks['lossless_ko'][:20]}")
    add(f"{ok(not checks['empty'])}Chunks vides : {len(checks['empty'])}")
    om = checks["over_max"]
    if strategy == "article":
        add(f"INFO Chunks > MAX_TOKENS ({len(om)}) : voulu par la stratégie de référence (aucun découpage) ; "
            f"les 10 plus gros : {[(a, b) for a, b, _ in sorted(om, key=lambda x: -x[1])[:10]]}")
    else:
        add(f"{ok(all(u for _, _, u in om))}Chunks > MAX_TOKENS : {len(om)} ; tous insécables ? "
            f"{all(u for _, _, u in om)} ; liste : {om[:20]}")
    add(f"INFO Chunks < MIN_TOKENS restants dans des parents scindés : {len(checks['under_min_in_split'])} "
        f"{checks['under_min_in_split'][:15]} ; chunks uniques sous MIN (petits articles entiers) : "
        f"{checks['under_min_single']}")
    add(f"{ok(not checks['notes_unattached'] and not checks['notes_multi'])}Notes : {checks['notes_total']} notes des "
        f"parents indexés ; non rattachées : {checks['notes_unattached'][:15]} ; rattachées plusieurs fois : "
        f"{checks['notes_multi'][:15]} ; rattachées au niveau article (appel dans un titre) : "
        f"{checks['notes_article_level']}")
    add(f"{ok(not checks['dup_ids'])}chunk_id uniques : {len(chunks) - len(checks['dup_ids'])}/{len(chunks)} ; "
        f"doublons : {checks['dup_ids'][:10]}")
    add(f"{ok(not checks['chain_ko'])}Chaînage prev/next : anomalies {checks['chain_ko'][:10]} ; "
        f"{ok(not checks['count_ko'])}chunk_index / n_chunks_in_parent : anomalies {checks['count_ko'][:10]}")
    add(f"{ok(not checks['indexed_without_chunks'])}Parents indexés sans chunk : {checks['indexed_without_chunks']}")
    for k, v in stats_extra.items():
        add(f"INFO {k} : {v}")

    add("\n## 4. Les 10 plus gros articles et leur découpage")
    big = sorted(live, key=lambda p: -p["n_tokens"])[:10]
    by_parent = {}
    for c in chunks:
        if c["corpus"] == "cgi":
            by_parent.setdefault(c["parent_id"], []).append(c)
    for p in big:
        cs = by_parent.get(p["parent_id"], [])
        toks = [c["n_tokens"] for c in cs]
        add(f"  - art. {p['id']} : {p['n_tokens']} tokens -> {len(cs)} chunks (tokens min={min(toks)} "
            f"méd={int(statistics.median(toks))} max={max(toks)}) ; méthodes : {_fmt(Counter(c['split_method'] for c in cs))}")

    add("\n## 5. Parents exclus du découpage (listés pour l'accès direct)")
    ex = [p for p in parents if not p["indexed"]]
    add(f"{len(ex)} parents exclus (aucun chunk), portant {sum(len(p['notes']) for p in ex)} notes de bas de page "
        f"(conservées dans parents.jsonl) : ")
    for p in ex:
        add(f"  - {p['corpus']}:{p['id']} ({p['excluded_reason']}) p.{p['page_debut']}"
            + (f" « {p['intitule'][:50]} »" if p['corpus'] == 'cgi' else ""))

    add("\n## 6. Comparaison des stratégies")
    add(f"{'stratégie':<14}{'chunks':>8}{'cgi':>7}{'tok moy':>9}{'tok méd':>9}{'tok p95':>9}{'tok max':>9}{'scindés':>9}")
    for s in cfg.strategies:
        a = allstats[s]
        t = a["tok_cgi"]
        add(f"{s:<14}{a['n_chunks']:>8}{a['n_cgi']:>7}{t['mean']:>9}{t['median']:>9}{t['p95']:>9}{t['max']:>9}{a['n_split']:>9}")
    add("(tokens = texte brut des chunks CGI ; « scindés » = articles CGI en plusieurs chunks)")

    add("\n## 7. Anomalies / remarques")
    for a in anomalies[:80]:
        add(f"  - {a}")
    if not anomalies:
        add("  aucune")
    path.write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    return "\n".join(L)


# ----------------------------------------------------------------------------------
# Review sample
# ----------------------------------------------------------------------------------
def write_review(path, chunks, parents, cfg: ChunkConfig, strategy: str):
    rnd = random.Random(cfg.review_seed)
    chosen: dict[str, str] = {}
    out: list[dict] = []

    def take(cands, n, why):
        cands = [c for c in cands if c["chunk_id"] not in chosen]
        for c in (cands if len(cands) <= n else rnd.sample(cands, n)):
            chosen[c["chunk_id"]] = why
            out.append(c)
    cg = [c for c in chunks if c["corpus"] == "cgi"]
    per = Counter(c["parent_id"] for c in cg)
    pmap = {(p["corpus"], p["parent_id"]): p for p in parents}
    big = sorted([p for p in parents if p["corpus"] == "cgi" and p["indexed"]], key=lambda p: -p["n_tokens"])
    q = cfg.review_quota
    take([next(c for c in cg if c["parent_id"] == p["parent_id"]) for p in big[:q["plus gros article"]]],
         q["plus gros article"], "plus gros article (1er chunk)")
    take([c for c in cg if per[c["parent_id"]] > 1], q["article scindé"], "chunk d'un article scindé")
    take([c for c in cg if c["split_method"] == "merged"], q["fusion"], "fusion de petits paragraphes")
    take([c for c in chunks if c["overlap"]], q["chevauchement"], "chevauchement d'une phrase")
    take([c for c in chunks if c["synthetic_header"]], q["tableau scindé"], "tableau scindé (en-tête répété)")
    take([c for c in chunks if c["notes"]], q["notes"], "chunk avec notes")
    take([c for c in chunks if c["chunk_type"] == "lead_in"], q["lead-in"], "lead-in")
    take([c for c in chunks if c["corpus"] == "annexe"], q["annexe"], "annexe")
    take([c for c in chunks if c["chunk_type"] == "table"], q["tableau de référence"], "tableau de référence")
    take([c for c in chunks if c["chunk_type"] == "table_row"], q["ligne de tableau"], "ligne de tableau")
    take(chunks, q["aléatoire"], "aléatoire")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"# Échantillon de relecture des chunks — stratégie {strategy}\n\n")
        for c in out:
            f.write(f"## `{c['chunk_id']}` — {chosen[c['chunk_id']]}\n\n")
            f.write(f"- type : {c['chunk_type']} | méthode : {c['split_method']} | tokens : {c['n_tokens']} "
                    f"(contextuel {c['n_tokens_contextuel']}) | chunk {c['chunk_index'] + 1}/{c['n_chunks_in_parent']}\n")
            f.write(f"- offsets : [{c['char_start']}:{c['char_end']}] | label : {c['paragraph_label']} | "
                    f"renvois : {', '.join(c['renvois']) or '-'} | notes : {len(c['notes'])}\n")
            if c["synthetic_header"]:
                f.write("- ⚠ en-tête de tableau répété (synthetic_header)\n")
            f.write("\nTexte contextuel (embeddé) :\n\n```text\n" + c["texte_contextuel"] + "\n```\n\n---\n\n")
