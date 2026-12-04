"""All tunable settings of steps 3 (indexing) and 4 (retrieval), in one place.

The dataclasses below are the source of truth. A YAML file can override any field
(``RetrievalSettings.load("config/retrieval.yaml")``), and every script exposes the
few paths it needs as variables at the top of the file plus CLI flags.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Top-level YAML sections that belong to another step's config object.
# Sections of the shared YAML that belong to another step and are ignored here
# (src/generation/config.py reads `generation`, app/backend/config.py reads `app`).
FOREIGN_SECTIONS = frozenset({"generation", "app"})


# ======================================================================================
# Step 3 - indexing
# ======================================================================================
@dataclass
class EmbeddingConfig:
    """Dense side. `backend="onnx"` runs the real model; `"hash"` is an offline stub."""

    model_name: str = "BAAI/bge-m3"
    backend: str = "onnx"                                  # onnx | hash
    model_dir: Path = Path("data/models/bge-m3")
    onnx_file: str = "onnx/model.onnx"                     # relative to model_dir
    tokenizer_file: str = "tokenizer.json"
    dim: int = 1024                                        # bge-m3 dense dimension
    pooling: str = "cls"                                   # cls | mean  (bge-m3 = cls)
    normalize: bool = True
    # bge-m3's window is 8192, but a 512-token cap is what makes a CPU build affordable
    # (measured: 1.8 s/chunk fp32 on 4 cores) and truncates few chunks (parent_child p95 =
    # 657 contextual tokens). The report counts every truncated sequence.
    max_seq_length: int = 512
    batch_size: int = 8
    intra_op_threads: int = 0                              # 0 = onnxruntime default
    query_prefix: str = ""                                 # bge-m3 needs no instruction prefix
    passage_prefix: str = ""
    cache_dir: Path = Path("data/index/_cache/embeddings")  # content-hash cache, shared


@dataclass
class BM25Config:
    """Lexical side. Preprocessing lives in :mod:`src.retrieval.textnorm`."""

    method: str = "lucene"                                 # bm25s scoring variant
    k1: float = 1.5
    b: float = 0.75
    stemmer: str = "snowball"                              # snowball | none
    remove_stopwords: bool = True
    expand_abbreviations: bool = True                       # IS/IR/TVA <-> long form
    index_header: bool = True                               # index the texte_contextuel header line
    # Bump this when src/retrieval/textnorm.py changes (stop list, abbreviations, stemming):
    # it is part of the index fingerprint, so `--incremental` then re-tokenises everything
    # instead of silently keeping tokens produced by the previous rules.
    preprocessing_version: str = "2"


@dataclass
class IndexConfig:
    chunks_dir: Path = Path("data/chunks")                  # <chunks_dir>/<strategy>/chunks.jsonl
    out_dir: Path = Path("data/index")                      # <out_dir>/<strategy>/
    strategies: tuple[str, ...] = ("article", "parent_child")
    edition: str = "CGI 2026"
    embed_field: str = "texte_contextuel"                   # never `texte` (the citation source)
    embedding: EmbeddingConfig = field(default_factory=EmbeddingConfig)
    bm25: BM25Config = field(default_factory=BM25Config)


# ======================================================================================
# Step 4 - retrieval
# ======================================================================================
@dataclass
class RerankConfig:
    enabled: bool = True
    backend: str = "onnx"                                   # onnx | lexical | none
    model_name: str = "BAAI/bge-reranker-v2-m3"
    model_dir: Path = Path("data/models/bge-reranker-v2-m3")
    onnx_file: str = "onnx/model_int8.onnx"
    tokenizer_file: str = "tokenizer.json"
    max_seq_length: int = 512
    batch_size: int = 4
    intra_op_threads: int = 0


@dataclass
class LLMConfig:
    """The LLM used by the step-4 query rewrite and by step-5 generation.

    `temperature = None` means *do not send the parameter*: some models accept only their
    default (measured: `gpt-6-luna` returns 400 for any explicit temperature). `seed` is
    sent when the provider supports it, for reproducibility.
    """

    provider: str = "openai"                                # openai | anthropic | none
    model: str = "gpt-6-luna"
    api_key_env: str = ""                                   # "" -> provider default
    base_url: str | None = None                             # for a gateway / proxy
    max_tokens: int = 256                                   # step-4 rewrite; generation passes its own
    temperature: float | None = None
    seed: int | None = 7
    timeout_s: float = 120.0                                # a grounded answer is not a one-liner


@dataclass
class QueryConfig:
    rewrite: str = "auto"            # auto (LLM, rules on failure) | llm | rules | off
    history_turns: int = 4           # turns of history used by the rewrite
    detect_direct_article: bool = True


@dataclass
class ExpansionConfig:
    enabled: bool = True
    context_token_budget: int = 3000                        # budget of the assembled context
    whole_article_max_tokens: int = 900                     # above this, use matched paragraphs
    include_lead_in: bool = True                            # lead-in / paragraph I (definitions)
    follow_renvois: bool = False                            # add articles cited in `renvois`
    max_renvois: int = 2
    renvoi_token_share: float = 0.3                         # at most 30 % of the budget


@dataclass
class RetrievalConfig:
    strategy: str = "parent_child"                          # article | parent_child
    mode: str = "hybrid_rerank"                             # dense | bm25 | hybrid | hybrid_rerank
    dense_top_n: int = 30
    bm25_top_n: int = 30
    rrf_k: int = 60
    rrf_top_n: int = 12                                     # fused list handed to the reranker
    #   (the cross-encoder costs ~0.9 s per pair on this CPU, so 12 candidates ~= 11 s)
    top_k: int = 8                                          # final results
    direct_access: bool = True
    include_corpora: tuple[str, ...] = ("cgi", "annexe", "table")
    corpus_filter: tuple[str, ...] | None = None            # payload filters (None = no filter)
    impot_filter: tuple[str, ...] | None = None
    article_filter: tuple[str, ...] | None = None
    # Prior over corpora, in rank space (see fusion.reciprocal_rank_fusion): an annex
    # document is long and full of tax vocabulary, so it can outrank the CGI article that
    # actually answers. 0 = no prior. Measured on dev in eval/reports/.
    corpus_rank_offset: dict = field(default_factory=lambda: {"cgi": 0, "annexe": 0, "table": 0})
    prefer_table_lookup: bool = True                        # numeric table questions
    mixed_request_context: bool = True                      # "explain article X" -> article + search
    rerank: RerankConfig = field(default_factory=RerankConfig)
    query: QueryConfig = field(default_factory=QueryConfig)
    expansion: ExpansionConfig = field(default_factory=ExpansionConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)


@dataclass
class RetrievalSettings:
    """Everything, in one object."""

    index: IndexConfig = field(default_factory=IndexConfig)
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    root: Path = PROJECT_ROOT

    # ---- paths -----------------------------------------------------------------------
    def abspath(self, p: Path | str) -> Path:
        p = Path(p)
        return p if p.is_absolute() else self.root / p

    def index_dir(self, strategy: str) -> Path:
        return self.abspath(self.index.out_dir) / strategy

    def chunks_path(self, strategy: str) -> Path:
        return self.abspath(self.index.chunks_dir) / strategy / "chunks.jsonl"

    def parents_path(self, strategy: str) -> Path:
        return self.abspath(self.index.chunks_dir) / strategy / "parents.jsonl"

    # ---- (de)serialisation -----------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return _to_plain(asdict(self))

    @classmethod
    def load(cls, path: Path | str | None = None, **overrides: Any) -> RetrievalSettings:
        """Dataclass defaults, then the YAML file (if any), then dotted keyword overrides.

        >>> RetrievalSettings.load(None, **{"retrieval.top_k": 5})      # doctest: +SKIP
        """
        s = cls()
        if path:
            import yaml                                      # PyYAML, already a dependency

            data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
            # One YAML holds every step; the sections owned by another config object are
            # skipped here and read by it (`generation:` -> src/generation/config.py).
            _apply_tree(s, {k: v for k, v in data.items() if k not in FOREIGN_SECTIONS})
        for dotted, value in overrides.items():
            if value is not None:
                s.set(dotted, value)
        return s

    def set(self, dotted: str, value: Any) -> None:
        """``settings.set("retrieval.rerank.enabled", False)``."""
        obj = self
        parts = dotted.split(".")
        for p in parts[:-1]:
            obj = getattr(obj, p)
        name = parts[-1]
        if not hasattr(obj, name):
            raise KeyError(f"unknown setting: {dotted}")
        setattr(obj, name, _coerce(obj, name, value))


# --------------------------------------------------------------------------------------
def _coerce(obj: Any, name: str, value: Any) -> Any:
    """Keep Path / tuple fields in their declared type (YAML and CLI give str / list)."""
    declared = {f.name: f.type for f in fields(obj)}.get(name)
    text = str(declared)
    if "Path" in text and not isinstance(value, Path):
        return Path(value)
    if "tuple" in text and isinstance(value, (list, tuple)):
        return tuple(value)
    return value


def _apply_tree(obj: Any, data: dict[str, Any], prefix: str = "") -> None:
    for key, value in data.items():
        if not hasattr(obj, key):
            raise KeyError(f"unknown setting in config file: {prefix}{key}")
        current = getattr(obj, key)
        if is_dataclass(current) and isinstance(value, dict):
            _apply_tree(current, value, f"{prefix}{key}.")
        else:
            setattr(obj, key, _coerce(obj, key, value))


def _to_plain(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_plain(v) for v in value]
    if isinstance(value, Path):
        return str(value).replace("\\", "/")
    return value
