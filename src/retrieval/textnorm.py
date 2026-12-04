"""BM25 preprocessing for French legal text (step 3).

One function, :func:`tokenize`, is applied **identically** to documents and to queries,
so every normalisation below works in both directions:

* lower case + accent folding (``Exonérations`` -> ``exoneration``);
* article references collapsed to one token: ``art. 6 bis``, ``article 6-bis`` and the
  heading ``Article 6 bis`` all give ``art§6-bis`` (see :mod:`.articleref`);
* abbreviations normalised both ways, from the tax codes of step 1
  (``IS`` <-> ``impôt sur les sociétés``, ``TVA`` <-> ``taxe sur la valeur ajoutée``...):
  the body of the CGI almost always writes the long form (299 "taxe sur la valeur
  ajoutée" vs 38 "TVA"), while users type the acronym, so both sides get both tokens;
* legal tokens kept intact: numbers, percentages, ``30%``, ``2°``, and the Latin
  ordinals ``bis / ter / quater ...`` (never stemmed, never dropped as stopwords);
* French stopwords removed, negations kept (``non``, ``sans``, ``ni``: they carry
  meaning in "produits **non** imposables");
* light stemming: Snowball French (see NOTES.md for the measured comparison).
"""
from __future__ import annotations

import functools
import re
import unicodedata

from ..ingestion.config import IMPOT_LABELS, IMPOT_RULES, SUFFIXES
from ..ingestion.textutils import fold as fold_upper
from ..ingestion.textutils import normalize, strip_markers
from .articleref import ARTICLE_TOKEN_PREFIX, article_token, paragraph_token, replace_article_refs

# --------------------------------------------------------------------------------------
# Abbreviations (evidence: occurrence counts measured on data/chunks, see NOTES.md)
# --------------------------------------------------------------------------------------
# acronym -> long form. The tax codes come from step 1 (IMPOT_LABELS), the others were
# found in the corpus with their definition ("un plan d'épargne en actions, désigné
# ci-après « PEA »").
ABBREVIATIONS: dict[str, str] = {
    **{code: label for code, label in IMPOT_LABELS.items() if code != "COMMUN"},
    "CSS": "Contribution sociale de solidarité",
    "CGI": "Code général des impôts",
    "DGI": "Direction générale des impôts",
    "LF": "Loi de finances",
    "PEA": "Plan d'épargne en actions",
    "PEL": "Plan d'épargne logement",
    "PEE": "Plan d'épargne éducation",
    "OPCI": "Organisme de placement collectif immobilier",
    "OPCVM": "Organisme de placement collectif en valeurs mobilières",
    "FPCT": "Fonds de placements collectifs en titrisation",
    "LASM": "Livraison à soi-même",
    "CPU": "Contribution professionnelle unique",
    "RNR": "Résultat net réel",
    "RNS": "Résultat net simplifié",
}
# Long form -> acronym. The tax patterns of step 1 are already accent-free upper case
# regexes, so they can be applied to fold_upper(text) as they are.
PHRASE_TO_ACRONYM: list[tuple[str, re.Pattern[str]]] = [
    *[(code.split("_")[0] if code.startswith("CSS") else code, re.compile(pat))
      for code, pat in IMPOT_RULES],
    *[(code, re.compile(fold_upper(label).replace(" ", r"\s+").replace("'", "['’]?\\s*")))
      for code, label in ABBREVIATIONS.items() if code not in {c for c, _ in IMPOT_RULES}],
]
# Full tax codes too ("CSS_BENEFICES" in the header line of texte_contextuel)
_ACRONYM_RE = re.compile(r"\b(" + "|".join(sorted(
    {*ABBREVIATIONS, *IMPOT_LABELS}, key=len, reverse=True)).replace("_", "_?") + r")\b")

# --------------------------------------------------------------------------------------
# Stopwords: French function words. Negations and quantifiers that change the meaning of
# a legal sentence are deliberately NOT in the list.
# --------------------------------------------------------------------------------------
STOPWORDS: frozenset[str] = frozenset("""
a ai aient ait alors apres as au aucun aucune auquel aura aurai auraient aurait auront aux
auxquelles auxquels avaient avais avait avant avec avoir avons ayant c ca ce ceci cela celle
celles celui cependant ces cet cette ceux chaque chez ci comme comment d dans de dedans dehors
dela depuis des desormais desquelles desquels dessous dessus doit doivent donc dont du duquel
elle elles en encore entre es est et eu eux font furent fut il ils j je
jusqu jusque l la laquelle le lequel les lesquelles lesquels leur leurs lors lorsque lui m ma
mais me meme memes mes moi mon n nos notre nous on ont ou par parce pas pour
pourquoi pres puis puisque qu quand que quel quelle quelles quels qui quoi s sa sans se selon
sera seraient serait seront ses si sien soient soit sommes son sont sous soyez suis sur t ta
te tel telle telles tels tes toi ton tous tout toute toutes tu un une vos votre vous y etaient
etais etait etant ete etre
""".split()) - {"non", "ni", "sauf", "sans"}
# Kept out of the list on purpose: the negations above, and "fait" ("le fait générateur de
# la TVA" is a defined legal term, not a verb form).

# Tokens the stemmer must never touch.
PROTECTED: frozenset[str] = frozenset({*SUFFIXES, *(a.lower() for a in ABBREVIATIONS),
                                       *(c.lower() for c in IMPOT_LABELS)})

_TOKEN_RE = re.compile(
    rf"{re.escape(ARTICLE_TOKEN_PREFIX)}\S+"        # art§6-bis, art§6-bis§i-a-2°
    r"|\d+(?:[.,]\d+)?\s*%"                          # 30%  2,5 %
    r"|\d{1,3}\s*°"                                  # 2°  29 °
    r"|\d+(?:[.,]\d+)*"                              # 100000  2026  10,640
    r"|[a-z]+"                                       # words (accents already folded)
)
_ROMAN_RE = re.compile(r"^[ivxl]{1,6}$")
TAX_TOKEN_PREFIX = "impot§"


def tax_token(code: str) -> str:
    """Tax code as its own token: "DE" (registration duties) must not collide with the
    French word "de", and "IS" / "IR" must not be swallowed by the stopword list."""
    return f"{TAX_TOKEN_PREFIX}{code.lower()}"


def fold(text: str) -> str:
    """Lower case, accent-free, ligature-free - keeps ``°``, ``%`` and digits."""
    t = unicodedata.normalize("NFD", normalize(text or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return t.replace("œ", "oe").replace("æ", "ae")


@functools.lru_cache(maxsize=1)
def _stemmer():
    import snowballstemmer

    return snowballstemmer.stemmer("french")


# Snowball French leaves "-us" plurals alone ("revenus" -> "revenus" but "revenu" ->
# "revenu"), which splits the commonest noun of an income-tax code in two. A plural
# pre-step fixes that family (measured in NOTES.md). "-aux" -> "-al" is already a
# Snowball rule (généraux -> general), so only the final "s" is handled here.
_PLURAL_KEEP = frozenset({"mois", "fois", "pays", "sens", "cas", "corps", "temps",
                          "lors", "alors", "plus", "moins", "divers", "dessous", "dessus"})


def depluralize(token: str) -> str:
    if len(token) <= 4 or token in _PLURAL_KEEP or token in PROTECTED:
        return token
    return token[:-1] if token.endswith("s") and not token.endswith("ss") else token


@functools.lru_cache(maxsize=200_000)
def stem(token: str) -> str:
    """Plural pre-step + Snowball French, except on protected legal tokens."""
    if (len(token) <= 3 or token in PROTECTED or token[0].isdigit() or _ROMAN_RE.match(token)
            or token.startswith((ARTICLE_TOKEN_PREFIX, TAX_TOKEN_PREFIX))):
        return token
    return _stemmer().stemWord(depluralize(token))


def acronym_tokens(text: str) -> list[str]:
    """Abbreviation tokens, in both directions, as *extra* tokens.

    Acronyms are looked up on the text **before** folding (case matters: "DE" is the tax
    code for registration duties, "de" is the commonest French word).
    """
    out: list[str] = []
    raw = normalize(text or "")
    for m in _ACRONYM_RE.finditer(raw):                      # IS -> impot sur les societes
        code = m.group(1).upper()
        label = ABBREVIATIONS.get(code) or IMPOT_LABELS.get(code)
        out.append(tax_token(code) if code in IMPOT_LABELS else code.lower())
        if label:
            out.extend(_words(fold(label)))
    upper = fold_upper(raw)
    for code, pat in PHRASE_TO_ACRONYM:                      # long form -> acronym
        if pat.search(upper):
            out.append(tax_token(code) if code in IMPOT_LABELS else code.lower())
    return out


def _words(folded: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(folded) if t not in STOPWORDS]


def tokenize(text: str, *, stemming: bool = True, stopwords: bool = True,
             abbreviations: bool = True, extra: list[str] | None = None) -> list[str]:
    """Text -> BM25 tokens. Same function for documents and queries."""
    text = strip_markers(text or "")                          # drop footnote calls [^12]
    replaced, _ = replace_article_refs(text)
    folded = fold(replaced)
    toks = [re.sub(r"\s+", "", t) for t in _TOKEN_RE.findall(folded)]
    if abbreviations:
        toks += acronym_tokens(text)
    if extra:
        toks += [t.lower() for t in extra]
    if stopwords:
        toks = [t for t in toks if t not in STOPWORDS]
    seen_pct = [t for t in toks if t.endswith("%")]           # "30%" also searchable as "30"
    toks += [t[:-1] for t in seen_pct]
    if stemming:
        toks = [stem(t) for t in toks]
    return [t for t in toks if t]


# --------------------------------------------------------------------------------------
# Chunk -> tokens (step 3). Metadata gives exact article / paragraph tokens, which is
# more reliable than re-parsing them out of the text.
# --------------------------------------------------------------------------------------
def chunk_extra_tokens(chunk: dict) -> list[str]:
    out: list[str] = []
    aid = chunk.get("parent_id") if chunk.get("corpus") == "cgi" else None
    if aid:
        out.append(article_token(aid))
        for label in (chunk.get("paragraph_labels") or
                      ([chunk["paragraph_label"]] if chunk.get("paragraph_label") else [])):
            out.append(paragraph_token(aid, label))
    out.extend(tax_token(c) for c in (chunk.get("impot") or []))
    out.append(chunk["corpus"])
    if chunk.get("chunk_type") in ("table", "table_row"):
        out += ["tableau", "tabl"]
    return out


def chunk_text_for_bm25(chunk: dict, *, index_header: bool = True) -> str:
    """What BM25 indexes: the contextual text (header line + text + notes) or the raw text.

    The header line carries the article number, its title and the hierarchy, so a query
    naming an article or a chapter hits it.
    """
    if index_header:
        return chunk.get("texte_contextuel") or chunk["texte"]
    parts = [chunk.get("intitule") or "", chunk["texte"]]
    return "\n".join(p for p in parts if p)
