"""Regression tests on real pages of the CGI 2026 PDF (skipped if the PDF is absent)."""
from collections import Counter

from ingestion.config import Config
from ingestion.layout import Line, Table, read_page
from ingestion.reftables import extract_reference_tables
from ingestion.structure import article_match, detect_zones
from ingestion.textutils import Joiner
from ingestion.toc import code_articles_from_toc, parse_toc


def _lines(pc):
    return [it for it in pc.items if isinstance(it, Line)]


def test_zones(pdf):
    z = detect_zones(pdf, Config())
    assert z["code"] == (5, 530) and z["annexes"] == (531, 736)
    assert z["ref"] == (737, 742) and z["toc"] == (743, 765)


def test_page6_header_folio_notes_and_calls(pdf):
    pc = read_page(pdf, 6, Config(), Joiner())
    assert pc.printed == 7
    assert [n.number for n in pc.notes] == [1, 2, 3, 4, 5, 6, 7]
    assert pc.notes[2].text == "Article 8 de la loi de finances n° 60-24 pour l'année budgétaire 2025"
    texts = [l.text for l in _lines(pc)]
    assert not any("CODE GÉNÉRAL" in t for t in texts)
    assert "fonds et celui de l'organisme gestionnaire[^1] ;" in texts
    assert any(t.startswith("II.[^5]-Sont passibles") and "irrévocable[^6]" in t for t in texts)


def test_page69_split_article_heading_is_merged(pdf):
    cfg = Config()
    pc = read_page(pdf, 69, cfg, Joiner())
    heads = [l for l in _lines(pc) if article_match(l, cfg)]
    assert len(heads) == 1 and heads[0].text.startswith("Article 32.- Régimes de détermination")


def test_page364_heading_is_not_a_table(pdf):
    cfg = Config()
    pc = read_page(pdf, 364, cfg, Joiner())
    assert not any(isinstance(it, Table) for it in pc.items)
    assert article_match(_lines(pc)[0], cfg).group("suf") == "bis"


def test_unflagged_and_glued_calls(pdf):
    cfg = Config()
    assert any("[^754]" in l.text for l in _lines(read_page(pdf, 202, cfg, Joiner())))
    assert any("m² [^601]" in l.text for l in _lines(read_page(pdf, 163, cfg, Joiner())))
    assert any("[^1241]," in l.text for l in _lines(read_page(pdf, 323, cfg, Joiner())))


def test_invisible_white_dots_removed(pdf):
    texts = [l.text for l in _lines(read_page(pdf, 25, Config(), Joiner()))]
    assert any(t.startswith("2°- la coopérative") for t in texts)


def test_table_p64_cells_and_merged_header(pdf):
    pc = read_page(pdf, 64, Config(), Joiner())
    t = next(it for it in pc.items if isinstance(it, Table))
    assert t.header_rows == 2
    assert t.rows[1] == ["SUPERFICIE COUVERTE", "RESIDENCE PRINCIPALE", "RESIDENCE SECONDAIRE"]
    assert t.rows[0][1] == t.rows[0][2] == "TARIF AU METRE CARRE"
    assert t.rows[2] == ["Tranche de la superficie couverte allant jusqu'à 150 mètres carrés", "Néant", "100 DH"]


def test_table_p506_header_band_and_values(pdf):
    pc = read_page(pdf, 506, Config(), Joiner())
    t = [it for it in pc.items if isinstance(it, Table)][0]
    assert "PUISSANCE FISCALE" in t.rows[0][2]
    assert t.rows[-1] == ["Véhicules à moteur gasoil", "700 DH", "1.500 DH", "6.000 DH", "20.000 DH"]


def test_table_p73_vertically_merged_cells(pdf):
    pc = read_page(pdf, 73, Config(), Joiner())
    t = next(it for it in pc.items if isinstance(it, Table))
    assert len(t.rows) == 24
    assert t.rows[1] == ["Commerce", "Alimentation générale", "6%"]
    assert t.rows[6][0] == "Prestation de services" and t.rows[-1] == [
        "Commerces et activités spécifiques", "Boulanger", "8%"]


def test_p243_table_rule_is_not_a_footnote_separator(pdf):
    pc = read_page(pdf, 243, Config(), Joiner())
    assert pc.notes == [] and not pc.anomalies
    assert any("homologation du cadi" in l.text for l in _lines(pc))


def test_toc_articles(pdf):
    toc = code_articles_from_toc(parse_toc(pdf, (743, 765), Config(), Joiner()))
    ids = [e["id"] for e in toc]
    assert len(ids) == len(set(ids)) == 372
    first = toc[0]
    assert first["id"] == "1" and first["page_imprimee"] == 6
    e149 = next(e for e in toc if e["id"] == "149")
    assert e149["titre"].endswith("CHANGEMENT DE DOMICILE FISCAL")


def test_reference_tables_numeric_fidelity(tables_pdf, tmp_path):
    cfg = Config()
    out = extract_reference_tables(tables_pdf, list(range(1, 7)), cfg, Joiner(), "t.pdf", tmp_path,
                                   Counter(), [])
    assert [t["id"] for t in out] == ["ref-01", "ref-02", "ref-03"]
    coef, change, taux = out
    assert coef["pages"] == [1, 2, 3] and coef["nb_lignes"] == 80
    row1946 = next(r for r in coef["lignes"] if r[0] == "1946")
    assert row1946[1] == "46,347" and row1946[-1] == "57,315"
    row1975 = next(r for r in coef["lignes"] if r[0] == "1975")
    assert row1975[1:4] == ["5,749", "5,840", "5,933"]
    assert ["2021", "1 Euro", "10,640"] in change["lignes"]          # printed "10, 640 DH"
    assert ["2009", "1 Dollar américain", "8,088"] in change["lignes"]  # printed "8,088. DH"
    assert taux["lignes"][2] == ["1999", "6,50%"] and taux["lignes"][-1] == ["2025", "2,74%"]
    assert (tmp_path / "tables" / "ref-02.csv").exists()
