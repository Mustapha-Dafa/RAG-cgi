"""Structured logging and a small rate limiter.

Both are deliberately minimal and single-process. The rate limiter is a token bucket per
client IP held in memory: it stops one tab from launching ten paid generations in a row, and
it is honest about being nothing more than that (see :class:`RateLimitConfig`).

Logs are one JSON object per line: a request id, the route, the status, the duration and - for
an answer - the status of the pipeline. A question is logged by length, never by content,
because the log file is not where a user's questions belong.
"""
from __future__ import annotations

import json
import logging
import sys
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

LOGGER = logging.getLogger("cgi.app")


class JsonFormatter(logging.Formatter):
    """One line, one object. Extra fields come from ``logger.info(..., extra={...})``."""

    RESERVED = set(vars(logging.LogRecord("", 0, "", 0, "", (), None)).keys()) | {
        "message", "asctime", "taskName"}

    def format(self, record: logging.LogRecord) -> str:
        payload = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)),
                   "level": record.levelname, "logger": record.name,
                   "msg": record.getMessage()}
        for key, value in vars(record).items():
            if key not in self.RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(level: str = "INFO", as_json: bool = True,
                  path: Path | None = None) -> logging.Logger:
    LOGGER.handlers.clear()
    LOGGER.setLevel(getattr(logging, str(level).upper(), logging.INFO))
    LOGGER.propagate = False
    formatter: logging.Formatter = JsonFormatter() if as_json else logging.Formatter(
        "%(asctime)s %(levelname)-7s %(message)s")
    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(formatter)
    LOGGER.addHandler(stream)
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(path, encoding="utf-8")
        file_handler.setFormatter(JsonFormatter())
        LOGGER.addHandler(file_handler)
    return LOGGER


def request_id() -> str:
    return uuid.uuid4().hex[:12]


# ======================================================================================
@dataclass
class TokenBucket:
    """Classic token bucket: ``burst`` tokens, refilled at ``per_minute`` per minute."""

    per_minute: float
    burst: int
    tokens: float = field(default=0.0)
    last: float = field(default_factory=time.monotonic)

    def __post_init__(self) -> None:
        self.tokens = float(self.burst)

    def take(self, now: float | None = None) -> tuple[bool, float]:
        """``(allowed, retry_after_seconds)``."""
        now = now if now is not None else time.monotonic()
        rate = self.per_minute / 60.0
        self.tokens = min(float(self.burst), self.tokens + (now - self.last) * rate)
        self.last = now
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True, 0.0
        missing = 1.0 - self.tokens
        return False, (missing / rate) if rate > 0 else 60.0


@dataclass
class RateLimiter:
    """One bucket per (client, scope). Idle clients are forgotten."""

    per_minute: float
    burst: int
    max_clients: int = 1024
    _buckets: dict = field(default_factory=dict, repr=False)
    _order: deque = field(default_factory=deque, repr=False)

    def check(self, client: str, scope: str = "default") -> tuple[bool, float]:
        key = (client or "?", scope)
        bucket = self._buckets.get(key)
        if bucket is None:
            bucket = TokenBucket(self.per_minute, self.burst)
            self._buckets[key] = bucket
            self._order.append(key)
            while len(self._order) > self.max_clients:
                self._buckets.pop(self._order.popleft(), None)
        return bucket.take()
