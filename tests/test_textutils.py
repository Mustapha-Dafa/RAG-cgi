"""Unit tests on pure text logic (synthetic fixtures)."""
from collections import Counter

import pytest

from ingestion.textutils import (Joiner, article_id, article_sort_key, build_vocabulary, detect_statut,
                                 expand_ranges, extract_renvois, normalize, split_paragraphs,
                                 starts_paragraph, strip_markers, table_to_markdown)


# ---------------------------------------------------------------- article ids
@pytest.mark.parametrize("num,suf,rom,expected", [
    ("6", "bis", None, "6-bis"),
    ("premier", None, None, "1"),
    ("1er", None, None, "1"),
    ("161", "quinquies", None, "161-quinquies"),
    ("247", None, "xxiv", "247-XXIV"),
    ("009", "BIS", None, "9-bis"),
])
def test_article_id(num, suf, rom, expected):
    assert article_id(num, suf, rom) == expected


def test_article_sort_key_orders_suffixes():
    ids = ["7", "6-ter", "6", "6-bis", "161-quinquies", "161-quater", "10"]
    assert sorted(ids, key=article_sort_key) == ["6", "6-bis", "6-ter", "7", "10", "161-quater", "161-quinquies"]


# ---------------------------------------------------------------- normalisation
def test_normalize_keeps_legal_characters():
    s = normalize("l’article 6 bis « ci‑dessus » 1º- 10 % ﬁnances")
    assert "'" in s and "«" in s and "»" in s
    assert "1°-" in s                     # masculine ordinal -> degree sign
    assert "10 %" in s and "finances" in s
    assert " " not in s


def test_strip_markers():
    assert strip_markers("Article 15 bis[^144] - Rémunérations") == "Article 15 bis - Rémunérations"


# ---------------------------------------------------------------- hyphenation
def test_joiner_keeps_compound_hyphens():
    j = Joiner(build_vocabulary(["les dispositions ci-dessus", "plus-values"]))
    assert j.join(["prévues à l'article 8 ci-", "dessus ;"]) == "prévues à l'article 8 ci-dessus ;"
    assert j.join(["la loi n° 13-", "97 promulguée"]) == "la loi n° 13-97 promulguée"


def test_joiner_removes_real_hyphenation_when_corpus_proves_it():
    vocab = build_vocabulary(["la comptabilité est tenue", "une comptabilité régulière"])
    j = Joiner(vocab)
    assert j.join(["tenir une compta-", "bilité régulière"]) == "tenir une comptabilité régulière"
    assert j.stats["cesure_supprimee"] == 1


def test_joiner_label_at_line_end_keeps_space():
    assert Joiner().join(["II.- A-", "Le contribuable"]) == "II.- A- Le contribuable"


def test_joiner_plain_space():
    assert Joiner().join(["Sont exclus du champ", "d'application"]) == "Sont exclus du champ d'application"


# ---------------------------------------------------------------- paragraphs
def test_split_paragraphs_paths_and_substrings():
    t = normalize("Préambule :\nI.- Sont passibles :\n1°- les sociétés ;\nsuite du 1°\n2° - les établissements ;\n"
                  "a) cas a ;\nII.[^5]-Sont passibles sur option\nB- autre\nI.-A- Pour les véhicules")
    ps = split_paragraphs(t)
    assert [p["chemin"] for p in ps] == ["", "I", "I-1°", "I-2°", "I-2°-a", "II", "II-B", "I-A"]
    assert all(p["texte"] in t for p in ps)
    assert ps[2]["texte"] == "1°- les sociétés ;\nsuite du 1°"


def test_enumeration_inside_sentence_is_not_a_paragraph():
    assert not starts_paragraph("14°, 16°, 17° et 36 ci-dessus, sont exclus")
    assert starts_paragraph("14°- l'Agence Bayt Mal Al Quods")
    assert not starts_paragraph("A compter du 1er janvier 2008")
    assert starts_paragraph("A- des coopératives")


# ---------------------------------------------------------------- statut
@pytest.mark.parametrize("intitule,texte,expected", [
    ("(abrogé)", "", "abrogé"),
    ("", "(abrogé)[^491]", "abrogé"),
    ("Définition", "L'impôt sur les sociétés s'applique ...", "en vigueur"),
    ("Taux", "(réservé)", "réservé"),
    ("Exonérations", "I.- (abrogé)\nII.- Sont exonérés ...", "en vigueur"),
])
def test_detect_statut(intitule, texte, expected):
    assert detect_statut(intitule, texte) == expected


# ---------------------------------------------------------------- cross references
def test_renvois_lists_and_suffixes():
    ids, _ = extract_renvois("prévus aux articles 4 et 8 ci-dessous, visées à l'article 2 ci-après "
                             "et aux articles 6 (I-A-29°) et 47-I, 15 bis et 161 quater")
    assert ids == ["4", "8", "2", "6", "47", "15-bis", "161-quater"]


def test_renvois_ignore_external_texts_and_self():
    ids, _ = extract_renvois("l'article 10 de la loi de finances n° 35-05 ; article 5 du dahir ; "
                             "l'article 9 du présent code ; l'article 12 ci-dessus", own_id="12")
    assert ids == ["9"]


def test_renvois_code_general_des_impots_is_internal():
    ids, _ = extract_renvois("l'article 6 (I-B-3°) du code général des impôts")
    assert ids == ["6"]


def test_renvois_ranges_expanded():
    ids, ranges = extract_renvois("conformément aux articles 33 à 37 ci-dessous")
    assert ranges == [("33", "37")]
    ordered = ["32", "33", "34", "35", "35-bis", "36", "37", "38"]
    assert expand_ranges(ids, ranges, ordered, own_id="32") == ["33", "37", "34", "35", "35-bis", "36"]


def test_renvois_ignore_markers_and_amounts():
    ids, _ = extract_renvois("l'article 8[^12] ci-dessus et 240.000 dirhams")
    assert ids == ["8"]


# ---------------------------------------------------------------- tables
def test_table_to_markdown_merges_header_rows_and_escapes():
    md = table_to_markdown([["Tranche", "Taux"], ["(DH)", ""], ["0 | 30 000", "0%"]], header_rows=2)
    assert md.splitlines()[0] == "| Tranche (DH) | Taux |"
    assert "0 \\| 30 000" in md
