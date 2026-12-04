"""Pluggable token counter: ``count_tokens(text) -> int``."""
from __future__ import annotations

import math
from pathlib import Path

from .config import ChunkConfig


class TokenCounter:
    """Callable with a cache. ``name`` / ``exact`` tell the report what was really used."""

    def __init__(self, fn, name: str, exact: bool, note: str = ""):
        self.fn, self.name, self.exact, self.note = fn, name, exact, note
        self._cache: dict[str, int] = {}

    def __call__(self, text: str) -> int:
        v = self._cache.get(text)
        if v is None:
            v = self.fn(text)
            if len(self._cache) < 400_000:
                self._cache[text] = v
        return v


def approx_counter(chars_per_token: float = 3.9, note: str = "") -> TokenCounter:
    return TokenCounter(lambda t: max(1, math.ceil(len(t) / chars_per_token)) if t else 0,
                        f"approximation len(text)/{chars_per_token}", False,
                        note or "APPROXIMATION: no tokenizer available offline")


def make_counter(cfg: ChunkConfig, root: Path | None = None) -> TokenCounter:
    root = root or Path(".")
    short = cfg.tokenizer_name.split("/")[-1]
    tdir = Path(cfg.tokenizer_dir)
    tdir = tdir if tdir.is_absolute() else root / tdir
    tfile = tdir / short / "tokenizer.json"
    try:
        from tokenizers import Tokenizer
        if tfile.exists():
            tk = Tokenizer.from_file(str(tfile))
            return TokenCounter(lambda t: len(tk.encode(t, add_special_tokens=False).ids),
                                f"{cfg.tokenizer_name} (tokenizer.json, add_special_tokens=False)", True)
    except ImportError:
        pass
    try:                                              # transformers, offline cache only
        from transformers import AutoTokenizer
        tk = AutoTokenizer.from_pretrained(cfg.tokenizer_name, local_files_only=True)
        return TokenCounter(lambda t: len(tk.encode(t, add_special_tokens=False)),
                            f"{cfg.tokenizer_name} (transformers, local cache)", True)
    except Exception:
        pass
    return approx_counter(cfg.approx_chars_per_token,
                          f"APPROXIMATION used instead of {cfg.tokenizer_name}: neither {tfile} nor a local "
                          f"transformers cache was found (run src/chunking/fetch_tokenizer.py once)")
