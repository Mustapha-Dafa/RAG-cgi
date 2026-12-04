"""Turning a half-written answer JSON into displayable draft text.

The model answers with one strict-schema JSON object, so its raw token stream is not text a
reader can follow (`{"refused":false,"answer_segments":[{"text":"Le taux...`). To stream
anything at all, the app pulls the ``text`` fields out of the *partial* JSON as they arrive.

What comes out of here is **provisional by construction**: its citations have not been
verified, so it is displayed greyed and marked as such, and it is replaced by the verified
answer. Nothing in this module feeds the final answer - that path still parses the complete
JSON and goes through ``verify_answer``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# `"text": "..."`, tolerating an unterminated value at the end of the buffer. The closing
# group tells complete values from the one still being written.
_TEXT_RE = re.compile(r'"text"\s*:\s*"((?:[^"\\]|\\.)*)(")?')

_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f",
            "n": "\n", "r": "\r", "t": "\t"}


def unescape_json_string(raw: str) -> str:
    """Decode a JSON string body, dropping a trailing half-written escape.

    A stream can cut between the backslash and its character, or in the middle of ``\\u00e9``;
    the incomplete tail is left out rather than rendered as mojibake, and it arrives with the
    next chunk.
    """
    out, i, n = [], 0, len(raw)
    while i < n:
        ch = raw[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        if i + 1 >= n:
            break                                   # "...\" -> wait for the next chunk
        nxt = raw[i + 1]
        if nxt == "u":
            if i + 6 > n:
                break                               # "...\u00" -> idem
            try:
                out.append(chr(int(raw[i + 2:i + 6], 16)))
            except ValueError:
                out.append(raw[i + 2:i + 6])
            i += 6
            continue
        out.append(_ESCAPES.get(nxt, nxt))
        i += 2
    return "".join(out)


def draft_text(buffer: str) -> str:
    """Every ``text`` value present in a partial answer JSON, joined as a paragraph.

    Limitation, stated rather than hidden: this reads the buffer with a regular expression,
    not a JSON parser, so a segment whose own prose contained the literal sequence
    ``"text":`` would confuse it. The consequence is a wrong *draft*, never a wrong answer.
    """
    parts = []
    for match in _TEXT_RE.finditer(buffer or ""):
        value = unescape_json_string(match.group(1))
        if value:
            parts.append(value)
    return "\n\n".join(parts)


@dataclass
class DraftStream:
    """Accumulates raw deltas and yields the *new* displayable characters.

    ``feed(None)`` resets it: the generation restarted (a JSON retry or a repair call), so
    whatever was shown is void and the consumer must clear it.
    """

    buffer: str = ""
    shown: str = ""
    restarts: int = 0
    _parts: list[str] = field(default_factory=list, repr=False)

    def feed(self, delta: str | None) -> str:
        """Returns the text to append. ``""`` when nothing new is displayable."""
        if delta is None:
            self.reset(keep_restarts=True)
            self.restarts += 1
            return ""
        self.buffer += delta
        text = draft_text(self.buffer)
        if not text.startswith(self.shown):
            # a value was re-read differently (rare: an escape completed) - resend from zero
            self.shown = ""
            return text
        new = text[len(self.shown):]
        self.shown = text
        return new

    @property
    def text(self) -> str:
        return self.shown

    def reset(self, *, keep_restarts: bool = False) -> None:
        self.buffer = ""
        self.shown = ""
        self._parts.clear()
        if not keep_restarts:
            self.restarts = 0
