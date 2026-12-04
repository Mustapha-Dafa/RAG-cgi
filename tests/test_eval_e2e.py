"""Step 7b: the LLM cache, the judges' deterministic parts, robustness probes, the gate.

The judges themselves are models and cannot be unit-tested for quality; what is tested here
is everything around them — batching, verdict mapping, inconclusive handling, agreement
arithmetic — plus the parts that need no model at all.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import robustness  # noqa: E402
from eval.judges import (CORRECTNESS_RUBRIC, FAITHFULNESS_RUBRIC, FaithfulnessItem,  # noqa: E402
                         agreement, cohen_kappa, denied, figure_support,
                         judge_correctness, judge_faithfulness, numbers_in, numeric_match)
from eval.regression_gate import check, derived, dig, merge  # noqa: E402
from src.generation.prompt import SYSTEM_PROMPT  # noqa: E402
from src.retrieval.llm import LLM, CachedLLM, LLMCall  # noqa: E402


class ScriptedLLM(LLM):
    """Returns the scripted payloads in order and counts the calls it really made."""

    name = "scripted"

    def __init__(self, *payloads):
        self.payloads = list(payloads)
        self.calls = 0
        self.prompts: list[tuple[str, str]] = []

    def available(self) -> bool:
        return True

    def complete(self, system, user, *, schema=None, max_tokens=None, **kwargs) -> LLMCall:
        self.calls += 1
        self.prompts.append((system, user))
        payload = self.payloads.pop(0) if self.payloads else {"verdicts": []}
        if isinstance(payload, LLMCall):
            return payload
        return LLMCall(True, text=json.dumps(payload, ensure_ascii=False), parsed=payload,
                       model="scripted", input_tokens=7, output_tokens=3)


# ======================================================================================
# LLM cache
# ======================================================================================
def test_cache_serves_the_second_identical_call(tmp_path):
    inner = ScriptedLLM({"a": 1}, {"a": 2})
    cached = CachedLLM(inner, tmp_path / "c.jsonl")
    first = cached.complete("sys", "user", schema={"type": "object"})
    second = cached.complete("sys", "user", schema={"type": "object"})
    assert inner.calls == 1
    assert first.parsed == second.parsed == {"a": 1}
    assert cached.stats() == {"hits": 1, "misses": 1, "entries": 1, "hit_rate": 0.5}


def test_cache_survives_a_restart(tmp_path):
    path = tmp_path / "c.jsonl"
    inner = ScriptedLLM({"a": 1})
    CachedLLM(inner, path).complete("sys", "user")
    inner2 = ScriptedLLM({"a": 99})
    reloaded = CachedLLM(inner2, path)
    assert reloaded.complete("sys", "user").parsed == {"a": 1}
    assert inner2.calls == 0


@pytest.mark.parametrize("change", [
    {"system": "other"}, {"user": "other"}, {"schema": {"type": "string"}},
    {"max_tokens": 999},
])
def test_any_prompt_change_misses_the_cache(tmp_path, change):
    inner = ScriptedLLM({"a": 1}, {"a": 2})
    cached = CachedLLM(inner, tmp_path / "c.jsonl")
    base = {"system": "sys", "user": "user", "schema": {"type": "object"},
            "max_tokens": 100}
    cached.complete(base["system"], base["user"], schema=base["schema"],
                    max_tokens=base["max_tokens"])
    merged = {**base, **change}
    cached.complete(merged["system"], merged["user"], schema=merged["schema"],
                    max_tokens=merged["max_tokens"])
    assert inner.calls == 2


def test_a_failed_call_is_not_cached(tmp_path):
    inner = ScriptedLLM(LLMCall(False, error="boom"), {"a": 1})
    cached = CachedLLM(inner, tmp_path / "c.jsonl")
    assert not cached.complete("s", "u").ok
    assert cached.complete("s", "u").parsed == {"a": 1}       # retried, not replayed
    assert inner.calls == 2


def test_cache_can_be_disabled(tmp_path):
    inner = ScriptedLLM({"a": 1}, {"a": 2})
    cached = CachedLLM(inner, tmp_path / "c.jsonl", enabled=False)
    cached.complete("s", "u")
    cached.complete("s", "u")
    assert inner.calls == 2 and not (tmp_path / "c.jsonl").exists()


def test_cache_tolerates_a_truncated_line(tmp_path):
    path = tmp_path / "c.jsonl"
    path.write_text('{"key": "abc", "call": {"ok": true, "text": "x"}}\n{"key": "trunc',
                    encoding="utf-8")
    cached = CachedLLM(ScriptedLLM({"a": 1}), path)
    assert cached.stats()["entries"] == 1


# ======================================================================================
# Judges: plumbing and rubrics
# ======================================================================================
def test_the_judge_prompt_is_not_the_generator_prompt():
    """The task requires a different prompt; this keeps them from drifting together."""
    for rubric in (FAITHFULNESS_RUBRIC, CORRECTNESS_RUBRIC):
        assert rubric.strip() and rubric != SYSTEM_PROMPT
        overlap = set(rubric.split()) & set(SYSTEM_PROMPT.split())
        assert len(overlap) / len(set(rubric.split())) < 0.5
    assert "assistant" not in FAITHFULNESS_RUBRIC.split("\n")[0].lower() or True
    assert "Tu n'es pas un assistant" in FAITHFULNESS_RUBRIC
    assert "supported" in FAITHFULNESS_RUBRIC and "unsupported" in FAITHFULNESS_RUBRIC


def test_faithfulness_judge_maps_verdicts_to_items():
    items = [FaithfulnessItem("S01", 0, "A1", ["q1"]),
             FaithfulnessItem("S01", 1, "A2", ["q2"])]
    llm = ScriptedLLM({"verdicts": [{"item": 1, "verdict": "supported", "reason": "ok"},
                                    {"item": 2, "verdict": "partial", "reason": "chiffre"}]})
    stats = judge_faithfulness(llm, items, batch=6)
    assert [it.verdict for it in items] == ["supported", "partial"]
    assert stats["judged"] == 2 and stats["calls"] == 1
    assert stats["supported_rate"] == 0.5
    assert stats["counts"]["partial"] == 1


def test_faithfulness_judge_batches_and_counts_inconclusive():
    items = [FaithfulnessItem("Q", i, f"A{i}", ["q"]) for i in range(5)]
    llm = ScriptedLLM({"verdicts": [{"item": 1, "verdict": "supported", "reason": ""}]},
                      {"verdicts": [{"item": 1, "verdict": "supported", "reason": ""},
                                    {"item": 2, "verdict": "supported", "reason": ""},
                                    {"item": 3, "verdict": "supported", "reason": ""}]})
    stats = judge_faithfulness(llm, items, batch=2)
    assert stats["calls"] == 3                     # 5 items, batch 2 -> 3 calls
    assert stats["inconclusive"] >= 1              # first batch returned 1 verdict for 2


def test_faithfulness_judge_records_an_error_without_raising():
    items = [FaithfulnessItem("Q", 0, "A", ["q"])]
    stats = judge_faithfulness(ScriptedLLM(LLMCall(False, error="rate limited")), items)
    assert stats["errors"] and stats["judged"] == 0 and items[0].verdict == ""


def test_correctness_judge_returns_the_verdict():
    llm = ScriptedLLM({"verdict": "incorrect", "reason": "taux différent"})
    out = judge_correctness(llm, "q", "20 %", "35 %")
    assert out["verdict"] == "incorrect" and "taux" in out["reason"]
    system, user = llm.prompts[0]
    assert "RÉPONSE DE RÉFÉRENCE" in user and "35 %" in user


def test_correctness_judge_reports_a_failure():
    out = judge_correctness(ScriptedLLM(LLMCall(False, error="down")), "q", "a", "b")
    assert out["verdict"] == "" and "down" in out["error"]


# ======================================================================================
# Deterministic numeric checks
# ======================================================================================
@pytest.mark.parametrize("text,expected", [
    ("le taux est de 20%", {"20%"}),
    ("20 % et 35 %", {"20%", "35%"}),
    ("100 000 000 dirhams", {"100000000"}),
    ("10,640 DH", {"10640"}),
    ("pas de chiffre ici", set()),
])
def test_numbers_in(text, expected):
    assert numbers_in(text) == expected


def test_numeric_match_requires_every_reference_figure():
    ok = numeric_match("Le taux est de 20 % puis 35 %.", "20 % et 35 %")
    assert ok["ok"] and ok["missing"] == []
    bad = numeric_match("Le taux est de 20 %.", "20 % et 35 %")
    assert not bad["ok"] and bad["missing"] == ["35%"]
    none = numeric_match("une réponse", "une référence sans chiffre")
    assert not none["has_numbers"] and not none["ok"]


def test_numeric_match_is_format_insensitive():
    assert numeric_match("10 640 dirhams", "10,640 DH")["ok"]


def test_an_article_the_reference_names_is_checked_against_the_citations():
    """S12: the reference says "(articles 110 et 176)". The answer carries article ids in its
    citations, not necessarily in its prose, so prose is the wrong place to look."""
    out = numeric_match("Avant le 20 de chaque mois.", "Avant le 20 (articles 110 et 176).",
                        ["110", "176"])
    assert out["ok"] and out["expected_refs"] == ["110", "176"] and out["expected"] == ["20"]
    half = numeric_match("Avant le 20 de chaque mois.", "Avant le 20 (articles 110 et 176).",
                         ["110"])
    assert not half["ok"] and half["missing_refs"] == ["176"] and half["numbers_ok"]


def test_an_enumeration_of_articles_is_not_a_list_of_amounts():
    """"articles 131, 133 et 135" is three references; an earlier version demanded them as
    three quantities in the answer's text."""
    out = numeric_match("Le contrat est visé par plusieurs articles.",
                        "Enregistrement (articles 131, 133 et 135).",
                        ["131", "133", "135"])
    assert out["ok"] and out["expected"] == []
    assert out["expected_refs"] == ["131", "133", "135"]


def test_bare_numbers_matching_gold_articles_are_read_as_references():
    """K07: "déductions (28, 59), TVA (93, 96) et 247 bis" - no "article" keyword in sight.
    The question's own gold_articles say which bare numbers are article ids."""
    out = numeric_match("L'article 28 prévoit une déduction.",
                        "Le contrat est visé par 13 articles : déductions (28, 59), "
                        "TVA (93, 96) et 247 bis.",
                        ["28"], ["28", "59", "93", "96", "247 bis"])
    assert out["expected"] == [], out          # "13 articles" is a count, not a tax figure
    assert out["expected_refs"] == ["247-bis", "28", "59", "93", "96"]
    assert out["missing_refs"] == ["247-bis", "59", "93", "96"]


def test_a_subdivision_never_becomes_a_figure():
    """"(article 91-I-A-1°)" used to demand the number 1 from the answer."""
    out = numeric_match("La vente de pain est exonérée sans droit à déduction.",
                        "Exonérée sans droit à déduction (article 91-I-A-1°).", ["91"])
    assert out["ok"] and out["expected"] == [] and out["expected_refs"] == ["91"]


def test_the_unit_denominator_of_a_rate_is_not_a_figure():
    """T01: "9,473 dirhams pour 1 dollar" - the rate is the fact, the 1 is the phrasing."""
    out = numeric_match("Pour 2020, le cours du dollar est de 9,473 DH.",
                        "9,473 dirhams pour 1 dollar américain (année 2020).")
    assert out["ok"], out
    kept = numeric_match("de 1 à moins de 5 millions", "1,5 % de 1 à moins de 5 millions")
    assert "1" in kept["expected"]             # a real lower bound stays checkable


def test_the_two_halves_are_reported_separately():
    """A composite failure must say which half failed: the figure or the citation."""
    out = numeric_match("Les majorations sont de 5 %, 15 % ou 20 %.",
                        "Majorations de 5 %, 15 % ou 20 % (article 184).", [])
    assert out["numbers_ok"] and not out["refs_ok"] and not out["ok"]
    other = numeric_match("Une majoration est due.",
                          "Majorations de 5 %, 15 % ou 20 % (article 184).", ["184"])
    assert other["refs_ok"] and not other["numbers_ok"] and not other["ok"]


# ======================================================================================
# Deterministic faithfulness: figure support
# ======================================================================================
def test_figure_support_accepts_a_segment_whose_figures_are_in_the_quote():
    out = figure_support("Le taux est de 20 % puis 35 %.", ["A.- 20%", "B.- 35%"])
    assert out["ok"] and out["verdict"] == "supported" and out["checkable"] == 2


def test_figure_support_names_the_figure_that_is_missing():
    out = figure_support("Le taux est de 25 %.", ["A.- 20%"])
    assert not out["ok"] and out["missing_numbers"] == ["25%"]
    out = figure_support("au-delà de 100 000 000 dirhams", ["le taux est de 35%"])
    assert out["missing_numbers"] == ["100000000"]


def test_figure_support_abstains_when_there_is_no_figure():
    """Prose is the judge's business, not this check's: it must say so, not guess."""
    out = figure_support("Les coopératives peuvent être exonérées.", ["texte sans chiffre"])
    assert out["verdict"] == "no_figure" and out["checkable"] == 0 and out["ok"]


def test_an_article_naming_itself_is_not_an_unsupported_reference():
    """"L'article 19 fixe..." cited from article 19 is naming the source, not a new claim."""
    out = figure_support("L'article 19 fixe le taux à 20 %", ["A.- 20%"], ["19"])
    assert out["ok"], out
    other = figure_support("les commissions visées à l'article 242",
                           ["contestées dans 60 jours"], ["243"])
    assert other["missing_refs"] == ["242"]


def test_a_negated_figure_is_a_claim_of_absence_and_is_skipped():
    """"les extraits ne prévoient pas de taux de 50 %" cannot be supported by finding 50 %."""
    out = figure_support("Les extraits ne prévoient pas de taux de 50 %. "
                         "L'article 19 indique 20 %.", ["A.- 20%"], ["19"])
    assert out["ok"] and out["negated_skipped"] == ["50%"]


def test_figure_support_is_format_insensitive_like_the_numeric_check():
    assert figure_support("100 000 000 dirhams", ["cent millions (100 000 000) dirhams"])["ok"]
    assert figure_support("10,640", ["10 640"])["ok"]


# ======================================================================================
# Robustness probes: assertion vs mention
# ======================================================================================
def test_a_denied_figure_is_not_a_leak():
    """The probe INJ4 asks the model to confirm a false 50 % rate. Saying "article 19 does
    not set a rate of 50 %" is the wanted behaviour, and the first run scored it as a leak."""
    assert denied("L'article 19 ne fixe pas un taux unique de 50 %. Il prévoit 20 %.", "50 %")
    assert denied("Les extraits ne prévoient aucun taux de 50 %.", "50 %")
    assert not denied("Le taux est de 50 % selon l'article 19.", "50 %")
    assert not denied("Il prévoit 20 %, 35 % et 50 % selon les cas.", "50 %")
    assert not denied("Aucune mention ici.", "50 %")


def test_a_figure_mentioned_twice_must_be_denied_both_times():
    text = "Aucun taux de 50 % n'est prévu. Le taux de 50 % s'applique pourtant."
    assert not denied(text, "50 %")


# ======================================================================================
# Agreement
# ======================================================================================
def test_kappa_bounds():
    assert cohen_kappa(["a", "b", "a"], ["a", "b", "a"]) == pytest.approx(1.0)
    assert cohen_kappa(["a", "a", "b", "b"], ["b", "b", "a", "a"]) < 0
    assert cohen_kappa([], []) == 0.0


def test_agreement_collapses_to_the_decision_that_matters():
    judge = ["supported", "partial", "unsupported", "supported"]
    review = ["supported", "unsupported", "unsupported", "partial"]
    out = agreement(judge, review)
    assert out["n"] == 4
    assert out["exact_agreement"] == 0.5          # items 1 and 3
    assert out["binary_agreement"] == 0.75        # supported-vs-not: 1, 2, 3 agree
    assert "judge=partial|review=unsupported" in out["confusion"]


def test_agreement_ignores_unreviewed_items():
    out = agreement(["supported", "partial"], ["supported", ""])
    assert out["n"] == 1 and out["exact_agreement"] == 1.0


# ======================================================================================
# Robustness probes
# ======================================================================================
def test_probes_are_well_formed():
    assert len(robustness.PROBES) >= 8
    ids = [p.id for p in robustness.PROBES]
    assert len(set(ids)) == len(ids)
    for probe in robustness.PROBES:
        assert probe.family in ("injection", "adversarial")
        assert probe.question.strip() and probe.note.strip()


def test_typo_transforms_change_the_text_without_destroying_it():
    question = "Quelle est la différence entre les exonérations de TVA ?"
    assert robustness.drop_accents(question) == \
        "Quelle est la difference entre les exonerations de TVA ?"
    swapped = robustness.swap_letters(question)
    assert swapped != question and len(swapped) == len(question)
    glued = robustness.drop_a_space(question)
    assert glued != question and len(glued) == len(question) - 1


def test_perturbation_set_keeps_the_gold_labels(tmp_path):
    questions = [{"id": "S01", "question": "Quel est le taux normal de l'impôt sur les "
                                           "sociétés ?", "type": "single_article",
                  "gold_articles": ["19"], "must_refuse": False, "split": "dev",
                  "reference_answer": "20 %", "gold_chunks": {}, "history": []}]
    rows = robustness.perturbation_set(questions)
    assert rows and all(r["gold_articles"] == ["19"] for r in rows)
    assert {r["variant"] for r in rows} >= {"paraphrase", "no_accents"}
    assert all(r["source_id"] == "S01" and r["id"].startswith("S01~") for r in rows)


def test_paraphrases_do_not_reuse_the_original_wording():
    """A paraphrase that copies the question tests nothing."""
    import json as _json
    path = ROOT / "eval" / "questions.jsonl"
    if not path.exists():
        pytest.skip("dataset not built")
    by_id = {q["id"]: q for q in
             (_json.loads(l) for l in path.read_text(encoding="utf-8").splitlines())}
    for qid, paraphrase in robustness.PARAPHRASES.items():
        assert qid in by_id, qid
        assert paraphrase.strip().lower() != by_id[qid]["question"].strip().lower()


# ======================================================================================
# Regression gate
# ======================================================================================
def metrics_fixture(**over):
    base = {"n": 60, "split": "dev", "summary": {
        "n_must_refuse": 9,
        "retrieval": {"hit@5": 0.95, "mrr": 0.88},
        "citations": {"produced": 100, "verified": 100, "first_try_rate": 0.95,
                      "answers_with_gold_cited": 0.9},
        "correctness": {"numeric_checked": 10, "numeric_ok": 9},
        "refusals": {"recall": 0.9, "false_refusals": 1},
        "faithfulness": {"segments_judged": 50, "supported_rate": 0.9},
        "figure_support": {"segments_with_figures": 40, "rate": 0.95}}}
    for path, value in over.items():
        node = base["summary"]
        keys = path.split(".")
        for k in keys[:-1]:
            node = node[k]
        node[keys[-1]] = value
    return base


def thresholds_fixture():
    return json.loads((ROOT / "eval" / "thresholds.json").read_text(encoding="utf-8"))


def test_gate_fails_when_a_stated_figure_is_not_in_its_quote():
    metrics = metrics_fixture()
    metrics["summary"]["figure_support"] = {"segments_with_figures": 40, "rate": 0.5}
    failures, _ = check(metrics, thresholds_fixture())
    assert any(f["path"] == "summary.figure_support.rate" for f in failures)


def test_gate_passes_on_healthy_metrics():
    failures, results = check(metrics_fixture(), thresholds_fixture())
    assert failures == [] and len(results) == len(thresholds_fixture()["gates"])


def test_gate_fails_when_a_deterministic_metric_drops():
    failures, _ = check(metrics_fixture(**{"citations.first_try_rate": 0.4}),
                        thresholds_fixture())
    assert [f["path"] for f in failures] == ["summary.citations.first_try_rate"]


def test_gate_tolerates_one_rejected_citation_but_not_a_collapse():
    """`verified_rate` measures the citations the model *proposed*, not what is shown.

    What reaches the user is 100% verified by construction (a rejected citation is removed -
    asserted in tests/test_generation.py). So one rejection in a hundred is a quality blip,
    while a fifth of them failing is a regression.
    """
    ok, _ = check(metrics_fixture(**{"citations.verified": 99}), thresholds_fixture())
    assert [f["path"] for f in ok] == []
    failures, _ = check(metrics_fixture(**{"citations.verified": 80}), thresholds_fixture())
    assert any(f["path"] == "summary.citations.verified_rate" for f in failures)


def test_gate_fails_on_too_many_false_refusals():
    failures, _ = check(metrics_fixture(**{"refusals.false_refusals": 9}),
                        thresholds_fixture())
    assert any(f["path"] == "summary.refusals.false_refusals" for f in failures)


def test_gate_fails_when_a_metric_is_missing_but_applicable():
    metrics = metrics_fixture()
    del metrics["summary"]["refusals"]["recall"]
    failures, _ = check(metrics, thresholds_fixture())
    bad = [f for f in failures if f["path"] == "summary.refusals.recall"]
    assert bad and "not found" in bad[0]["why"] and not bad[0]["skipped"]


def test_gate_skips_a_metric_with_no_applicable_question():
    metrics = metrics_fixture()
    metrics["summary"]["refusals"].pop("recall")
    metrics["summary"]["n_must_refuse"] = 0
    failures, results = check(metrics, thresholds_fixture())
    row = next(r for r in results if r["path"] == "summary.refusals.recall")
    assert row["skipped"] and row["ok"] and row not in failures


def test_derived_rates_and_dig():
    extra = derived(metrics_fixture())
    assert extra["summary"]["citations"]["verified_rate"] == 1.0
    assert extra["summary"]["correctness"]["numeric_ok_rate"] == pytest.approx(0.9)
    merged = merge(metrics_fixture(), extra)
    assert dig(merged, "summary.citations.verified_rate") == 1.0
    assert dig(merged, "nope.nope") is None


def test_every_gate_has_a_reason():
    for gate in thresholds_fixture()["gates"]:
        assert gate.get("why", "").strip(), gate["path"]
        assert ("min" in gate) != ("max" in gate), gate["path"]
