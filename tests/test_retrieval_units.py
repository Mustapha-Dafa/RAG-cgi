"""Step 3-4 unit tests: query parser, BM25 preprocessing, RRF, table lookup, config.

No model and no index: everything here is pure logic.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.retrieval.articleref import (ArticleRef, article_token, expand_range,  # noqa: E402
                                      normalize_paragraph, parse_article_refs,
                                      replace_article_refs)
from src.retrieval.config import RetrievalSettings  # noqa: E402
from src.retrieval.fusion import reciprocal_rank_fusion  # noqa: E402
from src.retrieval.query import analyse, classify, is_follow_up, rule_rewrite  # noqa: E402
from src.retrieval.tables import lookup as table_lookup  # noqa: E402
from src.retrieval.textnorm import (acronym_tokens, chunk_extra_tokens, depluralize,  # noqa: E402
                                    stem, tokenize)
from src.retrieval.vectorstore import Hit, matches, payload_of  # noqa: E402


# ======================================================================================
# Query parser: article references
# ======================================================================================
@pytest.mark.parametrize("text,expected", [
    ("article 6 bis", ["6-bis"]),
    ("Article 6 bis", ["6-bis"]),
    ("ARTICLE 6 BIS", ["6-bis"]),
    ("article 6-bis", ["6-bis"]),
    ("art. 6 bis", ["6-bis"]),
    ("art 6bis", ["6-bis"]),
    ("art.6 bis", ["6-bis"]),
    ("l'article 6 bis du CGI", ["6-bis"]),
    ("que dit l'article 9 bis ?", ["9-bis"]),
    ("article premier", ["1"]),
    ("article 1er", ["1"]),
    ("ART 19", ["19"]),
    ("art 161 quinquies", ["161-quinquies"]),
    ("articles 6, 7 et 8", ["6", "7", "8"]),
    ("articles 33 à 37", ["33", "37"]),
    ("selon les articles 92 et 93 ci-dessus", ["92", "93"]),
])
def test_article_reference_spellings(text, expected):
    assert [r.article_id for r in parse_article_refs(text)] == expected


@pytest.mark.parametrize("text,article_id,paragraph", [
    ("art. 247-XXIV", "247", "XXIV"),
    ("l'article 89, II", "89", "II"),
    ("article 247 (XII-A)", "247", "XII-A"),
    ("art.92 (I-23°)", "92", "I-23°"),
    ("l'article 6 (I-A-29°)", "6", "I-A-29°"),
    ("article 20 bis, I-A-2°", "20-bis", "I-A-2°"),
    ("article 19", "19", None),
])
def test_paragraph_paths(text, article_id, paragraph):
    (ref,) = [r for r in parse_article_refs(text) if r.article_id == article_id]
    assert ref.paragraph == paragraph


def test_article_heading_title_is_not_a_paragraph():
    """"Article 6 bis - Exonérations": the "E" is a word, not a paragraph label."""
    (ref,) = parse_article_refs("Article 6 bis - Exonérations")
    assert (ref.article_id, ref.paragraph) == ("6-bis", None)
    (ref2,) = parse_article_refs("Article 20 - Validité des déclarations")
    assert ref2.paragraph is None


@pytest.mark.parametrize("text", ["l'art de vivre", "le tableau des taux", "les arts et métiers",
                                  "Quel est le taux de l'IS ?", ""])
def test_no_false_positive(text):
    assert parse_article_refs(text) == []


@pytest.mark.parametrize("text,alinea", [
    ("le 2e alinéa de l'article 10", 2),
    ("alinéa 2 de l'article 10", 2),
    ("le dernier alinéa de l'article 10", -1),
    ("le premier alinéa de l'article 10", 1),
    ("l'alinéa de l'article 10", 0),
    ("article 10", None),
])
def test_alinea_detection(text, alinea):
    (ref,) = parse_article_refs(text)
    assert ref.alinea == alinea


def test_external_reference_is_flagged():
    (ref,) = parse_article_refs("article 8 de la loi de finances n° 38-07")
    assert ref.external and ref.article_id == "8"
    (own,) = parse_article_refs("article 8 du code général des impôts")
    assert not own.external


def test_range_expansion():
    (ref, _) = parse_article_refs("articles 33 à 37")
    ordered = ["32", "33", "34", "35", "36", "37", "38"]
    assert expand_range(ref, ordered) == ["33", "34", "35", "36", "37"]
    assert expand_range(ArticleRef("article 6", "6", "6"), ordered) == ["6"]


def test_range_longer_than_max_span_is_not_expanded():
    (ref, _) = parse_article_refs("articles 1 à 300")
    ordered = [str(i) for i in range(1, 301)]
    assert expand_range(ref, ordered, max_span=40) == ["1", "300"]


def test_normalize_paragraph():
    assert normalize_paragraph(" (i-a-29 °)") == "I-A-29°"
    assert normalize_paragraph(", ii") == "II"
    assert normalize_paragraph(None) is None


def test_replace_article_refs_is_spelling_independent():
    for text in ("art. 6 bis", "article 6-bis", "Article 6 bis - Exonérations"):
        _, tokens = replace_article_refs(text)
        assert article_token("6-bis") in tokens


# ======================================================================================
# BM25 preprocessing
# ======================================================================================
def test_acronym_and_long_form_give_the_same_tokens():
    short = set(tokenize("Quel est le taux de l'IS ?"))
    long = set(tokenize("Quel est le taux de l'impôt sur les sociétés ?"))
    assert {"impot", "societ", "impot§is"} <= short & long


def test_tax_code_de_does_not_collide_with_the_word_de():
    """"DE" is the tax code of registration duties; "de" is the commonest French word."""
    assert "impot§de" in tokenize("les droits d'enregistrement (DE)")
    assert "impot§de" not in tokenize("le taux de la taxe sur les véhicules")


def test_plural_and_singular_share_a_stem():
    for singular, plural in [("revenu", "revenus"), ("société", "sociétés"),
                             ("général", "généraux"), ("immeuble", "immeubles"),
                             ("prévu", "prévus")]:
        assert tokenize(singular) == tokenize(plural), (singular, plural)


def test_legal_tokens_survive_stemming():
    assert stem("bis") == "bis" and stem("ter") == "ter" and stem("quater") == "quater"
    assert stem("taux") == "taux"
    assert stem("art§6-bis") == "art§6-bis"
    assert stem("impot§tva") == "impot§tva"
    assert depluralize("mois") == "mois" and depluralize("taux") == "taux"


def test_numbers_and_percentages_are_kept():
    toks = tokenize("un taux de 20% sur 100 000 dirhams en 2026")
    assert "20%" in toks and "20" in toks and "2026" in toks


def test_negations_are_not_stopwords():
    """A negation must change the token list - it carries the legal meaning."""
    assert "non" in tokenize("produits non imposables")
    assert tokenize("produits non imposables") != tokenize("produits imposables")
    assert tokenize("sans justification") != tokenize("justification")
    assert tokenize("ni les primes") != tokenize("les primes")


def test_article_query_and_header_share_one_token():
    header = "CGI 2026 | IS | LIVRE PREMIER | Article 9 bis - Produits non imposables"
    assert article_token("9-bis") in tokenize(header)
    assert article_token("9-bis") in tokenize("que dit l'article 9 bis ?")


def test_acronym_detection_is_case_sensitive():
    assert "impot§is" in acronym_tokens("le taux de l'IS")
    assert "impot§is" not in acronym_tokens("il is not french")


def test_chunk_extra_tokens():
    chunk = {"parent_id": "6-bis", "corpus": "cgi", "impot": ["IS"], "chunk_type": "paragraph",
             "paragraph_label": "I-A-2°", "paragraph_labels": ["I-A-2°"]}
    toks = chunk_extra_tokens(chunk)
    assert "art§6-bis" in toks and "art§6-bis§i-a-2°" in toks and "impot§is" in toks


# ======================================================================================
# Reciprocal Rank Fusion
# ======================================================================================
def hits(ids, source="dense"):
    return [Hit(cid, 1.0 / (i + 1), {}, rank=i + 1, source=source) for i, cid in enumerate(ids)]


def test_rrf_formula():
    fused = reciprocal_rank_fusion({"dense": hits(["a"]), "bm25": hits(["a"], "bm25")}, k=60)
    assert fused[0].chunk_id == "a"
    assert fused[0].score == pytest.approx(2 / 61)


def test_rrf_rewards_documents_found_by_both_lists():
    fused = reciprocal_rank_fusion({"dense": hits(["a", "b", "c"]),
                                    "bm25": hits(["c", "d", "a"], "bm25")}, k=60)
    assert [h.chunk_id for h in fused][:2] == ["a", "c"]
    assert fused[0].ranks == {"dense": 1, "bm25": 3}
    assert set(h.chunk_id for h in fused) == {"a", "b", "c", "d"}


def test_rrf_is_deterministic_on_ties():
    a = reciprocal_rank_fusion({"dense": hits(["x", "y"]), "bm25": hits(["y", "x"], "bm25")}, k=60)
    b = reciprocal_rank_fusion({"bm25": hits(["y", "x"], "bm25"), "dense": hits(["x", "y"])}, k=60)
    assert [h.chunk_id for h in a] == [h.chunk_id for h in b] == ["x", "y"]


def test_rrf_weights_and_top_n():
    fused = reciprocal_rank_fusion({"dense": hits(["a", "b"]), "bm25": hits(["b", "a"], "bm25")},
                                   k=10, top_n=1, weights={"dense": 2.0, "bm25": 1.0})
    assert len(fused) == 1 and fused[0].chunk_id == "a"


def test_rrf_rank_offset_expresses_a_corpus_prior():
    """An offset demotes a corpus inside the formula without changing reported ranks."""
    dense = [Hit("annexe:1", 0.9, {"corpus": "annexe"}, rank=1),
             Hit("cgi:19", 0.8, {"corpus": "cgi"}, rank=2)]
    plain = reciprocal_rank_fusion({"dense": dense}, k=10)
    assert [h.chunk_id for h in plain] == ["annexe:1", "cgi:19"]
    biased = reciprocal_rank_fusion(
        {"dense": dense}, k=10,
        rank_offset=lambda h: 20.0 if h.payload.get("corpus") == "annexe" else 0.0)
    assert [h.chunk_id for h in biased] == ["cgi:19", "annexe:1"]
    assert biased[1].ranks == {"dense": 1}          # the reported rank is untouched


def test_rrf_ranks_are_1_based_and_contiguous():
    fused = reciprocal_rank_fusion({"dense": hits(["a", "b", "c"])}, k=60)
    assert [h.rank for h in fused] == [1, 2, 3]


# ======================================================================================
# Payload filtering
# ======================================================================================
def test_payload_filters():
    payload = {"corpus": "cgi", "impot": ["IS", "IR"], "parent_id": "6", "statut": "en vigueur"}
    assert matches(payload, None)
    assert matches(payload, {"corpus": ["cgi"]})
    assert not matches(payload, {"corpus": ["table"]})
    assert matches(payload, {"impot": ["IR"]})
    assert not matches(payload, {"impot": ["TVA"]})
    assert matches(payload, {"corpus": ["cgi"], "impot": ["IS"]})
    assert not matches(payload, {"corpus": ["cgi"], "impot": ["TVA"]})
    assert matches(payload, {"corpus": None})


def test_article_filter_accepts_every_spelling():
    from src.retrieval.retrieve import _normalize_article_filter as norm

    assert norm("9 bis") == norm("9-bis") == norm("article 9 bis") == "9-bis"
    assert norm("premier") == "1" and norm("6") == "6"
    assert norm("161 quinquies") == "161-quinquies"
    assert norm("ref-02") == "ref-02" and norm("annexe-013") == "annexe-013"


def test_payload_of_keeps_the_required_metadata():
    chunk = {"chunk_id": "cgi:6:p0:c1", "parent_id": "6", "corpus": "cgi", "chunk_type": "article",
             "article": "6", "hierarchie": ["LIVRE"], "impot": ["IS"], "statut": "en vigueur",
             "paragraph_label": None, "paragraph_labels": [], "intitule": "Exonérations",
             "n_tokens": 10, "chunk_index": 0, "n_chunks_in_parent": 1,
             "page_imprimee_debut": 11, "page_imprimee_fin": 12, "page_debut": 10, "page_fin": 11}
    payload = payload_of(chunk)
    for field in ("chunk_id", "parent_id", "corpus", "chunk_type", "article", "hierarchie",
                  "impot", "statut", "pages", "paragraph_label"):
        assert field in payload
    assert payload["pages"] == [11, 12]


# ======================================================================================
# Follow-ups and intent
# ======================================================================================
HISTORY = [{"role": "user", "content": "Quel est le taux de l'IS ?"},
           {"role": "assistant", "content": "Le taux normal est de 20 %."}]


@pytest.mark.parametrize("query,expected", [
    ("et pour les sociétés agricoles ?", True),
    ("et les banques ?", True),
    ("pour les sociétés de leasing", True),
    ("dans ce cas, quelle majoration ?", True),
    ("Quel est le taux de la TVA sur le sucre ?", False),
    ("que dit l'article 19 ?", False),
    ("quelles sont les exonérations permanentes prévues par le code ?", False),
])
def test_follow_up_detection(query, expected):
    assert is_follow_up(query, HISTORY)[0] is expected


def test_follow_up_needs_history():
    assert is_follow_up("et pour les sociétés ?", None) == (False, "no history")


def test_rule_rewrite_merges_with_the_previous_question():
    out = rule_rewrite("et pour les sociétés agricoles ?", HISTORY)
    assert out == "Quel est le taux de l'IS pour les sociétés agricoles ?"
    assert rule_rewrite("et les banques ?", HISTORY) == "Quel est le taux de l'IS pour les banques ?"


def test_rewrite_is_skipped_when_disabled():
    from src.retrieval.config import QueryConfig

    a = analyse("et pour les banques ?", HISTORY, QueryConfig(rewrite="off"))
    assert a.text == "et pour les banques ?" and not a.rewrite.applied


def test_rewrite_falls_back_to_rules_without_an_llm():
    a = analyse("et pour les banques ?", HISTORY)
    assert a.rewrite.method == "rules" and a.rewrite.applied
    assert "rule-based rewrite" in a.rewrite.reason


@pytest.mark.parametrize("query,kind", [
    ("article 6 bis", "direct"),
    ("que dit l'article 9 bis ?", "direct"),
    ("texte intégral de l'article 19", "direct"),
    ("explique l'article 6 bis", "mixed"),
    ("quel est le taux prévu à l'article 19 pour les sociétés industrielles ?", "mixed"),
    ("quel est le taux de la TVA ?", "search"),
])
def test_intent_classification(query, kind):
    assert classify(query, parse_article_refs(query))[0] == kind


# ======================================================================================
# Reference tables
# ======================================================================================
TABLES = [
    {"parent_id": "ref-02", "corpus": "table",
     "intitule": "TAUX DE CHANGE, BASE DE CONVERSION DES REVENUS PERÇUS EN MONNAIE ETRANGERE",
     "entetes": ["Année", "Devise", "Cours en dirhams (DH)"],
     "lignes": [["2020", "1 Euro", "10,816"], ["2020", "1 dollar américain", "9,473"],
                ["2019", "1 Euro", "10,765"]]},
    {"parent_id": "ref-03", "corpus": "table",
     "intitule": "EVOLUTION DES TAUX DES INTERETS CREDITEURS APPLICABLES DE 1997 A 2025",
     "entetes": ["Année", "Taux"], "lignes": [["2019", "2,19%"], ["2020", "1,75%"]]},
]


def test_table_lookup_finds_the_exact_row():
    out = table_lookup("taux de change du dollar en 2020", TABLES)
    assert out.is_table_question and out.table_id == "ref-02"
    assert [r.chunk_id for r in out.rows] == ["table:ref-02:r2"]
    assert out.rows[0].value == "9,473" and out.rows[0].column == "Cours en dirhams (DH)"


def test_table_lookup_picks_the_right_table():
    out = table_lookup("taux des intérêts créditeurs en 2019", TABLES)
    assert out.table_id == "ref-03" and out.rows[0].value == "2,19%"


def test_table_lookup_ignores_a_plain_legal_question():
    out = table_lookup("Quel est le taux de l'impôt sur les sociétés ?", TABLES)
    assert not out.is_table_question and out.rows == []
    assert "not enough evidence" in out.reason or "no reference table" in out.reason


def test_table_lookup_without_a_year_keeps_the_label_rows():
    out = table_lookup("cours de l'euro", TABLES)
    assert out.is_table_question and len(out.rows) == 2


# ======================================================================================
# Config
# ======================================================================================
def test_settings_defaults_and_paths():
    s = RetrievalSettings()
    assert s.index.embed_field == "texte_contextuel"          # never `texte`
    assert s.retrieval.mode == "hybrid_rerank"
    assert s.index_dir("article").name == "article"
    assert s.chunks_path("parent_child").name == "chunks.jsonl"


def test_settings_dotted_overrides_and_types():
    s = RetrievalSettings.load(None, **{"retrieval.top_k": 3, "index.out_dir": "tmp/idx",
                                        "retrieval.corpus_filter": ["cgi", "annexe"]})
    assert s.retrieval.top_k == 3
    assert isinstance(s.index.out_dir, Path) and s.index.out_dir.as_posix() == "tmp/idx"
    assert s.retrieval.corpus_filter == ("cgi", "annexe")


def test_settings_yaml_file(tmp_path):
    (tmp_path / "c.yaml").write_text(
        "retrieval:\n  mode: bm25\n  top_k: 2\n  rerank:\n    enabled: false\n"
        "index:\n  embedding:\n    backend: hash\n", encoding="utf-8")
    s = RetrievalSettings.load(tmp_path / "c.yaml")
    assert s.retrieval.mode == "bm25" and s.retrieval.top_k == 2
    assert s.retrieval.rerank.enabled is False
    assert s.index.embedding.backend == "hash"


def test_settings_rejects_unknown_keys(tmp_path):
    (tmp_path / "c.yaml").write_text("retrieval:\n  nope: 1\n", encoding="utf-8")
    with pytest.raises(KeyError):
        RetrievalSettings.load(tmp_path / "c.yaml")
    with pytest.raises(KeyError):
        RetrievalSettings.load(None, **{"retrieval.unknown": 1})
