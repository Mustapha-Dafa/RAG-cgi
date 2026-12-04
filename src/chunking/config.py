"""All tunable settings of step 2 (chunking), in one place."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ChunkConfig:
    # ---- inputs / outputs (relative to the project root unless absolute) -----------
    processed_dir: Path = Path("data/processed")
    out_dir: Path = Path("data/chunks")                 # -> <out_dir>/<strategy>/
    tokenizer_dir: Path = Path("data/tokenizers")       # <tokenizer_dir>/<model short name>/tokenizer.json
    edition: str = "CGI 2026"

    # ---- strategies ------------------------------------------------------------------
    strategies: tuple = ("article", "parent_child")     # "article" = baseline, no splitting

    # ---- sizes (in tokens of the chosen tokenizer, measured on the RAW chunk text) -----
    max_tokens: int = 800
    min_tokens: int = 60
    overlap_sentences: int = 1          # sentence-level splits only; 0 disables
    overlap_max_tokens: int = 80        # a longer sentence is not repeated

    # ---- tokenizer -------------------------------------------------------------------
    # BAAI/bge-m3 or intfloat/multilingual-e5-large. Resolution order: local
    # <tokenizer_dir>/<short name>/tokenizer.json ("tokenizers" package), then
    # transformers with local_files_only, then the documented approximation.
    tokenizer_name: str = "BAAI/bge-m3"
    approx_chars_per_token: float = 3.9   # measured on the CGI with the bge-m3 tokenizer: 3.89

    # ---- review sample -----------------------------------------------------------------
    review_seed: int = 2026
    review_quota: dict = field(default_factory=lambda: {
        "plus gros article": 3, "article scindé": 3, "fusion": 2, "chevauchement": 2,
        "tableau scindé": 1, "notes": 3, "lead-in": 1, "annexe": 3, "tableau de référence": 1,
        "ligne de tableau": 2, "aléatoire": 2,
    })


# --------------------------------------------------------------------------------------
# Structure of annex documents (no `paragraphes` field: derived from the text lines).
# level: 1 = annex article, 2 = I.-, 3 = A-, 4 = 1°- / 1-, 5 = a)
# --------------------------------------------------------------------------------------
ANNEX_ARTICLE_RE = re.compile(
    r"^(?:ARTICLE|Article|ART)\s*\.?\s*(?P<num>PREMIER|premier|1er|\d{1,3})\b(?P<suf>\s*(?:bis|ter|quater))?")
ANNEX_LEVEL_RES = [
    (2, re.compile(r"^(?P<label>[IVXL]{1,6})\s*(?:\.\s*-|\.|-|–)(?=\s|[A-Za-zÀ-ÿ(])")),
    (3, re.compile(r"^(?P<label>[A-H])\s*(?:\.\s*-|-|–|\))(?=\s|[A-Za-zÀ-ÿ(])")),
    (4, re.compile(r"^(?P<label>\d{1,3}\s*°?)\s*(?:\.\s*-|-|–|\)|\.)(?!\d)(?=\s|[A-Za-zÀ-ÿ(])")),
    (5, re.compile(r"^(?P<label>[a-z])\s*\)(?=\s|[A-Za-zÀ-ÿ(])")),
]
