"""Step 4.1 - query understanding.

Three questions are answered here, all before any search happens:

1. does the query name an article?  -> :mod:`.articleref` (regex, many spellings)
2. is it a conversational follow-up ("et pour les sociétés ?") that must be rewritten
   into a standalone question?  -> LLM rewrite behind :mod:`.llm`, rule-based fallback,
   switch ``retrieval.query.rewrite`` = auto | llm | rules | off
3. what is it asking for: the article itself (``direct``), the article *and* an
   explanation (``mixed``), or a plain search (``search``)?
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..ingestion.textutils import strip_accents
from .articleref import ArticleRef, parse_article_refs
from .config import QueryConfig
from .llm import LLM, LLMCall

# --------------------------------------------------------------------------------------
# Intent words
# --------------------------------------------------------------------------------------
# "just give me the article" wording - these words do NOT make a request "mixed"
_DIRECT_BOILERPLATE = {
    "que", "dit", "dis", "disent", "quel", "quelle", "est", "le", "la", "les", "texte",
    "contenu", "integral", "integralite", "dispositions", "disposition", "prevoit",
    "prevu", "stipule", "enonce", "montre", "affiche", "donne", "donner", "citer",
    "citation", "lire", "lis", "complet", "complete", "exactement", "precisement",
    "article", "articles", "art", "cgi", "code", "general", "impots", "svp", "merci",
    "quoi", "qu", "quels", "quelles", "sur", "de", "du", "des", "a", "au", "aux",
    "contient", "alinea", "alineas", "paragraphe", "paragraphes", "point", "ci",
}
# words that ask for an explanation on top of the text
_EXPLAIN_WORDS = {
    "explique", "expliquer", "explication", "explications", "comment", "pourquoi",
    "signifie", "signification", "sens", "interprete", "interpretation", "resume",
    "resumer", "synthese", "vulgarise", "exemple", "exemples", "pratique", "concretement",
    "difference", "differences", "comparer", "comparaison", "implique", "consequence",
    "consequences", "portee", "applique", "application", "applicable", "cas",
}
# conversational follow-ups
_CONJ_START = ("et ", "et,", "mais ", "ou ", "donc ", "puis ", "aussi ", "alors ")
_ANAPHORA = ("ce cas", "cette", "ces ", "celui", "celle", "ceux", "cela", "ca ", "idem",
             "pareil", "le meme", "la meme", "les memes", "et si", "quid", "pour eux",
             "pour elles", "pour lui", "y a-t-il", "dans ce", "precedent", "ci-dessus",
             "la question", "meme chose")
_PREP_START = ("pour ", "en ", "dans ", "avec ", "sans ", "chez ", "apres ", "avant ",
               "depuis ", "sous ", "sur ", "a partir", "au dela", "jusqu")
_DETERMINERS = ("le ", "la ", "les ", "l'", "un ", "une ", "des ", "du ", "de ", "d'",
                "ce ", "cet ", "cette ", "ces ", "mon ", "leur ", "leurs ", "son ", "ses ")
_QUESTION_WORDS = ("quel", "quelle", "quels", "quelles", "combien", "comment", "pourquoi",
                   "qui", "quoi", "ou ", "est-ce", "qu'est")

REWRITE_SYSTEM = (
    "Tu reformules des questions de suivi en questions autonomes, pour un moteur de "
    "recherche documentaire sur le Code Général des Impôts marocain.\n"
    "Règles :\n"
    "- utilise l'historique pour remplacer les références implicites (pronoms, « et pour "
    "... ? », « dans ce cas ») par les termes explicites ;\n"
    "- garde la langue et le vocabulaire juridique d'origine, n'ajoute aucune information "
    "qui ne vient pas de l'historique ;\n"
    "- réponds uniquement par la question reformulée, sur une seule ligne, sans guillemets.")


@dataclass
class Rewrite:
    applied: bool = False
    method: str = "none"             # llm | rules | none
    original: str = ""
    rewritten: str = ""
    reason: str = ""
    llm: LLMCall | None = None


@dataclass
class QueryAnalysis:
    raw: str
    text: str                                        # what the search stages use
    kind: str = "search"                             # direct | mixed | search
    refs: list[ArticleRef] = field(default_factory=list)       # all references found
    direct_refs: list[ArticleRef] = field(default_factory=list)  # internal (CGI) ones
    external_refs: list[ArticleRef] = field(default_factory=list)
    is_follow_up: bool = False
    rewrite: Rewrite = field(default_factory=Rewrite)
    residual_words: list[str] = field(default_factory=list)     # content words beyond the ref
    explain_words: list[str] = field(default_factory=list)

    @property
    def article_ids(self) -> list[str]:
        return [r.article_id for r in self.direct_refs]


# --------------------------------------------------------------------------------------
def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", strip_accents(text or "").lower()).strip()


def _content_words(text: str) -> list[str]:
    from .textnorm import STOPWORDS

    return [w for w in re.findall(r"[a-z]+", _norm(text))
            if len(w) > 1 and w not in STOPWORDS]


def is_follow_up(query: str, history: list[dict] | None) -> tuple[bool, str]:
    """Rule-based follow-up detection. Returns (verdict, reason)."""
    if not history:
        return False, "no history"
    q = _norm(query)
    if parse_article_refs(query):
        return False, "names an article explicitly"
    if q.startswith(_CONJ_START):
        return True, "starts with a coordinating conjunction"
    for marker in _ANAPHORA:
        if marker in q:
            return True, f"anaphoric marker {marker!r}"
    words = _content_words(q)
    if len(words) <= 5 and q.startswith(_PREP_START) and not q.startswith(_QUESTION_WORDS):
        return True, "short prepositional phrase without a question word"
    if len(words) <= 3 and q.startswith(_DETERMINERS):
        return True, "short noun phrase"
    return False, "self-contained"


def _last_user_question(history: list[dict]) -> str:
    for turn in reversed(history or []):
        if turn.get("role") in ("user", None) and (turn.get("content") or "").strip():
            return turn["content"].strip()
    return ""


def rule_rewrite(query: str, history: list[dict]) -> str:
    """Merge the follow-up with the previous question, deterministically.

    "Quel est le taux de l'IS ?" + "et pour les sociétés agricoles ?"
    -> "Quel est le taux de l'IS pour les sociétés agricoles ?"
    """
    previous = _last_user_question(history)
    if not previous:
        return query
    tail = query.strip()
    tail = re.sub(r"^\s*(et|mais|ou|donc|puis|alors|aussi)\s*,?\s*", "", tail, flags=re.I)
    tail = tail.strip(" ?!.")
    if not tail:
        return previous
    base = previous.strip().rstrip(" ?!.")
    first = _norm(tail).split(" ")[0] + " "
    joiner = " " if _norm(tail).startswith(_PREP_START) else " pour "
    if first in ("si ", "quand ", "lorsque "):
        joiner = " "
    return f"{base}{joiner}{tail} ?"


def rewrite_query(query: str, history: list[dict] | None, cfg: QueryConfig,
                  llm: LLM | None = None) -> Rewrite:
    """Rewrite a follow-up into a standalone question (LLM first, rules as fallback)."""
    rw = Rewrite(original=query, rewritten=query)
    if cfg.rewrite == "off":
        rw.reason = "rewrite disabled (query.rewrite = off)"
        return rw
    follow_up, reason = is_follow_up(query, history)
    if not follow_up:
        rw.reason = f"not a follow-up: {reason}"
        return rw
    turns = (history or [])[-cfg.history_turns:]
    if cfg.rewrite in ("llm", "auto") and llm is not None and llm.available():
        transcript = "\n".join(f"{t.get('role', 'user')}: {t.get('content', '')}" for t in turns)
        call = llm.complete(REWRITE_SYSTEM,
                            f"Historique :\n{transcript}\n\nQuestion de suivi : {query}\n\n"
                            f"Question reformulée :")
        rw.llm = call
        if call.ok and call.text:
            rw.applied, rw.method = True, "llm"
            rw.rewritten = call.text.splitlines()[0].strip().strip('"')
            rw.reason = f"follow-up ({reason}), rewritten by {call.model}"
            return rw
        if cfg.rewrite == "llm":
            rw.reason = f"follow-up ({reason}) but LLM rewrite failed: {call.error}"
            return rw
    if cfg.rewrite in ("rules", "auto"):
        rewritten = rule_rewrite(query, turns)
        rw.applied = rewritten.strip() != query.strip()
        rw.method = "rules" if rw.applied else "none"
        rw.rewritten = rewritten
        detail = f" (LLM unavailable: {rw.llm.error})" if rw.llm and not rw.llm.ok else ""
        if llm is not None and not llm.available() and not detail:
            detail = f" (LLM unavailable: {getattr(llm, 'reason', 'n/a')})"
        rw.reason = f"follow-up ({reason}), rule-based rewrite{detail}"
    return rw


# --------------------------------------------------------------------------------------
def classify(query: str, refs: list[ArticleRef]) -> tuple[str, list[str], list[str]]:
    """direct / mixed / search, plus the residual content words and explain words."""
    internal = [r for r in refs if not r.external]
    text = _norm(query)
    for r in refs:                                    # remove the reference wording itself
        text = text.replace(_norm(r.raw), " ")
    words = [w for w in _content_words(text) if w not in _DIRECT_BOILERPLATE]
    explain = [w for w in words if w in _EXPLAIN_WORDS]
    if not internal:
        return "search", words, explain
    if explain or len(words) - len(explain) >= 2:
        return "mixed", words, explain
    return "direct", words, explain


def analyse(query: str, history: list[dict] | None = None, cfg: QueryConfig | None = None,
            llm: LLM | None = None) -> QueryAnalysis:
    """Full query understanding: rewrite, references, intent."""
    cfg = cfg or QueryConfig()
    rw = rewrite_query(query, history, cfg, llm)
    text = rw.rewritten if rw.applied else query
    refs = parse_article_refs(text) if cfg.detect_direct_article else []
    kind, words, explain = classify(text, refs)
    return QueryAnalysis(
        raw=query, text=text, kind=kind, refs=refs,
        direct_refs=[r for r in refs if not r.external],
        external_refs=[r for r in refs if r.external],
        is_follow_up=rw.applied or rw.reason.startswith("follow-up"),
        rewrite=rw, residual_words=words, explain_words=explain,
    )
