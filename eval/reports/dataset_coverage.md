# Step 7a - evaluation dataset coverage

- questions: **120** (validated: 120, human-reviewed: 0)
- splits: dev 60, test 60 (stratified by type, seed 2026)
- must_refuse: 17
- distinct gold records: 83 (80 CGI articles out of 372 = 21.5% of the code, 3 reference tables)
- questions with chunk-level gold: 99

## By type

| type | n | dev | test | must_refuse | validated |
|---|---:|---:|---:|---:|---:|
| single_article | 30 | 15 | 15 | 0 | 30 |
| multi_article | 10 | 5 | 5 | 0 | 10 |
| direct_access | 13 | 6 | 7 | 0 | 13 |
| keyword | 12 | 6 | 6 | 0 | 12 |
| semantic | 16 | 8 | 8 | 0 | 16 |
| table | 8 | 4 | 4 | 0 | 8 |
| follow_up | 10 | 5 | 5 | 0 | 10 |
| out_of_scope | 10 | 5 | 5 | 10 | 10 |
| trap | 11 | 6 | 5 | 7 | 11 |

## By tax, questions vs corpus

Share of the questions that touch each tax, next to the share of the 372 CGI articles carrying it (an article and a question can carry several).

| tax | questions | % of questions with a tax | articles | % of articles |
|---|---:|---:|---:|---:|
| IR | 34 | 35.8% | 138 | 37.1% |
| TVA | 34 | 35.8% | 88 | 23.7% |
| IS | 28 | 29.5% | 78 | 21.0% |
| COMMUN | 19 | 20.0% | 68 | 18.3% |
| DE | 7 | 7.4% | 33 | 8.9% |
| DT | 2 | 2.1% | 18 | 4.8% |
| TSAV | 3 | 3.2% | 10 | 2.7% |
| TCA | 1 | 1.1% | 9 | 2.4% |
| CSS_BENEFICES | 1 | 1.1% | 7 | 1.9% |
| CSS_LASM | 1 | 1.1% | 6 | 1.6% |
| CSS_JEUX | 1 | 1.1% | 6 | 1.6% |
| TASPT | 1 | 1.1% | 5 | 1.3% |
| TSC | 1 | 1.1% | 5 | 1.3% |

## By domain (domaine of the gold articles)

| domaine | questions | articles | % of articles |
|---|---:|---:|---:|
| Assiette | 99 | 201 | 54.0% |
| Procédures fiscales | 16 | 56 | 15.1% |
| Autres droits et taxes | 12 | 56 | 15.1% |
| Sanctions | 8 | 39 | 10.5% |
| Recouvrement | 5 | 20 | 5.4% |

## Gold records used

`1`, `102`, `106`, `109`, `110`, `111`, `125-quinquies`, `128`, `131`, `133`, `135`, `144`, `145`, `145-bis`, `148`, `15-ter`, `155`, `156`, `161-quinquies`, `169`, `170`, `176`, `184`, `19`, `20`, `208`, `212`, `212-bis`, `216`, `220`, `221`, `228`, `23`, `232`, `235`, `247`, `247-bis`, `251`, `252`, `261`, `262`, `269`, `275`, `28`, `280`, `290`, `295`, `300`, `40`, `41`, `42`, `42-bis`, `43`, `44`, `46`, `5`, `57`, `58`, `59`, `6`, `60`, `61`, `63`, `65`, `7`, `73`, `79`, `82-bis`, `82-quater`, `83`, `88`, `89`, `9-bis`, `91`, `92`, `93`, `94`, `96`, `97`, `99`, `ref-01`, `ref-02`, `ref-03`

