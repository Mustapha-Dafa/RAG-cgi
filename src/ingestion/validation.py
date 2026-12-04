"""Validation report and human review sample."""
from __future__ import annotations

import difflib
import random
import re
import statistics
from collections import Counter

from .config import Config
from .textutils import article_sort_key, fold


def _fmt_list(xs, n=60):
    xs = list(xs)
    s = ", ".join(map(str, xs[:n]))
    return s + (f", ... (+{len(xs) - n})" if len(xs) > n else "")


def _pct(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, int(q * (len(v) - 1)))] if v else 0


def title_similarity(a: str, b: str) -> float:
    fa = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", fold(a))).strip()
    fb = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", fold(b))).strip()
    if min(len(fa), len(fb)) >= 15 and (fa.startswith(fb) or fb.startswith(fa)):
        return 1.0          # one title is a truncation of the other (TOC titles are often cut)
    return difflib.SequenceMatcher(None, fa, fb).ratio()


def validate(ctx: dict, cfg: Config) -> tuple[str, dict]:
    """ctx: everything produced by the pipeline. Returns (report text, numbers)."""
    recs = ctx["articles"]
    toc = ctx["toc_articles"]
    L: list[str] = []
    add = L.append
    nums: dict = {}

    add("=" * 78)
    add(f"RAPPORT DE VALIDATION - corpus {cfg.edition}")
    add("=" * 78)
    add(f"Source : {ctx['source']}  ({ctx['n_pages']} pages)")
    add(f"Sommaire : {ctx['toc_source']}  pages {ctx['zones']['toc']}")
    add(f"Tableaux de référence : {ctx['tables_source']}")
    add("Zones détectées (pages PDF, 1-based) : " +
        "; ".join(f"{k}={v}" for k, v in ctx["zones"].items()))

    # ---- page numbering ----------------------------------------------------
    add("\n## 1. Numérotation des pages")
    offs = Counter(ctx["folio_offsets"].values())
    add(f"Décalage page PDF - folio imprimé (pages du code et des annexes) : {dict(offs)}")
    odd = [p for p, o in ctx["folio_offsets"].items() if o != cfg.expected_page_offset]
    add(f"Pages dont le décalage diffère de {cfg.expected_page_offset} : {_fmt_list(odd)}")
    add(f"Pages sans folio détecté : {_fmt_list(ctx['pages_without_folio'])}")
    nums["page_offset"] = offs.most_common(1)[0][0] if offs else None

    # ---- text accounting ---------------------------------------------------
    add("\n## 2. Bilan du texte (caractères) - rien n'est supprimé sans être compté")
    acc = ctx["accounting"]
    for k, v in acc.items():
        add(f"  {k:<48} {v:>10,}".replace(",", " "))

    # ---- TOC comparison ----------------------------------------------------
    add("\n## 3. Comparaison avec la table des matières")
    got_ids = [r["id"] for r in recs]
    toc_ids = [e["id"] for e in toc]
    dup_toc = [a for a, c in Counter(toc_ids).items() if c > 1]
    missing = sorted(set(toc_ids) - set(got_ids), key=article_sort_key)
    extra = sorted(set(got_ids) - set(toc_ids), key=article_sort_key)
    add(f"Articles dans le sommaire : {len(toc_ids)} (uniques : {len(set(toc_ids))}, doublons : {dup_toc})")
    add(f"Articles détectés dans le corps : {len(got_ids)} (uniques : {len(set(got_ids))})")
    add(f"Absents du corpus mais dans le sommaire ({len(missing)}) : {_fmt_list(missing)}")
    add(f"Dans le corpus mais absents du sommaire ({len(extra)}) : {_fmt_list(extra)}")
    for a in extra:
        r = next(r for r in recs if r["id"] == a)
        add(f"    - {a}: p.{r['page_debut']} « {r['intitule'][:70]} » [{r['statut']}]")
    nums.update(toc_articles=len(set(toc_ids)), corpus_articles=len(got_ids),
                missing=len(missing), extra=len(extra))
    toc_by_id = {e["id"]: e for e in toc}
    page_diffs = []
    off = nums["page_offset"] if nums["page_offset"] is not None else cfg.expected_page_offset
    for r in recs:
        e = toc_by_id.get(r["id"])
        if e and e["page_imprimee"] is not None:
            d = r["page_debut"] - off - e["page_imprimee"]
            if d != 0:
                page_diffs.append((r["id"], e["page_imprimee"], r["page_debut"] - off, d))
    add(f"Pages : page imprimée du corpus (page PDF {off:+d}) comparée à la page du sommaire.")
    add(f"  Articles dont la page diffère ({len(page_diffs)}) : " +
        _fmt_list(f"{a} (sommaire {t}, corpus {c})" for a, t, c, _ in page_diffs))
    nums["page_diffs"] = len(page_diffs)
    tdiff = []
    for r in recs:
        e = toc_by_id.get(r["id"])
        if e:
            s = title_similarity(r["intitule"], e["titre"])
            if s < 0.85:
                tdiff.append((r["id"], round(s, 2), r["intitule"], e["titre"]))
    add(f"  Intitulés différents du sommaire (similarité < 0,85) : {len(tdiff)}")
    for a, s, t1, t2 in tdiff[:80]:
        add(f"    - {a} [{s}] corpus « {t1[:90]} »")
        add(f"      {' ' * len(a)}      sommaire « {t2[:90]} »")
    nums["title_diffs"] = len(tdiff)

    # hierarchy headings of the TOC must all be found among detected headings
    det = [(h["page"], re.sub(r"[^A-Z0-9]", "", fold(h["libelle"]))) for h in ctx["headings"]]
    det_all = "|".join(x for _, x in det)
    art_titles = "|".join(re.sub(r"[^A-Z0-9]", "", fold(r["intitule"])) for r in recs)
    not_found, as_title = [], []
    for e in ctx["toc_headings"]:
        key = re.sub(r"[^A-Z0-9]", "", fold(e["texte"]))
        if not key or key in det_all:
            continue
        if key in art_titles:
            as_title.append(e["texte"])      # fragment of a wrapped article title in the TOC
        else:
            not_found.append(f"{e['texte'][:80]} (p.{e['page_imprimee']})")
    add(f"Titres de hiérarchie du sommaire : {len(ctx['toc_headings'])} entrées ; retrouvés dans les titres "
        f"détectés : {len(ctx['toc_headings']) - len(not_found) - len(as_title)} ; fragments d'intitulés "
        f"d'articles coupés dans le sommaire : {len(as_title)} ; NON retrouvés : {len(not_found)}")
    for x in not_found:
        add(f"    - non retrouvé : {x}")
    lv = Counter(h["niveau"] for h in ctx["headings"])
    add("Titres détectés par niveau : " + ", ".join(f"{k}={lv[k]}" for k in
        ["livre", "partie", "titre", "sous_titre", "chapitre", "section", "paragraphe", "sous_paragraphe"]))
    nums["toc_headings_not_found"] = len(not_found)

    # ---- sequence -------------------------------------------------------------
    add("\n## 4. Séquence de numérotation")
    keys = [(r["id"], article_sort_key(r["id"])) for r in recs]
    back, gaps = [], []
    for (a, ka), (b, kb) in zip(keys, keys[1:]):
        if kb < ka:
            back.append(f"{a}->{b}")
        elif kb[0] - ka[0] > 1:
            missing_nums = [str(x) for x in range(ka[0] + 1, kb[0])]
            in_toc = [x for x in missing_nums if x in set(toc_ids)]
            gaps.append(f"{a}->{b} (manquants: {','.join(missing_nums)}; dont au sommaire: {in_toc or 'aucun'})")
    add(f"Retours en arrière ({len(back)}) : {_fmt_list(back)}")
    add(f"Sauts ({len(gaps)}) : {_fmt_list(gaps)}")
    nums.update(backward=len(back), gaps=len(gaps))

    # ---- statistics -------------------------------------------------------------
    add("\n## 5. Statistiques des articles")
    lengths = [len(r["texte"]) for r in recs]
    add(f"Longueur du texte (car.) : min={min(lengths)} p10={_pct(lengths, .1)} médiane={int(statistics.median(lengths))} "
        f"p90={_pct(lengths, .9)} max={max(lengths)} total={sum(lengths):,}".replace(",", " "))
    buckets = Counter()
    for n in lengths:
        b = "<100" if n < 100 else "100-499" if n < 500 else "500-1999" if n < 2000 else \
            "2000-9999" if n < 10000 else ">=10000"
        buckets[b] += 1
    add("Distribution : " + ", ".join(f"{k}: {buckets[k]}" for k in ["<100", "100-499", "500-1999", "2000-9999", ">=10000"]))
    empty = [r["id"] for r in recs if not r["texte"].strip()]
    short = [r["id"] for r in recs if len(r["texte"]) < cfg.min_article_chars and r["statut"] == "en vigueur"]
    huge = [(r["id"], len(r["texte"])) for r in recs if len(r["texte"]) > cfg.max_article_chars]
    add(f"Articles vides ({len(empty)}) : {_fmt_list(empty)}")
    add(f"Articles « en vigueur » de moins de {cfg.min_article_chars} car. ({len(short)}) : {_fmt_list(short)}")
    for a in short:
        r = next(r for r in recs if r["id"] == a)
        add(f"    - {a}: « {r['intitule'][:50]} » texte={r['texte'][:80]!r}")
    add(f"Articles de plus de {cfg.max_article_chars} car. ({len(huge)}) : {_fmt_list(f'{a} ({n})' for a, n in huge)}")
    nohier = [r["id"] for r in recs if not r["hierarchie"]]
    add(f"Articles sans hiérarchie ({len(nohier)}) : {_fmt_list(nohier)}")
    imp = Counter(i for r in recs for i in r["impot"])
    add("Impôt (un article peut en avoir plusieurs) : " + ", ".join(f"{k}={v}" for k, v in imp.most_common()))
    commun = [r["id"] for r in recs if r["impot"] == ["COMMUN"]]
    add(f"Articles sans impôt spécifique -> 'COMMUN' ({len(commun)}) (procédures, recouvrement, sanctions "
        f"communes...) : {_fmt_list(commun, 40)}")
    dom = Counter(r["domaine"] for r in recs)
    add("Domaine : " + ", ".join(f"{k}={v}" for k, v in dom.most_common()))
    st = Counter(r["statut"] for r in recs)
    add("Statut : " + ", ".join(f"{k}={v}" for k, v in st.items()))
    add(f"  Abrogés/réservés : {_fmt_list(r['id'] for r in recs if r['statut'] != 'en vigueur')}")
    multi = [r["id"] for r in recs if r["page_fin"] > r["page_debut"]]
    add(f"Articles sur plusieurs pages : {len(multi)}")
    no_par = [r["id"] for r in recs if r["statut"] == "en vigueur" and not any(p["label"] for p in r["paragraphes"])]
    add(f"Articles sans paragraphe numéroté (I., A-, 1°...) : {len(no_par)}")
    nums.update(empty=len(empty), short=len(short), huge=len(huge), no_hierarchy=len(nohier),
                statut=dict(st), multipage=len(multi))

    # ---- notes ------------------------------------------------------------------
    add("\n## 6. Notes de bas de page")
    ns = ctx["note_stats"]
    att = Counter(n["rattachement"] for r in recs for n in r["notes"])
    add(f"Notes extraites (toutes zones) : {ns['total']} ; numéros {ns['min']}..{ns['max']} ; "
        f"ruptures de séquence : {ns['seq_breaks']} ; doublons de numéro : {ns['dups']}")
    add(f"Notes rattachées aux articles du code : {sum(att.values())} -> " +
        ", ".join(f"{k}={v}" for k, v in att.items()))
    add(f"Notes rattachées aux annexes/préambule : {ctx['annex_notes']}")
    add(f"Notes non rattachées : {len(ctx['unattached_notes'])} {_fmt_list(ctx['unattached_notes'])}")
    add(f"Notes continuant sur la page suivante (sans numéro en tête de zone) : {ns['continuations']}")
    for k in ("appels_sans_note", "appels_multiples_meme_note", "appels_note_autre_page",
              "appels_sans_drapeau_exposant", "exposants_avant_appel", "exposants_numeriques_non_appels",
              "pages_notes_sans_filet", "filets_rejetes_sans_note"):
        add(f"  {k} : {ctx['stats'].get(k, 0)}")
    fb = [(r["id"], n["marqueur"]) for r in recs for n in r["notes"] if n["rattachement"].startswith("par_defaut")]
    add(f"  Notes rattachées par défaut (sans appel trouvé) : {_fmt_list(f'{a}:{m}' for a, m in fb)}")
    nums.update(notes_total=ns["total"], notes_marker=att.get("marqueur", 0) + att.get("marqueur_titre_hierarchie", 0),
                notes_fallback=sum(v for k, v in att.items() if k.startswith("par_defaut")),
                notes_unattached=len(ctx["unattached_notes"]))

    # ---- tables -----------------------------------------------------------------
    add("\n## 7. Tableaux")
    bt = [(r["id"], t["pages"], len(t["lignes"]), len(t["lignes"][0])) for r in recs for t in r["tableaux"]]
    add(f"Tableaux dans les articles : {len(bt)} (multi-pages : {sum(1 for r in recs for t in r['tableaux'] if t['multi_pages'])})")
    for a, p, nr, nc in bt:
        add(f"    - article {a}, pages {p}, {nr} lignes x {nc} colonnes")
    add(f"Détections find_tables rejetées (fonds blancs sans filets) : {ctx['stats'].get('tableaux_rejetes_sans_filets', 0)}")
    add(f"Tableaux hors article (orphelins) : {ctx['orphan_tables']}")
    add(f"Tableaux dans les annexes : {ctx['annex_tables']}")
    add(f"Tableaux de référence : {len(ctx['ref_tables'])}")
    for t in ctx["ref_tables"]:
        add(f"    - {t['id']} « {t['titre'][:80]} » pages {t['pages']} (imprimées {t['pages_imprimees']}) "
            f"{t['nb_lignes']} lignes x {len(t['entetes'])} col. [{t['mode_extraction']}]"
            + (" MULTI-PAGES" if t["multi_pages"] else ""))
    if ctx["ref_unparsed"]:
        add(f"  Lignes non reconnues dans les tableaux de référence : {ctx['ref_unparsed']}")
    if ctx.get("ref_tables_check"):
        add(f"  Contrôle : {ctx['ref_tables_check']}")
    nums.update(body_tables=len(bt), ref_tables=len(ctx["ref_tables"]))

    # ---- references -------------------------------------------------------------
    add("\n## 8. Renvois")
    known = set(got_ids)
    allr = [x for r in recs for x in r["renvois"]]
    unknown = Counter(x for x in allr if x not in known)
    add(f"Renvois extraits : {len(allr)} ; articles avec renvois : {sum(1 for r in recs if r['renvois'])}")
    add(f"Renvois vers des ids inexistants ({sum(unknown.values())}) : " +
        _fmt_list(f"{k}×{v}" for k, v in unknown.most_common()))

    # ---- orphans / anomalies ---------------------------------------------------
    add("\n## 9. Lignes hors article, anomalies")
    add(f"Lignes du code hors article (après un titre, avant l'article suivant) : {len(ctx['orphans'])}")
    for p, t in ctx["orphans"][:60]:
        add(f"    - p{p}: {t[:100]!r}")
    add(f"Lignes de préambule avant le Livre premier (-> annexes.jsonl, id 'preambule') : {ctx['preamble_lines']}")
    add(f"Sous-titres non numérotés reconnus (niveau sous_paragraphe) : {ctx['stats'].get('sous_titres_non_numerotes', 0)}")
    add(f"Doublons d'id d'article : {ctx['stats'].get('doublons_id', 0)}")
    for a in ctx["anomalies"][:40]:
        add(f"    - {a}")
    add(f"Césures/tirets en fin de ligne : " + ", ".join(f"{k}={v}" for k, v in ctx["joiner_stats"].items()))

    # ---- annexes ------------------------------------------------------------------
    add("\n## 10. Annexes (hors articles du code, fichier annexes.jsonl)")
    add(f"Documents détectés : {len(ctx['annexes'])} (dont préambule) ; entrées d'annexes au sommaire : {ctx['toc_annex_count']}")
    kinds = Counter(a["type"] for a in ctx["annexes"])
    add("Types : " + ", ".join(f"{k}={v}" for k, v in kinds.items()))
    nums.update(annex_docs=len(ctx["annexes"]))
    return "\n".join(L) + "\n", nums


def write_review(recs: list[dict], path, cfg: Config):
    rnd = random.Random(cfg.review_seed)
    picks, why = [], {}

    def take(cands, n, reason):
        cands = [r for r in cands if r["id"] not in why]
        for r in rnd.sample(cands, min(n, len(cands))):
            why[r["id"]] = reason
            picks.append(r)
    c = cfg.review_counts
    take([r for r in recs if r["tableaux"]], c["tableaux"], "tableau")
    take([r for r in recs if r["notes"]], c["notes"], "notes")
    take([r for r in recs if "-" in r["id"]], c["suffixe"], "suffixe")
    take([r for r in recs if r["page_fin"] > r["page_debut"]], c["multi-pages"], "multi-pages")
    take([r for r in recs if r["statut"] != "en vigueur"], c["abrogé"], "abrogé/réservé")
    take(recs, c["aléatoire"], "aléatoire")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# Échantillon de relecture — {cfg.edition}\n\n")
        f.write("Comparer chaque article avec les pages PDF indiquées (texte, notes, tableaux, intitulé, "
                "hiérarchie). Le résultat de la relecture est consigné dans NOTES.md.\n\n")
        for r in sorted(picks, key=lambda r: article_sort_key(r["id"])):
            f.write(f"## Article {r['article']} — {r['intitule']}\n\n")
            f.write(f"- motif de sélection : {why[r['id']]}\n- pages PDF {r['page_debut']}–{r['page_fin']} "
                    f"(imprimées {r['page_imprimee_debut']}–{r['page_imprimee_fin']})\n"
                    f"- impôt : {', '.join(r['impot'])} | domaine : {r['domaine']} | statut : {r['statut']}\n"
                    f"- hiérarchie : {' > '.join(r['hierarchie'])}\n"
                    f"- paragraphes : {', '.join(p['chemin'] for p in r['paragraphes'] if p['label']) or '-'}\n"
                    f"- renvois : {', '.join(r['renvois']) or '-'}\n\n")
            f.write("```text\n" + r["texte"] + "\n```\n\n")
            for n in r["notes"]:
                f.write(f"> [^{n['marqueur']}] (p.{n['page']}, {n['rattachement']}) {n['texte']}\n>\n")
            f.write("\n---\n\n")
    return picks
