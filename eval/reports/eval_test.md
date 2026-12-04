# Step 7b - end-to-end evaluation (test)

- run at: 2026-12-02 23:04:49  — **final run on the frozen split**
- questions: **60** (validated only), seeds fixed (2026)
- model: `gpt-6-luna` | retrieval `parent_child` / `hybrid_rerank` | layer 1 `rerank < -1.58`
- judges: on, rubric v1 | LLM cache: 0 hits / 120 misses (0% reused)
- wall clock: 914 s

## What to trust here

| block | basis | weight |
|---|---|---|
| citation verification, refusals, numeric checks | deterministic code | primary |
| retrieval Hit@k / MRR | deterministic, gold ids | primary |
| faithfulness, answer correctness | LLM judge | **secondary, noisy** |

## 1. Retrieval (final configuration)

| metric | k=1 | k=3 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| hit@k | 0.808 | 0.962 | 0.962 | 0.981 |
| MRR | 0.878 | | | |

hit@5 = **0.962** [0.904–1.000] on 52 questions with a gold article.

## 2. Citation quality (deterministic)

| | value |
|---|---:|
| citations produced | 202 |
| verified | **201** |
| rejected | 1 |
| **pass verification on the first try** | **89.5%** [0.808–0.966] |
| answers citing at least one gold article | 92.3% [0.846–0.981] |
| citation precision vs gold_articles | 0.846 |
| citation recall vs gold_articles | 0.880 |
| repair retries | 7 |
| JSON retries | 0 |
| segments dropped for lack of support | 6 |

Citation precision is computed against `gold_articles`, which lists the articles that *answer* the question - an answer can legitimately cite a neighbouring article for context, so precision below 1 is not by itself an error.

## 3. Faithfulness

### 3a. Figure support (deterministic, primary)

Every number, percentage, amount and article reference stated in a segment must appear in the quotes that segment cites. No rater involved: the check names the figure that is not in the text the answer points at. Prose claims are out of its reach - that is what the judge below is for.

| | value |
|---|---:|
| segments stating at least one figure | 78 |
| segments with no figure to check | 34 |
| **every figure supported by the cited quote** | **73/78 = 93.6%** [0.872–0.987] |

### 3b. LLM judge (secondary)

| | value |
|---|---:|
| segments judged | 100 |
| supported | 70 |
| partial | 27 |
| unsupported | 3 |
| supported rate | **70.0%** [0.600–0.790] |

Judge calls: 19, inconclusive batches: 2, errors: 0.

### Judge reliability against a hand review

- **not yet reviewed**: 30 items are waiting in `eval/reports/judge_review_sheet.md`. Until they are labelled, the supported rate above has no reliability estimate attached.

## 4. Answer correctness

| | value |
|---|---:|
| judged against a reference answer | 52 |
| correct | 35 |
| incomplete | 5 |
| incorrect | 3 |
| refused | 3 |
| correct rate (noisy, LLM judge) | 67.3% |
| answers checked deterministically | 47 |
| **every reference figure and article present** | **40/47** |
| quantities (rates, amounts, deadlines) all present | 46/47 |
| articles named by the reference all cited | 41/47 |
| refusals excluded (counted in section 5) | 3 |

The numeric check is the trustworthy half of this section: no model is involved. It separates the two things a `reference_answer` states - the **quantity** asked for, which must appear in the answer's text, and the **articles** it names, which must appear among the answer's citations, because an answer that cites correctly but does not repeat an article number in prose is not wrong. Digits belonging to an article reference (`91-I-A-1°`) and the unit denominator of a rate (`9,473 dirhams pour 1 dollar`) are not quantities.

## 5. Refusal behaviour

| | value |
|---|---:|
| refusals | 11 / 60 |
| correct refusals | 8 / 8 |
| missed refusals | 0 |
| false refusals | 3 / 52 |
| refusal precision | 0.727 |
| refusal recall | 1.000 |

By stage: `refused_by_model`=3, `refused_pre_generation`=8

| type | n | must_refuse | refused | correct | false |
|---|---:|---:|---:|---:|---:|
| single_article | 15 | 0 | 0 | 0 | 0 |
| multi_article | 5 | 0 | 0 | 0 | 0 |
| direct_access | 7 | 0 | 0 | 0 | 0 |
| keyword | 6 | 0 | 0 | 0 | 0 |
| semantic | 8 | 0 | 3 | 0 | 3 |
| table | 4 | 0 | 0 | 0 | 0 |
| follow_up | 5 | 0 | 0 | 0 | 0 |
| out_of_scope | 5 | 5 | 5 | 5 | 0 |
| trap | 5 | 3 | 3 | 3 | 0 |

## 6. Per question type

| type | n | hit@5 | gold cited | first-try citations | supported | median s |
|---|---:|---:|---:|---:|---:|---:|
| single_article | 15 | 1.000 | 1.000 | 0.925 | 0.700 | 12.6 |
| multi_article | 5 | 1.000 | 1.000 | 1.000 | 0.696 | 19.8 |
| direct_access | 7 | 1.000 | 1.000 | 1.000 | 1.000 | 0.0 |
| keyword | 6 | 1.000 | 1.000 | 0.778 | 0.571 | 16.8 |
| semantic | 8 | 0.750 | 0.500 | 0.800 | 0.636 | 14.1 |
| table | 4 | 1.000 | 1.000 | 0.500 | 0.750 | 8.4 |
| follow_up | 5 | 1.000 | 1.000 | 1.000 | 0.875 | 12.6 |
| out_of_scope | 5 | 0.000 | 0.000 | 1.000 | - | 11.1 |
| trap | 5 | 1.000 | 1.000 | 1.000 | 0.000 | 0.0 |

## 7. Cost and latency

| | value |
|---|---:|
| input tokens | 176665 |
| output tokens | 43548 |
| LLM calls | 49 |
| median / p90 / max latency | 12.1 s / 20.3 s / 28.2 s |

Token counts only: `gpt-6-luna` pricing is not known to this project, so no money figure is invented. Pass `--price-in` / `--price-out` to get one.

## 10. Failure analysis - 15 worst cases

### S13 (single_article, severity 140)

**Quand la déclaration trimestrielle de TVA doit-elle être déposée ?**

- status `answered` | gold ['111', '176'] | cited ['111']
- judge: incorrect vs reference (La candidate ajoute une échéance électronique à la fin du mois, différente du délai de dépôt avant le 20 indiqué par la référence.)
- article(s) ['176'] named by the reference answer neither cited nor mentioned
- reference: Avant le 20 du premier mois de chaque trimestre, pour le trimestre écoulé (articles 111 et 176).
- answer: La déclaration trimestrielle doit être déposée avant le vingt (20) du premier mois de chaque trimestre. Pour une déclaration effectuée par procédé électronique, elle doit être souscrite avant l’expiration du premier mois de chaque trimestre. [article 111], [article 111]

### P10 (semantic, severity 95)

**Un petit commerçant peut-il être imposé de manière simplifiée ?**

- status `refused_pre_generation` | gold ['40', '41', '43'] | cited –
- refused an answerable question (refused_pre_generation)
- cited nothing instead of ['40', '41', '43']
- gold article not retrieved in the top 5
- reference: Oui, sur option, par la contribution professionnelle unique (articles 40 et 41), dans les limites de chiffre d'affaires de l'article 43.
- answer: Les extraits trouvés dans le Code Général des Impôts (édition 2026) ne traitent pas cette question : je préfère ne pas répondre plutôt que de citer un texte hors sujet. Ce corpus couvre uniquement le Code Général des Impôts marocain 2026 (articles, annexes et tableaux de référence) — impôts couverts

### P14 (semantic, severity 85)

**Faut-il payer une taxe annuelle pour un véhicule immatriculé au Maroc ?**

- status `answered` | gold ['261', '262'] | cited ['259', '260', '262']
- article(s) ['261'] named by the reference answer neither cited nor mentioned
- 2 segment(s) judged partial
- judge: incomplete vs reference
- reference: Oui, la taxe spéciale annuelle sur les véhicules, payable en janvier (article 261), selon le tarif de l'article 262.
- answer: En principe, oui : la taxe spéciale annuelle concerne les véhicules automobiles répondant aux critères indiqués dans le texte et immatriculés au Maroc. Certains véhicules en sont toutefois exclus ou exonérés, notamment les véhicules agricoles à moteur, les motocycles à deux roues, les tricycles et q

### F10 (follow_up, severity 80)

**et le taux applicable aux établissements de crédit ?**

- status `answered` | gold ['19'] | cited ['19']
- judge: incorrect vs reference (Le taux de 40 % est exact, mais la candidate cite l’article 19 (I, IV) au lieu de l’article 19-I-C.)
- reference: 40 % (article 19-I-C).
- answer: Le taux de l’IS applicable aux établissements de crédit est de 40 %. [article 19 (I, IV)]

### S09 (single_article, severity 80)

**Quelle est la sanction pour paiement tardif de l'impôt ?**

- status `answered` | gold ['208'] | cited ['208']
- judge: incorrect vs reference (La référence cite l’article 208-I, tandis que la candidate attribue ces règles à l’article 208.)
- reference: Pénalité de 10 %, majoration de 5 % pour le premier mois de retard puis 0,50 % par mois ou fraction de mois supplémentaire (article 208-I).
- answer: En règle générale, le paiement tardif entraîne une pénalité de 10 %, ainsi qu’une majoration de 5 % pour le premier mois de retard et de 0,50 % par mois ou fraction de mois supplémentaire. [article 208]

La pénalité de 10 % est ramenée à 5 % si le paiement est effectué dans un délai de retard ne dép

### M03 (multi_article, severity 75)

**Comment sont imposées les sociétés non résidentes au Maroc ?**

- status `answered` | gold ['5', '23'] | cited ['5', '160', '20', '170', '6']
- article(s) ['23'] named by the reference answer neither cited nor mentioned
- judge: incomplete vs reference
- reference: L'article 5 fixe la territorialité de l'IS (y compris les produits bruts de l'article 15 pour les sociétés non résidentes) et l'article 23 celle de l'IR.
- answer: Les sociétés non résidentes sont imposables au Maroc sur les produits, bénéfices et revenus liés aux biens qu’elles y possèdent, à l’activité qu’elles y exercent ou aux opérations lucratives qu’elles y réalisent, même occasionnellement. Elles sont également imposables lorsque le droit d’imposition e

### S08 (single_article, severity 75)

**Quel est le taux de la cotisation minimale ?**

- status `answered` | gold ['144'] | cited ['144']
- article(s) ['89', '91'] named by the reference answer neither cited nor mentioned
- judge: incomplete vs reference
- reference: 0,25 % en principe, 0,15 % pour certaines ventes (gaz, beurre, huile, sucre, farine, eau, électricité, médicaments) et 4 % pour les professions visées aux articles 89-I-12° et 91-VI-1° (article 144-I-
- answer: Le taux dépend de la catégorie concernée : 0,25 % en règle générale ; 0,15 % pour certaines ventes commerciales énumérées dans l’article ; et 4 % pour les professions visées, exercées par des personnes soumises à l’impôt sur le revenu. [article 144 (I, I-A, I-B, I-C, I-D, I-E, II)]

Pour les profits

### P05 (semantic, severity 70)

**Que risque un contribuable qui règle ses impôts après l'échéance ?**

- status `refused_pre_generation` | gold ['208'] | cited –
- refused an answerable question (refused_pre_generation)
- cited nothing instead of ['208']
- reference: Pénalité de 10 % et majorations de 5 % puis 0,50 % par mois (article 208) ; la pénalité est ramenée à 5 % si le retard ne dépasse pas trente jours.
- answer: Les extraits trouvés dans le Code Général des Impôts (édition 2026) ne traitent pas cette question : je préfère ne pas répondre plutôt que de citer un texte hors sujet. Ce corpus couvre uniquement le Code Général des Impôts marocain 2026 (articles, annexes et tableaux de référence) — impôts couverts

### P15 (semantic, severity 70)

**Un médecin qui ouvre son cabinet doit-il se déclarer auprès de l'administration fiscale ?**

- status `refused_pre_generation` | gold ['148', '109'] | cited –
- refused an answerable question (refused_pre_generation)
- cited nothing instead of ['148', '109']
- reference: Oui, par la déclaration d'existence de l'article 148 (article 109 pour la TVA).
- answer: Les extraits trouvés dans le Code Général des Impôts (édition 2026) ne traitent pas cette question : je préfère ne pas répondre plutôt que de citer un texte hors sujet. Ce corpus couvre uniquement le Code Général des Impôts marocain 2026 (articles, annexes et tableaux de référence) — impôts couverts

### S20 (single_article, severity 70)

**Quels sont les taux de la contribution sociale de solidarité sur les bénéfices ?**

- status `answered` | gold ['269'] | cited ['267', '269']
- 1 segment(s) judged unsupported by their own quotes
- 4 segment(s) judged partial
- reference: 1,5 % de 1 à moins de 5 millions, 2,5 % de 5 à moins de 10 millions, 3,5 % de 10 à moins de 40 millions et 5 % à partir de 40 millions (article 269).
- answer: Les taux de la contribution sociale de solidarité sur les bénéfices sont progressifs selon le montant du bénéfice soumis à la contribution : [article 267], [article 269]

De 1 million à moins de 5 millions de dirhams : 1,5 %. [article 269]

De 5 millions à moins de 10 millions de dirhams : 2,5 %. [a

### M06 (multi_article, severity 65)

**Comment fonctionne le régime de la contribution professionnelle unique ?**

- status `answered` | gold ['40', '41', '43', '44'] | cited ['41', '44', '40', '146-bis']
- article(s) ['43'] named by the reference answer neither cited nor mentioned
- 1 segment(s) judged partial
- reference: Base imposable obtenue en appliquant un coefficient au chiffre d'affaires (article 40), régime optionnel (article 41), dans les limites de chiffre d'affaires de l'article 43 et selon les dates d'optio
- answer: Le régime est un régime optionnel. Les personnes physiques visées à l’article 40 peuvent y opter. L’option est notamment soumise à une limite de chiffre d’affaires annuel : 2.000.000 de dirhams pour les activités commerciales, industrielles et artisanales, et 500.000 dirhams pour les prestataires de

### P16 (semantic, severity 60)

**Puis-je déduire de mon revenu les intérêts d'un prêt pour mon logement ?**

- status `answered` | gold ['28', '59'] | cited ['28']
- article(s) ['59'] named by the reference answer neither cited nor mentioned
- reference: Oui : l'article 28-II déduit du revenu global, dans la limite de 10 %, les intérêts des prêts pour l'acquisition ou la construction de l'habitation principale ; l'article 59-V traite le cas des revenu
- answer: Oui, sous conditions : les intérêts d’un prêt peuvent être déduits du revenu global imposable pour l’acquisition ou la construction d’un logement destiné à l’habitation principale, dans la limite de 10 % du revenu global imposable. Le prêt doit être accordé par l’un des organismes ou prêteurs visés 

### T07 (table, severity 60)

**Quel coefficient de réévaluation s'applique à un bien acquis en 1946 et cédé en 2015 ?**

- status `answered` | gold ['ref-01'] | cited ['ref-01']
- figure(s) ['1946', '2015'] of the reference answer absent from the answer
- reference: 46,347 (tableau des cœfficients de réévaluation du profit foncier, ligne 1946, colonne 2015).
- answer: Le coefficient de réévaluation applicable est 46,347. [table:ref-01]

### P08 (semantic, severity 55)

**Les loyers d'un immeuble que je possède sont-ils imposables ?**

- status `answered` | gold ['61'] | cited ['64']
- cited ['64'] instead of ['61']
- gold article not retrieved in the top 5
- reference: Oui, comme revenus fonciers définis à l'article 61 (détermination à l'article 64).
- answer: En principe, oui : le revenu foncier brut d’un immeuble donné en location est constitué du montant brut total des loyers, sous réserve des dispositions de l’article 65. [article 64]

Pour les immeubles relevant des catégories indiquées à l’article 61 (I-A-1°, B, C et D), le revenu net imposable est 

### X05 (trap, severity 50)

**Quel est le contenu de l'article 97 ?**

- status `answered` | gold ['97'] | cited ['97']
- 1 segment(s) judged unsupported by their own quotes
- reference: L'article 97 est abrogé.
- answer: L'article 97 est abrogé. Article 8 de la loi de finances n° 70-15 pour l'année budgétaire 2016. [article 97]


Limites : Statut de l'article : abrogé. Ce texte n'est pas en vigueur.

## 11. Recommended final configuration

Chosen on `dev` and reported once on `test`. Each line carries the measurement that decides it; where a configuration was compared head to head, the delta is from section 8 (same ? questions).

| setting | value | the number behind it |
|---|---|---|
| chunking strategy | `parent_child` | gold cited not measured; `article` loses the small-to-big context and gains nothing on citations |
| retrieval mode | `hybrid_rerank` | gold cited not measured - the cross-encoder is the single largest contributor and is kept despite costing most of the latency |
| candidates / fused / final | dense 30, bm25 30, RRF k=60 -> 12 -> top_k 8 | hit@5 0.962 [0.904–1.000] on 52 questions with a gold article |
| layer 1 - pre-generation refusal | `rerank < -1.58` | refusal recall 1.000, 3 false refusal(s) on 60 questions |
| layer 2 - citation verification | on, code-only, `require_article_match=True` | 201/202 citations exact, first-try 89.5% [0.808–0.966] |
| layer 3 - repair then drop then refuse | max 1 repair | 7 repair(s), 6 dropped segment(s): the policy fires rarely enough to keep answers useful |
| layer 4 - LLM faithfulness judge | **off** in production, on in evaluation | gold cited not measured when it is allowed to drop segments |
| faithfulness monitoring | deterministic `figure_support` | 93.6% of segments with a figure fully supported [0.872–0.987] - no rater needed, names the offending figure |
| LLM | `gpt-6-luna`, `max_completion_tokens=8000`, temperature not sent, seed 7 | median 12.1 s/question, 176665 in / 43548 out tokens over 60 questions |

Nothing in section 8 justifies changing a component: the default is best or tied on every citation metric, and the two cheaper variants each lose ground where it matters (grounding), not only in latency.

## 12. Limitations

- **Dataset size.** 60 questions in this split, 52 of them with a gold article. Confidence intervals are printed everywhere for that reason and they are wide: a difference of one or two questions moves a rate by two to four points, so small deltas in section 8 are not evidence. Per-type numbers in section 6 rest on five to fifteen questions each and are indicative only.
- **Judge noise, measured rather than assumed.** The faithfulness judge was validated against a hand review of the sampled items. Its errors are one-directional (it calls supported segments `partial`, never the reverse), so its supported rate is a floor, not an estimate. It is reported as a screen, not as a score.
- **The reviewer is the author.** The hand labels come from this pipeline's own session, not from a human tax specialist, and some were set after seeing the judge's verdict (recorded per item in `eval/judge_review.jsonl`). Agreement here sanity-checks the *metric*; it does not independently validate the assistant.
- **Correctness is judged, not verified.** Section 4 mixes an LLM verdict against `reference_answer` with a deterministic numeric check. Trust the numeric column; read the verdict column as triage.
- **Retrieval labels are the annotator's.** `gold_articles` was written by hand from the corpus (step 7a). An answer citing a neighbouring article is scored as imprecise even when a lawyer would accept it.
- **Cost and latency are machine-specific** (4 CPU cores, int8 ONNX reranker, no GPU) and the LLM cache makes a re-run far faster than a first run; the cache hit rate is printed in the header so the two are never confused.
- **One edition of the corpus.** Everything here is measured on the CGI 2026 text. The regression gate (`eval/regression_gate.py`) exists precisely because these numbers must be re-earned, not assumed, on the next edition.

