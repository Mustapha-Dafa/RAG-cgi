"""All tunable settings of the CGI corpus pipeline, in one place.

Every value here was calibrated by inspecting the CGI 2026 PDF (see NOTES.md).
When a new edition comes out, re-run ``build_corpus.py --inspect`` on a few
pages and adjust this file only. Page numbers are 1-based (as shown by a PDF
reader), ``None`` means "auto-detect".
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# Latin ordinal suffixes used in article numbers (Article 6 bis, 161 quinquies...)
SUFFIXES = [
    "bis", "ter", "quater", "quinquies", "sexies", "septies", "octies",
    "nonies", "novies", "decies", "undecies", "duodecies",
]
SUFFIX_ALT = "|".join(SUFFIXES)

# --------------------------------------------------------------------------
# Regular expressions (applied to text where footnote calls were removed)
# --------------------------------------------------------------------------
# Body article heading: "Article premier.- Définition", "Article 9 bis – ...",
# "Article 42 ter.- ...", "Article 247 bis" (title on the next line),
# "Article 145 bis-(abrogé)". Case-sensitive "Article" on purpose: in-text
# references are lowercase ("l'article 8") and are never bold at the margin.
ARTICLE_HEADING_RE = re.compile(
    r"^Article\s+(?P<num>premier|1er|\d+)"
    rf"(?:\s*(?P<suf>{SUFFIX_ALT})\b)?"
    r"(?:\s*-\s*(?P<rom>[IVXL]+)\b(?=\s*[.\-–—]))?"      # e.g. "Article 247-XXIV.-" (not used in 2026)
    r"\s*(?P<sep>\.\s*[-–—]|[-–—]|\.|:)?"
    r"\s*(?P<titre>.*)$"
)

# Table of contents article entry: "ARTICLE 9 BIS – PRODUITS NON IMPOSABLES ..... 31"
TOC_ARTICLE_RE = re.compile(
    r"^ARTICLE\s+(?P<num>PREMIER|1ER|\d+)"
    rf"(?:\s*(?P<suf>{SUFFIX_ALT.upper()})\b)?"
    r"\s*(?P<sep>\.\s*[-–—]|[-–—]|\.|:)?\s*(?P<titre>.*)$"
)
TOC_PAGE_RE = re.compile(r"(?:\.{2,}|\s)\s*(?P<page>\d{1,4})\s*$")
TOC_START_RE = re.compile(r"^([IVX]{1,5}\s*\.?\s*-\s|ARTICLE\s|LIVRE\s|[A-Z]+IEME\s+PARTIE|PREMIERE\s+PARTIE|TITRE\s|SOUS\s+TITRE|"
                          r"CHAPITRE\s|SECTION\s|PARAGRAPHE\s|ANNEXE|DECRET|ARRETE|DECISION|TABLEAU|TAUX\s|"
                          r"EVOLUTION\s|TEXTES\s|PREAMBULE|CODE\s+GENERAL|TABLE\s+DES)")

# Hierarchy headings (matched on accent-stripped, upper-cased text).
# Order matters: SOUS TITRE must be tested before TITRE.
LEVELS = ["livre", "partie", "titre", "sous_titre", "chapitre", "section",
          "paragraphe", "sous_paragraphe"]
HEADING_RES = [
    ("livre", re.compile(r"^LIVRE\s+(PREMIER|[IVX]+)\b")),
    ("partie", re.compile(r"^(PREMIERE|DEUXIEME|TROISIEME|QUATRIEME|CINQUIEME)\s+PARTIE\b")),
    ("sous_titre", re.compile(r"^SOUS[\s-]*TITRE\s+(PREMIER|[IVX]+)\b")),
    ("titre", re.compile(r"^TITRE\s+(PREMIER|[IVX]+)\b")),
    ("chapitre", re.compile(r"^CHAPITRE\s+(PREMIER|[IVX]+)\b")),
    ("section", re.compile(r"^SECTION\s+(PREMIERE|[IVX]+)\b")),
    ("paragraphe", re.compile(r"^PARAGRAPHE\s+(PREMIER|[IVX]+)\b")),
]
# Unnumbered sub-heading placed right before an article ("I.- Régime du résultat net réel")
SUBHEADING_RE = re.compile(r"^[IVX]{1,5}\s*\.?\s*-\s*\S")

# Labels of inner paragraphs, by level (applied to the start of a text paragraph)
PARA_LABEL_RES = [
    (1, re.compile(r"^(?P<label>[IVXL]{1,6})\s*(?:\.\s*-|\.|-|–)\s*")),             # I.-  II -  IV.
    (2, re.compile(r"^(?P<label>[A-H](?:\s*bis)?)\s*(?:\.\s*-|-|–|\))\s*")),        # A-  B.-  A)
    (3, re.compile(r"^(?P<label>\d{1,3}\s*°(?:\s*-?\s*bis)?)\s*(?:\.\s*-|-|–|\)|\.)\s*")),  # 1°-  2° -  3°.-
    (4, re.compile(r"^(?P<label>[a-z](?:\s*bis)?)\s*\)\s*")),                       # a)  b)
]
# Start of a new paragraph when a line begins with a label or a bullet
PARA_START_RE = re.compile(r"^(?:[IVXL]{1,6}\s*(?:\.\s*-|\.|-|–)|[A-H]\s*(?:\.\s*-|-|–|\))|"
                           r"\d{1,3}\s*°(?:\s*-?\s*bis)?\s*(?:\.\s*-|-|–|\)|\.)|[a-z]\)|[-•▪*–]\s)")

# Repealed / reserved article text (whole article or title)
ABROGE_RE = re.compile(r"^\(?\s*abrog[ée]e?s?\s*\)?\s*\.?$", re.I)
RESERVE_RE = re.compile(r"^\(?\s*r[ée]serv[ée]e?s?\s*\)?\s*\.?$", re.I)

# Cross references "article 8", "articles 6 (I-A-29°) et 47-I"...
REF_INTRO_RE = re.compile(r"\b[Aa]rticles?\s+(?=\d|premier\b)")
# Words that, right after a referenced number, mean the article belongs to another text
REF_EXTERNAL_RE = re.compile(
    r"^\s*(?:\([^)]*\)\s*)?(?:de\s+la\s+loi|de\s+la\s+même\s+loi|du\s+dahir|du\s+d[ée]cret|de\s+l[’']arr[êe]t[ée]|"
    r"de\s+la\s+convention|du\s+code\s+(?!g[ée]n[ée]ral\s+des\s+imp[ôo]ts)|de\s+l[’']accord|"
    r"du\s+r[èe]glement|de\s+la\s+constitution|du\s+livre\s+des)", re.I)

# Page furniture
HEADER_TEXT_RE = re.compile(r"^CODE\s+G[ÉE]N[ÉE]RAL\s+DES\s+IMP[ÔO]TS$", re.I)
FOLIO_RE = re.compile(r"^\d{1,4}$")

# Zone detection (auto mode)
TOC_TITLE_RE = re.compile(r"^TABLE\s+DES\s+MATI[ÈE]RES$", re.I)
ANNEX_START_RE = re.compile(r"^DISPOSITIONS\s+FISCALES\s+CONCERNANT\s+LE\s+CODE", re.I)
REF_TABLES_START_RE = re.compile(r"^TABLEAU\s+RELATIF\s+AUX\s+C", re.I)
# Start of an annex document (finance-law provisions, decree, order...)
ANNEX_DOC_RE = re.compile(r"^(DISPOSITIONS\s+FISCALES|DECRET\s+N|ARRETE\s+(?:DU\s+MINISTRE|N\b)|DECISION\s+DU|"
                          r"ANNEXES?\s+(?:AU|DU|AUX)\b|TEXTES\s+REGLEMENTAIRES)")

# Reference tables written as leader lines: "- 1 Euro --------- 10, 640 DH"
LEADER_LINE_RE = re.compile(
    r"^(?P<annee>(?:19|20)\d\d)?\s*-?\s*(?P<libelle>(?:1\s+)?[A-Za-zÀ-ÿ][^\-]*?)\s*[-\s]{3,}\s*"
    r"(?P<valeur>\d+\s*,\s*\d+)\.?\s*(?P<unite>DH)?\s*$")
YEAR_LINE_RE = re.compile(r"^(?P<annee>(?:19|20)\d\d)$")

# --------------------------------------------------------------------------
# Tax tagging: keyword (accent-free, upper case) -> code. Searched in the
# hierarchy labels, deepest level first. All codes found in the deepest
# matching label are kept, in reading order.
# --------------------------------------------------------------------------
IMPOT_RULES = [
    ("CSS_JEUX", r"CONTRIBUTION SOCIALE DE SOLIDARITE SUR LES BENEFICES DES ENTREPRISES DE JEUX"),
    ("CSS_BENEFICES", r"CONTRIBUTION SOCIALE DE SOLIDARITE SUR LES BENEFICES ET LES REVENUS"),
    ("CSS_LASM", r"CONTRIBUTION SOCIALE DE SOLIDARITE SUR LES LIVRAISONS A SOI-?\s?MEME"),
    ("IS", r"IMPOT SUR LES SOCIETES"),
    ("IR", r"IMPOT SUR LE REVENU"),
    ("TVA", r"TAXE SUR LA VALEUR AJOUTEE"),
    ("DE", r"DROITS D'ENREGISTREMENT"),
    ("DT", r"DROITS DE TIMBRE"),
    ("TSAV", r"TAXE SPECIALE ANNUELLE SUR LES VEHICULES"),
    ("TCA", r"TAXE SUR LES CONTRATS D'ASSURANCES"),
    ("TASPT", r"TAXE AERIENNE POUR LA SOLIDARITE"),
    ("TSC", r"TAXE SPECIALE SUR LE CIMENT"),
]
IMPOT_LABELS = {
    "IS": "Impôt sur les sociétés", "IR": "Impôt sur le revenu",
    "TVA": "Taxe sur la valeur ajoutée", "DE": "Droits d'enregistrement",
    "DT": "Droits de timbre", "TSAV": "Taxe spéciale annuelle sur les véhicules",
    "TCA": "Taxe sur les contrats d'assurances",
    "TASPT": "Taxe aérienne pour la solidarité et la promotion touristique",
    "TSC": "Taxe spéciale sur le ciment",
    "CSS_BENEFICES": "Contribution sociale de solidarité sur les bénéfices et les revenus",
    "CSS_LASM": "Contribution sociale de solidarité sur les livraisons à soi-même de construction",
    "CSS_JEUX": "Contribution sociale de solidarité sur les bénéfices des entreprises de jeux de hasard",
    "COMMUN": "Dispositions communes à plusieurs impôts",
}
# Domain of the article, from the Livre / Partie labels (first match wins)
DOMAINE_RULES = [
    ("Procédures fiscales", r"PROCEDURES FISCALES"),
    ("Autres droits et taxes", r"AUTRES DROITS ET TAXES"),
    ("Sanctions", r"PARTIE.*SANCTIONS"),
    ("Recouvrement", r"PARTIE.*RECOUVREMENT"),
    ("Assiette", r"PARTIE.*ASSIETTE"),
]


@dataclass
class Config:
    # ---- inputs / outputs ------------------------------------------------
    source_pdf: Path = Path("data/raw/CGI-2026.pdf")        # body (+ TOC if toc_pdf is None)
    toc_pdf: Path | None = None                              # None -> same file as source_pdf
    tables_pdf: Path | None = Path("data/raw/CGI-2026-Tableaux de référence.pdf")
    out_dir: Path = Path("data/processed")
    edition: str = "CGI 2026"

    # ---- page zones in source_pdf (1-based, inclusive). None = auto ------
    preamble_pages: tuple[int, int] | None = None   # front matter before the code
    code_pages: tuple[int, int] | None = None       # Livre I .. last article
    annex_pages: tuple[int, int] | None = None      # annexes + regulatory texts
    ref_pages: tuple[int, int] | None = None        # reference tables inside source_pdf
    toc_pages: tuple[int, int] | None = None        # in toc_pdf
    expected_page_offset: int = -1                  # pdf page - printed page

    # ---- page furniture ---------------------------------------------------
    header_band: float = 0.075       # fraction of page height for the running header
    footer_band: float = 0.85        # folio (page number) lines start below this fraction
    folio_max_size: float = 9.0

    # ---- fonts / geometry (points) ---------------------------------------
    body_size: float = 11.0
    baseline_tol: float = 2.0        # fragments on the same baseline are merged into one line
    call_max_size: float = 9.5       # footnote call = superscript digits smaller than this
    call_unflagged_max_size: float = 7.5   # calls printed small without the superscript flag
    note_number_max_size: float = 5.8
    note_text_max_size: float = 8.5
    sep_min_width: float = 90.0      # footnote separator rule
    sep_max_width: float = 210.0
    sep_max_height: float = 2.5
    sep_max_x0: float = 80.0
    sep_min_y: float = 0.30          # fraction of page height
    paragraph_gap: float = 4.0       # vertical gap above a line that starts a new paragraph
    article_max_x0: float = 75.0     # article headings start at the left margin
    title_cont_min_x0: float = 90.0  # wrapped article titles are indented
    title_cont_max_gap: float = 4.0
    centered_tol: float = 45.0       # |line centre - page centre| for centred headings
    heading_cont_max_gap: float = 9.0
    heading_cont_max_lines: int = 4

    # ---- tables -----------------------------------------------------------
    min_table_rows: int = 2
    min_table_cols: int = 2
    min_table_rulings: int = 4       # thin rules inside the bbox (rejects white-fill "tables")
    table_top_continuation: float = 0.20  # table starting above this fraction may continue the previous page

    # ---- validation / review ---------------------------------------------
    min_article_chars: int = 60
    max_article_chars: int = 25000
    review_seed: int = 2026
    review_counts: dict = field(default_factory=lambda: {
        "aléatoire": 12, "tableaux": 4, "notes": 3, "suffixe": 4,
        "multi-pages": 4, "abrogé": 3,
    })

    def resolved_toc_pdf(self) -> Path:
        return self.toc_pdf or self.source_pdf
