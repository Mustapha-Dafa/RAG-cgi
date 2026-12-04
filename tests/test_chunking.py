"""Step 2 (chunking): synthetic fixtures + a few real-data regression cases."""
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chunking.assemble import build_parents, chunk_all  # noqa: E402
from chunking.config import ChunkConfig  # noqa: E402
from chunking.splitter import drop_false_labels, nodes_from_annex, nodes_from_cgi  # noqa: E402
from chunking.validate import run_checks  # noqa: E402
from ingestion.textutils import split_paragraphs  # noqa: E402

PROCESSED = ROOT / "data" / "processed"
CHUNKS = ROOT / "data" / "chunks"


# ----------------------------------------------------------------------------------
# Helpers: a word-based token counter so the tests do not depend on tokenizer files
# ----------------------------------------------------------------------------------
def words(text: str) -> int:
    return len(text.split())


def cfg_of(max_tokens=40, min_tokens=8, overlap=1, overlap_max=15):
    return ChunkConfig(max_tokens=max_tokens, min_tokens=min_tokens, overlap_sentences=overlap,
                       overlap_max_tokens=overlap_max)


def article(texte, aid="1", statut="en vigueur", notes=(), intitule="Titre", renvois=()):
    return {"id": aid, "article": aid, "intitule": intitule,
            "hierarchie": ["LIVRE PREMIER", "TITRE PREMIER – L'IMPOT SUR LES SOCIETES"],
            "impot": ["IS"], "domaine": "Assiette", "statut": statut,
            "page_debut": 10, "page_fin": 11, "page_imprimee_debut": 11, "page_imprimee_fin": 12,
            "texte": texte, "paragraphes": split_paragraphs(texte), "tableaux": [],
            "notes": [dict(n) for n in notes], "renvois": list(renvois)}


def note(marker, texte="Article 8 de la loi de finances"):
    return {"marqueur": str(marker), "page": 10, "page_imprimee": 11, "texte": texte,
            "rattachement": "marqueur"}


def run_one(parent_records, cfg, strategy="parent_child", annexes=(), tables=()):
    parents = build_parents(list(parent_records), list(annexes), list(tables), cfg, words)
    chunks, stats, anomalies = chunk_all(parents, strategy, cfg, words)
    return chunks, parents, stats, anomalies


def assert_offsets_and_lossless(chunks, parents, cfg):
    checks = run_checks(chunks, parents, cfg, "parent_child")
    assert checks["offsets_ko"] == []
    assert checks["lossless_ko"] == []
    assert checks["empty"] == []
    assert checks["dup_ids"] == []
    assert checks["chain_ko"] == [] and checks["count_ko"] == []
    return checks


# ----------------------------------------------------------------------------------
# 1. whole article / paragraph split
# ----------------------------------------------------------------------------------
def test_short_article_is_one_chunk():
    cfg = cfg_of()
    chunks, parents, _, _ = run_one([article("Sont exclus du champ d'application de l'impôt.")], cfg)
    assert len(chunks) == 1
    c = chunks[0]
    assert c["chunk_type"] == "article" and c["split_method"] == "whole"
    assert c["chunk_id"] == "cgi:1:p0:c1" and c["paragraph_label"] is None
    assert c["char_start"] == 0 and c["char_end"] == len(parents[0]["texte"])
    assert c["n_chunks_in_parent"] == 1 and c["prev_chunk_id"] is None and c["next_chunk_id"] is None
    assert_offsets_and_lossless(chunks, parents, cfg)


def test_long_article_splits_on_root_paragraphs():
    body = " ".join(f"mot{i}" for i in range(35))
    texte = f"I.- {body}\nII.- {body}\nIII.- {body}"
    cfg = cfg_of()
    chunks, parents, _, _ = run_one([article(texte)], cfg)
    assert [c["paragraph_label"] for c in chunks] == ["I", "II", "III"]
    assert all(c["chunk_type"] == "paragraph" and c["split_method"] == "paragraph" for c in chunks)
    assert [c["chunk_id"] for c in chunks] == ["cgi:1:p1:c1", "cgi:1:p2:c1", "cgi:1:p3:c1"]
    assert [c["chunk_index"] for c in chunks] == [0, 1, 2]
    assert chunks[0]["next_chunk_id"] == chunks[1]["chunk_id"] and chunks[2]["next_chunk_id"] is None
    assert_offsets_and_lossless(chunks, parents, cfg)


def test_long_lead_in_is_its_own_chunk():
    body = " ".join(f"mot{i}" for i in range(35))
    lead_long = " ".join(f"tete{i}" for i in range(30))
    chunks, parents, _, _ = run_one([article(f"{lead_long}\nI.- {body}\nII.- {body}")], cfg_of())
    assert chunks[0]["chunk_type"] == "lead_in" and chunks[0]["char_start"] == 0
    assert_offsets_and_lossless(chunks, parents, cfg_of())


def test_short_lead_in_is_merged_into_the_first_paragraph():
    body = " ".join(f"mot{i}" for i in range(25))      # leaves room under MAX for the merge
    cfg = cfg_of()
    chunks, parents, _, _ = run_one([article(f"Le tarif est fixé comme suit :\nI.- {body}\nII.- {body}")], cfg)
    assert "lead_in" not in [c["chunk_type"] for c in chunks]
    assert chunks[0]["texte"].startswith("Le tarif est fixé comme suit :")
    assert chunks[0]["paragraph_label"] == "I" and chunks[0]["split_method"] == "merged"
    assert_offsets_and_lossless(chunks, parents, cfg)


def test_short_lead_in_stays_separate_when_the_merge_would_exceed_max():
    body = " ".join(f"mot{i}" for i in range(35))      # 35 + lead-in > MAX_TOKENS
    chunks, _, _, _ = run_one([article(f"Le tarif est fixé comme suit :\nI.- {body}\nII.- {body}")], cfg_of())
    assert chunks[0]["chunk_type"] == "lead_in"
    assert all(c["n_tokens"] <= cfg_of().max_tokens for c in chunks)


# ----------------------------------------------------------------------------------
# 2. sub-structure and sentences
# ----------------------------------------------------------------------------------
def test_root_paragraph_splits_on_sub_structure():
    body = " ".join(f"mot{i}" for i in range(30))
    texte = f"I.- Sont imposables :\nA- {body}\nB- {body}\n1°- {body}"
    cfg = cfg_of()
    chunks, parents, _, _ = run_one([article(texte)], cfg)
    # the stem of I is merged with its first child A; B and 1° become their own sub-chunks
    assert [c["paragraph_label"] for c in chunks] == ["I", "I-B", "I-B-1°"]
    assert [c["paragraph_labels"] for c in chunks] == [["I", "I-A"], ["I-B"], ["I-B-1°"]]
    assert [c["chunk_type"] for c in chunks] == ["paragraph", "sub_paragraph", "sub_paragraph"]
    assert [c["split_method"] for c in chunks] == ["merged", "sub_structure", "sub_structure"]
    assert chunks[0]["texte"].startswith("I.- Sont imposables :")     # the stem stays with the first child
    assert_offsets_and_lossless(chunks, parents, cfg)


def test_sentence_split_adds_one_sentence_overlap():
    sents = [f"Phrase numero {i} qui occupe un peu de place dans le texte." for i in range(12)]
    texte = "I.- " + " ".join(sents)
    cfg = cfg_of(max_tokens=40, min_tokens=5, overlap=1, overlap_max=15)
    chunks, parents, _, _ = run_one([article(texte)], cfg)
    assert len(chunks) > 1
    assert all(c["split_method"] == "sentence" for c in chunks)
    assert any(c["overlap"] for c in chunks)
    for prev, cur in zip(chunks, chunks[1:]):
        if cur["overlap"]:
            tail = prev["texte"].split(". ")[-1].strip()
            assert cur["texte"].startswith(tail[:30])
            assert cur["char_start"] < prev["char_end"]       # the overlap really goes backwards
    assert_offsets_and_lossless(chunks, parents, cfg)


def test_overlap_disabled_when_configured():
    sents = [f"Phrase numero {i} qui occupe un peu de place dans le texte." for i in range(12)]
    cfg = cfg_of(max_tokens=40, min_tokens=5, overlap=0)
    chunks, _, _, _ = run_one([article("I.- " + " ".join(sents))], cfg)
    assert not any(c["overlap"] for c in chunks)


# ----------------------------------------------------------------------------------
# 3. tables
# ----------------------------------------------------------------------------------
TABLE = ("| Tranche | Taux |\n|---|---|\n"
         + "\n".join(f"| de {i}000 a {i + 1}000 dirhams par an | {i}% |" for i in range(1, 13)))


def test_small_table_is_never_split():
    cfg = cfg_of(max_tokens=400, min_tokens=5)
    chunks, parents, _, _ = run_one([article("Le tarif :\n" + TABLE)], cfg)
    assert len(chunks) == 1 and "|---|---|" in chunks[0]["texte"]


def test_big_table_splits_by_rows_and_repeats_header():
    cfg = cfg_of(max_tokens=40, min_tokens=5)
    chunks, parents, _, _ = run_one([article("Le tarif est fixe comme suit :\n" + TABLE)], cfg)
    tables = [c for c in chunks if c["chunk_type"] == "table"]
    assert len(tables) > 1
    assert all(c["split_method"] == "table_rows" for c in tables)
    assert tables[0]["synthetic_header"] is False
    for c in tables[1:]:
        assert c["synthetic_header"] is True
        assert c["texte"].startswith("| Tranche | Taux |\n|---|---|\n")
        body = c["texte"][c["synthetic_header_chars"]:]
        assert parents[0]["texte"][c["char_start"]:c["char_end"]] == body    # offsets exclude the header
        assert "|---|---|" not in body
    # no row is lost and none is duplicated (apart from the repeated header)
    rows = [l for c in tables for l in c["texte"].split("\n") if l.startswith("| de ")]
    assert len(rows) == 12 and len(set(rows)) == 12
    assert_offsets_and_lossless(chunks, parents, cfg)


def test_table_boundary_is_never_crossed_by_a_sentence_split():
    cfg = cfg_of(max_tokens=45, min_tokens=5)
    long_tail = " ".join(f"mot{i}" for i in range(40))
    chunks, parents, _, _ = run_one([article("Le tarif :\n" + TABLE + "\n" + long_tail)], cfg)
    for c in chunks:
        inside = [l for l in c["texte"].split("\n") if l.startswith("|")]
        assert not inside or c["chunk_type"] == "table"
    assert_offsets_and_lossless(chunks, parents, cfg)


# ----------------------------------------------------------------------------------
# 4. merge of small siblings
# ----------------------------------------------------------------------------------
def test_small_siblings_are_merged_inside_the_article():
    big = " ".join(f"mot{i}" for i in range(35))
    texte = "I.- petit un\nII.- petit deux\nIII.- petit trois\nIV.- " + big
    cfg = cfg_of(max_tokens=40, min_tokens=8)
    chunks, parents, _, _ = run_one([article(texte)], cfg)
    assert len(chunks) == 2
    assert chunks[0]["split_method"] == "merged"
    assert chunks[0]["texte"].startswith("I.- petit un") and "III.- petit trois" in chunks[0]["texte"]
    assert chunks[0]["paragraph_labels"] == ["I", "II", "III"]
    assert all(c["n_tokens"] >= cfg.min_tokens or c["n_chunks_in_parent"] == 1 for c in chunks)
    assert_offsets_and_lossless(chunks, parents, cfg)


def test_merge_never_crosses_articles():
    cfg = cfg_of(max_tokens=40, min_tokens=30)
    chunks, parents, _, _ = run_one([article("Texte court un.", aid="1"),
                                     article("Texte court deux.", aid="2")], cfg)
    assert [c["parent_id"] for c in chunks] == ["1", "2"]
    assert all(c["n_chunks_in_parent"] == 1 for c in chunks)


# ----------------------------------------------------------------------------------
# 5. footnotes
# ----------------------------------------------------------------------------------
def test_each_note_goes_to_the_chunk_holding_its_marker():
    big = " ".join(f"mot{i}" for i in range(33))
    texte = f"I.- {big} premier[^11]\nII.- {big} second[^12]"
    cfg = cfg_of()
    chunks, parents, _, _ = run_one([article(texte, notes=[note(11), note(12)])], cfg)
    assert [[n["marqueur"] for n in c["notes"]] for c in chunks] == [["11"], ["12"]]
    assert chunks[0]["notes"][0]["rattachement_chunk"] == "marqueur"
    assert "[^11]" in chunks[0]["texte"] and "Notes :" not in chunks[0]["texte"]     # raw text stays clean
    assert chunks[0]["texte_contextuel"].endswith("[^11] Article 8 de la loi de finances")
    checks = assert_offsets_and_lossless(chunks, parents, cfg)
    assert checks["notes_unattached"] == [] and checks["notes_multi"] == []


def test_note_without_marker_goes_to_the_first_chunk_and_is_flagged():
    big = " ".join(f"mot{i}" for i in range(33))
    chunks, parents, stats, _ = run_one([article(f"I.- {big}\nII.- {big}", notes=[note(7)])], cfg_of())
    assert chunks[0]["notes"][0]["rattachement_chunk"] == "article_level"
    assert stats["notes_sans_marqueur_dans_texte"] == 1
    assert run_checks(chunks, parents, cfg_of(), "parent_child")["notes_unattached"] == []


def test_marker_inside_an_overlap_stays_with_its_owner():
    sents = [f"Phrase numero {i} qui occupe de la place ici." for i in range(6)]
    sents[2] += "[^5]"
    cfg = cfg_of(max_tokens=25, min_tokens=5, overlap=1, overlap_max=15)
    chunks, parents, _, _ = run_one([article("I.- " + " ".join(sents), notes=[note(5)])], cfg)
    owners = [i for i, c in enumerate(chunks) if c["notes"]]
    assert len(owners) == 1
    holders = [i for i, c in enumerate(chunks) if "[^5]" in c["texte"]]
    assert owners[0] == min(holders)      # the first chunk containing it owns it, not the overlap copy


# ----------------------------------------------------------------------------------
# 6. repealed articles, annexes, reference tables
# ----------------------------------------------------------------------------------
def test_repealed_article_produces_no_chunk_but_stays_a_parent():
    chunks, parents, _, _ = run_one([article("", aid="42", statut="abrogé", intitule="(abrogé)",
                                             notes=[note(99)])], cfg_of())
    assert chunks == []
    p = parents[0]
    assert p["indexed"] is False and p["excluded_reason"] == "statut: abrogé"
    assert p["chunk_ids"] == [] and p["notes"][0]["marqueur"] == "99"    # direct access still possible


ANNEX = {"id": "annexe-009", "type": "decret", "titre": "DECRET N° 2-08-124", "page_debut": 662, "page_fin": 664,
         "page_imprimee_debut": 663, "page_imprimee_fin": 665, "tableaux": [], "notes": [], "renvois_cgi": ["41"],
         "texte_contextuel": "",
         "texte": ("LE PREMIER MINISTRE,\nVu l'article 41 du code général des impôts ;\nDECRETE\n"
                   "ARTICLE PREMIER.- En application du 1° de l'article 41, les professions suivantes.\n"
                   "ART. 2.- Le présent décret sera publié au Bulletin officiel.")}


def test_annex_structure_is_derived_from_the_text():
    nodes, anomalies = nodes_from_annex(ANNEX["texte"])
    assert [n.label for n in nodes] == ["Article 1", "Article 2"]
    assert anomalies == []
    cfg = cfg_of(max_tokens=14, min_tokens=4)
    chunks, parents, _, _ = run_one([], cfg, annexes=[ANNEX])
    assert all(c["corpus"] == "annexe" and c["annex_type"] == "decret" for c in chunks)
    assert chunks[0]["chunk_type"] == "lead_in"
    assert [c["paragraph_label"] for c in chunks[1:]] == ["Article 1", "Article 2"]
    assert chunks[0]["chunk_id"].startswith("annexe:annexe-009:")
    assert chunks[1]["texte_contextuel"].startswith("CGI 2026 | Annexe (decret) | DECRET N° 2-08-124")
    assert_offsets_and_lossless(chunks, parents, cfg)


REF_TABLE = {"id": "ref-03", "titre": "EVOLUTION DES TAUX", "pages": [6], "pages_imprimees": [743],
             "multi_pages": False, "entetes": ["Année", "Taux"],
             "lignes": [["1997", "9%"], ["1998", "8%"], ["1999", "6,50%"]],
             "texte_lignes": ["EVOLUTION DES TAUX — Année: 1997; Taux: 9%",
                              "EVOLUTION DES TAUX — Année: 1998; Taux: 8%",
                              "EVOLUTION DES TAUX — Année: 1999; Taux: 6,50%"],
             "csv": "tables/ref-03.csv"}


def test_reference_table_gives_one_table_chunk_plus_one_chunk_per_row():
    cfg = cfg_of(max_tokens=400, min_tokens=5)
    chunks, parents, _, _ = run_one([], cfg, tables=[REF_TABLE])
    assert [c["chunk_type"] for c in chunks] == ["table", "table_row", "table_row", "table_row"]
    assert all(c["corpus"] == "table" and c["parent_id"] == "ref-03" for c in chunks)
    rows = chunks[1:]
    assert [c["chunk_id"] for c in rows] == ["table:ref-03:r1", "table:ref-03:r2", "table:ref-03:r3"]
    assert rows[2]["row_values"] == {"Année": "1999", "Taux": "6,50%"}
    assert "6,50%" in rows[2]["texte"]                      # numbers kept exactly as in the source
    assert "| 1999 | 6,50% |" in chunks[0]["texte"]
    assert_offsets_and_lossless(chunks, parents, cfg)


# ----------------------------------------------------------------------------------
# 7. determinism and ids
# ----------------------------------------------------------------------------------
def test_chunk_ids_are_stable_across_runs():
    big = " ".join(f"mot{i}" for i in range(35))
    recs = [article(f"I.- {big}\nII.- {big}", aid="6-bis")]
    a = [c["chunk_id"] for c in run_one(recs, cfg_of())[0]]
    b = [c["chunk_id"] for c in run_one(recs, cfg_of())[0]]
    assert a == b == ["cgi:6-bis:p1:c1", "cgi:6-bis:p2:c1"]


def test_article_strategy_is_one_chunk_per_article():
    big = " ".join(f"mot{i}" for i in range(80))
    chunks, parents, _, _ = run_one([article(f"I.- {big}\nII.- {big}")], cfg_of(), strategy="article")
    assert len(chunks) == 1
    assert chunks[0]["chunk_type"] == "article" and chunks[0]["oversize_unsplittable"] is True
    assert chunks[0]["texte"] == parents[0]["texte"]


# ----------------------------------------------------------------------------------
# 8. real data (skipped if step 1 outputs are missing)
# ----------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def real():
    if not (CHUNKS / "parent_child" / "chunks.jsonl").exists():
        pytest.skip("chunks not built")
    def load(p):
        return [json.loads(l) for l in open(p, encoding="utf-8")]
    return {s: {"chunks": load(CHUNKS / s / "chunks.jsonl"), "parents": load(CHUNKS / s / "parents.jsonl")}
            for s in ("article", "parent_child")}


def test_real_offsets_and_losslessness(real):
    cfg = ChunkConfig()
    for strategy, d in real.items():
        checks = run_checks(d["chunks"], d["parents"], cfg, strategy)
        assert checks["offsets_ko"] == [], strategy
        assert checks["lossless_ko"] == [], strategy
        assert checks["dup_ids"] == [] and checks["empty"] == [], strategy
        assert checks["notes_unattached"] == [] and checks["notes_multi"] == [], strategy


def test_real_parent_child_respects_max_tokens(real):
    over = [c for c in real["parent_child"]["chunks"] if c["n_tokens"] > ChunkConfig().max_tokens]
    assert all(c["oversize_unsplittable"] for c in over), [c["chunk_id"] for c in over]


def test_real_article_247_is_split_and_covers_everything(real):
    cs = [c for c in real["parent_child"]["chunks"] if c["parent_id"] == "247" and c["corpus"] == "cgi"]
    p = next(p for p in real["parent_child"]["parents"] if p["parent_id"] == "247")
    assert len(cs) > 20
    assert cs[0]["char_start"] == 0 and cs[-1]["char_end"] == len(p["texte"])
    for a, b in zip(cs, cs[1:]):
        # contiguous (or overlapping); any gap is the whitespace separating two paragraphs
        assert p["texte"][a["char_end"]:b["char_start"]].strip() == ""
    assert all(p["texte"][c["char_start"]:c["char_end"]] == c["texte"] for c in cs)


def test_real_repealed_articles_are_excluded_but_present(real):
    parents = real["parent_child"]["parents"]
    rep = [p for p in parents if p["corpus"] == "cgi" and p["statut"] != "en vigueur"]
    assert len(rep) == 14
    assert all(p["indexed"] is False and p["chunk_ids"] == [] for p in rep)
    ids = {c["parent_id"] for c in real["parent_child"]["chunks"]}
    assert not ids & {p["parent_id"] for p in rep}


def test_real_run_is_byte_identical(tmp_path):
    """Determinism: a fresh run reproduces the committed outputs byte for byte."""
    if not (PROCESSED / "articles.jsonl").exists():
        pytest.skip("step 1 outputs missing")
    from chunking.build_chunks import run
    cfg = ChunkConfig(out_dir=tmp_path)
    run(cfg, root=ROOT, verbose=False)
    for strategy in ("article", "parent_child"):
        for name in ("chunks.jsonl", "parents.jsonl", "chunking_report.txt", "chunks_review.md"):
            new = (tmp_path / strategy / name).read_bytes()
            old = (CHUNKS / strategy / name).read_bytes()
            assert new == old, f"{strategy}/{name} differs between runs"


def test_real_false_paragraph_labels_are_dropped():
    if not (PROCESSED / "articles.jsonl").exists():
        pytest.skip("step 1 outputs missing")
    arts = {json.loads(l)["id"]: json.loads(l) for l in open(PROCESSED / "articles.jsonl", encoding="utf-8")}
    a = arts["57"]
    nodes = nodes_from_cgi(a["texte"], a["paragraphes"])
    kept, dropped = drop_false_labels(a["texte"], nodes)
    assert [n.chemin for n in dropped] == ["C"]          # "C) ci-dessous" is a wrapped cross-reference
    assert all(n.chemin != "C" for n in kept)
