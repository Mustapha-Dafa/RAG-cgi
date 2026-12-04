"""One-time SETUP (needs network): download the ONNX embedding / reranking models.

Indexing and retrieval never touch the network: they load these local files only.

    python scripts/fetch_models.py                  # embedder + reranker, default variants
    python scripts/fetch_models.py --only embedder
    python scripts/fetch_models.py --embedder-variant int8     # 568 MB instead of 2.3 GB

Files land in data/models/<short name>/ (git-ignored):
    bge-m3/onnx/model.onnx (+ model.onnx_data), tokenizer.json, config.json
    bge-reranker-v2-m3/onnx/model_int8.onnx, tokenizer.json, config.json
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = ROOT / "data" / "models"

# repo -> (destination name, files). The embedder is BAAI's own export; the reranker has no
# official ONNX export, so the widely used onnx-community conversion is used instead.
EMBEDDER = {
    "fp32": ("BAAI/bge-m3", "bge-m3",
             ["onnx/model.onnx", "onnx/model.onnx_data", "onnx/Constant_7_attr__value",
              "tokenizer.json", "config.json"]),
    "int8": ("onnx-community/bge-m3-ONNX", "bge-m3-int8",
             ["onnx/model_int8.onnx", "tokenizer.json", "config.json"]),
}
RERANKER = {
    "int8": ("onnx-community/bge-reranker-v2-m3-ONNX", "bge-reranker-v2-m3",
             ["onnx/model_int8.onnx", "tokenizer.json", "config.json"]),
    "fp32": ("onnx-community/bge-reranker-v2-m3-ONNX", "bge-reranker-v2-m3",
             ["onnx/model.onnx", "onnx/model.onnx_data", "tokenizer.json", "config.json"]),
}


def fetch(repo: str, dest_name: str, files: list[str]) -> None:
    from huggingface_hub import hf_hub_download

    dest = MODELS_DIR / dest_name
    dest.mkdir(parents=True, exist_ok=True)
    for f in files:
        t0 = time.time()
        try:
            p = hf_hub_download(repo, f, local_dir=str(dest))
        except Exception as exc:                                  # noqa: BLE001 - report, never fail silently
            print(f"  FAILED {repo}/{f}: {type(exc).__name__}: {exc}", flush=True)
            continue
        mb = Path(p).stat().st_size / 1e6
        print(f"  {f:40s} {mb:9.1f} MB  {time.time() - t0:6.1f}s", flush=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", choices=["embedder", "reranker"], default=None)
    ap.add_argument("--embedder-variant", choices=sorted(EMBEDDER), default="fp32")
    ap.add_argument("--reranker-variant", choices=sorted(RERANKER), default="int8")
    args = ap.parse_args(argv)

    jobs = []
    if args.only in (None, "embedder"):
        jobs.append(("embedder " + args.embedder_variant, EMBEDDER[args.embedder_variant]))
    if args.only in (None, "reranker"):
        jobs.append(("reranker " + args.reranker_variant, RERANKER[args.reranker_variant]))
    for label, (repo, dest_name, files) in jobs:
        print(f"{label}: {repo} -> {MODELS_DIR / dest_name}", flush=True)
        fetch(repo, dest_name, files)
    print("done", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
