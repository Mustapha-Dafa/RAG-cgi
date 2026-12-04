"""Steps 3-4 on a synthetic corpus: index build, incremental rebuild, retrieve().

Everything runs with the ``hash`` embedding backend and the ``lexical`` reranker, so the
tests need no model download and no network. A few regression tests at the end run
against the real index when it exists (skipped otherwise).
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.retrieval.build_index import build_strategy, fingerprint  # noqa: E402
from src.retrieval.config import ExpansionConfig, RetrievalSettings  # noqa: E402
from src.retrieval.expand import expand  # noqa: E402
from src.retrieval.retrieve import Retriever  # noqa: E402
from src.retrieval.store import Corpus, chunk_hash  # noqa: E402
from src.retrieval.vectorstore import Hit, NumpyVectorStore  # noqa: E402

HIER = ["LIVRE PREMIER – REGLES D'ASSIETTE ET DE RECOUVREMENT",
        "TITRE PREMIER – L'IMPOT SUR LES SOCIETES"]


# ======================================================================================
# Synthetic step-2 output
# ======================================================================================
def chunk(cid, parent_id, texte, *, corpus="cgi", chunk_type="article", article=None,
          impot=("IS",), statut="en vigueur", label=None, n_tokens=None, intitule="Titre",
          char_start=0, index=0, total=1, renvois=()):
    n = n_tokens if n_tokens is not None else max(1, len(texte.split()))
    header = f"CGI 2026 | {'/'.join(impot)} | {' > '.join(HIER)} | Article {article or parent_id}"
    return {"chunk_id": cid, "parent_id": parent_id, "corpus": corpus, "chunk_type": chunk_type,
            "article": article or (parent_id if corpus == "cgi" else None),
            "intitule": intitule, "hierarchie": HIER if corpus == "cgi" else [],
            "impot": list(impot), "statut": statut, "page_debut": 10, "page_fin": 11,
            "page_imprimee_debut": 11, "page_imprimee_fin": 12, "paragraph_label": label,
            "paragraph_labels": [label] if label else [], "renvois": list(renvois),
            "texte": texte, "char_start": char_start, "char_end": char_start + len(texte),
            "synthetic_header": False, "synthetic_header_chars": 0, "notes": [],
            "split_method": "whole", "overlap": False, "oversize_unsplittable": False,
            "texte_contextuel": f"{header}\n\n{texte}", "n_tokens": n,
            "n_tokens_contextuel": n + 20, "chunk_index": index, "n_chunks_in_parent": total,
            "prev_chunk_id": None, "next_chunk_id": None}


def parent(pid, texte, *, corpus="cgi", article=None, impot=("IS",), statut="en vigueur",
           n_tokens=None, chunk_ids=(), paragraphes=(), notes=(), renvois=(), intitule="Titre",
           extra=None):
    rec = {"parent_id": pid, "corpus": corpus, "id": pid, "article": article or pid,
           "intitule": intitule, "hierarchie": HIER if corpus == "cgi" else [],
           "impot": list(impot), "domaine": "Assiette", "statut": statut, "page_debut": 10,
           "page_fin": 11, "page_imprimee_debut": 11, "page_imprimee_fin": 12, "texte": texte,
           "paragraphes": list(paragraphes), "tableaux": [], "notes": list(notes),
           "renvois": list(renvois),
           "n_tokens": n_tokens if n_tokens is not None else max(1, len(texte.split())),
           "indexed": bool(chunk_ids), "excluded_reason": None, "chunk_ids": list(chunk_ids)}
    rec.update(extra or {})
    return rec


LONG_LEAD = "Sont exonérés de l'impôt sur les sociétés :"
LONG_P1 = "I.- Au sens du présent article, on entend par société industrielle toute entité."
LONG_P2 = "II.- Le taux de l'impôt sur les sociétés est fixé à 20% du bénéfice net."
LONG_P3 = "III.- Les sociétés de services bénéficient d'un taux réduit de 15%."


def write_corpus(tmp_path: Path, strategy: str = "parent_child") -> Path:
    chunks = [
        chunk("cgi:1:p0:c1", "1", "L'impôt sur les sociétés s'applique aux produits.",
              article="premier", intitule="Définition", n_tokens=40),
        chunk("cgi:9-bis:p0:c1", "9-bis", "Les produits non imposables sont énumérés ci-après.",
              article="9 bis", intitule="Produits non imposables", n_tokens=50),
        chunk("cgi:19:p0:c1", "19", LONG_LEAD, chunk_type="lead_in", n_tokens=300,
              intitule="Taux d'imposition", char_start=0, index=0, total=4),
        chunk("cgi:19:p1:c1", "19", LONG_P1, chunk_type="paragraph", label="I", n_tokens=300,
              intitule="Taux d'imposition", char_start=50, index=1, total=4),
        chunk("cgi:19:p2:c1", "19", LONG_P2, chunk_type="paragraph", label="II", n_tokens=300,
              intitule="Taux d'imposition", char_start=130, index=2, total=4),
        chunk("cgi:19:p3:c1", "19", LONG_P3, chunk_type="paragraph", label="III", n_tokens=300,
              intitule="Taux d'imposition", char_start=210, index=3, total=4),
        chunk("cgi:73:p0:c1", "73", "Le taux de l'impôt sur le revenu est progressif.",
              impot=("IR",), intitule="Taux de l'impôt", n_tokens=60, renvois=("19",)),
        chunk("annexe:annexe-001:p0:c1", "annexe-001",
              "Décret relatif aux biens d'équipement exonérés de la taxe.",
              corpus="annexe", chunk_type="paragraph", impot=(), statut=None,
              intitule="Décret", n_tokens=70),
        chunk("table:ref-02:p0:c1", "ref-02", "TAUX DE CHANGE | Année | Devise | Cours",
              corpus="table", chunk_type="table", impot=(), statut=None,
              intitule="TAUX DE CHANGE", n_tokens=30, index=0, total=3),
        chunk("table:ref-02:r1", "ref-02", "TAUX DE CHANGE — Année: 2020; Devise: 1 Euro; "
                                           "Cours en dirhams (DH): 10,816",
              corpus="table", chunk_type="table_row", impot=(), statut=None,
              intitule="TAUX DE CHANGE", n_tokens=35, index=1, total=3),
        chunk("table:ref-02:r2", "ref-02", "TAUX DE CHANGE — Année: 2020; Devise: 1 dollar "
                                           "américain; Cours en dirhams (DH): 9,473",
              corpus="table", chunk_type="table_row", impot=(), statut=None,
              intitule="TAUX DE CHANGE", n_tokens=35, index=2, total=3),
        chunk("cgi:empty:p0:c1", "empty", "", n_tokens=0),      # must be skipped
    ]
    chunks[-1]["texte_contextuel"] = ""
    long_text = "\n".join([LONG_LEAD, LONG_P1, LONG_P2, LONG_P3])
    parents = [
        parent("1", "L'impôt sur les sociétés s'applique aux produits.", article="premier",
               intitule="Définition", n_tokens=40, chunk_ids=["cgi:1:p0:c1"]),
        parent("9-bis", "Les produits non imposables sont énumérés ci-après.", article="9 bis",
               intitule="Produits non imposables", n_tokens=50, chunk_ids=["cgi:9-bis:p0:c1"]),
        parent("19", long_text, intitule="Taux d'imposition", n_tokens=1200,
               chunk_ids=["cgi:19:p0:c1", "cgi:19:p1:c1", "cgi:19:p2:c1", "cgi:19:p3:c1"],
               paragraphes=[{"label": None, "niveau": 0, "chemin": "", "texte": LONG_LEAD},
                            {"label": "I", "niveau": 1, "chemin": "I", "texte": LONG_P1},
                            {"label": "II", "niveau": 1, "chemin": "II", "texte": LONG_P2},
                            {"label": "III", "niveau": 1, "chemin": "III", "texte": LONG_P3}],
               renvois=["73"]),
        parent("42", "", intitule="(abrogé)", statut="abrogé", n_tokens=0,
               notes=[{"marqueur": "264", "texte": "Article 6 de la loi de finances n° 65-20",
                       "rattachement": "marqueur"}]),
        parent("73", "Le taux de l'impôt sur le revenu est progressif.", impot=("IR",),
               intitule="Taux de l'impôt", n_tokens=60, chunk_ids=["cgi:73:p0:c1"],
               renvois=["19"]),
        parent("annexe-001", "Décret relatif aux biens d'équipement exonérés de la taxe.",
               corpus="annexe", impot=(), statut=None, intitule="Décret", n_tokens=70,
               chunk_ids=["annexe:annexe-001:p0:c1"]),
        parent("ref-02", "TAUX DE CHANGE", corpus="table", impot=(), statut=None,
               intitule="TAUX DE CHANGE, BASE DE CONVERSION DES REVENUS", n_tokens=100,
               chunk_ids=["table:ref-02:p0:c1", "table:ref-02:r1", "table:ref-02:r2"],
               extra={"entetes": ["Année", "Devise", "Cours en dirhams (DH)"],
                      "lignes": [["2020", "1 Euro", "10,816"],
                                 ["2020", "1 dollar américain", "9,473"]],
                      "markdown": "", "csv": "", "texte_lignes": [], "multi_pages": False,
                      "table_head_end": 0}),
        parent("empty", "", intitule="vide", n_tokens=0, chunk_ids=["cgi:empty:p0:c1"]),
    ]
    out = tmp_path / "chunks" / strategy
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "chunks.jsonl", "w", encoding="utf-8") as fh:
        for c in chunks:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    with open(out / "parents.jsonl", "w", encoding="utf-8") as fh:
        for p in parents:
            fh.write(json.dumps(p, ensure_ascii=False) + "\n")
    return tmp_path


@pytest.fixture
def settings(tmp_path):
    write_corpus(tmp_path)
    return RetrievalSettings.load(None, **{
        "index.chunks_dir": tmp_path / "chunks",
        "index.out_dir": tmp_path / "index",
        "index.embedding.backend": "hash",
        "index.embedding.cache_dir": tmp_path / "cache",
        "retrieval.rerank.backend": "lexical",
        "retrieval.query.rewrite": "rules",
    })


@pytest.fixture
def built(settings):
    build_strategy(settings, "parent_child", incremental=False, log=lambda *a: None)
    return settings


@pytest.fixture
def retriever(built):
    return Retriever(built)


# ======================================================================================
# Step 3 - indexing
# ======================================================================================
def test_build_creates_both_indexes(settings):
    manifest = build_strategy(settings, "parent_child", incremental=False, log=lambda *a: None)
    index_dir = settings.index_dir("parent_child")
    assert (index_dir / "dense" / "vectors.npy").exists()
    assert (index_dir / "dense" / "payloads.jsonl").exists()
    assert (index_dir / "bm25" / "docs.jsonl").exists()
    assert (index_dir / "manifest.json").exists()
    assert manifest["counts"]["indexed"] == 11          # 12 chunks, 1 empty -> skipped
    assert manifest["counts"]["bm25_docs"] == 11
    assert manifest["counts"]["skipped"] == 1
    assert manifest["skipped_chunks"][0]["chunk_id"] == "cgi:empty:p0:c1"
    assert manifest["counts"]["bm25_vocabulary"] > 0
    assert manifest["sizes_bytes"]["dense"] > 0 and manifest["sizes_bytes"]["bm25"] > 0
    assert manifest["timings_s"]["total"] >= 0


def test_payloads_carry_the_required_metadata(built):
    store = NumpyVectorStore.load(built.index_dir("parent_child") / "dense")
    payload = store.get("cgi:9-bis:p0:c1")
    assert payload["parent_id"] == "9-bis" and payload["corpus"] == "cgi"
    assert payload["impot"] == ["IS"] and payload["statut"] == "en vigueur"
    assert payload["pages"] == [11, 12] and payload["chunk_type"] == "article"
    assert len(store) == 11
    assert store.ids == sorted(store.ids)              # stable on-disk order


def test_dense_vectors_are_normalised(built):
    import numpy as np

    store = NumpyVectorStore.load(built.index_dir("parent_child") / "dense")
    norms = np.linalg.norm(store.vectors, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5)


def test_build_is_deterministic(settings):
    import numpy as np

    first = build_strategy(settings, "parent_child", incremental=False, log=lambda *a: None)
    vectors = np.load(settings.index_dir("parent_child") / "dense" / "vectors.npy").copy()
    docs = (settings.index_dir("parent_child") / "bm25" / "docs.jsonl").read_text(encoding="utf-8")
    second = build_strategy(settings, "parent_child", incremental=False, log=lambda *a: None)
    assert np.array_equal(
        vectors, np.load(settings.index_dir("parent_child") / "dense" / "vectors.npy"))
    assert docs == (settings.index_dir("parent_child") / "bm25" / "docs.jsonl").read_text(
        encoding="utf-8")
    assert first["chunk_hashes"] == second["chunk_hashes"]


def test_incremental_rebuild_reuses_unchanged_chunks(built):
    manifest = build_strategy(built, "parent_child", incremental=True, log=lambda *a: None)
    assert manifest["counts"]["added"] == 0 and manifest["counts"]["changed"] == 0
    assert manifest["counts"]["reused_bm25_docs"] == 11
    assert manifest["counts"]["embedded_now"] == 0      # all served from the cache


def test_incremental_rebuild_detects_changed_added_and_removed(built):
    path = built.chunks_path("parent_child")
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    for rec in records:                                 # change one chunk
        if rec["chunk_id"] == "cgi:73:p0:c1":
            rec["texte"] = "Le taux de l'impôt sur le revenu a été modifié."
            rec["texte_contextuel"] = rec["texte_contextuel"] + " modifié"
    new = dict(records[0])                              # add one
    new["chunk_id"] = "cgi:1:p0:c2"
    records.append(new)
    records = [r for r in records if r["chunk_id"] != "cgi:9-bis:p0:c1"]   # remove one
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records),
                    encoding="utf-8")

    manifest = build_strategy(built, "parent_child", incremental=True, log=lambda *a: None)
    assert manifest["counts"]["added"] == 1
    assert manifest["counts"]["changed"] == 1
    assert manifest["counts"]["removed"] == 1
    store = NumpyVectorStore.load(built.index_dir("parent_child") / "dense")
    assert "cgi:9-bis:p0:c1" not in store.ids and "cgi:1:p0:c2" in store.ids


def test_changing_the_index_config_forces_a_full_rebuild(built):
    built.index.bm25.stemmer = "none"
    manifest = build_strategy(built, "parent_child", incremental=True, log=lambda *a: None)
    assert manifest["counts"]["added"] == 11            # nothing reused
    assert manifest["fingerprint"] == fingerprint(built)


def test_chunk_hash_tracks_content_only():
    base = chunk("a", "1", "texte")
    same = dict(base, chunk_index=7, next_chunk_id="x")
    other = dict(base, texte_contextuel="autre")
    assert chunk_hash(base) == chunk_hash(same)
    assert chunk_hash(base) != chunk_hash(other)


# ======================================================================================
# Step 4 - direct access
# ======================================================================================
def test_direct_access_returns_the_parent_record_without_searching(retriever):
    res = retriever.retrieve("Que dit l'article 9 bis ?")
    assert res.status == "direct" and res.found
    assert [p.parent_id for p in res.pieces] == ["9-bis"]
    assert res.pieces[0].kind == "article"
    assert [s.name for s in res.trace.stages] == ["query_understanding", "direct_access"]
    assert "Les produits non imposables" in res.context


def test_direct_access_spellings_agree(retriever):
    ids = []
    for query in ("article 9 bis", "art. 9-bis", "ARTICLE 9 BIS", "l'article 9 bis du CGI"):
        res = retriever.retrieve(query)
        ids.append(tuple(p.parent_id for p in res.pieces))
    assert len(set(ids)) == 1 and ids[0] == ("9-bis",)


def test_missing_article_is_an_explicit_not_found(retriever):
    res = retriever.retrieve("Que dit l'article 6 bis ?")
    assert res.status == "not_found" and not res.found and res.pieces == []
    assert "no such article" in res.message
    assert not any(s.name in ("dense", "bm25") for s in res.trace.stages)


def test_repealed_article_is_returned_with_its_status(retriever):
    res = retriever.retrieve("Que dit l'article 42 ?")
    assert res.status == "direct" and res.found
    assert res.pieces[0].statut == "abrogé"
    assert "abrogé" in res.message and "65-20" in res.message


def test_paragraph_request_returns_that_paragraph(retriever):
    res = retriever.retrieve("l'article 19, II")
    assert res.status == "direct"
    piece = res.pieces[0]
    assert "II" in piece.paragraph_labels
    assert "20%" in piece.texte


def test_mixed_request_adds_search_context(retriever):
    res = retriever.retrieve("Explique l'article 19")
    assert res.status == "mixed"
    assert res.pieces[0].parent_id == "19"              # the article comes first
    assert len(res.pieces) > 1
    assert any(s.name == "dense" for s in res.trace.stages)


def test_external_reference_does_not_trigger_direct_access(retriever):
    res = retriever.retrieve("article 1 de la loi de finances n° 38-07")
    assert res.status != "direct"
    assert any("another text" in n for n in res.trace.notes)


def test_direct_access_can_be_switched_off(retriever):
    res = retriever.retrieve("article 9 bis", direct_access=False)
    assert res.status in ("search", "empty")
    assert any(s.name == "bm25" for s in res.trace.stages)


def test_several_articles_in_one_query(retriever):
    res = retriever.retrieve("articles 1 et 73")
    assert {p.parent_id for p in res.pieces} == {"1", "73"}


# ======================================================================================
# Step 4 - search, ablations, filters
# ======================================================================================
@pytest.mark.parametrize("mode,expected_stages", [
    ("dense", {"dense"}),
    ("bm25", {"bm25"}),
    ("hybrid", {"dense", "bm25"}),
    ("hybrid_rerank", {"dense", "bm25", "rerank"}),
])
def test_ablation_modes_run_the_right_stages(retriever, mode, expected_stages):
    res = retriever.retrieve("taux de l'impôt sur le revenu", mode=mode)
    names = {s.name for s in res.trace.stages}
    assert expected_stages <= names
    assert ({"dense", "bm25"} - expected_stages) & names == set()
    assert res.hits


def test_hybrid_fuses_both_lists(retriever):
    res = retriever.retrieve("taux de l'impôt sur le revenu", mode="hybrid")
    fusion = res.trace.stage("fusion")
    assert "rrf k=" in fusion.detail
    assert any(len(h.ranks) == 2 for h in res.hits)


def test_corpus_rank_offset_demotes_annexes(retriever):
    plain = retriever.retrieve("biens d'équipement exonérés de la taxe", mode="bm25")
    biased = retriever.retrieve("biens d'équipement exonérés de la taxe", mode="bm25",
                                corpus_rank_offset={"annexe": 50})
    assert plain.hits and biased.hits
    assert (plain.hits[0].payload or {}).get("corpus") == "annexe"
    assert (biased.hits[0].payload or {}).get("corpus") != "annexe"
    assert "corpus_rank_offset" in biased.trace.stage("fusion").detail


def test_corpus_filter(retriever):
    res = retriever.retrieve("taux de change", corpus_filter=("table",))
    assert res.pieces and all(p.corpus == "table" for p in res.pieces)
    assert res.trace.filters["corpus"] == ["table"]


def test_impot_filter(retriever):
    res = retriever.retrieve("taux de l'impôt", impot_filter=("IR",), mode="bm25")
    assert all("IR" in (p.impot or []) for p in res.pieces)


def test_annexes_are_retrievable_and_marked(retriever):
    res = retriever.retrieve("biens d'équipement exonérés par décret", mode="bm25")
    annexe = [p for p in res.pieces if p.corpus == "annexe"]
    assert annexe and annexe[0].kind == "annexe"


def test_table_question_pins_the_exact_row(retriever):
    res = retriever.retrieve("cours du dollar en 2020")
    assert res.table is not None and res.table.is_table_question
    assert res.hits[0].chunk_id == "table:ref-02:r2"
    assert res.hits[0].pinned == "exact table lookup"
    assert res.pieces[0].kind == "table_row"
    assert "9,473" in res.pieces[0].texte


def test_follow_up_is_rewritten_before_searching(retriever):
    history = [{"role": "user", "content": "Quel est le taux de l'impôt sur le revenu ?"},
               {"role": "assistant", "content": "L'article 73 le fixe."}]
    res = retriever.retrieve("et pour les sociétés ?", history)
    assert res.analysis.rewrite.applied and res.query_used != "et pour les sociétés ?"
    assert "impôt sur le revenu" in res.query_used


def test_trace_reports_every_stage_with_timings(retriever):
    res = retriever.retrieve("taux de l'impôt sur le revenu")
    timings = res.trace.timings_ms()
    for stage in ("query_understanding", "dense", "bm25", "fusion", "expansion"):
        assert stage in timings
    assert timings["total"] >= 0
    assert res.trace.config["mode"] == "hybrid_rerank"


def test_unknown_mode_is_rejected(retriever):
    with pytest.raises(ValueError):
        retriever.retrieve("taux", mode="magic")


# ======================================================================================
# Step 4 - expansion
# ======================================================================================
def test_short_article_is_returned_whole(retriever):
    res = retriever.retrieve("produits non imposables", mode="bm25", direct_access=False)
    piece = next(p for p in res.pieces if p.parent_id == "9-bis")
    assert piece.kind == "article" and piece.texte.startswith("Les produits")


def test_long_article_is_returned_as_matched_paragraphs_with_the_lead_in(built):
    corpus = Corpus.load(built.chunks_path("parent_child"), built.parents_path("parent_child"))
    hits = [Hit("cgi:19:p2:c1", 1.0, {}, rank=1)]
    exp = expand(hits, corpus, ExpansionConfig(context_token_budget=3000,
                                               whole_article_max_tokens=900))
    (piece,) = exp.pieces
    assert piece.kind == "paragraphs"
    assert "II" in piece.paragraph_labels
    assert LONG_LEAD in piece.texte                      # lead-in kept
    assert LONG_P1 in piece.texte                        # paragraph I defines the terms
    assert LONG_P3 not in piece.texte                    # unmatched paragraph left out


def test_lead_in_can_be_switched_off(built):
    corpus = Corpus.load(built.chunks_path("parent_child"), built.parents_path("parent_child"))
    exp = expand([Hit("cgi:19:p2:c1", 1.0, {}, rank=1)], corpus,
                 ExpansionConfig(whole_article_max_tokens=900, include_lead_in=False))
    assert LONG_LEAD not in exp.pieces[0].texte


def test_expansion_off_returns_the_chunks_themselves(built):
    corpus = Corpus.load(built.chunks_path("parent_child"), built.parents_path("parent_child"))
    exp = expand([Hit("cgi:19:p2:c1", 1.0, {}, rank=1)], corpus,
                 ExpansionConfig(enabled=False))
    assert exp.pieces[0].kind == "chunk"
    assert exp.pieces[0].texte == LONG_P2


def test_expansion_off_keeps_one_block_per_hit(built):
    """Two chunks of the same article stay two blocks when expansion is off."""
    corpus = Corpus.load(built.chunks_path("parent_child"), built.parents_path("parent_child"))
    hits = [Hit("cgi:19:p2:c1", 1.0, {}, rank=1), Hit("cgi:19:p3:c1", 0.9, {}, rank=2)]
    off = expand(hits, corpus, ExpansionConfig(enabled=False, context_token_budget=3000))
    assert [p.texte for p in off.pieces] == [LONG_P2, LONG_P3]
    on = expand(hits, corpus, ExpansionConfig(enabled=True, context_token_budget=3000))
    assert len(on.pieces) == 1 and on.pieces[0].kind == "paragraphs"


def test_expansion_switch_through_retrieve(retriever):
    res = retriever.retrieve("taux réduit sociétés de services", mode="bm25",
                             expansion__enabled=False)
    assert res.pieces and all(p.kind == "chunk" for p in res.pieces)
    assert res.trace.stage("expansion").detail.startswith("enabled=False")


def test_expansion_respects_the_token_budget(built):
    corpus = Corpus.load(built.chunks_path("parent_child"), built.parents_path("parent_child"))
    hits = [Hit("cgi:1:p0:c1", 1.0, {}, rank=1),        # 40 tokens
            Hit("cgi:73:p0:c1", 0.9, {}, rank=2),       # 60 tokens
            Hit("cgi:9-bis:p0:c1", 0.8, {}, rank=3)]    # 50 tokens
    exp = expand(hits, corpus, ExpansionConfig(context_token_budget=100))
    assert [p.parent_id for p in exp.pieces] == ["1", "73"]
    assert exp.total_tokens == 100 <= exp.budget
    assert exp.dropped and exp.dropped[0]["parent_id"] == "9-bis"
    assert exp.dropped[0]["reason"] == "token budget exhausted"


def test_budget_falls_back_to_paragraphs_before_dropping(built):
    corpus = Corpus.load(built.chunks_path("parent_child"), built.parents_path("parent_child"))
    hits = [Hit("cgi:1:p0:c1", 1.0, {}, rank=1),
            Hit("cgi:19:p2:c1", 0.9, {}, rank=2)]
    exp = expand(hits, corpus, ExpansionConfig(context_token_budget=1000,
                                               whole_article_max_tokens=5000))
    kinds = {p.parent_id: p.kind for p in exp.pieces}
    assert kinds["19"] == "paragraphs"                   # whole article (1200) would overflow
    assert exp.total_tokens <= 1000
    assert any("matched paragraphs" in note for note in exp.trace)


def test_top_hit_is_kept_even_when_it_alone_exceeds_the_budget(built):
    corpus = Corpus.load(built.chunks_path("parent_child"), built.parents_path("parent_child"))
    exp = expand([Hit("cgi:19:p2:c1", 1.0, {}, rank=1)], corpus,
                 ExpansionConfig(context_token_budget=10, whole_article_max_tokens=5000))
    assert len(exp.pieces) == 1 and exp.pieces[0].exceeds_budget
    assert any("exceed the budget" in note for note in exp.trace)


def test_renvois_are_bounded_and_switchable(built):
    corpus = Corpus.load(built.chunks_path("parent_child"), built.parents_path("parent_child"))
    hit = [Hit("cgi:73:p0:c1", 1.0, {}, rank=1)]
    off = expand(hit, corpus, ExpansionConfig(follow_renvois=False))
    assert off.renvois_added == []
    on = expand(hit, corpus, ExpansionConfig(follow_renvois=True, max_renvois=2,
                                             context_token_budget=4000,
                                             whole_article_max_tokens=5000))
    assert on.renvois_added == ["19"]
    assert [p.kind for p in on.pieces] == ["article", "renvoi"]
    capped = expand(hit, corpus, ExpansionConfig(follow_renvois=True, max_renvois=0))
    assert capped.renvois_added == []
    share = expand(hit, corpus, ExpansionConfig(follow_renvois=True, max_renvois=2,
                                                context_token_budget=1000,
                                                renvoi_token_share=0.05))
    assert share.renvois_added == [] and share.dropped[0]["reason"] == "renvoi over its share"


def test_table_rows_are_never_expanded_to_the_whole_table(built):
    corpus = Corpus.load(built.chunks_path("parent_child"), built.parents_path("parent_child"))
    exp = expand([Hit("table:ref-02:r1", 1.0, {}, rank=1)], corpus, ExpansionConfig())
    assert exp.pieces[0].kind == "table_row"
    assert "10,816" in exp.pieces[0].texte and "9,473" not in exp.pieces[0].texte


def test_citations_expose_pages_and_chunk_ids(retriever):
    res = retriever.retrieve("article 9 bis")
    (citation,) = res.citations
    assert citation["parent_id"] == "9-bis" and citation["pages"] == [11, 12]
    assert citation["corpus"] == "cgi" and citation["statut"] == "en vigueur"


# ======================================================================================
# Regressions against the real index (skipped when it has not been built)
# ======================================================================================
REAL = RetrievalSettings()
HAS_REAL = (REAL.index_dir("parent_child") / "manifest.json").exists()
real_only = pytest.mark.skipif(not HAS_REAL, reason="real index not built")


@pytest.fixture(scope="module")
def real_retriever():
    return Retriever(REAL)


@real_only
def test_real_corpus_has_no_article_6_bis(real_retriever):
    """The expectation of the smoke report: 6 bis does not exist, 9 bis does."""
    corpus, _, _ = real_retriever.load("parent_child")
    assert not corpus.has_article("6-bis")
    assert corpus.has_article("9-bis") and corpus.has_article("15-ter")
    assert corpus.article("42")["statut"] == "abrogé"


@real_only
def test_real_direct_access_and_not_found(real_retriever):
    assert real_retriever.retrieve("article 9 bis").status == "direct"
    assert real_retriever.retrieve("article 6 bis").status == "not_found"
    repealed = real_retriever.retrieve("article 42")
    assert repealed.pieces[0].statut == "abrogé"


@real_only
def test_real_bm25_finds_the_article_by_number(real_retriever):
    res = real_retriever.retrieve("que dit l'article 9 bis", mode="bm25", direct_access=False)
    assert "9-bis" in {h.payload.get("parent_id") for h in res.hits}
