"""Parents -> chunk records (both strategies). Deterministic, no I/O."""
from __future__ import annotations

import re
from collections import Counter

from ingestion.textutils import article_sort_key, extract_renvois

from .config import ChunkConfig
from .splitter import Piece, Splitter, Unit, drop_false_labels, nodes_from_annex, nodes_from_cgi

_MARKER = "[^{}]"


# ----------------------------------------------------------------------------------
# Parents
# ----------------------------------------------------------------------------------
def md_escape(c) -> str:
    return str(c or "").replace("|", "\\|").replace("\n", " ").strip()


def table_markdown(entetes, lignes) -> str:
    w = len(entetes)
    out = ["| " + " | ".join(md_escape(h) for h in entetes) + " |", "|" + "---|" * w]
    for r in lignes:
        r = list(r) + [""] * (w - len(r))
        out.append("| " + " | ".join(md_escape(c) for c in r[:w]) + " |")
    return "\n".join(out)


def build_parents(articles, annexes, tables, cfg: ChunkConfig, ntok) -> list[dict]:
    parents = []
    for a in articles:
        live = a["statut"] == "en vigueur" and bool(a["texte"].strip())
        reason = None if live else ("statut: " + a["statut"] if a["statut"] != "en vigueur" else "texte vide")
        parents.append({
            "parent_id": a["id"], "corpus": "cgi", "id": a["id"], "article": a["article"], "intitule": a["intitule"],
            "hierarchie": a["hierarchie"], "impot": a["impot"], "domaine": a.get("domaine"), "statut": a["statut"],
            "page_debut": a["page_debut"], "page_fin": a["page_fin"],
            "page_imprimee_debut": a["page_imprimee_debut"], "page_imprimee_fin": a["page_imprimee_fin"],
            "texte": a["texte"], "paragraphes": a["paragraphes"], "tableaux": a["tableaux"], "notes": a["notes"],
            "renvois": a["renvois"], "n_tokens": ntok(a["texte"]), "indexed": live, "excluded_reason": reason})
    for x in annexes:
        live = bool(x["texte"].strip())
        nodes, anomalies = nodes_from_annex(x["texte"]) if live else ([], [])
        parents.append({
            "parent_id": x["id"], "corpus": "annexe", "id": x["id"], "type": x["type"], "intitule": x["titre"],
            "hierarchie": ["Annexes", x["titre"]], "impot": [], "statut": None,
            "page_debut": x["page_debut"], "page_fin": x["page_fin"],
            "page_imprimee_debut": x["page_imprimee_debut"], "page_imprimee_fin": x["page_imprimee_fin"],
            "texte": x["texte"], "tableaux": x["tableaux"], "notes": x["notes"], "renvois": x["renvois_cgi"],
            "structure_detectee": [{"label": n.label, "niveau": n.level, "chemin": n.chemin,
                                    "char_start": n.start, "char_end": n.end} for n in nodes],
            "anomalies_structure": anomalies, "n_tokens": ntok(x["texte"]), "indexed": live,
            "excluded_reason": None if live else "texte vide (page de garde)"})
    for t in tables:
        md = table_markdown(t["entetes"], t["lignes"])
        head = f"{t['titre']}\n\n{md}"
        texte = head + "\n\n" + "\n".join(t["texte_lignes"])
        pi = t["pages_imprimees"]
        parents.append({
            "parent_id": t["id"], "corpus": "table", "id": t["id"], "intitule": t["titre"], "hierarchie": [],
            "impot": [], "statut": None, "page_debut": pi[0] - 1, "page_fin": pi[-1] - 1,
            "page_imprimee_debut": pi[0], "page_imprimee_fin": pi[-1],
            "texte": texte, "tableaux": [], "notes": [], "renvois": [], "entetes": t["entetes"], "lignes": t["lignes"],
            "texte_lignes": t["texte_lignes"], "markdown": md, "table_head_end": len(head), "csv": t["csv"],
            "multi_pages": t["multi_pages"], "n_tokens": ntok(texte), "indexed": True, "excluded_reason": None})
    return parents


# ----------------------------------------------------------------------------------
# Chunk records
# ----------------------------------------------------------------------------------
def header_line(p: dict, label: str | None, cfg: ChunkConfig) -> str:
    if p["corpus"] == "cgi":
        h = f"{cfg.edition} | {', '.join(p['impot'])} | {' > '.join(p['hierarchie'])} | Article {p['article']}"
        if p["intitule"]:
            h += f" - {p['intitule']}"
    elif p["corpus"] == "annexe":
        h = f"{cfg.edition} | Annexe ({p['type']}) | {p['intitule']}"
    else:
        h = f"{cfg.edition} | Tableau de référence | {p['intitule']}"
    return h + (f" | § {label}" if label else "")


def contextual(p, label, texte, notes, cfg) -> str:
    out = header_line(p, label, cfg) + "\n\n" + texte
    if notes:
        out += "\n\nNotes :\n" + "\n".join(f"[^{n['marqueur']}] {n['texte']}" for n in notes)
    return out


def chunk_renvois(p: dict, texte: str, whole: bool) -> list[str]:
    if whole:
        return list(p["renvois"])
    ids, ranges = extract_renvois(texte, p.get("id") if p["corpus"] == "cgi" else None)
    keep = set(ids)
    for a, b in ranges:
        lo, hi = article_sort_key(a), article_sort_key(b)
        keep |= {r for r in p["renvois"] if lo <= article_sort_key(r) <= hi}
    return [r for r in p["renvois"] if r in keep]


def piece_text(T: str, pc: Piece) -> tuple[str, int]:
    """(chunk text, length of the synthetic header prefix)."""
    s = T[pc.start:pc.end]
    if pc.header:
        return pc.header + "\n" + s, len(pc.header) + 1
    return s, 0


def attach_notes(p: dict, pieces: list[Piece], stats: Counter) -> list[list[dict]]:
    """Each note goes to the piece whose core span contains its marker; a note without
    marker in the text (call in a heading/title) goes to the first piece (flagged)."""
    T = p["texte"]
    out: list[list[dict]] = [[] for _ in pieces]
    for n in p["notes"]:
        pos = T.find(_MARKER.format(n["marqueur"]))
        owner, how = 0, "article_level"
        if pos >= 0:
            for i, pc in enumerate(pieces):
                if pc.core_start <= pos < pc.core_end or (pc.header and pc.start <= pos < pc.end):
                    owner, how = i, "marqueur"
                    break
            else:
                stats["marqueur_hors_cœur"] += 1
        else:
            stats["notes_sans_marqueur_dans_texte"] += 1
        out[owner].append({**n, "rattachement_chunk": how})
    return out


def _label(pc: Piece) -> str | None:
    return pc.labels[0] if pc.labels else None


def make_cgi_like(p: dict, pieces: list[Piece], cfg: ChunkConfig, stats: Counter) -> list[dict]:
    corpus = p["corpus"]
    T = p["texte"]
    notes_by = attach_notes(p, pieces, stats)
    counters: Counter = Counter()
    chunks = []
    for i, pc in enumerate(pieces):
        counters[pc.group] += 1
        texte, hlen = piece_text(T, pc)
        label = _label(pc)
        whole = len(pieces) == 1
        notes = notes_by[i]
        c = {
            "chunk_id": f"{corpus}:{p['id']}:p{pc.group}:c{counters[pc.group]}",
            "parent_id": p["parent_id"], "corpus": corpus,
            "chunk_type": pc.kind if not (pc.kind == "article" and corpus == "annexe") else "article",
            "article": p.get("article"), "intitule": p["intitule"], "hierarchie": p["hierarchie"],
            "impot": p["impot"], "statut": p["statut"],
            "page_debut": p["page_debut"], "page_fin": p["page_fin"],
            "page_imprimee_debut": p["page_imprimee_debut"], "page_imprimee_fin": p["page_imprimee_fin"],
            "paragraph_label": label, "paragraph_labels": list(pc.labels),
            "renvois": chunk_renvois(p, texte, whole),
            "texte": texte, "char_start": pc.start, "char_end": pc.end,
            "synthetic_header": bool(pc.header), "synthetic_header_chars": hlen,
            "notes": notes,
            "split_method": pc.method, "overlap": pc.overlap, "oversize_unsplittable": pc.unsplittable,
        }
        if corpus == "annexe":
            c["annex_type"] = p["type"]
        chunks.append(c)
    return chunks


def make_table_chunks(p: dict, cfg: ChunkConfig, ntok) -> list[dict]:
    T = p["texte"]
    head_end = p["table_head_end"]
    md_start = len(p["intitule"]) + 2
    sp = Splitter(T, [], cfg, ntok)
    if sp.tok(0, head_end) <= cfg.max_tokens:
        tpieces = [Piece(0, head_end, 0, head_end, "table", 0, -1, [], method="whole")]
    else:
        u = Unit(md_start, head_end, 0, "table", 0)
        tpieces = sp.table_pieces(u, 0, -1, [], first_start=0)   # the title stays with the first piece
        tpieces[0].core_start = 0
    chunks = []
    for k, pc in enumerate(tpieces, 1):
        texte, hlen = piece_text(T, pc)
        chunks.append(_table_chunk(p, f"table:{p['id']}:p0:c{k}", "table", texte, pc.start, pc.end,
                                   bool(pc.header), hlen, cfg, row=None, method=pc.method,
                                   unsplittable=pc.unsplittable))
    pos = head_end + 2
    for i, (sentence, row) in enumerate(zip(p["texte_lignes"], p["lignes"])):
        vals = {h: v for h, v in zip(p["entetes"], row) if v}
        chunks.append(_table_chunk(p, f"table:{p['id']}:r{i + 1}", "table_row", sentence, pos, pos + len(sentence),
                                   False, 0, cfg, row=(i + 1, vals), method="row", unsplittable=False))
        pos += len(sentence) + 1
    return chunks


def _table_chunk(p, cid, ctype, texte, cs, ce, synth, hlen, cfg, row, method, unsplittable) -> dict:
    c = {
        "chunk_id": cid, "parent_id": p["parent_id"], "corpus": "table", "chunk_type": ctype,
        "article": None, "intitule": p["intitule"], "hierarchie": [], "impot": [], "statut": None,
        "page_debut": p["page_debut"], "page_fin": p["page_fin"],
        "page_imprimee_debut": p["page_imprimee_debut"], "page_imprimee_fin": p["page_imprimee_fin"],
        "paragraph_label": None, "paragraph_labels": [], "renvois": [],
        "texte": texte, "char_start": cs, "char_end": ce,
        "synthetic_header": synth, "synthetic_header_chars": hlen, "notes": [],
        "split_method": method, "overlap": False, "oversize_unsplittable": unsplittable,
    }
    if row:
        c["row_index"], c["row_values"] = row
    return c


# ----------------------------------------------------------------------------------
# One strategy
# ----------------------------------------------------------------------------------
def finalize(chunks: list[dict], p: dict, cfg: ChunkConfig, ntok) -> None:
    n = len(chunks)
    for i, c in enumerate(chunks):
        # a merged chunk advertises every label it covers ("§ I, II"), so that a query
        # naming any of them can match it
        label = ", ".join(c["paragraph_labels"]) or c["paragraph_label"]
        c["texte_contextuel"] = (contextual(p, label, c["texte"], c["notes"], cfg)
                                 if p["corpus"] != "table" else
                                 (f"{cfg.edition} | Tableau de référence\n\n{c['texte']}" if c["char_start"] == 0 else
                                  f"{cfg.edition} | Tableau de référence | {c['intitule']}\n\n{c['texte']}")
                                 if c["chunk_type"] == "table" else
                                 f"{cfg.edition} | Tableau de référence\n\n{c['texte']}")
        c["n_tokens"] = ntok(c["texte"])
        c["n_tokens_contextuel"] = ntok(c["texte_contextuel"])
        c["chunk_index"], c["n_chunks_in_parent"] = i, n
        c["prev_chunk_id"] = chunks[i - 1]["chunk_id"] if i else None
        c["next_chunk_id"] = chunks[i + 1]["chunk_id"] if i + 1 < n else None


def chunk_all(parents: list[dict], strategy: str, cfg: ChunkConfig, ntok) -> tuple[list[dict], Counter, list[str]]:
    stats: Counter = Counter()
    anomalies: list[str] = []
    all_chunks: list[dict] = []
    for p in parents:
        if not p["indexed"]:
            p["chunk_ids"] = []
            continue
        if p["corpus"] == "table":
            chunks = make_table_chunks(p, cfg, ntok)
        else:
            if p["corpus"] == "cgi":
                nodes = nodes_from_cgi(p["texte"], p["paragraphes"])
                if nodes is None:
                    anomalies.append(f"{p['id']}: paragraphes introuvables dans le texte -> découpe sans structure")
                    nodes = []
                nodes, dropped = drop_false_labels(p["texte"], nodes)
                for n in dropped:
                    stats["faux_paragraphes_ignorés"] += 1
                    anomalies.append(f"art. {p['id']}: {p['texte'][n.start:n.start + 40]!r} lu par l'étape 1 comme "
                                     f"paragraphe '{n.chemin}' (renvoi coupé en début de ligne) -> ignoré")
            else:
                nodes = nodes_from_annex(p["texte"])[0]
                nodes, dropped = drop_false_labels(p["texte"], nodes)
                for n in dropped:
                    stats["faux_paragraphes_ignorés"] += 1
                    anomalies.append(f"annexe {p['id']}: {p['texte'][n.start:n.start + 40]!r} lu comme "
                                     f"paragraphe '{n.chemin}' (renvoi coupé en début de ligne) -> ignoré")
                for a in p["anomalies_structure"]:
                    anomalies.append(f"annexe {p['id']}: {a}")
            sp = Splitter(p["texte"], nodes, cfg, ntok)
            pieces = sp.whole() if strategy == "article" else sp.segment()
            chunks = make_cgi_like(p, pieces, cfg, stats)
        finalize(chunks, p, cfg, ntok)
        p["chunk_ids"] = [c["chunk_id"] for c in chunks]
        all_chunks += chunks
    return all_chunks, stats, anomalies
