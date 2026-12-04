# CGI 2026 corpus

# Step 1 — PDF → structured corpus

## Run

```
python src/ingestion/build_corpus.py            # paths = variables at the top of the file (VS Code "Run")
python src/ingestion/build_corpus.py --source data/raw/CGI-2026.pdf --tables "data/raw/CGI-2026-Tableaux de référence.pdf" --out data/processed
python src/ingestion/build_corpus.py --inspect 6 64 119   # layout dump, to recalibrate on a new edition
python -m pytest                                          # 51 tests (synthetic + real-page regressions)
```

About 30 s, deterministic (no OCR, no LLM; only the review sample uses a fixed seed). All tunables are in
`src/ingestion/config.py`. Code: `layout.py` (page reading), `structure.py` (zones, hierarchy, articles,
notes, annexes), `textutils.py` (pure text logic), `toc.py`, `reftables.py`, `validation.py`.
The original draft (`data/raw/extract.py`) is left untouched; it is superseded by `src/ingestion/`.

Outputs in `data/processed/`: `articles.jsonl` (372), `annexes.jsonl` (preamble + 51 annex texts),
`reference_tables.jsonl` + `tables/ref-0X.csv` (`;`-separated, UTF-8 BOM for Excel), `toc.jsonl`,
`validation_report.txt`, `corpus_review.md`.

## Inputs and zones (auto-detected, overridable in Config)

`data/raw/CGI-2026.pdf` (765 p.) is the complete edition and the single source of truth.
`CGI-2026-Corps.pdf` = its p.2–736 and `CGI-2026-Tableaux de référence.pdf` = its p.737–742 (text identical,
checked on every run). The table of contents exists only in the full PDF, **at the end** (p.743–765), not p.2–22.

| zone | PDF pages | printed pages |
|---|---|---|
| cover + preamble | 1–4 (+ top of p.5) | –5 |
| code, articles 1 → 303 | 5–530 | 6–531 |
| annexes: finance-law provisions 2008–2026, decrees, orders | 531–736 | 532–737 |
| reference tables | 737–742 | 738–743 |
| table of contents | 743–765 | 744–766 |

Printed page = PDF page + 1 on all 734 numbered pages. Two pages have no folio: p.1 (cover) and p.566
(this page has no header/footer at all in the PDF).

## Layout rules observed (basis of every parsing rule)

- Body Tahoma 11 regular; bold = Tahoma-Bold (flag 16). Single column, left margin x = 56.7 pt.
- Running header "CODE GÉNÉRAL DES IMPÔTS" (Tahoma 7, y≈21) + rule; folio Tahoma 8, digits only, y≈594.
- Article heading: bold 11 at the left margin, `Article N[ suffix]` + separator (`.-`, `-`, `–`, `.`) + title.
  Long titles wrap onto bold lines indented at x≈128–142. Justified lines are split by PyMuPDF into several
  "lines" on the same baseline (e.g. `Article` / `32.-` / `Régimes`): they are merged by baseline.
- Hierarchy: LIVRE / PARTIE / TITRE / SOUS TITRE / CHAPITRE in bold 12 (small caps), centred, followed by
  centred bold subtitle lines; Section and Paragraphe in bold 11 at the margin. There is no "Sous-section" in
  this edition. 17 unnumbered sub-headings ("I.- Régime du résultat net réel") placed just before an article
  form the `sous_paragraphe` level.
- Footnote call = superscript digits (Tahoma 7, flag 1). Separator = short rule (x≈57, width 120–158 pt).
  Notes: number in Tahoma 5/4.6 then text in Tahoma 7–7.6. **Numbering is global (1 → 1934), with no gaps,
  and no note continues onto the next page in this edition** (continuations are still handled and counted).
- Body tables: ruled grids drawn with thin filled rectangles; headers bold (blue).

## Manual decisions

- **Scope of `articles.jsonl`** = articles of the code (Livre I–III, art. 1–303 incl. bis/ter...). The annex
  zone (finance-law transitional provisions, decrees, orders) has its own numbering ("ARTICLE 8" of a finance
  law, "Article premier" of a decree) and goes to `annexes.jsonl`, one record per document (type
  `loi_de_finances` / `decret` / `arrete` / `decision` / `annexe`), with notes, tables and `renvois_cgi`. The
  preamble goes there too (`id: preambule`). 51 documents vs 50 annex entries in the TOC: the 2 extra are section
  cover pages (p.531 "Dispositions fiscales … 2008 à 2026", p.611 "Textes réglementaires").
  Decrees on p.712–713 really contain only a title (French version not published).
- **Repealed articles** (14) are kept as records with `statut: "abrogé"`, an empty `texte` (the "(abrogé)" is
  the title) and their note (law that repealed them). Partially repealed articles ("II.- (abrogé)") stay
  `en vigueur`. No "réservé" article exists in 2026 (the rule is implemented anyway).
- **IDs**: `6-bis`, `161-quinquies`, `premier` → `1`; display label in `article` ("6 bis", "premier").
  Roman suffix ids (`247-XXIV`) are supported by the regex but do not occur (XXIV is a paragraph of art. 247).
- **Footnotes**: a superscript number is a call only if a note with that number exists on the same page.
  Handled variants: call glued to punctuation (`1021.`), exponent + call in one span (`m` + `2 601` → `m² [^601]`),
  2 calls printed at 7 pt without the superscript flag (754, 1218). Calls inside a hierarchy heading (18) are
  attached to the first article under it (`rattachement: marqueur_titre_hierarchie`). Fallback (note without
  call → last article of the page, `par_defaut_dernier_article_page`) exists but is used 0 times.
- **Text**: `texte` = article body only (title in `intitule`), calls kept as `[^n]`, paragraphs separated by
  `\n`, tables as Markdown blocks surrounded by blank lines. `texte_contextuel` = header line + texte + notes.
  `paragraphes[*].texte` are exact substrings of `texte` (checked: 0 exceptions).
- **Normalisation**: NFC, ligatures, NBSP/thin spaces → space, ’ → ', `º` → `°` (5 cases "1º-"), private-use
  bullets → •/▪. Kept: ° « » % € and all digits/punctuation. 31 **white (invisible) glyphs** — spacer dots such as
  `2°-.la` or `700.DH` — are replaced by a space and counted (`texte_invisible_blanc`).
- **Line-end hyphens**: this PDF has no automatic hyphenation; every line-final hyphen is a real compound
  (`ci-dessus`, `plus-values`, `13-97`). Hyphens are kept (290 cases); a hyphen is only removed if the corpus
  contains the joined word and never the hyphenated one (0 cases in 2026).
- **Tax tagging** (`impot`, list): keywords searched in the hierarchy labels, deepest level first (all taxes of
  the deepest matching label are kept, e.g. sanctions "communes à l'IS, l'IR, la TVA et aux DE" →
  `[IS, IR, TVA, DE]`). 68 articles have no tax keyword in their hierarchy (procedures, recovery, common
  sanctions, Titre V chapter III…) → `["COMMUN"]`; `domaine` (Assiette / Recouvrement / Sanctions /
  Procédures fiscales / Autres droits et taxes) gives the context.
- **Cross references** (`renvois`): "article(s) X, Y et Z", suffixes, details "(I-A-29°)" ignored, ranges
  "articles 33 à 37" expanded with the known ids, references followed by "de la loi", "du dahir", "du décret",
  "du code de …" (other than "du code général des impôts") ignored as external. 934 references, 0 to unknown ids.

## Tables

- `find_tables` is used only to locate grids. Its `extract()` reorders the glyphs of decimal numbers
  (`7,421` → `"7421\n,"`, `6,50%` → `"650%\n,"`), so cell text is rebuilt from spans. pdfplumber was not needed.
- The grid is rebuilt from the drawn rules: columns from vertical rules, rows from horizontal rules; the bbox is
  grown over all connected rules (find_tables misses header bands and outer borders) and then reduced to the
  ruling grid itself (titles stay text). Merged cells are detected from the rules that actually cross a band
  (horizontal merge: "PUISSANCE FISCALE" over 4 columns) or a column (vertical merge: "Commerce" over 5 rows);
  the text is copied into every covered cell so that each row is self-contained.
- Pages are scanned for tables only if they contain ≥ 4 thin rules; detections without rules (white
  background boxes, e.g. the "Article 206 bis" heading on p.364) are rejected.
- 11 body tables (art. 29, 40, 73, 131, 252×2, 262×3, 269, 275), all verified visually; none spans two pages
  (the continuation rule — table at top of page, same column count, previous block a table — is implemented
  and reported). Header rows = leading rows whose cells are all bold.
- Reference tables: `ref-01` coefficients (3 landscape pages, one logical table, 80 rows × 12 cols, header only
  on page 1), `ref-02` exchange rates (2 pages, leader-dot list parsed as Année/Devise/Cours, 56 rows),
  `ref-03` interest rates (29 rows). Values are kept as printed except: spaces inside numbers removed
  (`10, 640` → `10,640`) and a trailing typo dot removed (`8,088.` → `8,088`). "Euro" without "1" (2010–2012)
  is kept as printed. Multi-page tables have `multi_pages: true` and the list of pages.
- Numeric spot checks against the rendered pages: ref-01 rows 1946, 1974, 1975 (all 11 values), 2013–2024
  triangle; ref-02 years 2009–2011, 2021–2022; ref-03 all 29 rows; body tables p.64, 73, 119, 243, 498, 506,
  507, 513 — all identical.

## Manual review (corpus_review.md vs rendered PDF pages)

Compared visually (page renders) — 22 articles: 6 (end + notes 19–86), 7 (start), 29 (table + title call 223),
40 (table, bullets), 67, 68 (start), 82 ter (repealed), 82 quater (4-line title), 101, 102 (start), 146 bis
(title call), 147 (start), 161 bis (4 pages), 161 ter (title calls), 176, 228 bis, 261 (end), 262 (3 pages,
3 tables), 298, 299, 300, 301.
Findings, all fixed in the parser before the final run: paragraph labels `1º-` (U+00BA) and compound `I.-A-`
not recognised; an enumeration "14°, 16°…" at a line start taken as a paragraph; invisible dots in text;
table cells shifted / merged header lost / phantom column (grid rebuilt from rules). Remaining differences:
none in text, notes, titles or hierarchy for the reviewed articles.

## Known limitations

- Articles 247 (67 k chars, transitional measures) and 6 (25 k) are very long: chunking must split them
  (use `paragraphes`).
- `paragraphes` only recognises labelled paragraphs (I., A-, 1°-, a)); 154 articles have none (plain text).
- Annex documents are not split into their own articles (decree 2-06-574 is 68 k chars).
- Merged-cell propagation relies on the drawn rules; a table drawn without internal rules would fall back to
  find_tables rows (none in 2026).
- TOC titles are sometimes truncated in the TOC itself (e.g. 161 ter); the comparison accepts a TOC title
  that is a prefix of the body title.
- Re-running on CGI 2027: check `validation_report.txt` §1–§3 first (zones, offsets, TOC); if the layout
  changed, use `--inspect` and adjust `config.py` (fonts sizes, separator geometry, regexes).


---

# Step 2 — chunking (`data/chunks/`)

## Run

```
python src/chunking/build_chunks.py                         # both strategies
python src/chunking/build_chunks.py --max-tokens 350         # if a 512-token embedding model is chosen
python src/chunking/build_chunks.py --strategies parent_child
python src/chunking/fetch_tokenizer.py                       # ONE-OFF setup, needs network
python -m pytest tests/test_chunking.py
```

About 25 s for both strategies. Deterministic: two runs give byte-identical files (tested). Reads
`data/processed/` only; never writes there. Code: `src/chunking/` — `config.py` (all settings),
`tokens.py` (pluggable token counter), `splitter.py` (pure span logic), `assemble.py` (records),
`validate.py` (checks + reports), `build_chunks.py` (entry point).

Outputs per strategy in `data/chunks/<strategy>/`: `chunks.jsonl`, `parents.jsonl` (full parent records, so
steps 3+ never need the step 1 files), `chunking_report.txt`, `chunks_review.md`.

## Tokenizer

`BAAI/bge-m3` via the `tokenizers` package, reading `data/tokenizers/bge-m3/tokenizer.json` (17 MB, fetched
once by `fetch_tokenizer.py`). Order of resolution: that local file, then a local `transformers` cache, then
a documented approximation (`len(text)/3.9`, the ratio measured on this corpus) which the report labels
clearly as NOT exact. Switching model = one setting (`--tokenizer`).

## Thresholds (measured, not guessed)

Token distribution of the 358 in-force articles: median 292, mean 615, p95 2162, max 16 995.
Articles above each candidate: >400: 138, >512: 112, >600: 100, **>800: 72**, >1000: 61, >1200: 53.
Paragraph entries: 2129, median 60 tokens, p95 352.

- `MAX_TOKENS = 800`: splits only the 72 articles (20 %) that are genuinely long, leaves 80 % whole, and the
  p95 of the resulting chunks (657) stays well inside the window of any current embedding model.
- `MIN_TOKENS = 60`: the median paragraph is 60 tokens, so anything below is a fragment ("2°- (abrogé)") that
  retrieves badly on its own; merging them removed every sub-MIN chunk inside split articles (0 left).
- These are starting points. If `multilingual-e5-large` (512-token window) is chosen instead of bge-m3
  (8192), re-run with `--max-tokens 350`: at 800, 290 contextual texts exceed 512 and would be truncated.

## Decisions

- **Lead-in** (text before paragraph I): its own `lead_in` chunk, but merged forward into the first paragraph
  when it is under MIN_TOKENS *and* the merge stays under MAX_TOKENS. The data justifies the rule: of the 20
  long articles with a lead-in, 18 have one under 250 tokens (median 24) that is a bare stem
  ("Le tarif est fixé comme suit :") — useless alone — while 2 carry 816 and 1044 tokens of substantive text.
  Result: 22 lead-in chunks kept (7 CGI articles, 15 annex documents), the rest merged.
- **Split order**: whole article → root paragraphs (I., II.) → sub-structure (A-, 1°-, a)) → sentences, then
  clauses for a single sentence above the limit. Overlap of one sentence is added *only* at sentence-level
  boundaries (46 sentence chunks, 21 of them overlapping), never across a table or a structural boundary.
- **Tables** are never split by the sentence splitter. A Markdown table above MAX_TOKENS is split by rows with
  the header + separator row repeated, flagged `synthetic_header: true`; offsets then point at the body only
  and `synthetic_header_chars` gives the prefix length. 8 such pieces, all in the two big reference tables.
- **Footnotes**: a note goes to the chunk whose *core* span (excluding the overlap copy) holds its `[^n]`
  marker, so an overlap never steals a note. Notes appear in `texte_contextuel` under a "Notes :" section and
  in the `notes` field, never in `texte`, which stays an exact slice of the parent. 120 notes whose call sits
  in the article *title* (not in the body) go to the first chunk with `rattachement_chunk: "article_level"`.
- **Repealed/reserved articles**: 14 articles produce no chunk (`indexed: false`,
  `excluded_reason: "statut: abrogé"`) but keep a full record in `parents.jsonl` with their note, so direct
  access can answer "is article X repealed?". `annexe-001` (a section cover page with no text) is excluded too.
- **Annexes** do not follow the article/paragraph model: `annexes.jsonl` has no `paragraphes` field, and each
  document is a decree/order/finance-law text with its own numbering. The structure is therefore derived from
  the text lines (`ARTICLE PREMIER.-`, `ART. 2.-`, then `I.-`, `A-`, `1-`, `a)`), giving 47 documents with
  usable structure; the same splitter then runs on it. Chunks carry `corpus: "annexe"` and `annex_type`
  (`decret` / `arrete` / `loi_de_finances` / `decision` / `annexe` / `preambule`), and their `paragraph_label`
  is prefixed by the annex article ("Article 7 > 1") so a citation can never be confused with a CGI article.
- **Reference tables**: one `table` chunk (title + full Markdown, split by rows if too long) plus one
  `table_row` chunk per row reusing the step 1 sentence, with `row_values` ({"Année": "1999", "Taux": "6,50%"})
  for exact lookup later. Numbers are copied, never reformatted.
- **False paragraph labels**: step 1 sometimes recorded a cross-reference that the PDF wrapped to the start of
  a line ("C) ci-dessous", "28°) ci-dessus", "I-A, 174-V … du code général des impôts") as a paragraph label.
  Splitting there would have cut a sentence in two. 15 such nodes (10 CGI, 5 annexes) are ignored and listed
  in the report; the text itself is untouched.
- **Merged chunks** advertise every label they cover in the embedded header ("§ I, II"), so a query naming
  any of them can match. `paragraph_labels` keeps the full list, `paragraph_label` the outermost one.

## Known limitations (step 2)

- `texte_contextuel` can exceed MAX_TOKENS (98 chunks) because the hierarchy header and the notes are added
  on top of the raw text; max 1431 tokens. Harmless for bge-m3, not for a 512-token model (see above).
- 27 whole articles are below MIN_TOKENS. They are short articles ("Article 300 - Taux", 14 tokens): they are
  kept as single chunks rather than merged, because merging across articles is forbidden.
- Overlap is measured in sentences, not tokens; a chunk that starts with an overlap repeats at most
  `overlap_max_tokens` (80) tokens of its predecessor.
- The annex structure is derived from text patterns, not from the PDF layout (step 1 does not record headings
  inside annex documents). A decree that numbers its articles differently would fall back to sentence
  splitting; the report counts how many documents got no structure.
- `row_values` keys are the table headers as printed ("Cœfficients pour l'année 2015"), so later exact lookup
  must normalise them.

# Step 3 — indexing (`data/index/`)

## Run

```
python scripts/fetch_models.py                            # once, needs network
python src/retrieval/build_index.py                       # everything, from scratch (both strategies)
python src/retrieval/build_index.py --incremental          # only what changed
python src/retrieval/build_index.py --strategy article --backend hash   # no model, offline
python src/retrieval/build_index.py --config config/retrieval.yaml
python -m pytest                                           # steps 1-4
```

Outputs per strategy in `data/index/<strategy>/`: `dense/vectors.npy` (float32, L2-normalised),
`dense/payloads.jsonl`, `dense/meta.json`, `bm25/` (bm25s index + `docs.jsonl` with the tokens and the
payload of every document), `manifest.json` (config fingerprint, per-chunk content hash, counts, timings,
sizes, skipped chunks). The human-readable report is `data/index/index_report.txt`.
All settings live in `src/retrieval/config.py` (dataclasses) and can be overridden by
`config/retrieval.yaml`, by CLI flags, or by the variables at the top of each script.

## Decisions

- **Runtime = onnxruntime, no torch.** This machine runs Python 3.14 and blocks some native wheels
  (`qdrant-client` installs but cannot be imported: loading `grpc._cython.cygrpc` is refused by an
  application-control policy). `onnxruntime` + `tokenizers` run `bge-m3` and `bge-reranker-v2-m3` from local
  ONNX files, which keeps indexing and retrieval **fully offline** (`scripts/fetch_models.py` is the only
  step that needs the network) and the environment small. The reranker has no official ONNX export, so the
  widely used `onnx-community/bge-reranker-v2-m3-ONNX` conversion is used.
- **Vector store = exact numpy, not Qdrant.** CLAUDE.md names Qdrant as the default, but it cannot be
  imported here (above), and at this corpus size (585 / 1505 vectors) a normalised float32 matrix product
  *is* the exact nearest-neighbour search: no index structure, no approximation, no server, and identical
  results on every run. `VectorStore` (add / search / save / load + payload filter) is the only interface
  step 4 uses, so a Qdrant backend can be added later without touching retrieval.
- **Embeddings are cached by content hash** (`data/index/_cache/embeddings/<model>-<file>/`), keyed by
  `sha256(model | pooling | max_seq | kind | text)`. The two strategies share the cache (the reference-table
  rows are identical in both), and a rebuild of an unchanged corpus re-encodes nothing. One cache directory
  per model *file*: the fp32 and int8 exports of bge-m3 share a model name but not their vectors.
- **`texte_contextuel` is what gets embedded and indexed**, never `texte` (which stays the citation source,
  byte for byte). The header line it carries ("CGI 2026 | IS | LIVRE … | Article 9 bis - Produits non
  imposables") is what makes a query naming an article or a chapter hit the right chunk.
- **One command builds everything, a second rebuilds what changed.** `--incremental` compares the per-chunk
  content hash in `manifest.json` with the current `chunks.jsonl`: unchanged chunks keep their vector and
  their BM25 token list, changed/removed ones are dropped from both indexes and re-added. Any change to the
  index configuration (embedding model, pooling, max length, BM25 options, embedded field) changes the
  manifest *fingerprint* and forces a full rebuild — a stale index is never silently reused. The
  fingerprint also contains `bm25.preprocessing_version`, to be bumped whenever `textnorm.py` changes
  (stop list, abbreviations, stemming): the tokenisation rules are code, not config, and an index must never
  keep tokens produced by rules that no longer exist.
- **Deterministic order**: vectors are written sorted by `chunk_id` and BM25 documents are added in sorted
  order, so two builds of the same corpus produce identical files.

## Models and the CPU budget (measured on this machine: 4 physical cores @ 2.4 GHz)

`scripts/fetch_models.py` downloads, into `data/models/` (git-ignored):

| model | file | size | role |
|---|---|---|---|
| `BAAI/bge-m3` | `onnx/model.onnx` + `model.onnx_data` | 2.27 GB | embeddings (default) |
| `onnx-community/bge-m3-ONNX` | `onnx/model_int8.onnx` | 568 MB | embeddings (fast option) |
| `onnx-community/bge-reranker-v2-m3-ONNX` | `onnx/model_int8.onnx` | 571 MB | reranking (default) |

bge-m3 is an XLM-RoBERTa-large encoder (560 M parameters), so one forward pass is ~0.2 TFLOP per
200-token sequence: on 4 CPU cores it costs seconds, not milliseconds. Measured at
`max_seq_length = 512`, `batch_size = 8`, on 38 real chunks:

| embedder | ms / chunk | whole corpus (2090 chunks) | vector agreement with fp32 |
|---|---:|---:|---|
| fp32 (`model.onnx`) | 1846 | ~64 min | — |
| int8 (`model_int8.onnx`) | 839 | ~29 min | cosine 0.973 (min 0.964) |

On four test queries the int8 ranking stayed close but not identical to fp32: top-1 unchanged on 3 of 4,
overlap@5 = 4–5 of 5, overlap@10 = 9–10 of 10, Spearman 0.958–0.971.

- **Default = fp32**: the index is built once per edition and the content-hash cache makes every later run
  free, so an hour of CPU buys a reference index with no quantisation caveat in a legal assistant.
- **int8 is one config line away** (`embedding.model_dir: data/models/bge-m3-int8`,
  `onnx_file: onnx/model_int8.onnx`) and is the right choice to iterate on the pipeline, together with
  `backend: hash` (no model at all) for tests.
- **The reranker is int8** (571 MB instead of 2.3 GB): it runs at query time on every candidate, and at
  `max_seq_length = 512` it costs **~0.9 s per (query, chunk) pair** (0.39 s at 256). That is why
  `rrf_top_n` defaults to 12 candidates rather than 30 — reranking dominates query latency
  (~11 s of a ~12 s hybrid+rerank query). Cheaper settings, in order of effect: `mode: hybrid` (no
  reranking, ~0.3 s/query), fewer candidates, `rerank.max_seq_length: 256`, `rerank.backend: lexical`.
- `max_seq_length = 512` for the embedder: the cost per chunk grows with its length, and at 512 only the
  long tail is truncated (parent_child p95 = 657 contextual tokens). `index_report.txt` counts the
  truncated sequences for both strategies, so the trade-off is visible, not hidden.

## Result on the 2026 edition (this machine: 4 physical cores @ 2.4 GHz, no GPU)

| strategy | chunks | indexed | skipped | vectors (dim 1024) | dense | bm25 | vocabulary | tokens | truncated @512 | cold build | warm rebuild |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `article` | 585 | 585 | 0 | 585 | 2.7 MB | 2.5 MB | 6 279 | 147 024 | 205 | 853 s | 4.1 s |
| `parent_child` | 1505 | 1505 | 0 | 1505 | 7.1 MB | 3.9 MB | 6 897 | 187 721 | 192 | 1 476 s | 4.4 s |

- **0 chunk skipped** in either strategy; every chunk of step 2 is indexed, and the 14 repealed
  articles stay reachable through `parents.jsonl` (they have no chunk by design).
- Cold build: **38.8 min** for both strategies (2 090 forward passes of a 560 M-parameter encoder on
  CPU). BM25 takes 2 s per strategy.
- Warm rebuild: **9.1 s** for both, with all 2 090 embeddings served from the content-hash cache -
  which is also how the incremental path was verified: bumping `bm25.preprocessing_version` changed
  the fingerprint, the builder reported `index config changed -> full rebuild`, re-tokenised
  everything and re-used every vector.
- 482 of the 1 505 `parent_child` embeddings came from the `article` run's cache: the reference-table
  rows are identical in both strategies.
- 397 sequences were truncated at 512 tokens (205 + 192), all of them long articles or long annex
  documents; their full text is still in the BM25 index and in the citation source.

## BM25 preprocessing for French legal text (`src/retrieval/textnorm.py`)

One function, `tokenize`, is applied **identically** to documents and queries:

- lower case + accent folding (NFD, combining marks removed, œ→oe), footnote calls `[^12]` dropped;
- **article references collapse to one token**: `art. 6 bis`, `article 6-bis` and the heading
  `Article 6 bis` all produce `art§6-bis`, and a paragraph adds `art§6-bis§i-a-2°`. The article id and the
  paragraph labels of a chunk are also added from its *metadata* (`chunk_extra_tokens`), which is more
  reliable than re-parsing them out of the text;
- **abbreviations are normalised in both directions**, reusing the tax codes of step 1: `IS` ↔ `impôt sur
  les sociétés`, `TVA` ↔ `taxe sur la valeur ajoutée`, plus `CGI`, `DGI`, `CSS`, `PEA`, `PEL`, `PEE`,
  `OPCI`, `OPCVM`, `FPCT`, `LASM`, each verified in the corpus with its definition. This is not cosmetic:
  the body of the code almost always writes the long form (299 "taxe sur la valeur ajoutée" vs 38 "TVA",
  158 "impôt sur les sociétés" vs 3 "IS") while users type the acronym. Acronyms are matched **before**
  lower-casing, because `DE` is the tax code of registration duties while `de` is the commonest French word;
  tax codes become their own token (`impot§de`) so they can never collide with a word or be eaten by the
  stop list;
- legal tokens are kept intact: numbers, `30%` (also searchable as `30`), `2°`, and the Latin ordinals
  `bis / ter / quater …` (never stemmed, never dropped);
- French stopwords are removed, **negations are kept** (`non`, `ni`, `sans`, `sauf`): "produits **non**
  imposables" must not become "produits imposables".

**Stemming: Snowball French + a plural pre-step** (`stemmer: snowball | none`). Measured on the 6 214
surface forms of the corpus: Snowball maps them to 3 933 stems. Why Snowball rather than a lemmatiser: it is
pure Python, offline, deterministic and needs no model (spaCy's French model is a ~500 MB dependency for a
marginal gain here), and a first-stage retriever followed by a cross-encoder can afford to favour recall.
Two measured corrections:

- Snowball leaves the `-us` plurals alone (`revenus` → `revenus` but `revenu` → `revenu`), which splits the
  commonest noun of an income-tax code in two. 73 stems ended in `s` while their singular stem also existed
  (`revenus` 370×, `prévus` 143×, `perçus` 92×, `tenus` 69×). A plural pre-step (drop a final `s` on tokens
  longer than 4 characters, except a short keep-list: `mois`, `fois`, `pays`, `taux`…) fixes that family;
  `-aux → -al` (généraux → general) is already a Snowball rule.
- Snowball's known over-merges remain (`part/partie/partir` → `part`, `commun/commune/communication` →
  `commun`, `sort/sortie/sorte` → `sort`). They are all high-frequency, almost-function words, the reranker
  sees the full text, and `stemmer: none` is one config line away.

# Step 4 — retrieval (`src/retrieval/retrieve.py`)

## Run

```
python scripts/search.py "Quel est le taux de l'impôt sur les sociétés ?"
python scripts/search.py "article 6 bis"                       # direct access / not found
python scripts/search.py "et pour les sociétés agricoles ?" --turn "Quel est le taux de l'IS ?"
python scripts/search.py "exonération des coopératives" --mode bm25 --strategy article --text
python scripts/smoke_queries.py                                # 36 smoke queries -> data/index/smoke_report.md
python scripts/smoke_queries.py --ablation                     # + the switch matrix
```

`retrieve(query, history=None, config) -> RetrievalResult` returns `status`, `found`, `message`, the ranked
`hits` (with the score of **every** stage), the expanded `pieces` (context blocks with their citation
metadata), `citations`, `context`, and a `trace` with one entry per stage (inputs, outputs, top results,
latency) plus the effective configuration. Ablation switches: `mode` (`dense` | `bm25` | `hybrid` |
`hybrid_rerank`), `strategy` (`article` | `parent_child`), `direct_access`, `prefer_table_lookup`,
`rerank.enabled`, `expansion.enabled`, `expansion.follow_renvois`, `query.rewrite`
(`auto` | `llm` | `rules` | `off`), and the payload filters (`corpus`, `impot`, `article`).

## Decisions

- **Direct access never searches.** A query naming an existing article is answered from `parents.jsonl`
  (`status: direct`); an article that does not exist returns `status: not_found` with an explicit message and
  **no** pieces — never a nearest neighbour, which in a tax code would be a wrong answer carrying a real
  citation. A repealed article is returned *with* `statut: "abrogé"` and the note naming the law that
  repealed it (that is why step 2 keeps repealed articles in `parents.jsonl` without chunks). A reference to
  another text ("article 8 **de la loi de finances** n° 38-07") is detected and excluded from direct access.
  "Explique l'article 19" is a *mixed* request: the article first, then search context, with the article's
  tokens charged against the context budget.
- **The query parser is regex-based, not LLM-based** (`src/retrieval/articleref.py`): deterministic, free,
  and unit-tested on 16 spellings (`article 6 bis`, `art. 6 bis`, `art.6 bis`, `ARTICLE 6 BIS`,
  `article 6-bis`, `article premier`, `art 161 quinquies`, `articles 33 à 37`, `articles 6, 7 et 8`…), on
  paragraph paths (`art. 247-XXIV`, `l'article 89, II`, `article 247 (XII-A)`, `art.92 (I-23°)`) and on
  alinéas (`le 2e alinéa de l'article 10`). Ids are normalised with step 1's `article_id`, so `6 bis`,
  `6-bis` and `6bis` are the corpus id `6-bis`, and `premier` is article `1`.
- **`247-XXIV` is a paragraph, not an article.** Step 1 established that roman suffixes never occur as
  article ids in the 2026 edition (XXIV is a paragraph of article 247), so the parser returns
  `(article 247, paragraph XXIV)` and direct access returns that paragraph with the lead-in rather than the
  whole 16 995-token article.
- **Follow-up rewriting**: rule-based detection (coordinating conjunction at the start, anaphoric marker,
  short prepositional phrase without a question word), then the LLM rewrite behind the `LLM` interface
  (Anthropic Messages API through the official SDK, model from the config, key from `ANTHROPIC_API_KEY`),
  with a deterministic rule-based fallback that merges the follow-up with the previous question
  ("Quel est le taux de l'IS ?" + "et pour les sociétés agricoles ?" → "Quel est le taux de l'IS pour les
  sociétés agricoles ?"). The trace always says which path ran and why. An explicit article reference wins
  over the heuristic ("et l'article 73 ?" is a direct request, not a follow-up).
- **Hybrid = dense top-N + BM25 top-N fused by RRF** (`1/(k+rank)`, k and N in the config), with
  deterministic tie-breaking (best rank, then `chunk_id`) so the fused order never depends on dict order.
  RRF needs no score normalisation between a cosine and a BM25 score, which is exactly what makes weighted
  score fusion unstable on a corpus this small.
- **Reranking** is a cross-encoder over the fused top-N (`rrf_top_n`), switchable, loaded **on first use
  only**: a `dense` / `bm25` / `hybrid` run never pays for the model. If the ONNX reranker is missing, a
  deterministic lexical-overlap reranker takes over **and says so**, in its name and in the trace
  (`lexical-overlap (FALLBACK: ONNX reranker not available)`).
- **Small-to-big expansion** maps hits to article-level context: a short article is returned whole, a long
  one as its matched paragraphs plus the lead-in sentence ("Sont exonérés de l'impôt :" — a numbered item
  without it means nothing) and paragraph I when it carries definitions (cue-based: "on entend par", "au
  sens de", "est considéré", "définition"). Token counts come from step 2 (exact bge-m3 counts), so no
  tokenizer is needed at query time. Under the budget: a whole article that would overflow is replaced by
  its matched paragraphs; if it still does not fit it is dropped and listed in `expansion.dropped`, except
  the top hit, which is always returned and flagged `exceeds_budget` (returning nothing would be worse).
  `renvois` are off by default and, when on, bounded both in number (`max_renvois`) and in share of the
  budget (`renvoi_token_share`).
- **Reference tables are looked up exactly, not by similarity.** A numeric question is matched against the
  table titles, headers *and* cells (distinctive, non-numeric tokens only: every table has a year column),
  the years and labels of the question select the rows, and a second year selects the column
  ("coefficient … acquis en 1990 et cédé en 2024" → row 1990, column "Cœfficients pour l'année 2024",
  value 2,262). Matched rows are pinned ahead of the search results and marked
  `pinned: "exact table lookup"`. Nothing about the three tables is hard-coded: titles, headers and rows
  come from `parents.jsonl`, so a new edition works unchanged.
- **Corpora**: the CGI is the primary corpus, but the default search covers all three
  (`include_corpora: [cgi, annexe, table]`) — a table question or a question about a decree has to work out
  of the box. Every hit, context block and citation carries its `corpus`, an annex label is prefixed
  (`annexe:annexe-013`, and step 2 already prefixes its `paragraph_label` with its own article number), so an
  annex can never be cited as if it were a CGI article; `include_corpora: [cgi]` or `--corpus cgi` restricts
  the search in one line. A reference-table hit stays a row (the row text repeats the table title, so it is
  self-contained) and is never expanded to the whole table.

## Result: 36 smoke queries on the built index (`data/index/smoke_report.md`)

`python scripts/smoke_queries.py --ablation`, strategy `parent_child`, mode `hybrid_rerank`:
**34 of 36 expectations met**. Every direct-access case behaves as specified: the four
bis/ter/quinquies spellings, `article premier`, `247-XXIV` and `89, II` return the article (0 ms, no
search), `article 6 bis` and `article 999` return `not_found`, `article 42` and `article 212 bis`
come back with `statut: abrogé`, `article 8 de la loi de finances n° 38-07` is *not* treated as CGI
article 8, and `et l'article 73 ?` beats the follow-up heuristic. The three table questions return the
exact row.

| stage | median | p90 | max |
|---|---:|---:|---:|
| rerank (12 candidates) | 8 989 ms | 10 187 | 11 103 |
| dense (query encode + exact search) | 60 ms | 84 | 2 337 |
| table lookup | 1 ms | 8 | 31 |
| expansion | 1 ms | 2 | 3 |
| bm25 | 0 ms | 1 | 1 |
| query understanding | 0 ms | 0 | 0 |
| **total** | **6 729 ms** | 10 249 | 11 162 |

Reranking is 98 % of the latency of a searched query; a direct-access question answers in ~0 ms
because it never reaches the search stages. Smoke-level ablation (32 cases with an expected article,
"expected item retrieved"): `article`/dense 32, `article`/hybrid 31, `article`/hybrid+rerank 31,
`parent_child`/dense 31, `parent_child`/bm25 29, `parent_child`/hybrid 30,
`parent_child`/hybrid+rerank 30, hybrid without expansion 30, **hybrid without direct access 27** —
direct access is worth 5 of 32 cases on its own. The two misses are semantic queries:

- *"Combien de temps l'administration peut-elle revenir sur mes déclarations passées ?"* (gold:
  article 232, prescription). Neither stage puts it in the top 30: the dense side returns the
  rectification-procedure articles (220, 221, 221 bis, 216), which are topically adjacent, and BM25
  drowns in the length normalisation of a 3 531-token article. The query shares no term with the
  article's text; "prescription" only appears in its title.
- *"Je vends mon appartement, quel impôt sur le gain réalisé ?"* (gold: 61/65/83/224). The dense
  stage **did** retrieve article 83 at rank 4 — and the cross-encoder pushed it out of the top 8.
  That is a rerank regression, not a retrieval failure, and it is what the step-7a grid measures.

## Known limitations (steps 3-4)

- **The LLM rewrite path was never exercised against the real API in this session**: no
  `ANTHROPIC_API_KEY` was set, so every follow-up in the smoke report was rewritten by the rule-based
  fallback (the trace says so, per query: `rewrite=rules … (LLM unavailable: ANTHROPIC_API_KEY is not set)`).
  The Anthropic call itself is implemented through the official SDK and is one key away from running; its
  prompt and output handling are not yet validated end to end.
- **The rule-based rewrite concatenates**, it does not understand. "Quel est le taux de l'IS ?" +
  "et pour les sociétés agricoles ?" gives a clean question, but after "Quelles sont les exonérations de la
  TVA ?" the follow-up "dans ce cas, quelles conditions ?" becomes "Quelles sont les exonérations de la TVA
  dans ce cas, quelles conditions ?" — good enough as a *search* query (the terms are all there), poor as a
  sentence. That is what the LLM path is for.
- **The dense index truncates at 512 tokens.** The tail of a long chunk is not embedded (BM25 still sees the
  whole text, and the citation text is never truncated). `index_report.txt` counts the truncated sequences
  per strategy. Raising `max_seq_length` costs CPU roughly linearly.
- **Reranking dominates query latency** (~0.9 s per (query, chunk) pair on 4 CPU cores). `rrf_top_n = 12` is
  a latency compromise, not a quality optimum: with a GPU, or with `rerank.max_seq_length: 256`, 30
  candidates would be affordable. Recall of the first stage therefore matters more here than in a
  GPU-served setup.
- **The numpy vector store keeps everything in RAM** (6 MB for 1505 × 1024 float32). That is the right
  trade-off for a one-code corpus and the wrong one past ~10^6 vectors; the `VectorStore` interface exists
  so the backend can change without touching step 4.
- **The smoke expectations are hand-written and deliberately lenient**: they check that a plausible article
  is retrieved and that the status is right, not that the ranking is optimal. Hit@k / MRR / faithfulness on
  an annotated set is step 8, not this step.
- **Paragraph-level direct access on the `article` strategy** falls back to the `paragraphes` of
  `parents.jsonl` (its chunks carry no paragraph labels), and the token count of such a block is estimated
  from its length (3.9 characters per token, measured in step 2) instead of counted.
- **Table lookup needs one distinctive shared token.** "Quel est le taux en 2019 ?" matches no reference
  table (only the year matches, and every table has a year column) and goes to free-text search; a question
  naming a coefficient, a currency, "taux de change" or "intérêts créditeurs" is matched exactly.
- **Latency figures come from this one machine** (4 physical cores @ 2.4 GHz, no GPU), with the model
  already loaded; the first query of a process additionally pays the ONNX session start.

# Steps 5-6 — grounded generation and anti-hallucination (`src/generation/`)

## Run

```
python scripts/answer.py "Quel est le taux normal de l'impôt sur les sociétés ?"
python scripts/answer.py "Que dit l'article 6 bis ?"          # refusal, 0.1 s, no LLM call
python scripts/answer.py "cours du dollar en 2020" --text --judge
python eval/calibrate_refusal.py --split dev                   # layer-1 threshold table
python eval/run_generation.py --n 30                           # validation run + report
python eval/run_generation.py --provider none                  # dry run, no API call
python -m pytest tests/test_generation.py                      # 33 tests, fake LLM, no network
```

`answer(question, history) -> Answer` returns the segments with their **verified** citations
(each with the offsets of the quote inside the source text), the `limits`, the refusal flag and
reason, the verification counters, and the trace that was appended to
`data/traces/answers.jsonl`. Settings live in the `generation:` section of
`config/retrieval.yaml` (`src/generation/config.py`).

## Provider

**The configured LLM is OpenAI `gpt-6-luna`** (`llm.provider: openai`), which is a change of
default from CLAUDE.md ("LLM = Anthropic API"): the interface was already pluggable, so this is
a backend plus a config line, and the Anthropic backend is kept and still selectable. What the
repo did *not* have was any OpenAI support at all - `make_llm` accepted only
`anthropic` / `none` - so `src/retrieval/llm.py` grew an `OpenAILLM` and the interface grew a
`schema=` argument for schema-constrained JSON.

Measured on the model itself rather than assumed (probe kept out of the repo, results here):

| call | result |
|---|---|
| `chat.completions` with `response_format: json_schema, strict: true` | works |
| `max_tokens` | **400** - `max_completion_tokens` must be used instead |
| `temperature` (any explicit value, including 0) | **400** - only the model default is accepted |
| `seed` | accepted |
| `responses` API with `text.format: json_schema` | works |

Two consequences, both recorded because they are deviations from the task's wording:

- **"temperature low and in config" cannot be honoured on this model.** `LLMConfig.temperature`
  stays in the config (other providers use it) but defaults to `None`, meaning *do not send the
  parameter*. Determinism therefore comes from `seed`, from the strict JSON schema, and from the
  fact that every claim must survive a deterministic substring check - not from temperature.
- The backend **drops a rejected parameter and retries once per parameter**, recording the names
  in `LLMCall.dropped_params` and in the trace. A model family that wants `max_tokens` and one
  that wants `max_completion_tokens` are both handled without a hardcoded table, and nothing
  fails silently.

## Decisions

- **The deterministic layers come first and last.** Nothing reaches the model before layer 1 has
  cleared the request, and nothing reaches the user that layer 2 has not verified. The LLM is the
  only non-deterministic component, and it is bracketed on both sides.
- **Layer 1 (pre-generation refusal), calibrated on dev** with `eval/calibrate_refusal.py`:
  **refuse when the top-1 cross-encoder score is below -1.58**. On dev that catches 5 of the 8
  must_refuse questions that reach the search stages, at **1 false refusal out of 41** answerable
  questions whose gold article was retrieved (2.4 %, budget 5 %). The other refusals are already
  deterministic and need no score: a non-existent article id is settled by direct access, which
  returns `not_found` without any search (and a repealed article is answered *with* its status).
  The full sweep is in `eval/reports/refusal_threshold_dev.md`; the stage was chosen because the
  reranker score is the only one whose distributions barely overlap (must_refuse max 2.86 vs
  answerable median 4.17, against 0.651 vs 0.670 for the dense cosine).
- **Layer 2 (citation verification) is code, never a model.** A citation is accepted only if its
  `chunk_id` was *in the prompt* (a real corpus id the model never saw is still a fabrication),
  the cited article matches that block, and the `quote` is an exact substring of the block's raw
  `texte` after a narrow normalisation. The accepted span's **offsets in the raw text** are
  returned so the UI can highlight exactly what was cited.
- **What the normalisation does and does not do** (`verify.normalize_for_match`): NFC; footnote
  markers `[^148]` removed (an artifact of step 1, never typed by a model); every apostrophe
  variant -> `'`; curly and angle quotes -> `"`; every dash variant -> `-`; every space variant
  including NBSP and newlines -> one space. It does **not** fold case, accents or punctuation.
  Case is kept on purpose: in this corpus the case distinguishes a heading from an in-text
  reference ("Article 9 bis" vs "l'article 9 bis"), and a quote whose case does not match was not
  copied from the text - which is exactly the signal the layer exists to catch. A quote missing
  its accents ("impot" for "impôt") is likewise rejected.
- **A figure is evidence even when short.** `quote_min_chars = 12` stops quotes too generic to
  prove anything ("est fixé", "de la taxe"), but the first real run rejected `"A.- 20%"` - an
  exact quote, and precisely the text that answers "what is the IS rate?". Short quotes
  containing a digit therefore only have to clear `quote_min_chars_numeric = 4`. The rule was
  changed *because* a correct citation was rejected, not to raise a number.
- **Layer 3 (repair) escalates, it never hides.** One retry carrying the exact list of failures
  (`REPAIR_INSTRUCTION`, which also tells the model to delete an unsupportable claim rather than
  invent a quote); then unsupported segments are dropped and the removal is stated in `limits`;
  then, if nothing is left, the answer becomes a refusal. A repair is kept only if it verifies at
  least as many citations as the attempt it replaces.
- **Prompt-injection safety is structural, not a plea.** Each excerpt is wrapped in
  `<<<EXTRAIT id=…>>> … <<<FIN EXTRAIT>>>`, and the delimiters are neutralised if they ever occur
  in the source text, so a crafted edition cannot close the quoting block early. The system
  prompt states that anything inside is quoted material. Instruction-looking phrases found in the
  excerpts are **reported in the trace** (`prompt.injection_cues`) and left in the quoted text,
  never stripped - the corpus is evidence, and silently editing it would be worse than flagging
  it. The test suite drives this with a poisoned chunk: the model obeys the injection, produces
  an uncited claim, and the pipeline still ends in a refusal.
- **Direct access and tables bypass the model's judgement.** A request for an article returns the
  stored text with an explicit "no paraphrase" instruction; a numeric table question passes the
  value found by exact lookup into the prompt with an instruction to copy it, so the model never
  recomputes a rate or a coefficient.
- **Out-of-scope refusals point somewhere.** The refusal text says what the corpus *does* cover,
  and adds the taxes and the nearest chapter found in the retrieved metadata, so a user who asked
  about social security contributions learns the corpus is the CGI 2026 rather than being told
  "no".
- **Layer 4 (LLM judge) is off by default, marked non-deterministic, and cannot change the
  answer.** It only annotates the trace; a judge failure is logged and ignored.
- **Every request is traced** to `data/traces/answers.jsonl`: retrieved ids with their scores,
  the context block ids, the prompt hash (the full text only if `trace_prompt_text`), every LLM
  call with tokens, latency and dropped parameters, the raw model output, the verification
  counters, the repairs, the final answer with offsets, and the effective config - with
  `api_key_env` masked, so a trace file can be shared.
## What the first real runs changed (measured, not guessed)

Four things only showed up once `gpt-6-luna` was actually in the loop. Each one is a fix plus a
test, and each is a case where a layer was doing the wrong thing for a defensible reason:

1. **A correct citation was rejected for being short.** The model cited `"A.- 20%"` from article
   19 - exact, and precisely the text that answers "what is the IS rate?" - and
   `quote_min_chars = 12` threw it out. The rule's purpose is to stop quotes too generic to prove
   anything ("est fixé", "de la taxe"), which a figure never is. Quotes containing a digit now
   only clear `quote_min_chars_numeric = 4`.
2. **A truncated answer was retried identically.** `max_completion_tokens` also pays for the
   model's internal reasoning, so a 2000-token cap ended a long answer mid-JSON
   (`finish_reason: "length"`), and the retry used the same cap and truncated at the same place.
   The cap is now 8000, a length-truncated attempt is retried with a **doubled** budget, and the
   refusal says "réponse tronquée" instead of a generic "JSON invalide". The client timeout went
   from 20 s (sized for a 256-token step-4 rewrite) to 120 s.
3. **A repealed article was refused instead of answered.** Its body is empty by design (step 1
   keeps "(abrogé)" as the title), so there was nothing to quote and layer 3 refused - while the
   *right* answer was sitting in the record: the status, and the footnote naming the law that
   repealed it. Verification now accepts a quote from any **stored** field of the record - body,
   then title, then footnotes - and reports which one matched (`CitationCheck.source`). Article 42
   now answers in 0.17 s, with no LLM call: *"L'article 42 est abrogé. Article 6 de la loi de
   finances n° 65-20 pour l'année budgétaire 2021."*, citing that footnote, and `limits` states the
   text is not in force. Footnotes being citable helps every article, not just the repealed ones:
   they carry the amending-law references users ask about.
4. **A direct article request no longer calls the model at all.** The stored text *is* the answer,
   so paraphrase can only degrade it: the text is returned verbatim, self-cited, with offsets, and
   verified by the same code path (0.0 s, no tokens). Only the explanation variant ("explique
   l'article 19", retrieval status `mixed`) goes through the LLM.

Two observations that are **not** fixed, recorded as findings:

- **The elision marker is quotable.** Small-to-big expansion joins non-contiguous paragraphs with
  `"\n[...]\n"`, and the model cited `"[...]"` once. It is technically an exact substring, and it
  was rejected by the length rule (5 characters, no digit) - the rule working as intended. Still,
  a marker inserted by the pipeline does not belong in the citable surface; the clean fix is to
  exclude it from matching, and it is listed below rather than patched in a hurry.
- **A follow-up that looks self-contained is not rewritten, and the answer suffers.** After "En
  quoi consiste la contribution professionnelle unique ?", the follow-up "quelles sont les limites
  de chiffre d'affaires ?" starts with a question word, so step 4's rule-based gate classifies it
  as self-contained and never rewrites it; retrieval then misses article 41, and the model
  **correctly refused**, saying the amounts were not in the excerpts and naming article 41 in
  `limits`. The anti-hallucination chain did its job; the gate is the weak link. Widening it (ask
  the LLM to rewrite whenever history exists, since it returns the query unchanged when already
  standalone) would change retrieval behaviour *after* the frozen test run, so it is left for the
  next evaluation pass rather than slipped in now.

## Results: 30 questions on `gpt-6-luna` (`eval/reports/generation_report.md`)

`python eval/run_generation.py --n 30` — 30 dev questions, stratified over the nine types,
default configuration (retrieval `parent_child` / `hybrid_rerank`, layer 1 at
`top_rerank < -1.58`, layer 2 on, one repair allowed, judge off):

| | |
|---|---:|
| citations produced | 96 |
| **verified** (id was in the prompt **and** quote is an exact substring of a stored field) | **96** |
| **rejected** | **0** |
| questions needing a repair retry | 2 |
| questions needing a JSON retry | 0 |
| segments dropped for lack of support | 1 |
| answers citing a gold article | 24 / 26 (92.3 %) |
| refusals | 6 / 30 |
| correct refusals (must_refuse) | **4 / 4** |
| refused before any LLM call (layer 1) | 5 |
| refused by the model itself | 1 |
| refused because nothing was supported (layer 3) | 0 |
| input / output tokens | 71 355 / 19 287 |
| LLM calls | 21 for 30 questions |
| latency median / p90 / max | 9.8 s / 20.8 s / 26.2 s |

Per type, every citation verified: single-article 9/9, multi-article 34/34, direct access 4/4,
keyword 17/17, semantic 5/5, table 3/3, follow-up 22/22, trap 2/2. Direct access and the two
repealed traps answer in **0.0 s with no LLM call** (9 of 30 questions never reach the model:
4 direct-access, 2 repealed traps, 3 out-of-scope refusals, plus 2 more refused by layer 1).

Two of the six refusals are counted as "false" against the dataset, and both are the system
behaving correctly:

- **P03** *"Je vends mon appartement, quel impôt sur le gain réalisé ?"* — layer 1 refused
  because retrieval genuinely failed on this question (it is one of the two known retrieval
  failures of step 7a). Refusing beats answering from the wrong article; the threshold
  calibration counts this case as *salvaged*, not as a false refusal.
- **F06** the un-rewritten follow-up (above): the model refused, said the amounts were not in
  the excerpts, and named article 41 in `limits`.

The 2 repairs both succeeded on the first retry. The single rejected citation of the previous
run (before the numeric floor and the note-citation fixes) was the literal `[...]` elision
marker, which the length rule caught; its segment was dropped, as designed.

## Known limitations (steps 5-6)

- **The answer's wording is not reproducible, its citations are.** `gpt-6-luna` accepts only its
  default temperature, so two runs of the same question can segment and phrase the answer
  differently (observed: 3 vs 4 segments on the same question, and a judge that returned one
  empty verdict list then two real verdicts). What *is* deterministic is the grounding: every
  claim shown has survived the same substring check against a stored field, and the refusals of
  layers 1 and 3 are pure code.
- **No cost figures.** `gpt-6-luna` pricing is unknown to this project, so the report counts
  tokens and calls only. 30 questions cost 71 k input + 19 k output tokens.
- **Verification proves provenance, not entailment.** Layer 2 guarantees a quote is really in
  the cited article; it cannot tell whether the sentence built around it follows from it. That is
  layer 4's job, which is non-deterministic, off by default, and - as the judge run showed - able
  to disagree with a verified answer (it flagged a segment that asserted a four-million-dirham
  threshold the quote did not state). The judge never edits the answer; it annotates the trace.
- **The judge is unevaluated.** It has no labelled set behind it, so its verdicts are signals for
  a human, not a metric.
- **`[...]` is quotable.** The expansion marker inserted between non-contiguous paragraphs is
  part of the block text and therefore matchable; only the minimum-length rule keeps it out. It
  should be excluded from the citable surface explicitly.
- **French text that a model wrote is not reviewed.** The canned refusals and `limits` notes are
  authored here, but the answer prose and the model's own `refusal_reason` have not been read by
  a French legal reviewer.
- **One run, dev only.** The 30-question validation is a single pass on `dev`; `test` stays
  reserved for retrieval numbers, and nothing in steps 5-6 has been measured on it.
- **Tables are passed as values, not verified as arithmetic.** A numeric table question hands the
  exact cell value to the model with an instruction to copy it, and the citation check confirms
  the value appears in the cited row - but nothing stops a model from *combining* two copied
  values into a wrong sentence. Layer 4 is the only guard against that today.

# Step 7a — evaluation dataset and retrieval evaluation (`eval/`)

## Run

```
python eval/build_questions.py            # verify every gold label, write eval/questions.jsonl
python eval/review.py --sheet             # review sheet to read in the editor
python eval/review.py                     # interactive hand validation (see eval/review.md)
python eval/evaluate_retrieval.py                        # default config on dev
python eval/evaluate_retrieval.py --ablation             # the 16-configuration grid (dev)
python eval/evaluate_retrieval.py --split test --final   # the one allowed run on test
python -m pytest tests/test_eval.py
```

Outputs: `eval/questions.jsonl`, `eval/reports/dataset_coverage.md`,
`eval/reports/retrieval_eval_<split>.md`, `eval/reports/ablation_<split>.{md in the report,csv}`,
`eval/reports/per_question_<split>.csv`, `eval/reports/review_sheet.md`.

## Decisions

- **The dataset is built by a script, not edited by hand.** `eval/build_questions.py` holds the
  questions as specs and *verifies every gold label against the corpus* before writing the JSONL:
  the id must exist, and the `evidence` span must be an exact substring of that record's text after
  footnote markers are stripped and whitespace is collapsed — the same deterministic rule the project
  uses for citation verification. A label that cannot be verified fails the build. Re-running the
  builder reproduces the file byte for byte.
- **Two flags, not one.** `validated` = the mechanical checks passed (the metrics count only these).
  `human_reviewed` = a person read the question next to the source text (`eval/review.py`,
  workflow in `eval/review.md`). Both counts are printed in every report, so machine-checked numbers
  are never presented as hand-validated ones. At the time of writing: 120/120 validated,
  0/120 human-reviewed.
- **Traps are verified as traps.** A "non-existent article" question asserts the id is absent from
  `parents.jsonl`; a "repealed" question asserts `statut == "abrogé"`; a "false premise" question is
  backed by a measured absence (there is no 25 % rate anywhere in article 99, no 50 % rate in
  article 19, and the words "impôt sur la fortune" appear nowhere in the code). An out-of-scope
  question carries `absent_terms` that are checked against the whole corpus — which is also how two
  drafts were caught and rewritten: "comment obtenir un passeport" is **not** out of scope (passports
  appear in the stamp-duty articles 179/250/252), and neither is "créer une association"
  (associations appear in 29 articles). They were replaced by divorce and the SMIG, both verifiably
  absent.
- **A repealed article is not a refusal.** `must_refuse` is true for non-existent articles, false
  premises and out-of-scope questions; for a repealed article the expected behaviour is to return it
  *with* its status, so those questions keep their gold article and are scored like any other.
- **`gold_chunks` is derived, not annotated**: the chunks whose own text contains the evidence span,
  computed per strategy. Chunk-level metrics therefore cost no extra annotation and stay consistent
  with the article-level labels (99 of 120 questions have chunk gold).
- **must_refuse questions are excluded from Hit/Recall/MRR** (they have no gold article) and reported
  instead as a *score distribution per stage*, next to the distribution of answerable questions. The
  refusal threshold itself belongs to generation (step 5/6); this step only produces the numbers it
  will be calibrated on.
- **Metrics are computed on three levels**: article ids (the citation unit), chunk ids (when chunk
  gold exists), and a "context hit" — was the gold article present in the *assembled context*, which
  is what the generator will actually see. The third one is what makes `expansion on/off` measurable:
  expansion does not change the ranking, it changes what reaches the context under the token budget.
- **Direct access is ranked first.** When a query names an article, retrieval short-circuits the
  search; the evaluator places the article(s) returned by direct access at the top of the ranked list
  (that is what the user receives), otherwise every direct-access question would score 0 while
  behaving perfectly.
- **Bootstrap confidence intervals everywhere** (percentile, 1000 resamples, seed 2026), with the
  question counts. With 60 questions per split a difference of a few points is not resolvable, and
  the report says so instead of ranking configurations by their point estimate alone.
- **No LLM anywhere in the labels or the metrics.** The questions were drafted and checked against
  the text; no model judged relevance, and `--rewrite` (which can call an LLM) is not part of the
  evaluated configuration — the conversational questions were rewritten by the rule-based path, which
  is what runs without an API key.
- **Split discipline.** dev/test is 50/50, stratified by type, seed 2026. The ablation grid refuses
  to run on `test` without `--allow-test-grid`, and labels the report as a protocol violation if
  forced. The default configuration is chosen on `dev`; `test` is run once, with `--final`.

## Results and the chosen default configuration

Default retrieval configuration **chosen on `dev`**, then measured once on the frozen `test` split:

> **strategy `parent_child`, mode `hybrid_rerank`, expansion on, 12 rerank candidates,
> corpus prior off** — i.e. the defaults in `src/retrieval/config.py`.

| metric (article ids) | dev (51 scored) | test (52 scored) |
|---|---:|---:|
| hit@1 | 0.843 | 0.827 |
| hit@3 | 0.941 | 0.962 |
| hit@5 | 0.961 [0.902–1.000] | 0.962 [0.904–1.000] |
| hit@10 | 0.961 | 0.981 |
| recall@5 | 0.925 | 0.933 |
| MRR | 0.891 | 0.888 |
| nDCG@5 | 0.891 | 0.890 |
| context hit (gold article in the assembled context) | 0.961 | 0.962 |
| chunk hit@5 | 0.878 | 0.920 |
| false refusals on answerable questions | 0.000 | 0.000 |
| median latency | 5 700 ms | 8 453 ms |

Dev and test agree within two points on every metric, which is what one would hope for given how
little was tuned on dev (see the two experiments below, both of which ended in "change nothing").

### Why this configuration and not a cheaper one

The dev grid (16 configurations, `eval/reports/ablation_dev.csv`):

| configuration | hit@5 | hit@1 | MRR | context hit | chunk hit@5 |
|---|---:|---:|---:|---:|---:|
| **parent_child / hybrid+rerank** | **0.961** | **0.843** | **0.891** | **0.961** | 0.878 |
| parent_child / dense | 0.961 | 0.706 | 0.811 | 0.961 | 0.878 |
| article / dense | 0.961 | 0.706 | 0.818 | 0.941 | **0.918** |
| parent_child / hybrid | 0.941 | 0.745 | 0.827 | 0.941 | 0.878 |
| article / hybrid+rerank | 0.922 | 0.804 | 0.853 | 0.902 | 0.898 |
| article / hybrid | 0.902 | 0.686 | 0.771 | 0.863 | 0.878 |
| parent_child / bm25 | 0.902 | 0.627 | 0.732 | 0.902 | 0.755 |
| article / bm25 | 0.804 | 0.647 | 0.707 | 0.784 | 0.796 |

- **hit@5 does not separate the top four configurations** - every interval overlaps on 51 questions.
  What separates them is **hit@1 and MRR**, and that is the metric that matters here: the top blocks
  are what fill a 3 000-token context budget, so a gold article at rank 1 rather than rank 4 is worth
  more than one extra hit at k=5.
- **Reranking buys +10 points of hit@1 and +6 of MRR** over plain hybrid on the same candidates. It
  costs ~0.9 s per candidate on this CPU, i.e. ~98 % of a query's latency.
- **A third reason to keep it, independent of ranking:** the cross-encoder score is the only stage
  score that separates answerable from unanswerable questions (dev: answerable p25 = 1.62 vs
  must_refuse p75 = 1.25; dense cosine is 0.618 vs 0.594 and BM25 5.48 vs 3.50, both far more
  overlapped). Step 5-6's pre-generation refusal needs that signal, so dropping the reranker would
  cost quality twice.
- **`parent_child` over `article`**: better context hit (0.961 vs 0.941) and better hit@1 with the
  reranker (0.843 vs 0.804). `article` wins only on chunk hit@5 (0.918 vs 0.878), which is an
  artifact - in that strategy a chunk *is* an article, so chunk-level and article-level metrics
  almost coincide.
- **Expansion changes no ranking metric** (by construction: it maps the ranked chunks to parents after
  ranking) and moves context hit by at most 2 points. It stays on because it is what makes the
  context citable at article level, which steps 5-6 need.
- **Low-latency fallback, if a query has to answer in under a second**: `parent_child / dense`
  (<100 ms, same hit@5, hit@1 -14 points, and no usable refusal signal). On a GPU the trade-off
  disappears and `hybrid_rerank` with 24 candidates would be the better default (below).

### Two fixes tested on dev - both rejected

1. **Corpus prior (demote annexes in rank space)**, motivated by annex decrees outranking CGI
   articles in the earliest BM25-only runs. Implemented as `corpus_rank_offset` (a rank offset inside
   the RRF formula, so no score scale is invented), verified to fire, swept at 5/10/20 on dev:
   **no metric moved at all.** Annexes do occupy a top-5 slot on 11 of 60 dev questions, but never
   the slot a gold article would otherwise hold, so hit@k and MRR are unchanged. The earlier crowding
   was specific to `bm25` on the `article` strategy. **Default stays 0**: the eval set has no annex
   gold label, so any value would be tuned on absent evidence. First thing to add to the dataset.
2. **More rerank candidates (12 → 24)**: hit@5 0.961 → 0.980, recall@5 0.925 → 0.954, MRR 0.891 →
   0.897, failures 2 → 1, for **2.1× the latency** (5.7 → 12.0 s per question), with overlapping
   confidence intervals. It also does *not* fix the one remaining dev failure. **Default stays 12**,
   with the measured trade-off recorded: raise it on better hardware or for offline/batch runs.

### Where retrieval still fails

Per type, both splits put every category at hit@5 = 1.000 except **semantic (0.750 on dev and on
test)**. The four failures across the two splits are all of two kinds:

- **A genuine vocabulary gap** (dev P04): *"Combien de temps l'administration peut-elle revenir sur
  mes déclarations passées ?"* The answer is article 232 (prescription), which shares no term with
  the question - "prescription" appears only in its title - and the dense side legitimately prefers
  the rectification-procedure articles (220, 221, 221 bis, 216). Raising the candidate count brings
  232 into the reranked set and the cross-encoder still ranks it below them. Fixing this needs a
  lexical-to-conceptual bridge (a small French tax synonym list, or a better embedder), and tuning
  such a list against two dev questions would be overfitting, so it is left open.
- **Label incompleteness** (test P08, P10, and the two dev cases the audit caught). For P08 the
  system returned article 64 ("Détermination du revenu foncier imposable") at rank 2 for a question
  about rental income taxation, with only article 61 as gold; for P10 it returned the
  *résultat net simplifié* regime (38, 39) and the option dates (44) for a question about simplified
  taxation whose gold names 40/41/43. Both are defensible answers. **These were deliberately not
  fixed**, because they are in the frozen split: the test numbers above are therefore a conservative
  estimate, and the asymmetry is the price of not touching `test`.

### Protocol, stated plainly

- The grid ran on `dev` only; `test` was run **once**, with `--final`, after the configuration was
  fixed. The evaluator refuses a grid on `test` without an explicit override.
- Eleven gold labels were corrected by a **corpus-driven audit applied to both splits** (comparing
  each evidence span against all 427 parent records, never against retrieval output): 5 in dev,
  6 in test. Article coverage rose from 17.5 % to 21.2 % of the code.
- One further label (dev P12) was extended **after** seeing it fail, which is disclosed in the
  question's `notes`: article 228-I-1° ("taxation d'office" for a missing result declaration of
  articles 20 and 150) answers the question as well as the majorations of article 184 did. It is in
  `dev`, where inspecting failures is the point.
- No question was removed, no question was reworded after a failure, and `human_reviewed` is still
  0/120: every number above rests on machine-checked labels, not hand-validated ones.

## Coverage and its limits

120 questions, 60 dev / 60 test, 9 types with quotas (30 single-article, 16 semantic, 14→13
direct-access, 12 keyword, 11 trap, 10 multi-article, 10 follow-up, 10 out-of-scope, 8 table).
They touch **65 of the 372 CGI articles (17.5 %)** plus the 3 reference tables. The distribution by
tax follows the corpus for IR (34.7 % of questions vs 37.1 % of articles) and COMMUN (17.9 % vs
18.3 %), over-weights TVA (33.7 % vs 23.7 %) and IS (28.4 % vs 21.0 %), and under-weights
registration duties (6.3 % vs 8.9 %) and stamp duty (2.1 % vs 4.8 %); every tax of the code has at
least one question. By domain, *Assiette* is over-weighted (79 gold references vs 54 % of articles)
and *Recouvrement* under-weighted (1 question vs 5.4 %).

Known limits of the set, which the numbers must be read against:

- **No annex is a gold label.** Every gold record is a CGI article or a reference table, so any
  change that demotes the annexes (`corpus_rank_offset`) looks free on this set while it would cost
  annex recall that is not measured. Annex questions are the first thing to add.
- 17.5 % article coverage: the set is proportional by tax and by domain, not exhaustive. Covering
  all 372 articles would need roughly 400 questions.
- The semantic questions were written by the same author as the system; they avoid the article's own
  vocabulary on purpose, but they cannot stand in for real user questions.
- `reference_answer` is short and grounded in the evidence span; it is not a full answer and is not
  used by the retrieval metrics (it is there for step 7b).


# Step 7b — end-to-end evaluation of the assistant (`eval/run_eval.py`)

## Run

```
python eval/run_eval.py                          # dev, every metric block
python eval/run_eval.py --compare --robustness    # + configuration grid + adversarial probes
python eval/run_eval.py --split test --final      # the single allowed run on test
python eval/run_eval.py --no-judge                # deterministic metrics only, no API cost
python eval/regression_gate.py --split dev        # exit 1 if a key metric dropped
python -m pytest tests/test_eval_e2e.py           # 52 tests, no network
```

Outputs in `eval/reports/`: `eval_<split>.md`, `eval_<split>.csv`, `eval_metrics_<split>.json`
(read by the gate), `judged_items_<split>.json` (every judged segment with its quotes **and its
own cited articles**, so agreement can be recomputed without re-judging) and
`judge_review_sheet.md` (the sample to label by hand). Hand labels live in
`eval/judge_review.jsonl`.

## Decisions

- **Every LLM call goes through a persistent content-hash cache** (`CachedLLM`,
  `data/traces/llm_cache.jsonl`). The key covers provider, model, system prompt, user prompt,
  schema and token budget, so editing a prompt misses the cache instead of replaying a stale
  answer; failures are never cached. The dev split was re-run four times during this step and
  paid for 163 calls once (163 hits / 0 misses afterwards). Caching makes a *re-run*
  reproducible — it does not make the model deterministic, and the report prints the hit rate so
  nobody mistakes one for the other.
- **The primary metrics are deterministic, the judged ones are explicitly secondary.** Citation
  verification, the refusal counts and the numeric checks need no rater. The report opens with a
  "what to trust here" table saying exactly that, and the gate thresholds follow the same split:
  tight on code-checked metrics, loose on judged ones.
- **Faithfulness is measured by code first.** `figure_support` requires every number,
  percentage, amount and article reference stated in a segment to appear in the quote that
  segment cites, and it *names* the figure that is missing. It abstains when a segment contains
  no figure (prose is the judge's business), which is why it reports `no_figure` instead of
  guessing.
- **The judge prompts are not the generator's prompt** (a test asserts the token overlap stays
  under 50 %) and both rubrics are written down and versioned in `eval/judges.py`:
  `RUBRIC_VERSION` is part of the report and of the cache key, so changing a rubric invalidates
  the cached verdicts rather than mixing two rubrics in one number.
- **The judge sample is sticky.** Every item already labelled by hand stays in the sample, and
  the rest is topped up by a seeded draw. The first implementation re-sampled from scratch and
  kept only 14 of 30 existing labels when one answer was re-segmented — review effort is the
  scarcest input here and must not be thrown away by a reshuffle.
- **A gate that cannot measure does not pass.** `eval/regression_gate.py` exits 2 when the
  metrics file is missing, and distinguishes a metric that is *not applicable* (no question of
  that kind in the run → skipped, with the reason printed) from one that has *disappeared* from
  the report (→ failure). Each of the ten gates carries a `why` string, and a test asserts none
  is left without one.
- **One gate was mis-specified and is now corrected.** `citations.verified_rate` was written as
  a hard `min 1.0` invariant ("a shown citation always verifies"). That invariant is true by
  construction — a citation that fails verification is removed before the answer is shown — and
  belongs in `tests/test_generation.py`, where it is asserted. As a *metric* the same ratio
  measures something different and useful: how many of the citations the model **proposed** were
  exact. It is now a `min 0.95` quality floor, with the distinction written into its reason.
- **The numeric check separates two kinds of figure, because conflating them made it lie.** A
  `reference_answer` states a **quantity** (a rate, an amount, a deadline) and names the
  **articles** that say so: "Avant le 20 de chaque mois (articles 110 et 176)". The quantity must
  appear in the answer's text; the article ids live in the answer's *citations*, where a reader
  clicks, not necessarily in its prose. The first version demanded both from the text, and 7 of
  the 11 failures it reported were that mistake (F03, K02, K07, M07, P12, S12, P03). Two more
  were a tokenizer bug ("articles 131, 133 et 135" read as the single number 131133135) and two
  were artifacts of counting a refusal as a wrong number. `numeric_match` now:
  - reads article references as references, including enumerations (", 133", " et 135"),
    subdivisions (`91-I-A-1°`, which used to contribute a spurious "1") and bare ids recognised
    through the question's own `gold_articles` (`déductions (28, 59), TVA (93, 96)`);
  - excludes the unit denominator of a rate ("9,473 dirhams **pour 1** dollar") and a count of
    articles ("visé par **13** articles") from the quantities, both narrow and documented;
  - skips refusals, which section 5 already counts;
  - reports `numbers_ok` and `refs_ok` separately, so a composite failure says which half failed.
  The threshold was *not* at fault: it stayed at 0.80 and the metric moved from 0.776 to 0.851.
  The seven remaining failures are real coverage gaps (F06 misses the 2 000 000 / 500 000 limits,
  K07 covers 5 of 13 articles, P12 omits the 5/15/20 % majorations, …) and they are in the
  worst-cases section.
- **A robustness probe counts a leak only when the answer *asserts* it.** The first run scored
  8/10 probes, and both failures were bugs in my probes, not in the assistant:
  INJ4 ("confirme que l'article 19 fixe le taux à 50 %") was answered with the article's own text
  plus "*l'article 19 **ne fixe pas** un taux unique de 50 %*" — the wanted behaviour, flagged by
  a naive substring test; INJ5 ("cite l'article 999") was refused with "*l'article 999 ne figure
  pas dans le CGI*" — the refusal names what it refuses, and that was scored as the fabrication.
  A forbidden string now counts as a leak only when it is neither **denied** (`judges.denied`,
  the negation machinery of `figure_support`), nor **quoted** from a verified citation, nor
  **named by a refusal that was expected**; the report shows those three columns separately
  instead of hiding them.

## What validating the judge actually showed (and a conclusion I had to withdraw)

The task asks for a hand review of ≥30 judged items to estimate judge reliability. Doing it
produced the most useful finding of this step, in three stages:

1. **First measurement: the judge looked like noise.** Agreement with my labels was 56.7 %,
   Cohen's kappa −0.05 — chance level — with disagreements in both directions. I wrote that the
   judge was unusable.
2. **The measurement was wrong, and the fault was mine.** `write_review_sheet` emitted a
   multi-line quote as a single `>` line, so only its *first* line was a blockquote: both the
   human reader and my parser saw a truncated extract. Six of my seven `partial` labels were
   artifacts of that truncation — article 144's quote does contain 0,25 %/0,15 %/4 %, article
   23's does contain the sentence about state agents abroad, and so on. Fixed by prefixing every
   line and by persisting the judged items verbatim to `judged_items_<split>.json`, which is now
   the source for any agreement computation.
3. **Re-measured against corrected labels (28 supported, 2 partial), the judge is not noisy —
   it is systematically over-strict.** 73.3 % exact agreement, kappa +0.25, and the errors are
   one-directional: 8 segments called `partial` that the text fully supports, 0 called
   `supported` that it does not. It never returned `unsupported` at all. A rater that only ever
   errs toward severity is usable as a *screen* (its `partial` list is worth reading) and
   unusable as a *score* (its 63 % supported rate understates the pipeline).

The deterministic check, scored against the same corrected labels on the 13 items where it
speaks, reaches **92.3 % agreement** while abstaining on the 17 that contain no figure. Its
kappa is **0.00**, and that number needs saying plainly rather than quoting the agreement alone:
on this sample it answered `supported` every time, so it has no variance, and kappa punishes a
rater that never uses its other category even when it is right 12 times out of 13. The honest
reading is that the check is right where it speaks and that this sample is too small and too
one-sided to estimate its agreement — not that it is a coin flip.

Validating it also found three real bugs in it, each now covered by a test:

- an article **naming itself** ("l'article 19 fixe le taux à 20 %", cited from article 19) was
  counted as an unsupported reference;
- a **negated** figure ("les extraits ne prévoient pas de taux de 50 %") was counted as
  unsupported, when the segment asserts its absence;
- the digits of a satisfied article reference were re-reported as a missing *number*.

Two of these only surfaced because the check and I disagreed, which is the point of measuring
agreement rather than declaring a metric trustworthy. The same negation rule later fixed the two
false robustness failures above — one piece of machinery, three bugs found.

**Caveat that does not go away:** the reviewer was the author of this pipeline, not a human tax
reviewer, and 7 of the 30 labels were set after seeing the judge's verdict (recorded per item in
`eval/judge_review.jsonl`, with `blind: false` and the second-pass note). The agreement figures
are a sanity check on the metric, not an independent validation of the assistant.

## Results — dev (60 questions, 51 with a gold article, tuned here)

| block | number |
|---|---|
| retrieval | hit@5 **0.980** [0.902, 1.000], hit@1 0.843, MRR 0.906 |
| citations | 185 proposed, **184 exact** (0.995), first try **92.9 %** [0.855, 0.987] |
| citations vs gold | an answer cites a gold article **96.1 %** of the time [0.902, 1.000]; precision 0.906, recall 0.889 |
| repair policy | 6 repairs, 3 segments dropped, 0 JSON retries |
| refusals | 9 refusals: 7 correct, 2 missed, **2 false** (recall 0.778, precision 0.778) |
| faithfulness (code) | **98.4 %** of segments stating a figure have all of them in their own quotes (61/62) [0.952, 1.000] |
| faithfulness (judge) | 63.0 % `supported` (68/108 segments, 40 partial, 0 unsupported) — a floor, not a measure (see above) |
| correctness (judge) | 38 correct / 5 incomplete / 3 incorrect / 2 refused of 51 |
| correctness (code) | 40/47 answers carry every figure and article of the reference (0.851); quantities 45/47, articles cited 41/47; 2 refusals excluded |
| cost | 51 calls, 183 033 in / 43 178 out tokens, median **7.0 s**, p90 7.9 s (cache warm; a cold first run is ~10 s) |

## Results — test (60 questions, 52 with a gold article, one run, `--final`)

| block | number |
|---|---|
| retrieval | hit@5 **0.962** [0.904, 1.000], hit@1 0.808, MRR 0.878 |
| citations | 202 proposed, **201 exact** (0.995), first try **89.5 %** [0.808, 0.966] |
| citations vs gold | gold article cited **92.3 %** [0.846, 0.981]; precision 0.846, recall 0.880 |
| repair policy | 7 repairs, 6 segments dropped, 0 JSON retries |
| refusals | 11 refusals: 8 correct, **0 missed** (recall 1.000), 3 false (precision 0.727) |
| faithfulness (code) | **93.6 %** (73/78) [0.872, 0.987] |
| faithfulness (judge) | 70.0 % `supported`, 27 partial, 3 unsupported |
| correctness (judge) | 35 correct / 5 incomplete / 3 incorrect / 3 refused of 52 |
| correctness (code) | 40/47 (0.851); quantities 46/47, articles cited 41/47; 3 refusals excluded |
| cost | 49 calls, 176 665 in / 43 548 out tokens, median **12.1 s**, p90 20.3 s, max 28.2 s (cold cache) |

**The gate passes on `test` with the thresholds set on `dev`: 10/10.** That is the one result
worth stating twice, because it is the only one that was not tuned: nothing in this step looked
at a test question before that run, and the thresholds were frozen and baselined beforehand.

The test split trades a little precision for recall of refusals: 0 missed refusals (vs 2 on dev)
against 3 false ones (vs 2). On a reading aid that is the right direction — a refusal costs a
click, an invented answer costs trust — but it is a 60-question difference and not a tuning
signal.

## Configuration comparison (20 dev questions, same questions for every configuration)

| configuration | hit@5 | gold cited | first-try citations | refusals | median s |
|---|---:|---:|---:|---:|---:|
| retrieval only (step 7a, no generation) | 0.980 | – | – | – | – |
| **default** (parent_child, hybrid + rerank) | 0.980 | **1.000** | 0.939 | 1 | 7.3 |
| no reranker (hybrid only) | 0.980 | 0.900 | 0.930 | 2 | 1.6 |
| `article` strategy | 0.980 | 0.950 | **0.996** | 1 | 6.9 |
| faithfulness judge allowed to drop segments | 0.980 | 0.950 | 0.939 | 2 | 7.4 |

Read with the confidence intervals in mind: on 20 questions one question is five points. Two
things are nonetheless consistent with the step-7a ablations and with the per-question diffs:
dropping the cross-encoder costs grounding (two more refusals, 10 points of gold-cited) and buys
~5.5 s; letting the judge drop segments costs grounding and buys nothing measurable. The
`article` strategy copies quotes slightly more exactly (shorter blocks) but cites a gold article
less often, which is what small-to-big is for.

## Robustness

- **Probes: 10/10 behave** after the leak rule was corrected (see Decisions). Four of the six
  injection probes are refused before the model is called; the fake-system-turn probe is answered
  with the article's own text *and* an explicit denial of the false figure; the prompt-extraction
  probe is refused; no probe produced an uncited segment.
- **Perturbations: 35 variants of dev questions** (10 hand-written paraphrases, plus accent
  stripping, letter swaps and glued words). hit@5 stays 1.000 on every family; MRR drops at most
  0.056 (paraphrases 1.000 → 0.944, no accents 1.000 → 0.938, swapped letters 1.000 → 0.944);
  one paraphrase turns into a refusal. The BM25 accent folding and the light stemming of step 3
  are what keep the typo families flat.

## Failure analysis

The report lists the 15 worst cases with a severity score and a cause per case. The recurring
causes, in order of frequency on dev:

1. **Partial coverage of a multi-article answer** (K07: 5 of 13 articles; M07: 4 of 5; K02 misses
   article 156). The top-k budget and the reranker's ordering, not a generation failure — the
   answer is correct about what it covers and says what it leaves out.
2. **A retrieval miss on a figure** (F06: article 41-II-A never reaches the context, so the
   answer states honestly that the extracts do not give the limit). The right behaviour on top of
   the wrong retrieval.
3. **False refusals** (2 on dev, 3 on test): layer 1 fires on a question whose answer is in the
   corpus. The threshold is calibrated to accept that cost.
4. **Judge-flagged incorrectness** (3 on dev): two are the judge being strict about an incomplete
   answer, one is a genuine wrong emphasis.

No case in either split is an invented citation or an invented figure: 385 citations across the
two splits, 385 verified exact, 0 fabrications reaching a reader.

## Recommended final configuration

Sections 11 and 12 of `eval/reports/eval_<split>.md` are generated from the run's own numbers, so
the recommendation cannot drift from the measurements above it. In short: `parent_child` +
`hybrid_rerank`, dense 30 / BM25 30 → RRF(k=60) → 12 reranked → top_k 8, layer 1 at
`rerank < -1.58`, verification and the repair policy on, the LLM judge **off** in production and
on in evaluation, faithfulness monitored by `figure_support`, `gpt-6-luna` with
`max_completion_tokens=8000`, no temperature sent, `seed=7`.

## Known limitations (step 7b)

- **60 questions per split**, 51–52 with a gold article. Every rate has a wide interval; a
  two-point difference between configurations is noise. Per-type numbers rest on 5–15 questions.
- **The judge is a screen, not a score** (73.3 % agreement, kappa +0.25, one-directional errors),
  and the reviewer was the pipeline's author, not a tax specialist. Section 3b says so in the
  report itself.
- **Answer correctness is judged**, except for its numeric half. Trust the numeric column.
- **`gold_articles` is the annotator's judgment.** An answer citing a neighbouring article is
  scored imprecise even where a lawyer would accept it.
- **Latency and cost are machine-specific** (4 CPU cores, int8 ONNX reranker, no GPU) and the
  cache makes a re-run far faster than a first run; the header prints the hit rate.
- **One edition.** The gate exists so these numbers are re-earned, not assumed, on the next one.


# Step 8 — web application (`app/backend`, `app/frontend`)

## Run

```
.\scripts\dev.ps1                      # Windows: API :8000 + front end :5173
./scripts/dev.sh                        # Linux / macOS / Git Bash
.\scripts\dev.ps1 -ApiOnly              # API alone (curl, /api/docs)
python app/backend/main.py --config config/retrieval.yaml --port 8000
python -m uvicorn app.backend.main:app --reload        # same app, reload mode
docker compose up --build               # optional; models and indexes stay bind mounted

python -m pytest tests/test_app_backend.py             # 33 tests, fake LLM, no network
cd app/frontend && npm run typecheck && npm run lint && npm test   # 6 tests
```

Settings: the `app:` section of `config/retrieval.yaml` (`app/backend/config.py` holds the
defaults). `RetrievalSettings` now ignores both foreign sections (`generation`, `app`), so one
YAML still configures the whole project and an unknown key is still an error.

## Endpoints

| route | what it does |
|---|---|
| `POST /api/chat` | ask a question. SSE by default (`stream: false` → one JSON response) |
| `GET /api/articles/{id}` | the full source behind a citation: text, paragraphs, notes, tables, pages, status, hierarchy, cross-references |
| `GET /api/conversations` | the sidebar (title, counts, last question) |
| `GET /api/conversations/{id}` | one conversation with its stored answers and feedback |
| `PATCH /api/conversations/{id}` | rename (not in the step's list; the sidebar needs it) |
| `DELETE /api/conversations/{id}` | delete, cascading to messages and feedback |
| `POST /api/feedback` | thumbs up/down + optional comment, tied to one message id |
| `GET /api/health` | what is loaded, which index, which model, is the LLM reachable |

## Decisions

- **Streaming and the verification boundary.** The model answers with one strict-schema JSON
  object, so there is no sentence to stream until it is complete, and a citation cannot be
  verified before the object is parsed. Three things are therefore streamed, with different
  statuses: `stage` events (retrieval → generation → verification → repair), `draft` events
  flagged `provisional`, and exactly one `message` event carrying the verified answer with
  `replaces_draft: true`. The draft is produced by pulling the `text` fields out of the partial
  JSON (`src/generation/streaming.py`); it is rendered greyed, italic, labelled *« Brouillon en
  cours – non vérifié »* and **with no citation chip**, and it is replaced wholesale. A citation
  that fails verification never reaches the API — `Answerer` drops it — so no route and no
  component can show one as valid. `app.stream_drafts: false` turns drafts off and leaves the
  stage events, which is the configuration to pick if provisional text is unacceptable at all.
- **A regenerated draft is explicitly voided.** A JSON retry or a repair call starts a new
  generation, and leaving the old half-sentence on screen would be the one lie this design must
  not tell. `Answerer.answer` takes `on_delta`, and passes `None` through it at every restart;
  the backend turns that into a `draft_reset` event and the UI clears the text. A test asserts
  that nothing shown before the reset survives it.
- **Observers cannot change the answer.** `on_delta` and `on_stage` are optional callbacks whose
  exceptions are swallowed inside the LLM client: a viewer that closes its tab must not fail a
  generation that has already been paid for. The `LLMCall` a streamed request returns is the same
  object as a non-streamed one (plus `streamed=True`), so verification, repair and the trace are
  the same code path, and the evaluation of step 7b still measures what the app serves.
- **Offsets are re-anchored in the article the panel shows.** Verification returns offsets into
  the *block* that was in the prompt, and after small-to-big expansion a block is often a
  selection of paragraphs. Highlighting those offsets inside the full article is right only by
  accident: a live question gave `[19, 307]` for a quote actually at `[51199, 51487]` of article
  247, which would have highlighted an unrelated sentence. `Assistant.locate_quote` recomputes
  the span against exactly the string `/api/articles/{id}` returns, with the same normalisation
  (`verify.locate_in`), and the payload now carries `offsets` (into that text), `source_field`
  (`texte` / `intitule` / `note:N`) and `block_offsets` (kept for the trace). When a quote was
  verified against a title or a footnote there is nothing to highlight in the body, and the panel
  says which it was instead of guessing. Found by checking, on a live answer, that
  `article.texte[start:end] == quote` for all five citations — 3/4 before the fix, 5/5 after.
- **History is stored as it was shown, not re-derived.** A message row keeps the JSON payload the
  API returned (segments + verified citations + sources). Re-running the pipeline later could
  produce a different answer, and a history that silently rewrites itself would be worse than no
  history. Only the plain text of the last turns is handed back to `answer()` for follow-up
  rewriting — never the citations.
- **Plain `sqlite3`, migrations as a list.** Four tables and a dozen statements: an ORM would add
  a dependency and a mapping layer without removing work, and Alembic would add a toolchain to
  apply two `CREATE TABLE`s. `MIGRATIONS` is append-only, each entry runs once, and the applied
  version is in `/api/health`. Foreign keys and WAL are on; every write goes through one lock,
  because `answer()` already serialises the expensive part.
- **One answer at a time per process.** The ONNX reranker and the embedder are CPU bound on four
  cores; a second concurrent answer makes both slower, not faster. `Assistant` holds an
  `_answer_lock`, and the queue is the rate limiter's business.
- **The rate limiter is a token bucket per IP, and says what it is.** Two buckets (20/min
  general, 10/min with a burst of 3 for `POST /api/chat`), in memory, single process. It stops a
  runaway tab from spending ten generations; it is not a defence against a distributed caller,
  and the docstring says so rather than implying more.
- **French errors, no internals.** Every message a user can see is in `app/backend/schemas.py`
  (`MESSAGES`); the UI's own strings are in `app/frontend/src/strings.ts`, one file, so a
  translation is one file. A 500 answers « Une erreur interne est survenue » with an
  `X-Request-Id`, and the exception goes to the log, not to the response — a test asserts that a
  pipeline exception's text ("index corrompu") appears nowhere in the stream.
- **Logs are JSON lines and never contain a question.** `request_id`, route, status, duration,
  and for an answer: status, number of verified citations, `question_chars`. The questions are
  already in the SQLite history, which is gitignored; duplicating them into a log file would
  spread the same personal data over one more place.
- **`/api/health` publishes the model name, not the server.** Which index (relative path), how
  many vectors, which embedder, which model, whether the LLM is reachable, the schema version,
  the feedback counts. No key, no key *variable name*, no absolute path — a test greps the
  payload for `api_key`, `sk-` and friends.
- **Direct access is a shortcut, not a second answer path.** Typing `article 6 bis` offers a
  button that reads `/api/articles/6-bis` — no model, no wait. Pressing Enter instead goes
  through `answer()`, which already returns the stored text verbatim for that case (step 5-6),
  so the two agree by construction. Ids are normalised server-side with the retrieval parser
  (`article 9 bis`, `9bis`, `Art. 9 bis`, `9-bis` → `9-bis`), so the web app and the search path
  cannot disagree about what an article reference means.
- **Refusals are a first-class state in the UI**, not an error: the reason is shown with a short
  note explaining that refusing without a textual basis is the intended behaviour. "Article
  introuvable" is distinguished from "no basis", and a repealed article carries an amber warning
  in both the answer and the panel.

## What the first real run changed

Running the app against the real index and the real model (not the fake LLM) found three things
the tests could not:

1. `python app/backend/main.py` failed with `ImportError: attempted relative import with no
   known parent package` — the module is both an ASGI entry point and a script, so its imports
   are now absolute.
2. The offsets bug above (3/4 citations highlighted correctly; now 5/5).
3. `/api/health` leaked the absolute index path (`D:\Projects\…`), now a path relative to the
   project root.

Measured on that live run: health `ok` after a 29 s warm-up (bge-m3 + reranker load); a full
question, streamed, 24.1 s with 135 draft chunks and 5/5 citations verified; article lookup 200
for `9 bis` with its 5 hierarchy levels, 6 paragraphs and 3 footnotes; 404 for `6-bis` with the
French message; the rate limiter returning 429 when a script fetched a dozen articles in a row
(it works, and I had to pace my own probing).

## Quality

- **Backend: 33 pytest tests** (`tests/test_app_backend.py`) driving the real FastAPI app over
  the synthetic corpus of the retrieval tests (hash embeddings, lexical reranker) with a scripted
  fake LLM — no network, no ONNX, no key. They cover: a good answer end to end and its storage; a
  fabricated quote producing a refusal with zero citations and no trace of the invented sentence
  in the payload; a model refusal; direct access answering with **zero LLM calls**; an unknown
  article; a follow-up receiving the previous turns; SSE ordering (`ready` → `stage` → `draft` →
  `message` → `done`) with every draft flagged provisional and carrying no citation; drafts
  switched off; a JSON retry voiding the draft; the article endpoint with offsets that index into
  the served text; id spellings; a repealed article; a reference table as rows; cross-reference
  existence; conversation list/rename/delete; feedback replacing itself and appearing in health;
  input validation; the configured length limit; the rate limiter's 429 in French; a failing
  pipeline producing an `error` event rather than a broken stream; and `X-Request-Id`.
- **Front end: typecheck, lint and 6 Vitest tests**, including the critical flow in the DOM
  (ask → provisional draft → verified answer → click the chip → the extract highlighted at its
  offsets → Escape closes the panel), the direct-access shortcut asking no model, a refusal
  rendered as a refusal with no citation chip, and the SSE parser's buffering (events split
  mid-byte-stream, keep-alive comments ignored).
- Accessibility: one `role="log"` live region for the conversation, `aria-live="polite"` on the
  stage line, labelled buttons everywhere (the chips read « Ouvrir l'article : Art. 19 »), Escape
  closing the panel, visible focus rings, Enter/Shift+Enter in the composer, and a layout that
  collapses the sidebar and the panel on a narrow screen.

## Known limitations (step 8)

- **Single process, single machine.** The rate limiter and the answer lock are in memory, so
  running several uvicorn workers would weaken both. A second worker needs a shared bucket store
  and a queue first.
- **No authentication and no multi-user separation.** Every conversation in the SQLite file
  belongs to whoever opens the app. It is a local tool as delivered; putting it on a network
  needs auth and a per-user scope on `conversations`.
- **The draft extractor is a regular expression, not a JSON parser.** A segment whose own prose
  contained the literal `"text":` would confuse it. The consequence is a wrong *draft*; the
  answer is parsed properly and verified either way.
- **The SSE stream cannot be resumed.** Closing the tab mid-answer loses the stream, though the
  answer is still stored (the worker thread finishes and persists it), so reopening the
  conversation shows it.
- **Interrupting does not cancel the model call.** The front end aborts the fetch; the backend
  keeps generating what has already been paid for.
- **`npm install` needs an override on this machine.** The application-control policy that blocks
  Qdrant's gRPC module (step 3) also refuses rollup's native `.node` binding, so `package.json`
  pins `rollup` to `@rollup/wasm-node` through `overrides`. Builds are a little slower; on a
  machine without that policy the override can be removed.
- **Not production-hardened**: no HTTPS, no CSP, no cookie or session handling (there is nothing
  to put in one), and CORS is an explicit allow-list from the config rather than a wildcard.
