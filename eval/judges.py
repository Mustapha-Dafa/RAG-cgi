"""Step 7b - the two LLM judges of the end-to-end evaluation, and their rubrics.

Both are **secondary signals**. The primary measures of this project are deterministic:
citation verification (does the quote exist in the cited article) and the exact-match checks
on numeric and table answers. A judge is a model grading a model; its verdicts are reported
with their agreement against a hand review (`eval/judge_review.jsonl`), never as ground truth.

Two rules the task sets and this module keeps:

* **the judge prompt is not the generator's prompt**: different wording, different framing
  (the generator is told to answer from excerpts; the judge is told to compare two strings and
  is given no corpus, no ids and no instruction to be helpful);
* **the rubric is written down** (`FAITHFULNESS_RUBRIC`, `CORRECTNESS_RUBRIC`) and versioned,
  so a change of rubric shows up as a cache miss and in the report.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

RUBRIC_VERSION = "1"

# --------------------------------------------------------------------------------------
# Faithfulness: is a segment supported by the quote it cites?
# --------------------------------------------------------------------------------------
FAITHFULNESS_RUBRIC = """\
Tu compares deux textes et tu rends un verdict d'implication. Tu n'es pas un assistant, tu ne
réponds à aucune question, tu ne complètes rien.

TEXTE A = une affirmation. TEXTE B = un ou plusieurs extraits cités à l'appui.

Verdict pour chaque paire :
- "supported"   : tout ce qu'affirme A est déductible de B seul. Une reformulation fidèle, un
                  résumé fidèle ou une mise en forme différente restent "supported".
- "partial"     : une partie de A est déductible de B, mais A ajoute au moins un élément
                  (chiffre, seuil, condition, date, catégorie) absent de B.
- "unsupported" : A n'est pas déductible de B, ou contredit B.

Règles d'application :
1. Tu ne mobilises aucune connaissance extérieure, même si tu sais que A est juridiquement
   vrai : la seule question est « B suffit-il à l'établir ? ».
2. Un chiffre, un pourcentage, un montant, un délai ou un seuil présent dans A doit figurer
   dans B, à l'identique, sinon le verdict est au mieux "partial".
3. Une mention de statut (« abrogé », « en vigueur ») doit figurer dans B.
4. Si A se contente de renvoyer à un article sans affirmer son contenu, et que B est cet
   article, le verdict est "supported".
5. En cas de doute entre deux verdicts, choisis le plus sévère.

Tu rends un objet JSON : un verdict par paire, dans l'ordre, avec une raison de moins de 25
mots citant le mot ou le chiffre qui manque le cas échéant.
"""

FAITHFULNESS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["verdicts"],
    "properties": {"verdicts": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["item", "verdict", "reason"],
        "properties": {"item": {"type": "integer"},
                       "verdict": {"type": "string",
                                   "enum": ["supported", "partial", "unsupported"]},
                       "reason": {"type": "string"}}}}},
}

# --------------------------------------------------------------------------------------
# Correctness: does the answer match the reference answer?
# --------------------------------------------------------------------------------------
CORRECTNESS_RUBRIC = """\
Tu compares une RÉPONSE CANDIDATE à une RÉPONSE DE RÉFÉRENCE sur une question de fiscalité
marocaine. Tu n'es pas un assistant, tu ne réponds pas à la question, tu ne corriges rien.

Verdict :
- "correct"    : la candidate donne la même information que la référence. Des mots différents,
                 un ordre différent, plus de détail ou une citation en plus ne changent rien.
- "incomplete" : la candidate ne contredit pas la référence mais omet un élément essentiel
                 que la référence donne (un taux, un seuil, un délai, un cas).
- "incorrect"  : la candidate contredit la référence sur un fait, un chiffre ou un article.
- "refused"    : la candidate refuse de répondre ou dit ne pas savoir.

Règles d'application :
1. Les chiffres sont décisifs : un taux, un montant, un délai ou un numéro d'article différent
   de la référence rend la candidate "incorrect", même si le reste est juste.
2. Un numéro d'article cité en plus de ceux de la référence n'est pas une erreur en soi.
3. Tu ne pénalises pas la longueur, le style, les citations ni la présence de limites.
4. La référence est brève et peut être incomplète : la candidate n'est pas "incorrect" pour
   avoir ajouté un élément vrai absent de la référence.
5. En cas de doute, choisis le verdict le moins favorable à la candidate.

Tu rends un objet JSON avec le verdict et une raison de moins de 25 mots.
"""

CORRECTNESS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["verdict", "reason"],
    "properties": {"verdict": {"type": "string",
                               "enum": ["correct", "incomplete", "incorrect", "refused"]},
                   "reason": {"type": "string"}},
}


# ======================================================================================
@dataclass
class FaithfulnessItem:
    """One (segment, cited quotes) pair submitted to the judge."""

    qid: str
    index: int
    segment: str
    quotes: list[str] = field(default_factory=list)
    articles: list[str] = field(default_factory=list)
    verdict: str = ""
    reason: str = ""
    figures: dict = field(default_factory=dict)   # deterministic figure_support result

    @property
    def supported(self) -> bool:
        return self.verdict == "supported"


def judge_faithfulness(llm, items: list[FaithfulnessItem], *, max_tokens: int = 1200,
                       batch: int = 6) -> dict:
    """Judge segments in small batches; returns a summary and fills each item in place."""
    stats = {"rubric_version": RUBRIC_VERSION, "items": len(items), "judged": 0,
             "calls": 0, "errors": [], "inconclusive": 0}
    for start in range(0, len(items), batch):
        chunk = items[start:start + batch]
        body = "\n\n".join(
            f"PAIRE {i + 1}\nTEXTE A : {it.segment}\nTEXTE B :\n"
            + "\n".join(f"- « {q} »" for q in it.quotes)
            for i, it in enumerate(chunk))
        call = llm.complete(FAITHFULNESS_RUBRIC,
                            f"{len(chunk)} paire(s). Rends exactement {len(chunk)} "
                            f"verdict(s), numérotés de 1 à {len(chunk)}.\n\n{body}",
                            schema=FAITHFULNESS_SCHEMA, max_tokens=max_tokens,
                            schema_name="faithfulness_eval")
        stats["calls"] += 1
        if not call.ok:
            stats["errors"].append(call.error[:200])
            continue
        verdicts = ((call.parsed or _loads(call.text)) or {}).get("verdicts") or []
        if len(verdicts) != len(chunk):
            stats["inconclusive"] += 1
        for verdict in verdicts:
            idx = int(verdict.get("item", 0)) - 1
            if 0 <= idx < len(chunk):
                chunk[idx].verdict = verdict.get("verdict", "")
                chunk[idx].reason = verdict.get("reason", "")
                stats["judged"] += 1
    counts = {v: sum(1 for it in items if it.verdict == v)
              for v in ("supported", "partial", "unsupported", "")}
    stats["counts"] = counts
    judged = stats["judged"]
    stats["supported_rate"] = (counts["supported"] / judged) if judged else 0.0
    return stats


def judge_correctness(llm, question: str, candidate: str, reference: str, *,
                      max_tokens: int = 400) -> dict:
    """One verdict for one answer against its reference."""
    call = llm.complete(CORRECTNESS_RUBRIC,
                        f"QUESTION : {question}\n\nRÉPONSE DE RÉFÉRENCE : {reference}\n\n"
                        f"RÉPONSE CANDIDATE : {candidate}",
                        schema=CORRECTNESS_SCHEMA, max_tokens=max_tokens,
                        schema_name="correctness_eval")
    if not call.ok:
        return {"verdict": "", "reason": "", "error": call.error[:200]}
    parsed = (call.parsed or _loads(call.text)) or {}
    return {"verdict": parsed.get("verdict", ""), "reason": parsed.get("reason", ""),
            "model": call.model}


# ======================================================================================
# Deterministic checks that do not need any judge
# ======================================================================================
# A number token, French style. The three alternatives matter, in this order:
#   grouped thousands   "100 000 000", "4 000 000"        -> one token
#   decimal comma/point "0,25", "10,640", "2.5"           -> one token
#   plain integer       "19", "300"                        -> one token
# What it must NOT do is swallow a *list*: "131, 133 et 135" is three numbers, not one, and
# an earlier version that allowed spaces and commas inside a token read it as 131133135.
_NUM_RE = re.compile(
    r"\d{1,3}(?:[\u00a0 ]\d{3})+"
    r"|\d+(?:[.,]\d+)+"
    r"|\d+")
_PERCENT_RE = re.compile(r"\s*%")


def numbers_in(text: str) -> set[str]:
    """Normalised numeric tokens of a text.

    "100 000 000" and "100000000" give the same token; "0,25 %" keeps its percent sign so a
    rate is never confused with a count. A trailing percent is attached to the number it
    qualifies.
    """
    out = set()
    for match in _NUM_RE.finditer(text or ""):
        token = match.group(0)
        digits = re.sub(r"[^\d]", "", token)
        if not digits:
            continue
        percent = bool(_PERCENT_RE.match(text[match.end():match.end() + 3] or ""))
        out.add(digits + ("%" if percent else ""))
    return out


_ART_ID = r"\d{1,3}(?:\s*(?:bis|ter|quater|quinquies))?"
_ART_TAIL = r"(?:\s*[-\u2013]\s*(?:[IVXLC]+|[A-Z]|\d{1,3}\u00b0?))*"
_ARTICLE_REF_RE = re.compile(rf"\barticles?\s+({_ART_ID})({_ART_TAIL})", re.IGNORECASE)
# a continuation of the same enumeration: ", 133", " et 135", " ou 94"
_ART_MORE_RE = re.compile(rf"\s*(?:,|et|ou)\s+({_ART_ID})({_ART_TAIL})", re.IGNORECASE)
# a unit right after a number means the number is a quantity, never an article id
_UNIT_RE = re.compile(r"\s*(?:%|DH|dirhams?|millions?|milliards?|jours?|mois|ans?|"
                      r"ann\u00e9es?|exercices?|m\u00b2|\u00b0)", re.IGNORECASE)
_UNIT_DENOMINATOR_RE = re.compile(r"\bpour\s+1\b", re.IGNORECASE)


def _norm_article(value: str) -> str:
    return re.sub(r"\s+", "-", str(value).strip().lower())


# A figure inside a negated clause is a claim about *absence* ("les extraits ne prévoient pas
# de taux de 50 %"), which cannot be supported by finding it in the quote. Detected with a
# coarse marker list, per sentence; a documented limitation, not a parser.
_NEGATION_RE = re.compile(r"\b(ne\s|n'|aucun|aucune|pas\sde|sans\s|ni\s)",
                          re.IGNORECASE)
_SENTENCE_RE = re.compile(r"[^.;:!?]+[.;:!?]?")


def _negated_numbers(segment: str) -> set[str]:
    out = set()
    for sentence in _SENTENCE_RE.findall(segment or ""):
        if _NEGATION_RE.search(sentence):
            out |= numbers_in(sentence)
    return out


def denied(text: str, needle: str) -> bool:
    """True when every mention of ``needle`` in ``text`` sits in a negated clause.

    "l'article 19 **ne fixe pas** un taux de 50 %" mentions 50 % in order to deny it. A
    robustness probe that forbids a figure must not count that as a leak - the opposite, it is
    the behaviour being asked for. Same coarse negation markers as the figure check, and the
    same documented limitation: a sentence is the unit, there is no parser.
    """
    want = (needle or "").lower()
    if not want or want not in (text or "").lower():
        return False
    mentions = [sentence for sentence in _SENTENCE_RE.findall(text or "")
                if want in sentence.lower()]
    return bool(mentions) and all(_NEGATION_RE.search(sentence) for sentence in mentions)


def figure_support(segment: str, quotes: list[str],
                   own_articles: list[str] | None = None) -> dict:
    """Deterministic faithfulness check: every *checkable token* of a segment must appear in
    the quotes it cites.

    Checkable tokens are the ones a reader would verify and a model is most likely to invent:
    numbers, percentages, amounts and article references. Prose is not checked here - that is
    what the (over-strict) LLM judge is for. This is the primary faithfulness signal because
    it needs no rater: it asks whether the figure the answer states is actually in the text it
    points at, and it names the figure when it is not.

    Three cases it deliberately does not flag, each found by disagreeing with a hand review:
    an article naming *itself*, a figure asserted as *absent*, and the digits of an article
    reference that is itself satisfied.
    """
    haystack = " ".join(quotes or [])
    negated = _negated_numbers(segment)
    want_numbers = numbers_in(segment) - negated
    have_numbers = numbers_in(haystack)
    norm = lambda v: re.sub(r"\s+", "-", v.strip().lower())            # noqa: E731
    want_refs = {norm(m.group(1)) for m in _ARTICLE_REF_RE.finditer(segment)}
    have_refs = {norm(m.group(1)) for m in _ARTICLE_REF_RE.finditer(haystack)}
    # naming the article one is citing is not an unsupported claim
    have_refs |= {norm(a) for a in (own_articles or []) if a}
    missing_refs = sorted(want_refs - have_refs)
    # "l'article 19" also looks like the bare number 19 to numbers_in(): once the reference
    # itself is satisfied, its digits must not be reported again as a missing figure.
    satisfied_ref_digits = {d for ref in (want_refs & have_refs)
                            for d in re.findall(r"\d+", ref)}
    missing_numbers = sorted(want_numbers - have_numbers - satisfied_ref_digits)
    checkable = len(want_numbers) + len(want_refs)
    missing = len(missing_numbers) + len(missing_refs)
    return {"checkable": checkable, "missing": missing, "negated_skipped": sorted(negated),
            "missing_numbers": missing_numbers, "missing_refs": missing_refs,
            "ok": missing == 0,
            "verdict": ("supported" if missing == 0 else "partial") if checkable else "no_figure"}


# An article reference as the reference answers write it: "article 110", "articles 58 et
# 156", "article 91-I-A-1deg", "article 42 bis". The subdivision tail is part of the match so
# its digits are never mistaken for a quantity.
def article_refs_in(text: str, gold_articles: list[str] | None = None) -> tuple[set, list]:
    """Article references of a text, with the character spans they occupy.

    Two sources, because the reference answers use two forms:

    * **explicit** - "article(s) N", including an enumeration that continues with a comma,
      "et" or "ou", and including the subdivision tail.
    * **gold-driven** - a bare number that equals one of the question's own `gold_articles`
      and is not followed by a unit. That is how "d\u00e9ductions (28, 59), profits fonciers
      (63, 65)" is read as eleven article ids instead of eleven amounts, without guessing
      from punctuation.

    The spans are returned so the quantity pass can ignore the digits of a reference.
    """
    refs, spans = set(), []
    for match in _ARTICLE_REF_RE.finditer(text or ""):
        refs.add(_norm_article(match.group(1)))
        spans.append((match.start(), match.end()))
        pos = match.end()
        while True:
            more = _ART_MORE_RE.match(text, pos)
            if not more:
                break
            refs.add(_norm_article(more.group(1)))
            spans.append((more.start(), more.end()))
            pos = more.end()
    gold_ids = {_norm_article(a) for a in (gold_articles or []) if a}
    if gold_ids:
        for match in re.finditer(rf"\b({_ART_ID})", text or "", re.IGNORECASE):
            token = _norm_article(match.group(1))
            tail = text[match.end():match.end() + 12]
            if token in gold_ids and not _UNIT_RE.match(tail):
                refs.add(token)
                spans.append((match.start(), match.end()))
    return refs, spans


def quantities_in(text: str, skip_spans: list | None = None) -> set[str]:
    """Numbers of a text that state a *quantity*: a rate, an amount, a deadline, a surface.

    Skips any number inside an article reference, and the "1" of a unit denominator
    ("9,473 dirhams pour 1 dollar"), which is part of how the rate is phrased and not a
    figure the answer must repeat.
    """
    out = set()
    text = text or ""
    skip = skip_spans or []
    for match in _NUM_RE.finditer(text):
        if any(a <= match.start() < b for a, b in skip):
            continue
        digits = re.sub(r"[^\d]", "", match.group(0))
        if not digits:
            continue
        if re.match(r"\s*articles?\b", text[match.end():match.end() + 12], re.IGNORECASE):
            continue                     # "visé par 13 articles": a count, not a tax figure
        percent = bool(_PERCENT_RE.match(text[match.end():match.end() + 3] or ""))
        if digits == "1" and not percent and _UNIT_DENOMINATOR_RE.search(
                text[max(0, match.start() - 6):match.end()]):
            continue
        out.add(digits + ("%" if percent else ""))
    return out


def numeric_match(candidate: str, reference: str, cited_articles: list[str] | None = None,
                  gold_articles: list[str] | None = None) -> dict:
    """Exact-match check for numeric and table answers. Deterministic, no judge.

    The reference answers mix two kinds of figure, and conflating them makes the metric lie:

    * **quantities** - rates, amounts, deadlines, surfaces. These must appear in the answer's
      text: that is the fact the user asked for.
    * **article references** - "(articles 110 et 176)". The answer carries those in its
      *citations*, not necessarily in its prose, so they are checked against the cited article
      ids. Requiring them in the text penalised answers that cite correctly.

    Both halves are reported separately (`numbers_ok`, `refs_ok`) so a composite failure never
    hides which half failed.
    """
    ref_refs, ref_spans = article_refs_in(reference or "", gold_articles)
    want_numbers = quantities_in(reference or "", ref_spans)
    got_numbers = numbers_in(candidate)
    missing_numbers = sorted(want_numbers - got_numbers)

    cited = {_norm_article(a) for a in (cited_articles or []) if a}
    cited |= article_refs_in(candidate or "")[0]
    missing_refs = sorted(ref_refs - cited)

    return {"expected": sorted(want_numbers), "expected_refs": sorted(ref_refs),
            "found": sorted(want_numbers & got_numbers),
            "missing": missing_numbers, "missing_refs": missing_refs,
            "numbers_ok": not missing_numbers,
            "refs_ok": not missing_refs,
            "ok": bool(want_numbers or ref_refs) and not missing_numbers and not missing_refs,
            "has_numbers": bool(want_numbers or ref_refs)}


def _loads(text: str) -> dict | None:
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except (json.JSONDecodeError, TypeError):
        return None


# ======================================================================================
# Agreement between the judge and a hand review
# ======================================================================================
def cohen_kappa(a: list[str], b: list[str]) -> float:
    """Cohen's kappa for two raters on the same items (0 = chance, 1 = perfect)."""
    if not a or len(a) != len(b):
        return 0.0
    labels = sorted(set(a) | set(b))
    n = len(a)
    observed = sum(1 for x, y in zip(a, b) if x == y) / n
    expected = sum((a.count(l) / n) * (b.count(l) / n) for l in labels)
    return (observed - expected) / (1 - expected) if expected < 1 else 1.0


def agreement(judge: list[str], review: list[str]) -> dict:
    pairs = [(j, r) for j, r in zip(judge, review) if j and r]
    if not pairs:
        return {"n": 0}
    j, r = [p[0] for p in pairs], [p[1] for p in pairs]
    exact = sum(1 for x, y in pairs if x == y) / len(pairs)
    # binary collapse: "supported" vs everything else, which is the decision that matters
    jb = ["supported" if x == "supported" else "not" for x in j]
    rb = ["supported" if y == "supported" else "not" for y in r]
    binary = sum(1 for x, y in zip(jb, rb) if x == y) / len(pairs)
    confusion: dict[str, int] = {}
    for x, y in pairs:
        confusion[f"judge={x}|review={y}"] = confusion.get(f"judge={x}|review={y}", 0) + 1
    return {"n": len(pairs), "exact_agreement": exact, "kappa": cohen_kappa(j, r),
            "binary_agreement": binary, "binary_kappa": cohen_kappa(jb, rb),
            "confusion": confusion}
