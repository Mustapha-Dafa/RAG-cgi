# Project: CGI 2026 RAG assistant (Moroccan General Tax Code)

Corpus and answers are in French. Code, comments and docs are in English.

## Pipeline status
- Step 1 (done): PDF -> structured corpus in data/processed/ (articles.jsonl, annexes.jsonl, reference_tables.jsonl, toc.jsonl).
- Step 2 (done): chunking -> data/chunks/<strategy>/ (chunks.jsonl, parents.jsonl), strategies: `article` and `parent_child`.
- Step 3 (done): dense + BM25 index per strategy -> data/index/ (`src/retrieval/build_index.py`, one command full, `--incremental` for what changed).
- Step 4 (done): `retrieve()` with direct article access, hybrid + RRF, cross-encoder rerank, small-to-big expansion, exact table lookup (`src/retrieval/retrieve.py`, CLI `scripts/search.py`).
- Steps 5-6 (done): `answer()` with grounded generation and the three deterministic anti-hallucination layers (`src/generation/`, CLI `scripts/answer.py`).
- Step 7a (done): annotated question set + retrieval evaluation (`eval/`, 120 questions, dev/test frozen split).
- Step 7b (done): end-to-end evaluation from one command, citation/faithfulness/correctness/refusal/robustness/cost blocks, 15 worst cases, configuration comparison, regression gate (`eval/run_eval.py`, `eval/regression_gate.py`, `eval/thresholds.json`). Reported once on the frozen test split: 10/10 gates with dev thresholds.
- Step 8 (done): web app. FastAPI backend with SSE streaming, article endpoint, SQLite conversation history, feedback, rate limiting (`app/backend/`); React + Vite + TS + Tailwind chat with clickable citations and a source panel that highlights the verified extract (`app/frontend/`); `scripts/dev.ps1` / `scripts/dev.sh`, docker-compose, README "run locally".
- Remaining: maintenance (next edition).

## Target features
Structured Q&A; per-claim citations (article + extract shown); hybrid search (semantic + BM25); direct access ("What does article 6 bis say?"); anti-hallucination (refuse without textual basis, verified citations); web chat with history and consultable sources; evaluation (annotated questions, Hit@k, MRR, faithfulness).

## Principles (apply to every task)
- Deterministic and reproducible: same inputs -> same outputs. The CGI is republished yearly, so everything must be re-runnable on the next edition.
- Never invent legal content. Every claim in an answer must be traceable to a retrieved chunk. Citation verification is deterministic code (id exists, chunk was in context, extract is an exact normalized substring of the source), never an LLM opinion.
- The raw chunk `texte` is the citation source and is never modified. Embeddings and BM25 use `texte_contextuel`.
- All settings in one config (YAML or a config module); paths and keys also settable from variables at the top of scripts (I run from VS Code) and via CLI. Secrets only in environment variables / .env (never committed); provide .env.example.
- LLM provider, embedding model, reranker, vector store are pluggable behind small interfaces. Defaults as built: embeddings `BAAI/bge-m3` and reranker `BAAI/bge-reranker-v2-m3` (both run from local ONNX files via onnxruntime, no torch), BM25 via `bm25s`, vector store = exact numpy (brute-force cosine), LLM = OpenAI `gpt-6-luna` with the model name read from config. Two deviations from the original defaults, with reasons in NOTES.md: Qdrant installs but cannot be imported on this machine (an application-control policy blocks `grpc._cython.cygrpc`), and at 585/1505 vectors exact search is both faster and exact; the LLM provider was switched to OpenAI, the Anthropic backend is kept and is one config line away (`llm.provider`).
- `gpt-6-luna` accepts only its default temperature (any explicit value returns 400) and requires `max_completion_tokens`. So `llm.temperature` defaults to `None` = "do not send it", determinism comes from `seed` + strict JSON schema + the deterministic citation check, and a rejected parameter is dropped, retried once and logged.
- Nothing fails silently: log it, count it, and put it in the step's report.
- pytest tests for every module; each step ends with a report containing real numbers, not impressions.
- Record every non-obvious decision in NOTES.md (decision, alternatives, reason). Do not invent facts about the corpus: inspect the data.
- Keep a clean repo: src/, tests/, data/, eval/, app/, scripts/, README.md. Use git-friendly outputs (large generated data in .gitignore).