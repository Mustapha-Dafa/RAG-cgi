"""All tunable settings of steps 5-6 (grounded generation + anti-hallucination).

Loaded from the same YAML as the rest (`config/retrieval.yaml`, section ``generation``),
or overridden field by field from a script or the CLI.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path


@dataclass
class VerificationConfig:
    """Layer 2: deterministic citation verification."""

    enabled: bool = True
    quote_min_chars: int = 12
    # A short quote is usually too generic to be evidence ("est fixé", "de la taxe"), which
    # is what quote_min_chars guards against. But in a tax code a *figure* is the evidence:
    # "A.- 20%" is 7 characters and is exactly what answers "what is the IS rate?".
    # A quote containing a digit therefore only has to clear this lower bound.
    quote_min_chars_numeric: int = 4
    # Case-insensitive matching is OFF: in a tax code "Article" vs "article" and
    # "EXONERATIONS" vs "exonérations" distinguish a heading from a reference, and a quote
    # that does not reproduce the case was not copied from the text. Accents, apostrophes,
    # footnote markers and whitespace *are* normalised (see verify.normalize_for_match).
    case_insensitive: bool = False
    require_article_match: bool = True      # the cited `article` must be the chunk's article
    max_citations_per_segment: int = 4


@dataclass
class RepairConfig:
    """Layer 3: what to do when verification fails."""

    max_repairs: int = 1                    # one retry with feedback, then drop/refuse
    drop_unsupported_segments: bool = True
    refuse_if_nothing_supported: bool = True


@dataclass
class JudgeConfig:
    """Layer 4: optional, non-deterministic faithfulness check."""

    enabled: bool = False
    model: str = ""                         # "" -> the answering model
    max_tokens: int = 400
    # Off by default on purpose: a non-deterministic judge must not remove content the
    # deterministic citation check accepted. Step 7b measures what turning it on would cost.
    drop_not_entailed: bool = False


@dataclass
class GenerationConfig:
    # ---- layer 1: pre-generation refusal (calibrated on dev, eval/calibrate_refusal.py) --
    refusal_min_score: float | None = -1.58
    refusal_score_stage: str = "rerank"     # rerank | dense | bm25 | rrf
    # ---- prompt ------------------------------------------------------------------------
    max_context_blocks: int = 8
    history_turns: int = 4
    direct_access_verbatim: bool = True     # "what does article X say" -> stored text, no paraphrase
    # ---- LLM ---------------------------------------------------------------------------
    # `max_completion_tokens` also pays for the model's internal reasoning, so a cap sized
    # for the visible answer truncates it: gpt-6-luna consumed 2000 tokens without finishing
    # the JSON (finish_reason="length"). A truncated answer is retried with a doubled cap.
    max_tokens: int = 8000
    max_json_retries: int = 1               # retry once on unparsable / non-conforming JSON
    # ---- layers 2-4 --------------------------------------------------------------------
    verification: VerificationConfig = field(default_factory=VerificationConfig)
    repair: RepairConfig = field(default_factory=RepairConfig)
    judge: JudgeConfig = field(default_factory=JudgeConfig)
    # ---- tracing -----------------------------------------------------------------------
    trace_path: Path = Path("data/traces/answers.jsonl")
    trace_prompt_text: bool = False         # the prompt hash is always logged; the text on demand

    # ------------------------------------------------------------------------------------
    @classmethod
    def load(cls, path: Path | str | None = None, **overrides) -> "GenerationConfig":
        """Dataclass defaults, then the ``generation:`` section of a YAML, then overrides."""
        cfg = cls()
        if path:
            import yaml

            data = (yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {})
            _apply(cfg, data.get("generation") or {})
        for dotted, value in overrides.items():
            if value is None:
                continue
            obj, _, leaf = dotted.rpartition(".")
            target = cfg
            for part in filter(None, obj.split(".")):
                target = getattr(target, part)
            if not hasattr(target, leaf):
                raise KeyError(f"unknown generation setting: {dotted}")
            setattr(target, leaf, _coerce(target, leaf, value))
        return cfg


def _coerce(obj, name: str, value):
    declared = str({f.name: f.type for f in fields(obj)}.get(name))
    if "Path" in declared and not isinstance(value, Path):
        return Path(value)
    return value


def _apply(obj, data: dict, prefix: str = "") -> None:
    from dataclasses import is_dataclass

    for key, value in data.items():
        if not hasattr(obj, key):
            raise KeyError(f"unknown setting in config file: generation.{prefix}{key}")
        current = getattr(obj, key)
        if is_dataclass(current) and isinstance(value, dict):
            _apply(current, value, f"{prefix}{key}.")
        else:
            setattr(obj, key, _coerce(obj, key, value))
