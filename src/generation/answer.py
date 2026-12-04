"""Steps 5-6 - ``answer(question, history) -> Answer``: grounded generation with the
deterministic anti-hallucination layers in front of and behind the model.

    retrieve (step 4 default configuration)
      -> layer 1  refuse before calling the LLM (no article found / score below threshold)
      -> prompt   excerpts as data, ids to cite, exact-quote instruction, table values
      -> LLM      schema-constrained JSON, retried once if unparsable
      -> layer 2  citation verification (code only: id was in context, quote is exact)
      -> layer 3  one repair retry with the failures listed, then drop, then refuse
      -> layer 4  optional LLM faithfulness judge (non-deterministic, logged apart)
      -> trace    one JSONL line per request

Nothing unverified is ever shown: a citation that fails layer 2 is removed, a segment with no
surviving citation is dropped, and an answer with no surviving segment becomes a refusal.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..retrieval.config import RetrievalSettings
from ..retrieval.llm import LLM, LLMCall, make_llm, parse_json_loose
from ..retrieval.retrieve import RetrievalResult, Retriever
from .config import GenerationConfig
from .prompt import (ANSWER_SCHEMA, SYSTEM_PROMPT, ContextBlock, blocks_from_pieces,
                     build_user_prompt, injection_cues, prompt_hash)
from .verify import VerificationReport, verify_answer

# French user-facing messages. The corpus and the answers are French; the code is English.
MSG_NOT_FOUND = ("L'article {label} ne figure pas dans le Code Général des Impôts (édition "
                 "2026). Je ne peux donc pas en citer le texte. Le code va de l'article "
                 "premier à l'article 303, avec des suffixes « bis », « ter », etc.")
MSG_LOW_SCORE = ("Les extraits trouvés dans le Code Général des Impôts (édition 2026) ne "
                 "traitent pas cette question : je préfère ne pas répondre plutôt que de citer "
                 "un texte hors sujet.")
MSG_NO_SUPPORT = ("Je ne peux pas étayer de réponse sur les extraits disponibles : aucune "
                  "citation vérifiable n'a pu être produite.")
MSG_COVERAGE = ("Ce corpus couvre uniquement le Code Général des Impôts marocain 2026 "
                "(articles, annexes et tableaux de référence){detail}.")
MSG_EMPTY = ("Aucun extrait du Code Général des Impôts ne correspond à cette question.")

STATUS_ANSWERED = "answered"
STATUS_REFUSED_PRE = "refused_pre_generation"
STATUS_REFUSED_MODEL = "refused_by_model"
STATUS_REFUSED_NO_SUPPORT = "refused_unsupported"
STATUS_LLM_ERROR = "llm_error"


# ======================================================================================
@dataclass
class Citation:
    chunk_id: str
    article: str | None
    quote: str
    label: str = ""
    offsets: tuple[int, int] | None = None
    pages: list = field(default_factory=list)
    statut: str | None = None
    corpus: str = ""

    def to_dict(self) -> dict:
        return {"chunk_id": self.chunk_id, "article": self.article, "quote": self.quote,
                "label": self.label, "offsets": list(self.offsets) if self.offsets else None,
                "pages": self.pages, "statut": self.statut, "corpus": self.corpus}


@dataclass
class AnswerSegment:
    text: str
    citations: list[Citation] = field(default_factory=list)


@dataclass
class Answer:
    question: str
    query_used: str = ""
    status: str = STATUS_ANSWERED
    segments: list[AnswerSegment] = field(default_factory=list)
    limits: str = ""
    refused: bool = False
    refusal_reason: str = ""
    verification: dict = field(default_factory=dict)
    # the same counters for the model's *first* attempt, before any repair: step 7b reports
    # "citations passing verification on the first try" apart from the repaired result
    first_verification: dict = field(default_factory=dict)
    repairs: int = 0
    json_retries: int = 0
    llm_calls: list[dict] = field(default_factory=list)
    judge: dict | None = None
    retrieval: RetrievalResult | None = None
    blocks: list[ContextBlock] = field(default_factory=list)
    trace: dict = field(default_factory=dict)
    seconds: float = 0.0

    @property
    def text(self) -> str:
        """The answer as shown to a user, each segment followed by its verified citations."""
        if self.refused:
            return self.refusal_reason
        lines = []
        for seg in self.segments:
            refs = ", ".join(f"[{c.label}]" for c in seg.citations) if seg.citations else ""
            lines.append(f"{seg.text}{(' ' + refs) if refs else ''}")
        if self.limits:
            lines.append(f"\nLimites : {self.limits}")
        return "\n\n".join(lines).strip()

    @property
    def all_citations(self) -> list[Citation]:
        return [c for s in self.segments for c in s.citations]


# ======================================================================================
class Answerer:
    """Holds the retriever, the LLM client and the configuration."""

    def __init__(self, settings: RetrievalSettings | None = None,
                 gen: GenerationConfig | None = None, *, retriever: Retriever | None = None,
                 llm: LLM | None = None):
        self.settings = settings or RetrievalSettings()
        self.gen = gen or GenerationConfig()
        self.retriever = retriever or Retriever(self.settings)
        self.llm = llm if llm is not None else make_llm(self.settings.retrieval.llm)

    # ---- public entry point ----------------------------------------------------------
    def answer(self, question: str, history: list[dict] | None = None, *,
               retrieval: RetrievalResult | None = None, on_delta=None,
               on_stage=None, **overrides) -> Answer:
        """Answer one question.

        ``on_delta(text | None)`` and ``on_stage(name, detail)`` are optional observers used
        by the web app to stream progress. ``on_delta(None)`` means *the draft so far is
        void* (the generation restarted). Neither can change the answer: they are called with
        what the pipeline is doing, and the answer returned is built exactly as without them.
        """
        t0 = time.perf_counter()
        notify = on_stage if callable(on_stage) else (lambda *a, **k: None)
        gen = self.gen
        result = retrieval or self.retriever.retrieve(question, history, **overrides)
        out = Answer(question=question, query_used=result.query_used, retrieval=result)
        notify("retrieval", {"status": result.status, "pieces": len(result.pieces),
                             "articles": result.article_ids[:8],
                             "query_used": result.query_used})

        # ---- layer 1: refuse without calling the LLM ---------------------------------
        pre = self._pre_generation_refusal(result, gen)
        if pre is not None:
            notify("refusal", {"layer": 1, "reason": pre})
            out.refused, out.status, out.refusal_reason = True, STATUS_REFUSED_PRE, pre
            out.seconds = time.perf_counter() - t0
            self._trace(out, system="", user="", reason=pre)
            return out

        blocks = blocks_from_pieces(result.pieces, gen.max_context_blocks)
        out.blocks = blocks
        cues = injection_cues(blocks)

        direct = result.status == "direct"
        # A pure "what does article X say" is answered from the stored text, with no model in
        # the loop at all: the text is the answer, so paraphrase can only degrade it. The
        # explanation case (`mixed`) still goes through the LLM.
        if direct and gen.direct_access_verbatim:
            notify("direct_access", {"articles": result.article_ids[:8]})
            self._verbatim(out, blocks, gen)
            out.seconds = time.perf_counter() - t0
            self._trace(out, system="", user="", cues=cues,
                        reason="direct access: stored text returned verbatim, no LLM call")
            return out

        mixed = result.status == "mixed"
        table_values = [{"chunk_id": r.chunk_id, "label": r.label, "column": r.column,
                         "value": r.value}
                        for r in ((result.table.rows if result.table else []) or [])
                        if r.value is not None]

        system = SYSTEM_PROMPT
        user = build_user_prompt(
            question, blocks,
            history=(history or [])[-gen.history_turns:] if history else None,
            rewritten=result.query_used, direct=direct and gen.direct_access_verbatim,
            mixed=mixed, table_values=table_values or None)

        # ---- generation + JSON retry --------------------------------------------------
        notify("generation", {"blocks": len(blocks), "model": getattr(self.llm, "name", "")})
        call, parsed = self._call_with_json_retry(system, user, gen, out, on_delta=on_delta)
        if parsed is None:
            out.status = STATUS_LLM_ERROR
            out.refused = True
            detail = (call.error or ("réponse tronquée par la limite de tokens"
                                     if call.finish_reason == "length" else "JSON invalide"))
            out.refusal_reason = f"{MSG_NO_SUPPORT} (réponse du modèle inexploitable : {detail})"
            out.seconds = time.perf_counter() - t0
            self._trace(out, system=system, user=user, cues=cues)
            return out

        # ---- layers 2 + 3 -------------------------------------------------------------
        notify("verification", {"segments": len(parsed.get("answer_segments") or [])})
        report = verify_answer(parsed, blocks, gen.verification) if gen.verification.enabled \
            else VerificationReport()
        out.first_verification = report.summary()     # before any repair, for step 7b
        if gen.verification.enabled and not report.ok and gen.repair.max_repairs > 0:
            for _ in range(gen.repair.max_repairs):
                problems = report.problems
                if not problems:
                    break
                repair_user = build_user_prompt(
                    question, blocks,
                    history=(history or [])[-gen.history_turns:] if history else None,
                    rewritten=result.query_used,
                    direct=direct and gen.direct_access_verbatim, mixed=mixed,
                    table_values=table_values or None, repair_problems=problems)
                notify("repair", {"problems": len(problems)})
                if callable(on_delta):
                    on_delta(None)      # the draft shown so far is being regenerated
                repaired, reparsed = self._call_with_json_retry(system, repair_user, gen, out,
                                                                on_delta=on_delta)
                out.repairs += 1
                if reparsed is None:
                    break
                new_report = verify_answer(reparsed, blocks, gen.verification)
                if new_report.n_verified >= report.n_verified:
                    parsed, report, call = reparsed, new_report, repaired
                if new_report.ok:
                    break

        out.verification = report.summary()
        out.limits = str(parsed.get("limits") or "")

        if parsed.get("refused"):
            out.refused, out.status = True, STATUS_REFUSED_MODEL
            reason = str(parsed.get("refusal_reason") or "").strip()
            out.refusal_reason = reason or MSG_NO_SUPPORT
            out.seconds = time.perf_counter() - t0
            self._trace(out, system=system, user=user, cues=cues, parsed=parsed)
            return out

        # keep only what is supported
        by_id = {b.block_id: b for b in blocks}
        for seg in report.segments:
            verified = [c for c in seg.citations if c.ok]
            if not verified and gen.repair.drop_unsupported_segments:
                continue
            out.segments.append(AnswerSegment(
                text=seg.text,
                citations=[Citation(chunk_id=c.chunk_id,
                                    article=(by_id[c.chunk_id].article
                                             if c.chunk_id in by_id else c.article),
                                    quote=c.matched_text or c.quote, label=c.block_label,
                                    offsets=c.offsets,
                                    pages=list(by_id[c.chunk_id].pages) if c.chunk_id in by_id else [],
                                    statut=by_id[c.chunk_id].statut if c.chunk_id in by_id else None,
                                    corpus=by_id[c.chunk_id].corpus if c.chunk_id in by_id else "")
                           for c in verified]))

        dropped = len(report.segments) - len(out.segments)
        if not out.segments and gen.repair.refuse_if_nothing_supported:
            out.refused, out.status = True, STATUS_REFUSED_NO_SUPPORT
            out.refusal_reason = MSG_NO_SUPPORT
        elif dropped:
            note = (f"{dropped} passage(s) sans citation vérifiable ont été retirés de la "
                    f"réponse.")
            out.limits = f"{out.limits} {note}".strip()

        # ---- layer 4 (optional, non-deterministic) ------------------------------------
        if gen.judge.enabled and out.segments and not out.refused:
            out.judge = self._judge(out, gen)
            # Opt-in only (and measured in step 7b): let the judge remove a segment it reads
            # as not entailed by its own verified quotes. Off by default, because a
            # non-deterministic rater should not override a deterministic check.
            if gen.judge.drop_not_entailed and out.judge.get("ok") \
                    and not out.judge.get("inconclusive"):
                drop = {int(i) for i in (out.judge.get("not_entailed") or []) if i}
                if drop:
                    kept = [seg for i, seg in enumerate(out.segments, start=1) if i not in drop]
                    out.judge["dropped_segments"] = sorted(drop)
                    out.segments = kept
                    note = (f"{len(drop)} passage(s) retirés par le contrôle de fidélité "
                            f"(contrôle non déterministe).")
                    out.limits = f"{out.limits} {note}".strip()
                    if not out.segments:
                        out.refused, out.status = True, STATUS_REFUSED_NO_SUPPORT
                        out.refusal_reason = MSG_NO_SUPPORT

        out.seconds = time.perf_counter() - t0
        self._trace(out, system=system, user=user, cues=cues, parsed=parsed)
        return out

    # ---- deterministic answer for a direct article request ---------------------------
    def _verbatim(self, out: Answer, blocks: list[ContextBlock], gen: GenerationConfig) -> None:
        """Return the stored text as the answer, self-cited, verified by the same code path."""
        from .verify import verify_answer

        segments = []
        for b in blocks:
            if (b.texte or "").strip():
                segments.append({"text": b.texte,
                                 "citations": [{"chunk_id": b.block_id,
                                                "article": str(b.article or b.parent_id),
                                                "quote": b.texte}]})
                continue
            # No body: a repealed (or reserved) article. The answer is its status, and the
            # citable evidence is the title step 1 recorded ("(abrogé)") plus the footnote
            # naming the law that repealed it - both stored fields, both verifiable.
            statut = b.statut or "sans texte"
            law = next((n for n in (b.notes or []) if n.strip()), "")
            text = f"L'article {b.article or b.parent_id} est {statut}."
            if law:
                text += f" {law}."
            citations = [{"chunk_id": b.block_id, "article": str(b.article or b.parent_id),
                          "quote": law or (b.intitule or "")}]
            segments.append({"text": text, "citations": citations})
        payload = {"refused": False, "refusal_reason": None, "limits": "",
                   "answer_segments": segments}
        report = verify_answer(payload, blocks, gen.verification)
        out.verification = out.first_verification = report.summary()
        out.status = STATUS_ANSWERED
        by_id = {b.block_id: b for b in blocks}
        for seg in report.segments:
            verified = [c for c in seg.citations if c.ok]
            if not verified:
                continue
            out.segments.append(AnswerSegment(
                text=seg.text,
                citations=[Citation(chunk_id=c.chunk_id, article=by_id[c.chunk_id].article,
                                    quote=c.matched_text or c.quote, label=c.block_label,
                                    offsets=c.offsets, pages=list(by_id[c.chunk_id].pages),
                                    statut=by_id[c.chunk_id].statut,
                                    corpus=by_id[c.chunk_id].corpus)
                           for c in verified]))
        statuses = {b.statut for b in blocks if b.statut and b.statut != "en vigueur"}
        if statuses:
            out.limits = ("Statut de l'article : " + ", ".join(sorted(statuses))
                          + ". Ce texte n'est pas en vigueur.").strip()
        if not out.segments:
            # nothing citable at all (no body, no title, no note)
            out.refused, out.status = True, STATUS_REFUSED_NO_SUPPORT
            label = ", ".join(b.label for b in blocks) or "cet article"
            statut = ", ".join(sorted(statuses)) or "sans texte"
            out.refusal_reason = (f"{label} ne contient aucun texte à citer (statut : "
                                 f"{statut}).")

    # ---- layer 1 ---------------------------------------------------------------------
    def _pre_generation_refusal(self, result: RetrievalResult, gen: GenerationConfig) -> str | None:
        if result.status == "not_found":
            labels = ", ".join(r.label for r in (result.analysis.direct_refs or [])) or "demandé"
            return MSG_NOT_FOUND.format(label=labels)
        if not result.pieces:
            return f"{MSG_EMPTY} {MSG_COVERAGE.format(detail='')}"
        if any(p.from_hit == "direct" for p in result.pieces):
            return None                       # an article was asked for by number and exists
        if gen.refusal_min_score is None:
            return None
        score = _stage_score(result, gen.refusal_score_stage)
        if score is None or score >= gen.refusal_min_score:
            return None
        detail = _coverage_detail(result)
        return (f"{MSG_LOW_SCORE} {MSG_COVERAGE.format(detail=detail)} "
                f"(score de pertinence {score:.2f} < seuil {gen.refusal_min_score:.2f})")

    # ---- LLM with JSON retry ---------------------------------------------------------
    def _call_with_json_retry(self, system: str, user: str, gen: GenerationConfig,
                              out: Answer, on_delta=None) -> tuple[LLMCall, dict | None]:
        attempt_user = user
        budget = gen.max_tokens
        call = LLMCall(False, error="no call made")
        kwargs = {"on_delta": on_delta} if callable(on_delta) else {}
        for attempt in range(gen.max_json_retries + 1):
            if attempt and callable(on_delta):
                on_delta(None)          # the previous draft is void: this is a new generation
            call = self.llm.complete(system, attempt_user, schema=ANSWER_SCHEMA,
                                     max_tokens=budget, schema_name="cgi_answer", **kwargs)
            out.llm_calls.append(_call_row(call, attempt))
            if not call.ok:
                return call, None
            parsed = call.parsed if call.parsed is not None else parse_json_loose(call.text)
            if _schema_shape_ok(parsed):
                return call, parsed
            if attempt >= gen.max_json_retries:     # no attempt left: a failure, not a retry
                break
            out.json_retries += 1
            if call.finish_reason == "length":
                # retrying with the same cap would truncate again at the same place
                budget *= 2
                attempt_user = (f"{user}\n\nTa réponse précédente a été coupée avant la fin. "
                                f"Réponds de nouveau, plus brièvement, par l'objet JSON "
                                f"complet.")
            else:
                attempt_user = (f"{user}\n\nTa réponse précédente n'était pas un objet JSON "
                                f"conforme au schéma. Réponds de nouveau, uniquement par "
                                f"l'objet JSON demandé, sans texte autour.")
        return call, None

    # ---- layer 4 ---------------------------------------------------------------------
    def _judge(self, out: Answer, gen: GenerationConfig) -> dict:
        items = []
        for i, seg in enumerate(out.segments):
            quotes = "\n".join(f"- [{c.label}] « {c.quote} »" for c in seg.citations)
            items.append(f"SEGMENT {i + 1} : {seg.text}\nCITATIONS :\n{quotes}")
        schema = {"type": "object", "additionalProperties": False,
                  "required": ["verdicts"],
                  "properties": {"verdicts": {"type": "array", "items": {
                      "type": "object", "additionalProperties": False,
                      "required": ["segment", "entailed", "why"],
                      "properties": {"segment": {"type": "integer"},
                                     "entailed": {"type": "boolean"},
                                     "why": {"type": "string"}}}}}}
        n = len(out.segments)
        call = self.llm.complete(
            f"Tu vérifies si chaque segment est entièrement justifié par ses citations. "
            f"Tu ne juges pas la véracité juridique, seulement l'implication : le segment "
            f"dit-il seulement ce que les citations permettent de dire ? Il y a {n} "
            f"segment(s) : rends exactement {n} verdict(s), un par segment, numérotés de 1 "
            f"à {n}, dans l'ordre. Réponds en JSON.",
            "\n\n".join(items), schema=schema, max_tokens=gen.judge.max_tokens,
            schema_name="faithfulness")
        out.llm_calls.append(_call_row(call, 0, kind="judge"))
        if not call.ok:
            return {"enabled": True, "ok": False, "error": call.error, "inconclusive": True,
                    "note": "non-deterministic check; failure does not change the answer"}
        verdicts = (call.parsed or parse_json_loose(call.text) or {}).get("verdicts") or []
        # A judge that returns nothing must not read as "everything is fine": one verdict per
        # segment is required, and anything else is reported as *not checked*.
        inconclusive = len(verdicts) != n
        return {"enabled": True, "ok": True, "model": call.model, "verdicts": verdicts,
                "segments": n, "inconclusive": inconclusive,
                "not_entailed": [v.get("segment") for v in verdicts
                                 if v.get("entailed") is False],
                "note": ("non-deterministic check, logged separately; it never removes a "
                         "verified citation")
                        + (f" - INCONCLUSIVE: {len(verdicts)} verdict(s) for {n} segment(s), "
                           f"treated as 'not checked'" if inconclusive else "")}

    # ---- trace -----------------------------------------------------------------------
    def _trace(self, out: Answer, *, system: str, user: str, cues=None, parsed=None,
               reason: str = "") -> None:
        result = out.retrieval
        gen = self.gen
        row = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "question": out.question,
            "query_used": out.query_used,
            "status": out.status,
            "refused": out.refused,
            "refusal_reason": out.refusal_reason,
            "retrieval": {
                "status": result.status if result else None,
                "strategy": result.trace.strategy if result else None,
                "mode": result.trace.mode if result else None,
                "hits": [{"chunk_id": h.chunk_id, "parent_id": (h.payload or {}).get("parent_id"),
                          "rrf": round(h.score, 6),
                          "rerank": (round(h.rerank_score, 4)
                                     if h.rerank_score is not None else None)}
                         for h in (result.hits if result else [])],
                "context_blocks": [b.block_id for b in out.blocks],
                "timings_ms": result.trace.timings_ms() if result else {},
            },
            "prompt": {"hash": prompt_hash(system, user), "blocks": len(out.blocks),
                       "system_chars": len(system), "user_chars": len(user),
                       "injection_cues": cues or []},
            "llm_calls": out.llm_calls,
            "raw_model_output": (out.llm_calls[-1].get("text") if out.llm_calls else None),
            "parsed": parsed,
            "verification": out.verification,
            "repairs": out.repairs,
            "json_retries": out.json_retries,
            "judge": out.judge,
            "answer": {"segments": [{"text": s.text,
                                     "citations": [c.to_dict() for c in s.citations]}
                                    for s in out.segments],
                       "limits": out.limits},
            "seconds": round(out.seconds, 3),
            "config": {"llm": asdict(self.settings.retrieval.llm) | {"api_key_env": "***"},
                       "refusal_min_score": gen.refusal_min_score,
                       "refusal_score_stage": gen.refusal_score_stage,
                       "verification": asdict(gen.verification),
                       "repair": asdict(gen.repair), "judge": asdict(gen.judge)},
        }
        if gen.trace_prompt_text:
            row["prompt"]["system"] = system
            row["prompt"]["user"] = user
        if reason:
            row["pre_generation_reason"] = reason
        out.trace = row
        path = Path(gen.trace_path)
        path = path if path.is_absolute() else self.settings.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


# ======================================================================================
def _stage_score(result: RetrievalResult, stage: str) -> float | None:
    """Top-1 score of a stage, the quantity layer 1 thresholds."""
    if not result.hits:
        return None
    best = result.hits[0]
    if stage == "rerank":
        return best.rerank_score if best.rerank_score is not None else None
    if stage == "rrf":
        return best.score
    st = result.trace.stage(stage)
    if st and st.results:
        value = st.results[0].get("score")
        return float(value) if value is not None else None
    return None


def _coverage_detail(result: RetrievalResult) -> str:
    """A short pointer to what the corpus does cover, from the best hits' metadata."""
    taxes, chapters = [], []
    for hit in (result.hits or [])[:3]:
        payload = hit.payload or {}
        for tax in payload.get("impot") or []:
            if tax not in taxes:
                taxes.append(tax)
        hierarchy = payload.get("hierarchie") or []
        if hierarchy and hierarchy[-1] not in chapters:
            chapters.append(hierarchy[-1])
    bits = []
    if taxes:
        bits.append("impôts couverts : " + ", ".join(taxes[:4]))
    if chapters:
        bits.append("le passage le plus proche trouvé est « " + chapters[0].strip() + " »")
    return (" — " + " ; ".join(bits)) if bits else ""


def _schema_shape_ok(parsed) -> bool:
    """Minimal shape validation, independent of the provider's schema enforcement."""
    if not isinstance(parsed, dict):
        return False
    if not isinstance(parsed.get("refused"), bool):
        return False
    segments = parsed.get("answer_segments")
    if not isinstance(segments, list):
        return False
    for seg in segments:
        if not isinstance(seg, dict) or not isinstance(seg.get("text"), str):
            return False
        citations = seg.get("citations")
        if not isinstance(citations, list):
            return False
        for cit in citations:
            if not isinstance(cit, dict):
                return False
            if not all(isinstance(cit.get(k), str) for k in ("chunk_id", "quote")):
                return False
    return True


def _call_row(call: LLMCall, attempt: int, kind: str = "answer") -> dict:
    return {"kind": kind, "attempt": attempt, "ok": call.ok, "model": call.model,
            "error": call.error, "seconds": round(call.seconds, 3),
            "input_tokens": call.input_tokens, "output_tokens": call.output_tokens,
            "finish_reason": call.finish_reason, "dropped_params": call.dropped_params,
            "text": call.text}


# --------------------------------------------------------------------------------------
_DEFAULT: Answerer | None = None


def answer(question: str, history: list[dict] | None = None, *,
           settings: RetrievalSettings | None = None, gen: GenerationConfig | None = None,
           **overrides) -> Answer:
    """Module-level convenience: keeps one :class:`Answerer` (indexes, model) loaded."""
    global _DEFAULT
    if _DEFAULT is None or settings is not None or gen is not None:
        _DEFAULT = Answerer(settings, gen)
    return _DEFAULT.answer(question, history, **overrides)


def reset() -> None:
    global _DEFAULT
    _DEFAULT = None
