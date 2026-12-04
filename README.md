# Assistant CGI 2026

A question-answering assistant over the **Moroccan General Tax Code, 2026 edition** (*Code
général des impôts*). It answers in French, and every claim it makes carries the article it
comes from and the exact extract that supports it. When the text does not support an answer,
it refuses instead of inventing one.

Corpus and answers are in French; code, comments and documentation are in English.

| | |
|---|---|
| corpus | 372 articles, 52 annexes, 3 reference tables, 1 505 chunks |
| retrieval | dense (`BAAI/bge-m3`, ONNX, CPU) + BM25 (`bm25s`), fused by RRF, cross-encoder rerank |
| generation | OpenAI `gpt-6-luna`, strict JSON schema, three deterministic anti-hallucination layers |
| measured on the frozen test split | hit@5 **0.962**, 201/202 citations exact, 0 missed refusals, 0.936 deterministic figure support |

Full engineering log, with every decision and its alternatives: [NOTES.md](NOTES.md).
A readable tour of how it was built, step by step: [HISTORY-CLAUDE.md](HISTORY-CLAUDE.md).

---

## Run the web app locally

Five commands, from a clone with Python 3.12+ and Node 20+ available:

```bash
python -m venv .venv && .venv/Scripts/activate      # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                                 # then put your OPENAI_API_KEY in it
python scripts/fetch_models.py                       # ~2 GB of ONNX files, once
python src/retrieval/build_index.py                  # ~40 min cold on 4 CPU cores, once
```

then start both servers with one command:

```powershell
.\scripts\dev.ps1            # Windows  → API :8000, front end :5173
```

```bash
./scripts/dev.sh             # Linux / macOS / Git Bash
```

Open <http://127.0.0.1:5173>. The API alone (for `curl` or the OpenAPI page at
`/api/docs`) is `.\scripts\dev.ps1 -ApiOnly` or `API_ONLY=1 ./scripts/dev.sh`.

`docker compose up --build` also works, with the caveats written at the top of
[docker-compose.yml](docker-compose.yml) (models and indexes are bind mounted, not built).

### What you can do in it

- ask a question and watch the answer arrive; the greyed italic text is a **provisional
  draft** and is replaced by the verified answer
- click a citation chip (`Art. 19`) to open the source panel: full article text with the
  cited extract highlighted, its page, its place in the code's hierarchy, its status badge
  (*en vigueur* / *abrogé*), its footnotes, its tables and its cross-references
- type `article 6 bis` to get that article immediately, without calling the model
- browse, rename and delete conversations in the sidebar; follow-ups use the history
- rate an answer (thumbs up/down with an optional comment), copy it, navigate by keyboard

---

## Run the pipeline

Each step is one command and writes a report; everything is deterministic and re-runnable on
the next edition of the code.

```bash
# 1. PDF -> structured corpus (data/processed/)
python src/ingestion/build_corpus.py

# 2. chunking (data/chunks/<strategy>/)
python src/chunking/build_chunks.py

# 3. dense + BM25 indexes (data/index/)
python src/retrieval/build_index.py                  # --incremental for what changed

# 4. retrieval, one query
python scripts/search.py "Que dit l'article 9 bis ?"

# 5-6. a grounded answer, with every layer shown
python scripts/answer.py "Quel est le taux de l'impôt sur les sociétés ?"

# 7a. retrieval evaluation on the annotated question set
python eval/evaluate_retrieval.py --split dev

# 7b. end-to-end evaluation (one command, LLM calls cached)
python eval/run_eval.py --split dev --compare --robustness
python eval/regression_gate.py --split dev           # exit 1 if a key metric dropped
```

Tests:

```bash
python -m pytest                                     # backend + pipeline, no network
cd app/frontend && npm run typecheck && npm run lint && npm test
```

---

## Layout

```
src/ingestion/    PDF -> articles, annexes, reference tables, table of contents
src/chunking/     two strategies: `article` and `parent_child`
src/retrieval/    embeddings, BM25, fusion, rerank, query understanding, retrieve()
src/generation/   prompt, answer(), citation verification, repair policy
app/backend/      FastAPI: /api/chat (SSE), /api/articles, /api/conversations, /api/feedback
app/frontend/     React + Vite + TypeScript + Tailwind chat UI
eval/             annotated questions, retrieval + end-to-end evaluation, regression gate
scripts/          one-off CLIs (search, answer, fetch models, dev servers)
config/           retrieval.yaml - every tunable, one file
data/             raw PDF, processed corpus, chunks, indexes (indexes are gitignored)
```

Configuration: `config/retrieval.yaml` holds the `index`, `retrieval`, `generation` and `app`
sections; anything left out keeps the dataclass default, and an unknown key is an error rather
than a silent no-op. Secrets live only in `.env` (see `.env.example`).

---

## How an answer is built

1. **Query understanding** — an article reference (`article 6 bis`, `art. 19-II`) is detected
   and answered by direct lookup, never by nearest neighbour. A follow-up is rewritten from
   the conversation.
2. **Hybrid retrieval** — dense and BM25 candidates fused by Reciprocal Rank Fusion, then
   reranked by a cross-encoder; a numeric question about a reference table goes through an
   exact table lookup instead.
3. **Small-to-big** — the matched chunk is expanded to its article (or to the matched
   paragraphs plus the lead-in) under a token budget.
4. **Grounded generation** — the model receives the delimited extracts and must answer in a
   strict JSON schema, segment by segment, each with its citations.
5. **Three deterministic layers** — a pre-generation refusal threshold calibrated on the dev
   split; code-only citation verification (the id must have been in the prompt, the article
   must match, the quote must be an exact normalised substring of the stored text); then
   repair → drop → refuse. None of this is an LLM's opinion.

The raw chunk text is the citation source and is never modified. A citation that fails
verification is removed before the answer leaves the pipeline, so the API cannot return one
and the UI has no way to render one.

---

## Limitations

- **One edition, one language.** Everything is measured on the CGI 2026 French text.
- **Reading aid, not advice.** The UI says so permanently, and this README says it too.
- **The question set is small** (120 annotated questions, frozen dev/test split). Confidence
  intervals are printed everywhere and they are wide.
- **The LLM judge is a screen, not a score.** Measured against a hand review it agrees 73 %
  (kappa +0.25) and errs in one direction only. Faithfulness is reported from a deterministic
  figure check first.
- **CPU-only latency.** A question costs ~12 s median on 4 cores, most of it the
  cross-encoder.
- **Single-process app.** The rate limiter and the one-answer-at-a-time lock live in memory;
  running several workers needs a shared store first.
