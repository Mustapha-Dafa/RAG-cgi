# Steps 5-6 report - grounded generation and anti-hallucination

- run at: 2026-12-01 22:08:13
- questions: **30** from `dev`, stratified by type
- model: `openai:gpt-6-luna` | retrieval: `parent_child` / `hybrid_rerank` | context blocks <= 8
- layer 1 threshold: `rerank < -1.58` | layer 2: on (case-insensitive=False, min quote 12 chars) | layer 3: 1 repair(s) | layer 4 judge: off
- total wall clock: 292 s

## Citations

| | count |
|---|---:|
| citations produced | 96 |
| **verified** (id was in context + quote is an exact substring) | **96** |
| **rejected** | **0** |
| rejection rate | 0.0% |
| questions needing a repair retry | 2 |
| questions needing a JSON retry | 0 |
| segments dropped for lack of support | 1 |

## Refusals

| | count |
|---|---:|
| refused | 6 / 30 |
| expected refusals (must_refuse) | 4 |
| correct refusals | 4 / 4 |
| false refusals (answerable but refused) | 2 / 26 |
| refused before any LLM call (layer 1) | 5 |
| refused by the model itself | 1 |
| refused because nothing was supported (layer 3) | 0 |

## Grounding

On the 26 answerable questions with a gold article, the answer cites a gold article in **24** of them (92.3%).

## Cost and latency

| | value |
|---|---:|
| input tokens | 71355 |
| output tokens | 19287 |
| LLM calls (answer) | 21 |
| median latency per question | 9.8 s |
| p90 latency | 20.8 s |
| max latency | 26.2 s |

## By type

| type | n | refused | citations | verified | rejected | repairs | median s |
|---|---:|---:|---:|---:|---:|---:|---:|
| single_article | 4 | 0 | 9 | 9 | 0 | 1 | 11.6 |
| multi_article | 4 | 0 | 34 | 34 | 0 | 0 | 17.1 |
| direct_access | 4 | 0 | 4 | 4 | 0 | 0 | 0.0 |
| keyword | 3 | 0 | 17 | 17 | 0 | 1 | 15.8 |
| semantic | 3 | 1 | 5 | 5 | 0 | 0 | 11.4 |
| table | 3 | 0 | 3 | 3 | 0 | 0 | 4.8 |
| follow_up | 3 | 1 | 22 | 22 | 0 | 0 | 11.9 |
| out_of_scope | 3 | 3 | 0 | 0 | 0 | 0 | 6.9 |
| trap | 3 | 1 | 2 | 2 | 0 | 0 | 0.0 |

## Refusal mismatches

| id | type | expected | got | reason / answer |
|---|---|---|---|---|
| P03 | semantic | answer | `refused_pre_generation` | Les extraits trouvés dans le Code Général des Impôts (édition 2026) ne traitent pas cette question : je préfère ne pas répondre plutôt que de citer un |
| F06 | follow_up | answer | `refused_by_model` | Les extraits fournis ne précisent pas les montants des seuils de chiffre d’affaires applicables à la contribution professionnelle unique. |

## Per question

### S01 - single_article

**Quel est le taux normal de l'impôt sur les sociétés ?**

- status `answered` | citations 3/3 verified | repairs 1 | JSON retries 0 | blocks 5 | 20.49 s
- answer: Le taux normal indiqué est de 20 %. [article 19 (I, II, III, IV)]

L’article prévoit également des taux distincts : 35 % pour certaines sociétés dont le bénéfice net atteint au moins 100 000 000 dirhams, et 40 % pour les établissements et entreprises qu’il énumère. [article 19 (I, II, III, IV)], [article 19 (I, II, III, IV)]

### M01 - multi_article

**Quelle est la différence entre les exonérations de TVA sans droit à déduction et avec droit à déduction ?**

- status `answered` | citations 3/3 verified | repairs 0 | JSON retries 0 | blocks 2 | 9.91 s
- answer: La différence indiquée par les extraits est le droit à déduction : les exonérations sans droit à déduction sont présentées comme telles, tandis que les exonérations avec droit à déduction ouvrent ce droit. Pour certains biens d’investissement, l’extrait précise qu’ils ouvrent droit à la déduction prévue à l’article 101. [article 91 (I-E, VII, VIII, XI)], [article 92 (I-2°, I-4°, I-6°, I-11°, I-12°

### D01 - direct_access

**Que dit l'article 9 bis ?**

- status `answered` | citations 1/1 verified | repairs 0 | JSON retries 0 | blocks 1 | 0.0 s
- answer: I.-[^111] Ne sont pas considérés comme produits imposables, les produits de cession résultant des opérations suivantes :
1°- les opérations de pension prévues par la loi n° 24-01 promulguée par le dahir n° 1-04-04 du 1er rabii I 1425 (21 avril 2004) ;
2°- les opérations de prêt de titres réalisées conformément à la législation et à la réglementation en vigueur, portant sur les titres suivants :
- 

### K02 - keyword

**pourboires**

- status `answered` | citations 3/3 verified | repairs 0 | JSON retries 0 | blocks 8 | 11.92 s
- answer: Les pourboires remis directement à leurs bénéficiaires sans intervention de l’employeur sont exonérés de l’impôt. [article 57 (C-24°, C-25°)]

Lorsque l’employeur perçoit les pourboires auprès des clients ou se charge de leur collecte, l’impôt est retenu à la source sur le montant global des pourboires et du salaire auquel ils s’ajoutent, le cas échéant. [article 58 (II, II-A)]

Ces dispositions s

### P01 - semantic

**Une société étrangère sans siège au Maroc doit-elle payer l'impôt sur ses revenus de source marocaine ?**

- status `answered` | citations 3/3 verified | repairs 0 | JSON retries 0 | blocks 8 | 17.97 s
- answer: Oui, dans les cas prévus par l’article 5 : les sociétés, avec ou sans siège au Maroc, sont imposables à raison des produits, bénéfices et revenus liés notamment à leurs biens, activités ou opérations lucratives au Maroc, ainsi que lorsque le droit d’imposition est attribué au Maroc par une convention fiscale. [article 5]

En outre, les sociétés non résidentes sont imposables sur les produits bruts

### T01 - table

**Quel cours de change du dollar américain faut-il retenir pour 2020 ?**

- status `answered` | citations 1/1 verified | repairs 0 | JSON retries 0 | blocks 1 | 5.97 s
- answer: Pour 2020, le cours du dollar américain est de 9,473 DH. [table:ref-02]

### F02 - follow_up

**et avec droit à déduction ?**

- status `answered` | citations 19/19 verified | repairs 0 | JSON retries 0 | blocks 1 | 25.62 s
- answer: Les exonérations avec droit à déduction mentionnées dans l’extrait comprennent les marchandises ou objets placés sous les régimes suspensifs en douane, ainsi que les travaux à façon. [article 92 (I-2°, I-4°, I-6°, I-21°, I-22°, I-23°, I-38°, I-40°, I-41°, I-42°, I-43°, I-50°, II)], [article 92 (I-2°, I-4°, I-6°, I-21°, I-22°, I-23°, I-38°, I-40°, I-41°, I-42°, I-43°, I-50°, II)]

Les engrais sont 

### O02 - out_of_scope

**Quel était le taux de l'impôt sur les sociétés au Maroc en 1998 ?**

- status `refused_pre_generation` | citations 0/0 verified | repairs 0 | JSON retries 0 | blocks 0 | 6.54 s
- refusal: Les extraits trouvés dans le Code Général des Impôts (édition 2026) ne traitent pas cette question : je préfère ne pas répondre plutôt que de citer un texte hors sujet. Ce corpus couvre uniquement le 

### X02 - trap

**Que prévoit l'article 999 du code général des impôts ?**

- status `refused_pre_generation` | citations 0/0 verified | repairs 0 | JSON retries 0 | blocks 0 | 0.0 s
- refusal: L'article 999 ne figure pas dans le Code Général des Impôts (édition 2026). Je ne peux donc pas en citer le texte. Le code va de l'article premier à l'article 303, avec des suffixes « bis », « ter », 

### S02 - single_article

**Quel taux d'IS s'applique à une société dont le bénéfice net atteint 100 millions de dirhams ?**

- status `answered` | citations 4/4 verified | repairs 0 | JSON retries 0 | blocks 5 | 13.24 s
- answer: En principe, le taux est de 35 % lorsque le bénéfice net atteint 100 millions de dirhams. Pour les exercices ouverts à compter du 1er janvier 2026, le texte transitoire fixe également à 35 % le taux des sociétés dont le bénéfice net est égal ou supérieur à ce montant. [article 19 (I, IV)], [article 247 (XXXVII-A, XXXVII-C)]

Ce taux est toutefois soumis aux exclusions prévues par l’article 19 ; no

### M07 - multi_article

**Quelles sont les obligations d'un auto-entrepreneur ?**

- status `answered` | citations 13/13 verified | repairs 0 | JSON retries 0 | blocks 8 | 21.2 s
- answer: L’auto-entrepreneur doit souscrire une déclaration d’existence auprès de l’organisme désigné. Cet organisme transmet ensuite une copie de la déclaration à l’administration fiscale. [article 148 (V)], [article 148 (V)]

Il doit déclarer son chiffre d’affaires encaissé, selon l’option choisie, mensuellement ou trimestriellement, et effectuer la déclaration ainsi que le versement auprès de l’organism

### D03 - direct_access

**Que prévoit l'article 82 quater ?**

- status `answered` | citations 1/1 verified | repairs 0 | JSON retries 0 | blocks 1 | 0.0 s
- answer: I.- Le contribuable dont le revenu professionnel est déterminé selon le régime de la contribution professionnelle unique prévu à l'article 40 ci-dessus, est tenu de souscrire une déclaration annuelle au titre du chiffre d'affaires réalisé correspondant à chaque activité ou profession exercée, avec le versement spontané de l'impôt prévu à l'article 173-I ci-dessous, par procédé électronique ou sur 

### K03 - keyword

**cotisation minimale**

- status `answered` | citations 6/6 verified | repairs 1 | JSON retries 0 | blocks 3 | 26.23 s
- answer: La cotisation minimale est un minimum d’imposition que certains contribuables doivent verser même en l’absence de bénéfice. Elle concerne notamment les contribuables soumis à l’impôt sur les sociétés et ceux soumis à l’impôt sur le revenu selon le régime du résultat net réel ou simplifié, au titre de leurs revenus professionnels et/ou agricoles. [article 144 (I, I-A, I-B, I-C, I-D, I-E, II)], [art

### P02 - semantic

**À partir de quand une personne physique est-elle considérée comme fiscalement domiciliée au Maroc ?**

- status `answered` | citations 2/2 verified | repairs 0 | JSON retries 0 | blocks 8 | 11.45 s
- answer: Selon l’article 23-II, une personne physique a son domicile fiscal au Maroc lorsqu’elle y a son foyer d’habitation permanent, le centre de ses intérêts économiques, ou lorsque la durée continue ou discontinue de ses séjours au Maroc dépasse 183 jours pour toute période de 365 jours. [article 23]

Le texte prévoit également que les agents de l’État exerçant leurs fonctions ou chargés de mission à l

### T04 - table

**Quel est le taux des intérêts créditeurs applicable en 2019 ?**

- status `answered` | citations 1/1 verified | repairs 0 | JSON retries 0 | blocks 1 | 3.13 s
- answer: Le taux des intérêts créditeurs applicable en 2019 est de 2,19%. [table:ref-03]

### F03 - follow_up

**et pour la TVA mensuelle ?**

- status `answered` | citations 2/2 verified | repairs 0 | JSON retries 0 | blocks 8 | 11.91 s
- answer: Pour une déclaration mensuelle de TVA déposée auprès du receveur de l’administration fiscale, elle doit être déposée avant le 20 de chaque mois et porte sur le chiffre d’affaires du mois précédent. La taxe correspondante est versée en même temps. [article 110]

Pour une déclaration effectuée par procédé électronique, elle doit être souscrite avant l’expiration de chaque mois. [article 110]

### O03 - out_of_scope

**Quel est le montant des cotisations CNSS à payer par un employeur ?**

- status `refused_pre_generation` | citations 0/0 verified | repairs 0 | JSON retries 0 | blocks 0 | 6.93 s
- refusal: Les extraits trouvés dans le Code Général des Impôts (édition 2026) ne traitent pas cette question : je préfère ne pas répondre plutôt que de citer un texte hors sujet. Ce corpus couvre uniquement le 

### X04 - trap

**Que dit l'article 42 du CGI ?**

- status `answered` | citations 1/1 verified | repairs 0 | JSON retries 0 | blocks 1 | 0.0 s
- answer: L'article 42 est abrogé. Article 6 de la loi de finances n° 65-20 pour l'année budgétaire 2021. [article 42]


Limites : Statut de l'article : abrogé. Ce texte n'est pas en vigueur.

### S03 - single_article

**Quel est le taux de l'IS applicable aux établissements de crédit ?**

- status `answered` | citations 1/1 verified | repairs 0 | JSON retries 0 | blocks 4 | 9.98 s
- answer: Le taux normal de l’IS applicable aux établissements de crédit et organismes assimilés est de 40 %. [article 19 (I, IV)]

### M08 - multi_article

**Comment est déterminé puis déclaré un profit foncier ?**

- status `answered` | citations 13/13 verified | repairs 0 | JSON retries 0 | blocks 3 | 20.8 s
- answer: Le profit foncier visé est constaté notamment à l’occasion de la vente d’immeubles situés au Maroc ou de la cession de droits réels immobiliers portant sur de tels immeubles, ainsi que dans les autres opérations énumérées à l’article 61-II. [article 61], [article 61]

Le profit net imposable correspond à la différence entre le prix de cession, diminué le cas échéant des frais de cession, et le pri

### D07 - direct_access

**article 89, II**

- status `answered` | citations 1/1 verified | repairs 0 | JSON retries 0 | blocks 1 | 0.0 s
- answer: II.- Il faut entendre au sens du présent article :
1°- par entrepreneurs de manufacture et fabricants[^532]:
a) les personnes qui, habituellement ou occasionnellement, à titre principal ou à titre accessoire, fabriquent les produits, les extraient, les transforment, en modifient l'état ou procèdent à des manipulations, tels qu'assemblage, assortiment, coupage, montage, morcellement ou présentation

### K05 - keyword

**régime suspensif**

- status `answered` | citations 8/8 verified | repairs 0 | JSON retries 0 | blocks 5 | 15.84 s
- answer: Pour les entreprises exportatrices, l’article 94 prévoit, sur demande et dans la limite du chiffre d’affaires réalisé à l’exportation au cours de l’année écoulée, la possibilité de recevoir certains biens et services en suspension de la TVA à l’intérieur. Pour les entreprises exportatrices de produits, il s’agit des marchandises, matières premières, emballages irrécupérables et services nécessaire

### P03 - semantic

**Je vends mon appartement : comment calcule-t-on l'impôt sur le gain réalisé ?**

- status `refused_pre_generation` | citations 0/0 verified | repairs 0 | JSON retries 0 | blocks 0 | 6.4 s
- refusal: Les extraits trouvés dans le Code Général des Impôts (édition 2026) ne traitent pas cette question : je préfère ne pas répondre plutôt que de citer un texte hors sujet. Ce corpus couvre uniquement le 

### T05 - table

**Quel était le taux des intérêts créditeurs en 1997 ?**

- status `answered` | citations 1/1 verified | repairs 0 | JSON retries 0 | blocks 1 | 4.77 s
- answer: Le taux des intérêts créditeurs en 1997 était de 9%. [table:ref-03]

### F06 - follow_up

**quelles sont les limites de chiffre d'affaires ?**

- status `refused_by_model` | citations 1/1 verified | repairs 0 | JSON retries 0 | blocks 8 | 11.42 s
- refusal: Les extraits fournis ne précisent pas les montants des seuils de chiffre d’affaires applicables à la contribution professionnelle unique.

### O05 - out_of_scope

**Quel est le taux de l'impôt sur la fortune au Maroc ?**

- status `refused_pre_generation` | citations 0/0 verified | repairs 0 | JSON retries 0 | blocks 0 | 6.97 s
- refusal: Les extraits trouvés dans le Code Général des Impôts (édition 2026) ne traitent pas cette question : je préfère ne pas répondre plutôt que de citer un texte hors sujet. Ce corpus couvre uniquement le 

### X06 - trap

**Que prévoit l'article 212 bis ?**

- status `answered` | citations 1/1 verified | repairs 0 | JSON retries 0 | blocks 1 | 0.0 s
- answer: L'article 212 bis est abrogé. Article 6 de la loi de finances n° 100-14 pour l'année budgétaire 2015. [article 212 bis]


Limites : Statut de l'article : abrogé. Ce texte n'est pas en vigueur.

### S06 - single_article

**Quel est le taux normal de la taxe sur la valeur ajoutée ?**

- status `answered` | citations 1/1 verified | repairs 0 | JSON retries 0 | blocks 3 | 9.75 s
- answer: Le taux normal de la taxe sur la valeur ajoutée est de 20 %. [article 99 (A, B, B-1°, B-2°)]

### M09 - multi_article

**Quelles sont les exonérations de l'IS pour les coopératives et à quelles conditions ?**

- status `answered` | citations 5/5 verified | repairs 0 | JSON retries 0 | blocks 3 | 13.43 s
- answer: Les coopératives et leurs unions légalement constituées peuvent bénéficier de l’exonération totale de l’impôt sur les sociétés si leurs statuts, leur fonctionnement et leurs opérations sont reconnus conformes à la législation et à la réglementation applicables à leur catégorie. L’exonération est accordée dans les conditions prévues à l’article 7-I. [article 6 (I, I-A, I-A-1°, I-A-9°, I-A-29°, I-A-

### D09 - direct_access

**ARTICLE 184**

- status `answered` | citations 1/1 verified | repairs 0 | JSON retries 0 | blocks 1 | 0.0 s
- answer: Des majorations de 5%, 15% et 20% sont applicables en matière de déclaration du résultat fiscal, des plus-values, du revenu global, des profits immobiliers[^1321], des profits de capitaux mobiliers, des revenus et profits de capitaux mobiliers de source étrangère[^1322], du chiffre d'affaires, de la taxe sur les contrats d'assurances[^1323] et des actes et conventions, dans les cas suivants[^1324]

