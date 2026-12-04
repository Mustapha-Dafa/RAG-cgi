"""Settings of the web application (step 8).

Loaded from the same YAML as the rest of the pipeline (``config/retrieval.yaml``, section
``app``), then overridden field by field from the launcher or the CLI - the convention used by
:class:`src.retrieval.config.RetrievalSettings` and
:class:`src.generation.config.GenerationConfig`.

Secrets are never here: the LLM key is read from the environment by the provider
(``OPENAI_API_KEY``), and no setting of this file is echoed in an HTTP response.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path


@dataclass
class RateLimitConfig:
    """A deliberately simple in-process token bucket, per client IP.

    It protects a single-process local deployment from a runaway tab, nothing more: it is not
    shared between workers and it is not a defence against a distributed caller. Said plainly
    here so nobody mistakes it for one.
    """

    enabled: bool = True
    requests_per_minute: int = 20        # answering costs ~10 s of CPU and one paid LLM call
    burst: int = 5                       # how many may be spent back to back
    ask_per_minute: int = 10             # stricter bucket for POST /api/chat
    ask_burst: int = 3                   # three questions in a row, then one per 6 s


@dataclass
class AppConfig:
    # ---- server -----------------------------------------------------------------------
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    root_path: str = ""
    # ---- storage ----------------------------------------------------------------------
    db_path: Path = Path("data/app/conversations.sqlite3")
    # ---- conversation -----------------------------------------------------------------
    history_turns: int = 4               # turns handed to answer() for follow-up rewriting
    max_question_chars: int = 2000
    max_title_chars: int = 120
    max_comment_chars: int = 2000
    # ---- streaming --------------------------------------------------------------------
    # Draft text is streamed only when the provider supports it AND this is on. It is always
    # tagged `provisional`: nothing unverified may be shown as the answer (see NOTES.md,
    # "Streaming and the verification boundary").
    stream_drafts: bool = True
    stage_events: bool = True            # retrieval / generation / verification progress
    heartbeat_s: float = 15.0            # keeps proxies from closing an idle SSE stream
    # ---- logging ----------------------------------------------------------------------
    log_level: str = "INFO"
    log_json: bool = True
    log_path: Path | None = None         # None = stderr only
    # ---- misc -------------------------------------------------------------------------
    rate_limit: RateLimitConfig = field(default_factory=RateLimitConfig)
    warm_up: bool = True                 # load indexes and models at startup, not on first ask
    disclaimer: str = ("Aide à la lecture du Code général des impôts 2026. "
                       "Ne constitue pas un conseil juridique ou fiscal.")

    # ------------------------------------------------------------------------------------
    @classmethod
    def load(cls, path: Path | str | None = None, **overrides) -> "AppConfig":
        """Dataclass defaults, then the ``app:`` section of a YAML, then overrides."""
        cfg = cls()
        if path:
            import yaml

            data = (yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {})
            _apply(cfg, data.get("app") or {})
        for dotted, value in overrides.items():
            if value is None:
                continue
            obj, _, leaf = dotted.rpartition(".")
            target = cfg
            for part in filter(None, obj.split(".")):
                target = getattr(target, part)
            if not hasattr(target, leaf):
                raise KeyError(f"unknown app setting: {dotted}")
            setattr(target, leaf, _coerce(target, leaf, value))
        return cfg


def _coerce(obj, name: str, value):
    declared = str({f.name: f.type for f in fields(obj)}.get(name))
    if "Path" in declared and value is not None and not isinstance(value, Path):
        return Path(value)
    if "tuple" in declared and isinstance(value, (list, tuple)):
        return tuple(value)
    return value


def _apply(obj, data: dict, prefix: str = "") -> None:
    from dataclasses import is_dataclass

    for key, value in data.items():
        if not hasattr(obj, key):
            raise KeyError(f"unknown setting in config file: app.{prefix}{key}")
        current = getattr(obj, key)
        if is_dataclass(current) and isinstance(value, dict):
            _apply(current, value, f"{prefix}{key}.")
        else:
            setattr(obj, key, _coerce(obj, key, value))
