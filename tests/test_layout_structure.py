"""Footnotes, article starts, hierarchy, tax tagging, assembly (synthetic fixtures)."""
from collections import Counter

from conftest import make_line
from ingestion.layout import Note, PageContent, merge_baselines, note_start, parse_notes, render_line
from ingestion.structure import (CodeAssembler, article_match, build_records, detect_domaine,
                                 detect_impots, heading_level)
from ingestion.textutils import Joiner

SUP = 1          # superscript flag
BOLD = 16


# ---------------------------------------------------------------- footnotes
def test_note_start_and_parse_notes(cfg):
    lines = [
        make_line("", y0=530, spans=[("1", 5.0, 0), (" Article 8 de la loi de finances n° 38-07", 7.6, 0)]),
        make_line("", y0=539, spans=[("2", 5.0, 0), (" Article 7 de la loi de finances n° 80-18 pour", 7.6, 0)]),
        make_line("", y0=548, spans=[("l'année budgétaire 2019", 7.6, 0)]),
    ]
    assert note_start(lines[0], cfg) == (1, "Article 8 de la loi de finances n° 38-07")
    assert note_start(lines[2], cfg) is None
    notes, leading = parse_notes(lines, cfg, Joiner())
    assert [n.number for n in notes] == [1, 2]
    assert notes[1].text == "Article 7 de la loi de finances n° 80-18 pour l'année budgétaire 2019"
    assert leading == ""


def test_note_continuation_from_previous_page(cfg):
    lines = [make_line("", y0=530, spans=[("suite de la note précédente", 7.6, 0)]),
             make_line("", y0=539, spans=[("12", 5.0, 0), (" Article 6 ...", 7.6, 0)])]
    notes, leading = parse_notes(lines, cfg, Joiner())
    assert leading == "suite de la note précédente" and notes[0].number == 12


def test_render_line_calls(cfg):
    stats = Counter()
    ln = make_line("", spans=[("fonds et celui de l'organisme gestionnaire", 11, 0), ("1", 7, SUP), (" ;", 11, 0)])
    render_line(ln, cfg, {1}, stats)
    assert ln.text == "fonds et celui de l'organisme gestionnaire[^1] ;" and ln.markers == [1]


def test_render_line_call_glued_to_punctuation_and_exponent(cfg):
    stats = Counter()
    ln = make_line("", spans=[("par les contractants", 11, 0), ("1021.", 7, SUP), (" Les", 11, 0)])
    render_line(ln, cfg, {1021}, stats)
    assert ln.text == "par les contractants[^1021]. Les"
    ln = make_line("", spans=[("quatre vingts (80) m", 11, 0), ("2 601 ", 7, SUP), ("et le prix", 11, 0)])
    render_line(ln, cfg, {601}, stats)
    assert ln.text == "quatre vingts (80) m² [^601] et le prix" and ln.markers == [601]


def test_render_line_unknown_superscript_is_not_a_call(cfg):
    stats = Counter()
    ln = make_line("", spans=[("surface en m", 11, 0), ("2", 7, SUP), (" couverte", 11, 0)])
    render_line(ln, cfg, {5}, stats)
    assert ln.text == "surface en m² couverte" and ln.markers == []
    assert stats["exposants_numeriques_non_appels"] == 1


def test_render_line_small_unflagged_call(cfg):
    ln = make_line("", spans=[("Article 116.-", 11, BOLD), ("754", 7, BOLD), ("Retenue à la source", 11, BOLD)])
    render_line(ln, cfg, {754}, Counter())
    assert ln.markers == [754] and "[^754]" in ln.text


def test_merge_baselines_joins_justified_fragments(cfg):
    a = make_line("Article", x0=56.7, y0=172.6, bold=True)
    b = make_line("32.-", x0=105, y0=172.6, bold=True)
    c = make_line("Régimes", x0=139, y0=172.6, bold=True)
    d = make_line("suite", x0=56.7, y0=186, bold=False)
    merged = merge_baselines([c, a, d, b], cfg.baseline_tol)
    assert len(merged) == 2
    assert "".join(s.text for s in merged[0].spans).split() == ["Article", "32.-", "Régimes"]


# ---------------------------------------------------------------- article starts
def _render(ln, cfg):
    render_line(ln, cfg, set(range(1, 2000)), Counter())
    return ln


def test_article_heading_variants(cfg):
    cases = {
        "Article premier.- Définition": ("premier", None, "Définition"),
        "Article 9 bis – Produits non imposables": ("9", "bis", "Produits non imposables"),
        "Article 59- Déductions": ("59", None, "Déductions"),
        "Article 46.-Définition des revenus agricoles": ("46", None, "Définition des revenus agricoles"),
        "Article 145 bis-(abrogé)": ("145", "bis", "(abrogé)"),
        "Article 161 quinquies.- Régime incitatif": ("161", "quinquies", "Régime incitatif"),
        "Article 247 bis": ("247", "bis", ""),
    }
    for text, (num, suf, titre) in cases.items():
        m = article_match(make_line(text, bold=True), cfg)
        assert m, text
        assert (m.group("num"), m.group("suf"), m.group("titre").strip()) == (num, suf, titre)


def test_article_heading_with_call_inside(cfg):
    ln = _render(make_line("", spans=[("Article 15 bis", 11, BOLD), ("144", 7, BOLD | SUP),
                                      (" - Rémunérations allouées à des tiers", 11, BOLD)]), cfg)
    m = article_match(ln, cfg)
    assert m.group("suf") == "bis" and m.group("titre") == "Rémunérations allouées à des tiers"


def test_not_article_heading(cfg):
    assert article_match(make_line("Article 2 de la loi n° 43-06", bold=True), cfg) is None   # no separator
    assert article_match(make_line("Article 2.- Personnes imposables", bold=False), cfg) is None
    assert article_match(make_line("Article premier", bold=True, x0=192), cfg) is None    # centred (decrees)
    assert article_match(make_line("articles 208 et 232 ci-dessous.", bold=False), cfg) is None


# ---------------------------------------------------------------- hierarchy / tax
def test_heading_levels():
    assert heading_level(make_line("LIVRE PREMIER", bold=True)) == "livre"
    assert heading_level(make_line("DEUXIEME PARTIE", bold=True)) == "partie"
    assert heading_level(make_line("SOUS TITRE II", bold=True)) == "sous_titre"
    assert heading_level(make_line("Titre IV", bold=True)) == "titre"
    assert heading_level(make_line("CHAPITRE PREMIER", bold=True)) == "chapitre"
    assert heading_level(make_line("Section I.- Détermination de la base imposable", bold=True)) == "section"
    assert heading_level(make_line("Paragraphe II.- Base d'imposition", bold=True)) == "paragraphe"
    assert heading_level(make_line("CHAPITRE II", bold=False)) is None
    assert heading_level(make_line("Section I.- texte", bold=False)) is None


def test_detect_impots_deepest_first():
    h = ["LIVRE PREMIER – REGLES D'ASSIETTE", "PREMIERE PARTIE – REGLES D'ASSIETTE",
         "TITRE PREMIER – L'IMPOT SUR LES SOCIETES", "CHAPITRE II – BASE IMPOSABLE"]
    assert detect_impots(h) == ["IS"]
    h2 = ["LIVRE PREMIER", "TROISIEME PARTIE – SANCTIONS",
          "Section I.- Sanctions communes à l'impôt sur les sociétés, à l'impôt sur le revenu, "
          "à la taxe sur la valeur ajoutée et aux droits d'enregistrement"]
    assert detect_impots(h2) == ["IS", "IR", "TVA", "DE"]
    h3 = ["LIVRE III – AUTRES DROITS ET TAXES",
          "TITRE III – CONTRIBUTION SOCIALE DE SOLIDARITE SUR LES BENEFICES ET LES REVENUS"]
    assert detect_impots(h3) == ["CSS_BENEFICES"]
    assert detect_impots(["LIVRE II – PROCEDURES FISCALES", "TITRE III – DISPOSITIONS DIVERSES"]) == []
    assert detect_domaine(["LIVRE II – PROCEDURES FISCALES"]) == "Procédures fiscales"


# ---------------------------------------------------------------- assembly + note attachment
def test_assembly_and_note_attachment(cfg):
    p1 = [make_line("TITRE PREMIER", y0=60, x0=185, size=12, bold=True),
          make_line("L'IMPOT SUR LES SOCIETES", y0=74, x0=156, bold=True),
          make_line("CHAPITRE PREMIER", y0=100, x0=172, size=12, bold=True),
          make_line("CHAMP D'APPLICATION", y0=114, x0=167, bold=True),
          make_line("Article premier.- Définition", y0=140, bold=True),
          make_line("", y0=166, spans=[("L'impôt s'applique aux sociétés", 11, 0), ("1", 7, SUP), (".", 11, 0)]),
          make_line("Article 2.- Personnes imposables", y0=200, bold=True),
          make_line("I.- Sont passibles de l'impôt :", y0=226, spans=[("I.-", 11, BOLD), (" Sont passibles de l'impôt :", 11, 0)]),
          make_line("1°- les sociétés ;", y0=250)]
    p2 = [make_line("2°- les établissements publics ;", y0=60, page=2),
          make_line("Article 3.- (abrogé)", y0=100, page=2, bold=True)]
    for ln in p1 + p2:
        render_line(ln, cfg, {1}, Counter())
    pages = [PageContent(1, 2, 467, 652, p1, [Note(1, 1, "Article 8 de la LF 2008")]),
             PageContent(2, 3, 467, 652, p2, [Note(2, 2, "Article 7 de la LF 2019")])]
    asm = CodeAssembler(cfg).run(pages)
    assert [a.id for a in asm.articles] == ["1", "2", "3"]
    recs, unattached = build_records(asm, {1: pages[0].notes[0], 2: pages[1].notes[0]}, -1, cfg,
                                     Joiner(), Counter())
    r1, r2, r3 = recs
    assert r1["hierarchie"] == ["TITRE PREMIER – L'IMPOT SUR LES SOCIETES", "CHAPITRE PREMIER – CHAMP D'APPLICATION"]
    assert r1["impot"] == ["IS"]
    assert r1["notes"][0]["rattachement"] == "marqueur" and r1["texte"] == "L'impôt s'applique aux sociétés[^1]."
    assert r2["page_debut"] == 1 and r2["page_fin"] == 2
    assert r2["texte"] == ("I.- Sont passibles de l'impôt :\n1°- les sociétés ;\n2°- les établissements publics ;")
    assert [p["chemin"] for p in r2["paragraphes"]] == ["I", "I-1°", "I-2°"]
    # note 2 has no call: attached to the last article of its page, flagged
    assert r3["notes"][0]["rattachement"] == "par_defaut_dernier_article_page"
    assert r3["statut"] == "abrogé" and r3["texte"] == ""
    assert r1["texte_contextuel"].startswith("CGI 2026 | IS | TITRE PREMIER")
    assert not r1["texte"].startswith("CGI")      # raw text has no prefix
    assert unattached == []
