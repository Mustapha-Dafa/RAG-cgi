# Reviewing the evaluation questions (step 7a)

`eval/questions.jsonl` is the annotated set the retrieval (and later the generation)
evaluation runs on. **Drafts are not ground truth**: this file describes how every gold
label gets checked, by the machine first and by you second.

## Two different flags

| field | who sets it | what it means |
|---|---|---|
| `validated` | `eval/build_questions.py` | every *mechanical* check passed (list below). Only questions with `validated: true` are counted in the metrics. |
| `human_reviewed` | you, through `eval/review.py` | a human read the question next to the source text and accepted (or fixed) the gold label. |

The evaluation report prints both counts, so a number is never passed off as
hand-validated when it is not.

### What the machine checks (`validated`)

* every `gold_articles` id exists in `data/chunks/*/parents.jsonl`;
* the `evidence` span is an exact substring of the gold record's text, after footnote
  markers are stripped and whitespace is collapsed - the same rule the project uses for
  citation verification (so a label can never point at an article that does not contain
  the quoted fact);
* a *non-existent article* trap asserts the id is **absent** from the corpus;
* a *repealed article* question asserts `statut == "abrogé"`;
* an *out-of-scope* question asserts its `absent_terms` appear nowhere in the corpus;
* consistency: `must_refuse` questions have no gold article, in-scope questions have at
  least one, the declared tax matches the one step 1 attached to the article;
* `gold_chunks` is derived from the evidence span per chunking strategy, so chunk-level
  metrics need no separate annotation.

What the machine **cannot** check: that the question is well formed and unambiguous, that
the gold set is *complete* (another article may answer just as well), that
`reference_answer` reads correctly, and that an out-of-scope question without an
`absent_terms` anchor really has no answer in the code. That is the human pass.

## Workflow

```bash
# 1. (re)build and verify the drafts - fails loudly on any unverifiable label
python eval/build_questions.py

# 2. read everything in one file: question + gold article + evidence in context
python eval/review.py --sheet          # -> eval/reports/review_sheet.md

# 3. go through what is not reviewed yet, in the terminal
python eval/review.py                  # [Enter]=accept  g=gold  n=note  r=reject  s=skip  q=quit
python eval/review.py --type semantic   # one type at a time
python eval/review.py --ids S01 K02 --all --full-text   # re-open specific ones, with the full article

# 4. if you edited eval/questions.jsonl by hand, re-run the mechanical checks
python eval/review.py --recheck

# 5. where does the review stand?
python eval/review.py --stats
```

`review.py` writes `eval/questions.jsonl` atomically and re-checks a question after every
edit, so a hand edit cannot leave a question marked `validated: true` while its evidence
no longer belongs to its gold article.

## What to look for, per type

* **single_article / multi_article** - does the quoted span really answer the question?
  Is any *other* article an equally good answer (then add it to the gold set: recall is
  computed over the whole set)?
* **direct_access** - the gold is the article named in the question, nothing else.
* **keyword** - the term should be distinctive. If it appears in ten articles, either
  narrow the question or list every article that genuinely answers it.
* **semantic** - the question must not contain the words of the article (that would make
  it a keyword question in disguise).
* **table** - check the row and the column: the value in `reference_answer` must be the
  cell the question asks for.
* **follow_up** - read `history` first: the follow-up must be impossible to answer
  without it.
* **out_of_scope** - is it really outside the 2026 code? Watch for topics the code
  mentions in passing (passports and driving licences appear in the stamp-duty articles,
  for instance, so "how do I get a passport?" would *not* be a clean out-of-scope case).
* **trap** - non-existent article (check the id really is absent), repealed article (the
  expected behaviour is "it is repealed", not a refusal and not a neighbouring article),
  or false premise (the premise must be verifiably false, e.g. there is no 25 % VAT rate
  in article 99).

## Changing the set

* Add or change a question in the `SPECS` list of `eval/build_questions.py`, never
  directly in the JSONL, then re-run the builder: that keeps the file reproducible and
  re-verifies every label.
* `eval/review.py` is for the human flags and for fixing a gold set in place.
* The dev/test split is assigned by type with a fixed seed (`SPLIT_SEED = 2026`).
  **Adding questions reshuffles the split**, so freeze the set before producing final
  numbers on `test`, and re-run `dev` tuning afterwards if you change it.
* `test` is for the final numbers only - the ablation grid refuses to run on it without
  `--allow-test-grid`, and says so in the report when forced.
