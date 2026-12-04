"""Small pluggable LLM interface, shared by step 4 (query rewrite) and steps 5-6
(grounded generation).

``complete(system, user, schema=None) -> LLMCall``. With a ``schema`` the backend asks the
provider for schema-constrained JSON and returns it parsed in ``LLMCall.parsed``; callers
still handle invalid JSON, because no provider guarantees it on every model.

Backends
--------
``openai``     Chat Completions through the official ``openai`` SDK. Model name, base URL and
               key variable come from the config.
``anthropic``  Messages API through the official ``anthropic`` SDK (the project's original
               default; kept so the choice stays a one-line config change).
``none``       disabled; every call returns ``ok=False`` with a reason, which the callers
               report instead of failing silently.

Keys are read from the environment (optionally through a ``.env`` that is never committed).
Nothing here raises on a provider error: a failed call comes back as ``LLMCall(ok=False)``
with the error text, so the pipeline can refuse, retry or fall back and *log* what happened.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import LLMConfig

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Default key variable per provider, used when the config leaves `api_key_env` empty.
DEFAULT_KEY_ENV = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}

# "Unsupported parameter: 'max_tokens' is not supported with this model."
# "Unsupported value: 'temperature' does not support 0 with this model."
_UNSUPPORTED_RE = re.compile(r"[Uu]nsupported (?:parameter|value):\s*'([A-Za-z_]+)'")


def load_env_file(path: Path | None = None) -> dict[str, str]:
    """Minimal ``.env`` reader (no dependency): ``KEY=value`` lines, ``#`` comments.

    Values already in ``os.environ`` win, so the shell always overrides the file.
    """
    path = Path(path or PROJECT_ROOT / ".env")
    loaded: dict[str, str] = {}
    if not path.exists():
        return loaded
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
            loaded[key] = value
    return loaded


@dataclass
class LLMCall:
    """One call, with everything the trace and the repair loop need."""

    ok: bool
    text: str = ""
    parsed: dict | None = None
    error: str = ""
    model: str = ""
    seconds: float = 0.0
    input_tokens: int | None = None
    output_tokens: int | None = None
    finish_reason: str = ""
    dropped_params: list[str] = field(default_factory=list)
    attempts: int = 1
    streamed: bool = False          # the text arrived as deltas (web app draft display)

    @property
    def total_tokens(self) -> int:
        return (self.input_tokens or 0) + (self.output_tokens or 0)


class LLM:
    """Interface."""

    name = "none"

    def available(self) -> bool:
        return False

    def complete(self, system: str, user: str, *, schema: dict | None = None,
                 max_tokens: int | None = None, **kwargs) -> LLMCall:  # pragma: no cover
        return LLMCall(False, error="no LLM configured")


@dataclass
class DisabledLLM(LLM):
    reason: str = "disabled"
    name: str = "none"

    def available(self) -> bool:
        return False

    def complete(self, system: str, user: str, *, schema: dict | None = None,
                 max_tokens: int | None = None, **kwargs) -> LLMCall:
        return LLMCall(False, error=self.reason)


# ======================================================================================
def _json_schema_payload(schema: dict, name: str = "answer") -> dict:
    return {"type": "json_schema",
            "json_schema": {"name": name, "schema": schema, "strict": True}}


def parse_json_loose(text: str) -> dict | None:
    """Parse a JSON object, tolerating a code fence or surrounding prose."""
    if not text:
        return None
    for candidate in (text, *_json_candidates(text)):
        try:
            value = json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(value, dict):
            return value
    return None


def _json_candidates(text: str):
    fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if fence:
        yield fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        yield text[start:end + 1]


# ======================================================================================
@dataclass
class OpenAILLM(LLM):
    """OpenAI Chat Completions.

    Parameters that a given model rejects are **dropped and retried once each**, and the
    dropped names come back in ``LLMCall.dropped_params`` instead of raising: model
    families differ on `max_tokens` vs `max_completion_tokens`, and some only accept the
    default temperature (measured: `gpt-6-luna` rejects every explicit `temperature`).
    """

    cfg: LLMConfig
    name: str = field(default="", init=False)
    _client: object | None = field(default=None, init=False, repr=False)
    _error: str = field(default="", init=False)
    _drop: set[str] = field(default_factory=set, init=False, repr=False)

    def __post_init__(self) -> None:
        self.name = f"openai:{self.cfg.model}"
        load_env_file()
        key_env = self.cfg.api_key_env or DEFAULT_KEY_ENV["openai"]
        key = os.environ.get(key_env)
        if not key:
            self._error = f"{key_env} is not set"
            return
        try:
            import openai
        except ImportError as exc:                                 # noqa: BLE001
            self._error = f"openai SDK not installed ({exc})"
            return
        kwargs = {"api_key": key, "timeout": self.cfg.timeout_s, "max_retries": 1}
        if self.cfg.base_url:
            kwargs["base_url"] = self.cfg.base_url
        self._client = openai.OpenAI(**kwargs)

    def available(self) -> bool:
        return self._client is not None

    def complete(self, system: str, user: str, *, schema: dict | None = None,
                 max_tokens: int | None = None, schema_name: str = "answer",
                 **kwargs) -> LLMCall:
        if not self.available():
            return LLMCall(False, error=self._error or "unavailable", model=self.cfg.model)
        params: dict = {
            "model": self.cfg.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "max_completion_tokens": max_tokens or self.cfg.max_tokens,
        }
        if self.cfg.temperature is not None:
            params["temperature"] = self.cfg.temperature
        if self.cfg.seed is not None:
            params["seed"] = self.cfg.seed
        if schema is not None:
            params["response_format"] = _json_schema_payload(schema, schema_name)
        for name in self._drop:                       # already known to be unsupported
            params.pop(name, None)

        # `on_delta` (used by the web app) switches the call to a token stream: the callback
        # receives raw text deltas, which only the *draft* display consumes. The LLMCall this
        # returns is the same object as a non-streamed one, so verification, repair and the
        # trace are unchanged - streaming adds a view, not a second answer path.
        on_delta = kwargs.get("on_delta")
        if callable(on_delta):
            params["stream"] = True
            params["stream_options"] = {"include_usage": True}

        dropped: list[str] = []
        t0 = time.perf_counter()
        for attempt in range(1, 5):
            try:
                if params.get("stream"):
                    return self._streamed(params, on_delta, schema, dropped, attempt, t0)
                response = self._client.chat.completions.create(**params)  # type: ignore[attr-defined]
            except Exception as exc:                                # noqa: BLE001
                message = str(exc)
                bad = _UNSUPPORTED_RE.search(message)
                if bad and bad.group(1) in params:
                    name = bad.group(1)
                    params.pop(name, None)
                    self._drop.add(name)
                    dropped.append(name)
                    continue
                return LLMCall(False, error=f"{type(exc).__name__}: {message[:400]}",
                               model=self.cfg.model, seconds=time.perf_counter() - t0,
                               dropped_params=dropped, attempts=attempt)
            choice = response.choices[0]
            text = (choice.message.content or "").strip()
            usage = getattr(response, "usage", None)
            return LLMCall(True, text=text, parsed=parse_json_loose(text) if schema else None,
                           model=response.model or self.cfg.model,
                           seconds=time.perf_counter() - t0,
                           input_tokens=getattr(usage, "prompt_tokens", None),
                           output_tokens=getattr(usage, "completion_tokens", None),
                           finish_reason=choice.finish_reason or "",
                           dropped_params=dropped, attempts=attempt)
        return LLMCall(False, error=f"gave up after dropping {dropped}", model=self.cfg.model,
                       seconds=time.perf_counter() - t0, dropped_params=dropped, attempts=4)

    def _streamed(self, params: dict, on_delta, schema, dropped: list, attempt: int,
                  t0: float) -> LLMCall:
        """One streamed completion. Raises like the non-streamed call, so the caller's
        parameter-dropping retry loop keeps working."""
        text_parts: list[str] = []
        finish, model, usage = "", self.cfg.model, None
        stream = self._client.chat.completions.create(**params)  # type: ignore[attr-defined]
        for event in stream:
            model = getattr(event, "model", None) or model
            if getattr(event, "usage", None):
                usage = event.usage
            for choice in getattr(event, "choices", None) or []:
                piece = getattr(getattr(choice, "delta", None), "content", None)
                if piece:
                    text_parts.append(piece)
                    try:
                        on_delta(piece)
                    except Exception:                               # noqa: BLE001
                        pass          # a disconnected viewer must not fail the generation
                finish = getattr(choice, "finish_reason", None) or finish
        text = "".join(text_parts).strip()
        return LLMCall(True, text=text, parsed=parse_json_loose(text) if schema else None,
                       model=model, seconds=time.perf_counter() - t0,
                       input_tokens=getattr(usage, "prompt_tokens", None),
                       output_tokens=getattr(usage, "completion_tokens", None),
                       finish_reason=finish, dropped_params=dropped, attempts=attempt,
                       streamed=True)


@dataclass
class AnthropicLLM(LLM):
    """Anthropic Messages API (the project's original default provider)."""

    cfg: LLMConfig
    name: str = field(default="", init=False)
    _client: object | None = field(default=None, init=False, repr=False)
    _error: str = field(default="", init=False)

    def __post_init__(self) -> None:
        self.name = f"anthropic:{self.cfg.model}"
        load_env_file()
        key_env = self.cfg.api_key_env or DEFAULT_KEY_ENV["anthropic"]
        key = os.environ.get(key_env)
        if not key:
            self._error = f"{key_env} is not set"
            return
        try:
            import anthropic

            self._client = anthropic.Anthropic(api_key=key, timeout=self.cfg.timeout_s,
                                               max_retries=1)
        except ImportError as exc:                                 # noqa: BLE001
            self._error = f"anthropic SDK not installed ({exc})"

    def available(self) -> bool:
        return self._client is not None

    def complete(self, system: str, user: str, *, schema: dict | None = None,
                 max_tokens: int | None = None, **kwargs) -> LLMCall:
        if not self.available():
            return LLMCall(False, error=self._error or "unavailable", model=self.cfg.model)
        if schema is not None:                        # ask for JSON in the prompt instead
            system = (f"{system}\n\nRéponds uniquement par un objet JSON valide conforme à ce "
                      f"schéma, sans texte autour :\n{json.dumps(schema, ensure_ascii=False)}")
        t0 = time.perf_counter()
        try:
            msg = self._client.messages.create(                    # type: ignore[attr-defined]
                model=self.cfg.model, max_tokens=max_tokens or self.cfg.max_tokens,
                system=system, messages=[{"role": "user", "content": user}],
                output_config={"effort": kwargs.get("effort", "low")})
        except Exception as exc:                                   # noqa: BLE001
            return LLMCall(False, error=f"{type(exc).__name__}: {str(exc)[:400]}",
                           model=self.cfg.model, seconds=time.perf_counter() - t0)
        if getattr(msg, "stop_reason", None) == "refusal":
            return LLMCall(False, error="refusal", model=self.cfg.model,
                           seconds=time.perf_counter() - t0)
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
        usage = getattr(msg, "usage", None)
        return LLMCall(True, text=text, parsed=parse_json_loose(text) if schema else None,
                       model=self.cfg.model, seconds=time.perf_counter() - t0,
                       input_tokens=getattr(usage, "input_tokens", None),
                       output_tokens=getattr(usage, "output_tokens", None),
                       finish_reason=getattr(msg, "stop_reason", "") or "")


@dataclass
class CachedLLM(LLM):
    """Persistent content-hash cache around any backend, so an evaluation can be re-run
    without paying for the same call twice.

    The key covers everything that can change the answer: provider, model, system prompt,
    user prompt, schema and token budget. A prompt edit therefore misses the cache instead
    of silently replaying a stale answer. The file is an append-only JSONL, so a crashed run
    keeps what it already paid for.

    Caching an LLM makes a *re-run* reproducible; it does not make the model deterministic.
    The first run of a given prompt is still whatever the model returned that day, and the
    report says how many calls were served from the cache.
    """

    inner: LLM
    path: Path
    enabled: bool = True
    hits: int = field(default=0, init=False)
    misses: int = field(default=0, init=False)
    _cache: dict[str, dict] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        self.name = f"{self.inner.name} [cache]"
        self.path = Path(self.path)
        if self.enabled and self.path.exists():
            with open(self.path, encoding="utf-8") as fh:
                for line in fh:
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue                      # a half-written line from a kill
                    if "key" in row:
                        self._cache[row["key"]] = row["call"]

    def available(self) -> bool:
        return self.inner.available()

    def key(self, system: str, user: str, schema: dict | None, max_tokens: int | None) -> str:
        payload = json.dumps([getattr(self.inner, "name", ""), system, user, schema,
                              max_tokens], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()[:32]

    def complete(self, system: str, user: str, *, schema: dict | None = None,
                 max_tokens: int | None = None, **kwargs) -> LLMCall:
        if not self.enabled:
            return self.inner.complete(system, user, schema=schema, max_tokens=max_tokens,
                                       **kwargs)
        k = self.key(system, user, schema, max_tokens)
        cached = self._cache.get(k)
        if cached is not None:
            self.hits += 1
            return LLMCall(**{**cached, "seconds": 0.0})
        call = self.inner.complete(system, user, schema=schema, max_tokens=max_tokens, **kwargs)
        self.misses += 1
        if call.ok:                                   # never cache a failure
            row = {k2: v for k2, v in vars(call).items()}
            self._cache[k] = row
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"key": k, "model": call.model, "call": row},
                                    ensure_ascii=False) + "\n")
        return call

    def stats(self) -> dict:
        total = self.hits + self.misses
        return {"hits": self.hits, "misses": self.misses, "entries": len(self._cache),
                "hit_rate": (self.hits / total) if total else 0.0}


def make_llm(cfg: LLMConfig) -> LLM:
    """Build the configured backend; a missing key or SDK gives a *disabled* client, never
    an exception, so a pipeline can run (and report) without an LLM."""
    if cfg.provider in ("none", "", None):
        return DisabledLLM("llm.provider = none")
    backends = {"openai": OpenAILLM, "anthropic": AnthropicLLM}
    if cfg.provider not in backends:
        raise ValueError(f"unknown LLM provider: {cfg.provider!r} "
                         f"(expected one of {sorted(backends)} or 'none')")
    llm = backends[cfg.provider](cfg)
    return llm if llm.available() else DisabledLLM(llm._error or "unavailable")
