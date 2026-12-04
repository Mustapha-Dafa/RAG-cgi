"""One-time SETUP (needs network): download the tokenizer file of the embedding model.
The chunker itself never touches the network.

    python src/chunking/fetch_tokenizer.py                          # BAAI/bge-m3
    python src/chunking/fetch_tokenizer.py intfloat/multilingual-e5-large
"""
import sys
from pathlib import Path

from huggingface_hub import hf_hub_download

name = sys.argv[1] if len(sys.argv) > 1 else "BAAI/bge-m3"
dest = Path(__file__).resolve().parents[2] / "data" / "tokenizers" / name.split("/")[-1]
print(hf_hub_download(name, "tokenizer.json", local_dir=str(dest)))
