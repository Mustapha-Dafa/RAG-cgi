# How this project was built, step by step

A build log for someone looking at this repository for the first time.

**What it is:** a question-answering assistant over the **Moroccan General Tax Code, 2026
edition** (*Code général des impôts*). You ask a tax question in French, it answers with the
article it comes from and the exact extract that supports the claim, and when the text does not
support an answer it refuses instead of inventing one.

**How it was built:** with Claude Code (Opus 5), in a series of sessions, one per numbered step
of the pipeline. Every session ended with the same three things: code with tests, real measured
numbers in a report, and an entry in [NOTES.md](NOTES.md) recording each non-obvious decision
with its alternatives. [NOTES.md](NOTES.md) is the full engineering log — 1 374 lines — and this
file is the tour of it.

Everything below runs on one laptop: **4 physical CPU cores @ 2.4 GHz, no GPU**, Windows. No
training, no fine-tuning. The only external call is to the answering model.

---

## The ground rules, set before any code

These were fixed at the start and never relaxed. They explain most of the design.

1. **Deterministic and re-runnable.** The tax code is republished every year, so the same inputs
   must give the same outputs, and the whole pipeline must survive the 2027 edition. No step uses
   an LLM to parse, chunk or index anything.
2. **Never invent legal content.** Every claim in an answer must be traceable to a retrieved
   chunk.
3. **Citation checking is code, never an LLM's opinion.** A citation is valid only if the article
   id was actually in the prompt, the article matches, and the quote is an *exact normalized
   substring* of the stored text. An LLM is never asked "is this faithful?" as the deciding vote.
4. **The raw article text is the citation source and is never modified.** Retrieval works on a
   contextualized copy; quotes are matched against the untouched original.
5. **Nothing fails silently.** Anything odd gets logged, counted, and printed in that step's
   report.
6. **One config file**, secrets only in `.env`, pluggable providers (LLM, embedder, reranker,
   vector store) behind small interfaces.

---

## Step 1 — the PDF becomes a structured corpus

Input: the official CGI 2026 PDF plus a separate reference-tables PDF. Output:
`data/processed/articles.jsonl` and friends.

The whole step is layout rules, not machine learning: page zones detected from font sizes and the
drawn separator lines, then article boundaries, hierarchy (part → title → chapter → section),
footnotes, annexes and the table of contents. Tables are read from the drawn rules of the page,
with merged cells propagated.

**Result:** 372 articles, 51 annex texts plus a preamble, 3 reference tables exported as CSV, a
table of contents, a validation report and a review file. About **30 seconds**, deterministic,
51 tests.

What the corpus actually looks like mattered for every later step, and it was inspected rather
than assumed: article 247 is **67 000 characters** (transitional measures), article 6 is 25 000,
and **154 articles have no labelled paragraphs at all** — so any chunking scheme that relies on
numbered paragraphs has to have a fallback.

## Step 2 — chunking

Two strategies, both built: `article` (one chunk per article, split only when too long) and
`parent_child` (small chunks that point back to the full article).

The thresholds were **measured, not guessed** — which is the part worth copying. The token
distribution of the 358 in-force articles is median 292, mean 615, p95 2 162, max 16 995. Above
800 tokens there are 72 articles (20 %). So `MAX_TOKENS = 800`: it splits the fifth of articles
that are genuinely long and leaves 80 % whole. `MIN_TOKENS = 60` because the median paragraph is
60 tokens and anything shorter is a fragment like `"2°- (abrogé)"` that retrieves badly alone.

**Result:** 585 chunks (`article`) and 1 505 (`parent_child`), ~25 s, byte-identical across runs
(there is a test for that).

## Step 3 — indexing

Dense vectors from **`BAAI/bge-m3`** (1024 dimensions) plus a **BM25** keyword index, per
strategy.

Two notable choices:

- **The models run from local ONNX files through onnxruntime, with no PyTorch.** That keeps the
  install small and the runtime predictable on a CPU-only machine.
- **The vector store is exact brute-force cosine in numpy, not Qdrant.** Qdrant installs on this
  machine but cannot be imported: an application-control policy blocks its gRPC module. And at
  585–1 505 vectors, exact search is both *faster* and *exact*, so the deviation costs nothing.
  The reason is written in NOTES.md, and the store is behind an interface if the corpus ever grows.

BM25 needed real work for French legal text: accent folding, light stemming, and handling of the
`1°`, `bis`, `ter` vocabulary of the code.

**Result:** 0 chunks skipped in either strategy. Cold build **38.8 min** for both (2 090 forward
passes of a 560 M-parameter encoder on CPU); **warm rebuild 9.1 s**, every embedding served from
a content-hash cache. The incremental path was verified by bumping the BM25 preprocessing version:
the builder correctly reported `index config changed -> full rebuild`, re-tokenised everything,
and re-used every vector.

## Step 4 — retrieval

A query goes through: query understanding → (direct article lookup | hybrid search) → fusion →
rerank → expansion.

- **Direct access.** "Que dit l'article 6 bis ?" is answered by *lookup*, never by nearest
  neighbour. The parser handles `bis`/`ter`/`quater`/`quinquies`, `article premier`, `247-XXIV`,
  `89, II`, `9bis`, `Art. 9 bis`. It also knows what *not* to catch: "article 8 de la loi de
  finances n° 38-07" is not CGI article 8.
- **Hybrid.** 30 dense + 30 BM25 candidates fused by Reciprocal Rank Fusion (k=60), the top 12
  reranked by a cross-encoder (`BAAI/bge-reranker-v2-m3`, int8), keep 8.
- **Small-to-big.** The matched chunk is expanded to its parent article, or to the matched
  paragraphs plus the lead-in, under a token budget.
- **Exact table lookup** for numeric questions that hit a reference table.

**Result:** 34 of 36 smoke expectations met. The latency breakdown is the useful finding —
**reranking is 98 % of the cost** of a searched query — 9.0 s median for the rerank stage
against 60 ms for dense search and 0 ms for BM25. A direct-access question answers in ~0 ms because it
never reaches the search stages. An ablation showed **direct access alone is worth 5 of 32 cases**.

The two misses were diagnosed rather than papered over: one query shares no vocabulary with its
article (the word "prescription" appears only in the title), and in the other the dense stage
*did* find the right article at rank 4 and **the cross-encoder pushed it out** — a rerank
regression, not a retrieval failure.

## Steps 5–6 — grounded generation and three anti-hallucination layers

The model (`gpt-6-luna`) receives the delimited extracts and must answer in a **strict JSON
schema**, segment by segment, each segment carrying its own citations. Then three deterministic
layers run, none of which is an LLM judgment:

1. **Refusal before generation.** If the best reranker score is below a threshold calibrated on
   the dev split (`rerank < -1.58`), the question is refused without calling the model at all.
2. **Citation verification in code.** Id must have been in the prompt, article must match, quote
   must be an exact normalized substring of a stored field.
3. **Repair → drop → refuse.** One repair retry is allowed; segments that still lack support are
   dropped and the removal is stated in the answer's `limits`; if nothing survives, the answer
   becomes a refusal.

A practical detail that shaped the code: this model **rejects an explicit `temperature`** (any
value returns HTTP 400) and **requires `max_completion_tokens`**. So the config sends no
temperature at all, determinism comes from the seed plus the strict schema plus the deterministic
check, and a rejected parameter is dropped, retried once, and logged.

**Result on 30 stratified questions:** 96 citations produced, **96 verified, 0 rejected**; 2
repairs, both successful on the first retry; 1 segment dropped; gold article cited in 24/26;
4/4 of the must-refuse questions refused; 21 LLM calls for 30 questions, because **9 questions
never reach the model** (direct access, repealed traps, out-of-scope refusals). Median 9.8 s.

## Step 7a — an annotated question set, and retrieval evaluation

120 questions written by hand across nine types (single-article, multi-article, direct access,
keyword, semantic, table, follow-up, trap, must-refuse), each with its gold articles, frozen into
a **dev/test split**. Everything after this was tuned on `dev` only.

This is where the default configuration was chosen by grid search rather than taste — and where
**two plausible improvements were tested and rejected** because they did not help on dev. Both are
written up in NOTES.md, which is more useful than a list of wins.

## Step 7b — end-to-end evaluation, one command

`python eval/run_eval.py --split dev --compare --robustness` produces the whole report: citation
quality, faithfulness, answer correctness, refusal precision/recall, robustness, cost and
latency, the 15 worst cases with a cause each, a four-way configuration comparison, and a
regression gate. LLM calls are cached, so a re-run is cheap and the cache hit rate is printed in
the header.

**The honest-measurement part of this step is the part I would show a friend first.**

- **Faithfulness is reported deterministically first.** A code check (`figure_support`) verifies
  that every figure a segment states appears in that segment's own quotes. The LLM judge is
  secondary and explicitly labelled a *screen, not a score*.
- **The judge was validated by hand, and a conclusion had to be withdrawn.** A review of 30 judged
  items showed the judge agrees **73.3 %** of the time, kappa **+0.25**, and — crucially — errs in
  **one direction only**: 8 segments called `partial` that the text fully supports, 0 called
  `supported` that it does not. It never returned `unsupported` at all. That makes its 63 %
  "supported" rate a floor, not a measure, and the report says so in its own section.
- **A metric was wrong and the metric got fixed, not the threshold.** The numeric correctness
  score sat at 0.796 and the temptation was to lower the bar. The actual causes were that the
  metric demanded article numbers in the *prose* (they belong in the citations) and counted
  refusals as wrong numbers. Rewritten to separate quantities from article references and to
  exclude refusals, it reads 0.851 — **with the threshold untouched**.
- **Two robustness probes were wrong, not the assistant.** One flagged a leak because the answer
  contained "50 %" — in the sentence *"l'article 19 **ne fixe pas** un taux de 50 %"*, i.e. the
  model denying the planted figure. The other flagged a refusal for naming "article 999". Both
  were fixed by teaching the checker about negation, which took the probes from 8/10 to **10/10**.

### Final numbers, reported once on the frozen test split

| block | number |
|---|---|
| retrieval | hit@5 **0.962**, hit@1 0.808, MRR 0.878 |
| citations | 202 proposed, **201 exact (0.995)**, 89.5 % right on the first try |
| citations vs gold | a gold article is cited **92.3 %** of the time |
| refusals | 11 refusals: 8 correct, **0 missed**, 3 false |
| faithfulness (code) | **93.6 %** of figure-stating segments fully supported by their own quotes |
| correctness (code) | 40/47 answers carry every figure and article of the reference |
| cost | 49 calls, median **12.1 s** per question (CPU, cold cache) |

**The regression gate passes on `test` with the thresholds set on `dev`: 10/10.** That is the one
result worth repeating, because it is the only number that was never tuned — no test question was
looked at before that single run.

Across both splits: **385 citations, 385 verified exact, 0 fabrications reached a reader.**

## Step 8 — the web application

FastAPI backend with Server-Sent Events streaming, SQLite conversation history, an article
endpoint, feedback and rate limiting; React + Vite + TypeScript + Tailwind chat front end.

The interesting problem here was **what is allowed on screen**. The model answers with one strict
JSON object, so there is no verified sentence to stream until the object is complete. The rule
adopted: three kinds of event with different statuses — stage events (retrieval → generation →
verification), `draft` events **flagged provisional** (rendered greyed, italic, labelled
*« Brouillon en cours – non vérifié »*, and **with no citation chips**), and exactly one final
`message` event carrying the verified answer, which replaces the draft wholesale. A citation that
fails verification never reaches the API at all, so no component *can* render one as valid. And
when a retry or repair starts a new generation, the backend emits `draft_reset` and the UI clears
the old half-sentence — leaving it there would be the one lie this design must not tell.

### What only a real run could find

The tests all passed and three bugs were still there. This is the part of the log I would read if
I were reviewing the project:

1. `python app/backend/main.py` crashed on import, because the module is both an ASGI entry point
   and a script. Fixed with absolute imports.
2. **The highlight offsets were subtly wrong.** Verification returns offsets into the *block* that
   was in the prompt, and after small-to-big expansion a block is often a selection of paragraphs.
   A live answer gave `[19, 307]` for a quote that actually sits at `[51199, 51487]` of article
   247 — so the panel would have highlighted an unrelated sentence. The fix re-computes the span
   against exactly the string the article endpoint serves. Verified by asserting
   `article.texte[start:end] == quote` on a live answer: **3/4 before, 5/5 after**.
3. `/api/health` leaked the absolute index path from the developer's disk. Now relative, with a
   test that greps the payload for secrets and path separators.

### Quality bar

**357 Python tests** (including 33 driving the real FastAPI app with a fake LLM over a synthetic
corpus — no network, no key, no ONNX) plus front-end typecheck, lint and **6 Vitest tests** that
cover the critical flow in the DOM: ask → provisional draft → verified answer → click the chip →
extract highlighted at its offsets → Escape closes the panel.

---

## Running it

Prerequisites: Python 3.12+, Node 20+, an OpenAI API key in `.env`, and the index built once
(`python src/retrieval/build_index.py`, ~40 min cold on 4 cores — see [README.md](README.md) for
the five setup commands).

```powershell
.\scripts\dev.ps1          # Windows:  API :8000 + front end :5173
./scripts/dev.sh           # Linux / macOS / Git Bash
```

Then open <http://127.0.0.1:5173>. The backend warms up for ~30 s (loading the embedder and the
reranker), and a question takes ~12–25 s on CPU, most of it the cross-encoder.

Worth trying, in order: a normal question (watch the grey draft get replaced, then click a
citation chip); `article 9 bis` typed alone (answers with **no model call**); a question the tax
code does not cover (a refusal, shown as a first-class state with its reason, not an error); then
a follow-up, to see the conversation history feed back into retrieval.

To see the whole thing without a key: `python -m pytest tests/test_app_backend.py`.

---

## What I would tell you before you judge it

- **The question set is small**: 120 questions, 60 per split. Every rate has a wide confidence
  interval, printed everywhere. A two-point difference between configurations is noise.
- **The LLM judge is a screen, not a score** (73 % agreement, kappa +0.25), and the person who
  hand-reviewed it wrote the pipeline and is not a tax specialist. The report says so in its own
  section rather than in a footnote.
- **"Gold articles" are an annotator's judgment.** An answer citing a neighbouring article is
  scored imprecise even where a lawyer might accept it.
- **One edition, one language.** Everything is measured on the French CGI 2026. The regression
  gate exists so that these numbers have to be *re-earned* on the 2027 edition, not assumed.
- **Latency is machine-specific** and CPU-bound by the cross-encoder; a GPU would change the
  picture entirely.
- **The app is a single-process local tool.** The rate limiter and the one-answer-at-a-time lock
  live in memory, there is no authentication, and it is not production-hardened (no HTTPS, no CSP).
- **It is a reading aid, not legal or tax advice.** The UI says so permanently, and so does this
  file.

The parts I am actually confident about are the deterministic ones: the corpus parsing, the
citation verification, the refusal behaviour, and the fact that in 385 citations across two
frozen splits, not one fabricated quote ever reached a reader.
