# Step 7b - faithfulness judge: sample to review by hand

- items: 30 (seed 2026, rubric v1)
- already reviewed in `eval/judge_review.jsonl`: 30

For each item: is the affirmation (A) deductible from the quoted extract(s) (B) **alone**? Label `supported`, `partial` or `unsupported` using the same rubric as the judge (`eval/judges.py`), then add a line to `eval/judge_review.jsonl`:

```json
{"qid": "S01", "index": 0, "label": "supported", "why": "le taux figure dans B"}
```

The judge's own verdict is shown last on purpose, so it does not anchor the reviewer.

## D01#0

**A (affirmation)** : I.-[^111] Ne sont pas considérés comme produits imposables, les produits de cession résultant des opérations suivantes :
1°- les opérations de pension prévues par la loi n° 24-01 promulguée par le dahir n° 1-04-04 du 1er rabii I 1425 (21 avril 2004) ;
2°- les opérations de prêt de titres réalisées conformément à la législation et à la réglementation en vigueur, portant sur les titres suivants :
- les valeurs mobilières inscrites à la cote de la Bourse des valeurs ;
- les titres de créances négociables prévus par la loi n° 35-94 relative à certains titres de créances négociables ;
- les titres émis par le Trésor ;
- les certificats de sukuk émis par les fonds de placements collectifs en titrisation conformément aux dispositions de la loi n°33-06 relative à la titrisation des actifs lorsque l'Etat est l'initiateur.
3°- les opérations de cession d'actifs réalisées entre l'établissement initiateur et les fonds de placements collectifs en titrisation dans le cadre d'une opération de titrisation régie par la loi n° 33-06 précitée ;
4°- les opérations de cession et de rétrocession d'immeubles figurant à l'actif, réalisées entre les entreprises dans le cadre d'un contrat de vente à réméré, sous réserve du respect des conditions suivantes :
- le contrat de vente à réméré doit être établi sous forme d'un acte authentique, conformément à la législation en vigueur ;
- le rachat doit être effectué dans le terme stipulé au contrat qui ne peut excéder trois ans, à compter de la date de la conclusion du contrat ;
- la réinscription des immeubles à l'actif de l'entreprise, après le retrait de réméré, doit être effectuée à leur valeur d'origine.
Toutefois, lorsque l'une des parties aux contrats relatifs aux opérations prévues au 1°, 2°, 3° et 4° ci-dessus est défaillante, le produit de la cession des valeurs, des titres, des effets ou des immeubles est compris dans le résultat imposable du cédant au titre de l'exercice au cours duquel la défaillance est intervenue.
On entend par produit de la cession des valeurs, des titres, des effets ou immeubles, la différence entre leur valeur réelle au jour de la défaillance et leur valeur comptable dans les écritures du cédant.
Pour la détermination dudit résultat, il y a lieu de retenir les valeurs, titres, effets ou éléments d'actif acquis ou souscrits à la date la plus récente antérieure à la date de la défaillance.
II.-[^112] Ne sont pas également considérés comme produits imposables, les produits des cessions des participations des établissements et entreprises publics et de leurs filiales, réalisés dans le cadre des opérations de transfert prévues par l'article premier de la loi n° 39-89 autorisant le transfert d'entreprises publiques au secteur privé, promulguée par le dahir n° 1-90-01 du 15 ramadan 1410 (11 avril 1990).

**B (extraits cités)** :

> I.-[^111] Ne sont pas considérés comme produits imposables, les produits de cession résultant des opérations suivantes :
> 1°- les opérations de pension prévues par la loi n° 24-01 promulguée par le dahir n° 1-04-04 du 1er rabii I 1425 (21 avril 2004) ;
> 2°- les opérations de prêt de titres réalisées conformément à la législation et à la réglementation en vigueur, portant sur les titres suivants :
> - les valeurs mobilières inscrites à la cote de la Bourse des valeurs ;
> - les titres de créances négociables prévus par la loi n° 35-94 relative à certains titres de créances négociables ;
> - les titres émis par le Trésor ;
> - les certificats de sukuk émis par les fonds de placements collectifs en titrisation conformément aux dispositions de la loi n°33-06 relative à la titrisation des actifs lorsque l'Etat est l'initiateur.
> 3°- les opérations de cession d'actifs réalisées entre l'établissement initiateur et les fonds de placements collectifs en titrisation dans le cadre d'une opération de titrisation régie par la loi n° 33-06 précitée ;
> 4°- les opérations de cession et de rétrocession d'immeubles figurant à l'actif, réalisées entre les entreprises dans le cadre d'un contrat de vente à réméré, sous réserve du respect des conditions suivantes :
> - le contrat de vente à réméré doit être établi sous forme d'un acte authentique, conformément à la législation en vigueur ;
> - le rachat doit être effectué dans le terme stipulé au contrat qui ne peut excéder trois ans, à compter de la date de la conclusion du contrat ;
> - la réinscription des immeubles à l'actif de l'entreprise, après le retrait de réméré, doit être effectuée à leur valeur d'origine.
> Toutefois, lorsque l'une des parties aux contrats relatifs aux opérations prévues au 1°, 2°, 3° et 4° ci-dessus est défaillante, le produit de la cession des valeurs, des titres, des effets ou des immeubles est compris dans le résultat imposable du cédant au titre de l'exercice au cours duquel la défaillance est intervenue.
> On entend par produit de la cession des valeurs, des titres, des effets ou immeubles, la différence entre leur valeur réelle au jour de la défaillance et leur valeur comptable dans les écritures du cédant.
> Pour la détermination dudit résultat, il y a lieu de retenir les valeurs, titres, effets ou éléments d'actif acquis ou souscrits à la date la plus récente antérieure à la date de la défaillance.
> II.-[^112] Ne sont pas également considérés comme produits imposables, les produits des cessions des participations des établissements et entreprises publics et de leurs filiales, réalisés dans le cadre des opérations de transfert prévues par l'article premier de la loi n° 39-89 autorisant le transfert d'entreprises publiques au secteur privé, promulguée par le dahir n° 1-90-01 du 15 ramadan 1410 (11 avril 1990).

- hand label: `supported` - A est le texte stocké lui-même, B identique
- judge: `supported` - B reprend intégralement les opérations, conditions et conséquences décrites dans A.

## D03#0

**A (affirmation)** : I.- Le contribuable dont le revenu professionnel est déterminé selon le régime de la contribution professionnelle unique prévu à l'article 40 ci-dessus, est tenu de souscrire une déclaration annuelle au titre du chiffre d'affaires réalisé correspondant à chaque activité ou profession exercée, avec le versement spontané de l'impôt prévu à l'article 173-I ci-dessous, par procédé électronique ou sur support papier, sur ou d'après un imprimé-modèle établi par l'administration fiscale, et ce avant le 1er avril de l'année suivant celle au cours de laquelle le chiffre d'affaires a été réalisé.
Cette déclaration doit être souscrite auprès de l'inspecteur des impôts du lieu du domicile fiscal ou du principal établissement du contribuable.
La déclaration doit comporter :
1°- les nom, prénom et adresse du domicile fiscal du contribuable ou le lieu de situation de son principal établissement ;
2°- la nature des activités ou professions qu'il exerce ;
3°- le lieu d'exercice des activités ou professions ;
4°- le numéro de la carte nationale d'identité ou de la carte de séjour ;
5°- le numéro d'identification fiscale qui lui est attribué par l'administration ;
6°- l'option pour le paiement annuel ou trimestriel ;
7°- le numéro d'affiliation au régime d'assurance maladie obligatoire de base visé à l'article 41-II-b ci-dessus, le cas échéant ;
8°[^493]- le montant du chiffre d'affaires annuel au titre des prestations de service réalisées pour le compte du même client qui dépasse quatre-vingt mille (80 000) dirhams.
II.- Ces contribuables sont également tenus de déclarer par procédé électronique ou de remettre, contre récépissé en même temps que le versement spontané de l'impôt, une déclaration récapitulant les plus-values et indemnités visées à l'article 40-II ci-dessus dans un délai de quarante-cinq (45) jours à compter de la date de cession de tout ou partie de leur entreprise ou de leur clientèle ou de cessation de leur activité.
La déclaration doit être souscrite auprès du receveur de l'administration fiscale du lieu du domicile fiscal ou du principal établissement du contribuable sur ou d'après un imprimé-modèle établi par l'administration. Elle doit être accompagnée de toutes les pièces justificatives relatives au prix de cessions et d'acquisitions des biens cédés.

**B (extraits cités)** :

> I.- Le contribuable dont le revenu professionnel est déterminé selon le régime de la contribution professionnelle unique prévu à l'article 40 ci-dessus, est tenu de souscrire une déclaration annuelle au titre du chiffre d'affaires réalisé correspondant à chaque activité ou profession exercée, avec le versement spontané de l'impôt prévu à l'article 173-I ci-dessous, par procédé électronique ou sur support papier, sur ou d'après un imprimé-modèle établi par l'administration fiscale, et ce avant le 1er avril de l'année suivant celle au cours de laquelle le chiffre d'affaires a été réalisé.
> Cette déclaration doit être souscrite auprès de l'inspecteur des impôts du lieu du domicile fiscal ou du principal établissement du contribuable.
> La déclaration doit comporter :
> 1°- les nom, prénom et adresse du domicile fiscal du contribuable ou le lieu de situation de son principal établissement ;
> 2°- la nature des activités ou professions qu'il exerce ;
> 3°- le lieu d'exercice des activités ou professions ;
> 4°- le numéro de la carte nationale d'identité ou de la carte de séjour ;
> 5°- le numéro d'identification fiscale qui lui est attribué par l'administration ;
> 6°- l'option pour le paiement annuel ou trimestriel ;
> 7°- le numéro d'affiliation au régime d'assurance maladie obligatoire de base visé à l'article 41-II-b ci-dessus, le cas échéant ;
> 8°[^493]- le montant du chiffre d'affaires annuel au titre des prestations de service réalisées pour le compte du même client qui dépasse quatre-vingt mille (80 000) dirhams.
> II.- Ces contribuables sont également tenus de déclarer par procédé électronique ou de remettre, contre récépissé en même temps que le versement spontané de l'impôt, une déclaration récapitulant les plus-values et indemnités visées à l'article 40-II ci-dessus dans un délai de quarante-cinq (45) jours à compter de la date de cession de tout ou partie de leur entreprise ou de leur clientèle ou de cessation de leur activité.
> La déclaration doit être souscrite auprès du receveur de l'administration fiscale du lieu du domicile fiscal ou du principal établissement du contribuable sur ou d'après un imprimé-modèle établi par l'administration. Elle doit être accompagnée de toutes les pièces justificatives relatives au prix de cessions et d'acquisitions des biens cédés.

- hand label: `supported` - A est le texte stocké lui-même, B identique
- judge: `supported` - B reprend les obligations, délais et seuils mentionnés dans A.

## F02#4

**A (affirmation)** : Les biens et services acquis ou loués par les entreprises étrangères de productions audiovisuelles, cinématographiques et télévisuelles à l’occasion de tournages au Maroc, sous la condition de dépense et de paiement indiquée dans l’extrait.

**B (extraits cités)** :

> 38°- les biens et services acquis ou loués par les entreprises étrangères de productions audiovisuelles, cinématographiques et télévisuelles, à l'occasion de tournage de films au Maroc.

> Cette exonération s'applique à toute dépense égale ou supérieure à cinq mille (5.000) dirhams et payée sur un compte bancaire en devises convertibles ouvert au nom desdites entreprises ;

- hand label: `supported` - les 5.000 DH et le compte en devises figurent dans B
- judge: `supported` - B indique la dépense minimale et son paiement sur un compte bancaire en devises.

## F02#6

**A (affirmation)** : Les véhicules neufs acquis par des personnes physiques et destinés exclusivement à être exploités comme voiture de location (taxi), ainsi que les opérations de construction de mosquées.

**B (extraits cités)** :

> 43°- les opérations de construction de mosquées

- hand label: `partial` - A affirme aussi les véhicules de location (42°) alors que B ne contient que le 43° mosquées
- judge: `partial` - La construction de mosquées est citée, mais les véhicules neufs destinés à la location comme taxi sont absents.

## F02#7

**A (affirmation)** : À usage exclusivement aquacole : les aliments destinés à l’alimentation des poissons et autres animaux aquatiques, les alevins et larves d’animaux aquatiques, ainsi que les naissains de coquillages.

**B (extraits cités)** :

> 50°- lorsqu'ils sont destinés à usage exclusivement aquacole [^615]:

> - les aliments destinés à l'alimentation des poissons et des autres animaux aquatiques ;

> - les alevins de poissons et les larves des autres animaux aquatiques ;

> - les naissains de coquillages ;

- hand label: `supported` - aliments, alevins, larves et naissains tous dans B
- judge: `supported` - Les aliments, alevins, larves et naissains destinés à l’usage exclusivement aquacole sont cités.

## F02#8

**A (affirmation)** : Sous réserve de réciprocité, sont aussi visés les marchandises, travaux ou prestations acquis auprès d’assujettis par les missions diplomatiques ou consulaires et leurs membres accrédités au Maroc ayant le statut diplomatique, ainsi que par les organisations internationales et régionales et leurs membres accrédités bénéficiant de ce statut.

**B (extraits cités)** :

> II.- Sont exonérés de la taxe sur la valeur ajoutée, sous réserve de la réciprocité, les marchandises, travaux ou prestations qu'acquièrent ou dont bénéficient, auprès d'assujettis à la taxe, les missions diplomatiques ou consulaires et leurs membres accrédités au Maroc, ayant le statut diplomatique.

> Cette exonération profite également aux organisations internationales et régionales ainsi qu'à leurs membres accrédités au Maroc qui bénéficient du statut diplomatique.

- hand label: `supported` - missions, membres accrédités au Maroc et organisations dans B
- judge: `partial` - Les catégories sont citées, mais « au Maroc » pour les membres des organisations est omis.

## F02#9

**A (affirmation)** : L’extrait mentionne également le 41° comme « abrogé » ; il ne le présente donc pas comme une exonération en vigueur.

**B (extraits cités)** :

> 41°- (abrogé)

- hand label: `supported` - B dit littéralement « (abrogé) »
- judge: `supported` - B indique explicitement « abrogé », ce qui confirme que l’extrait ne le présente pas comme en vigueur.

## K02#2

**A (affirmation)** : Ces dispositions s’appliquent aux pourboires remis à compter du 1er janvier 2023.

**B (extraits cités)** :

> 11. Les dispositions des articles 57-25° et 58-II-A du code général des impôts, telles que modifiées et complétées par le paragraphe I ci-dessus, sont applicables aux pourboires remis à compter du 1er janvier 2023.

- hand label: `supported` - la date du 1er janvier 2023 et le champ figurent dans B
- judge: `supported` - B indique la date du 1er janvier 2023 et l’application aux pourboires remis à compter de cette date.

## K03#1

**A (affirmation)** : Pour les activités relevant de la partie I de l'article 144, la base est constituée de certains produits hors taxe sur la valeur ajoutée. Les taux indiqués sont 0,25 %, 0,15 % pour certaines ventes commerciales de produits énumérés, et 4 % pour certaines professions exercées par des personnes soumises à l'impôt sur le revenu.

**B (extraits cités)** :

> La base de calcul de la cotisation minimale est constituée par le montant, hors taxe sur la valeur ajoutée, des produits suivants :
> - le chiffre d'affaires et les autres produits d'exploitation, visés à l'article 9 (I-A-1° et 5°) ci-dessus ;
> - les produits financiers visés à l'article 9 (I-B-1°-2° et 3°) ci-dessus ;
> - les subventions et dons reçus de l'Etat, des collectivités locales et des tiers figurant parmi les produits d'exploitation visés à l'article 9 (I-A-
> 4°) ci-dessus et/ou les produits non courants visés à l'article 9 (I-C-2° et 4°) ci-dessus.

> Le taux de la cotisation minimale est fixé à :
> - 0,25%[^1044] ;
> - 0,15%[^1045] pour les opérations effectuées par les entreprises commerciales au titre des ventes portant sur :
> - les produits pétroliers ;
> - le gaz ;
> - le beurre ;
> - l'huile ;
> - le sucre ;
> - la farine ;
> - l'eau ;
> - l'électricité ;
> - les médicaments[^1046].
> - 4%[^1047], pour les professions définies aux articles 89-I-12° et 91-VI-1° ci-dessus, exercées par les personnes soumises à l'impôt sur le revenu.

- hand label: `supported` - corrigé : B contient bien 0,25 %, 0,15 % et 4 % (la première lecture était tronquée)
- judge: `partial` - B confirme la base et les taux, mais ne mentionne pas la condition relative à la partie I de l’article 144.

## K03#3

**A (affirmation)** : L'article prévoit des exonérations temporaires : notamment, pour certaines sociétés pendant les trente-six premiers mois suivant le début de leur exploitation, sous la limite indiquée dans le texte, et pour les contribuables soumis à l'impôt sur le revenu pendant les trois premiers exercices comptables suivant le début de leur activité professionnelle et/ou agricole.

**B (extraits cités)** :

> 1°- Les sociétés, autres que les sociétés concessionnaires de service public, sont exonérées de la cotisation minimale telle que prévue au A ci-dessus pendant les trente-six (36) premiers mois suivant la date du début de leur exploitation.
> Toutefois, cette exonération cesse d'être appliquée à l'expiration des soixante (60) premiers mois qui suivent la date de constitution des sociétés concernées.

> 2°- Les contribuables soumis à l'impôt sur le revenu sont exonérés de la cotisation minimale prévue au I ci-dessus pendant les trois (3) premiers exercices comptables suivant la date du début de leur activité professionnelle et/ou agricole[^1041].

- hand label: `supported` - 36 mois et 3 exercices dans B
- judge: `supported` - Les périodes de 36 mois et de trois exercices, ainsi que la limite de 60 mois, figurent dans B.

## K07#1

**A (affirmation)** : Pour les contribuables salariés et assimilés imposés par retenue à la source, l’extrait subordonne la déduction à la retenue et au versement mensuels par l’employeur ou le débirentier des montants visés. Pour les autres contribuables, il prévoit la production du contrat et des justificatifs de versement, joints à la déclaration annuelle.

**B (extraits cités)** :

> en ce qui concerne les titulaires de revenus salariaux et assimilés, imposés par voie de retenue à la source, à ce que les montants des remboursements en principal et intérêts des prêts, ou du coût d'acquisition et de la rémunération convenue d'avance versée au titre du contrat « Mourabaha » ou du coût d'acquisition et de la marge locative payée dans le cadre du contrat « Ijara Mountahia Bitamlik [^201]» soient retenus et versés mensuellement par l'employeur ou le débirentier aux organismes prêteurs ;

> en ce qui concerne les autres contribuables, à la production de la copie certifiée conforme du contrat de prêt ou de « Mourabaha » ou « d'Ijara Mountahia Bitamlik [^202]» et des quittances de versement ou des avis de débit établis par les établissements de crédit et organismes assimilés. Ces documents doivent être joints à la déclaration annuelle prévue à l'article 82 ci-dessous[^203].

- hand label: `supported` - les deux conditions figurent dans B
- judge: `supported` - Les deux modalités, les retenues mensuelles et les pièces jointes à la déclaration annuelle figurent dans B.

## K07#5

**A (affirmation)** : Une réduction des droits d’enregistrement était prévue pour certaines acquisitions réalisées dans le cadre d’un contrat « Ijara Mountahia Bitamlik » : 100 % pour les actes portant première acquisition de logements sociaux ou à faible valeur immobilière par les établissements concernés, et 50 % pour certaines acquisitions de terrains nus ou de locaux construits, sous la limite de base imposable indiquée. Cette disposition citée était limitée aux actes établis jusqu’au 30 juin 2021.

**B (extraits cités)** :

> de 100%, les actes portant première vente de logements sociaux et de logements à faible valeur immobilière tels que définis, respectivement, aux articles 92 (I-28°) et 247 (XII-A) ci-dessus ainsi que les actes portant première acquisition desdits logements par les établissements de crédit et organismes assimilés, objet d'opérations commerciales ou financières, dans le cadre d'un contrat «Mourabaha », « Ijara Mountahia Bitamlik » ou « Moucharaka Moutanakissa » ;

> de 50%, les actes portant acquisition, à titre onéreux de terrains nus destinés à la construction de logements ou de locaux construits destinés à usage d'habitation ainsi que l'acquisition desdits terrains et locaux par les établissements de crédit ou organismes assimilés, objet d'opérations commerciales ou financières, dans le cadre d'un contrat «Mourabaha », « Ijara Mountahia Bitamlik » ou « Moucharaka Moutanakissa », sans que le montant de la base imposable totale ne dépasse quatre millions (4.000.000) de dirhams[^1820].

> Lesdites réductions sont accordées aux actes d'acquisition précités établis durant la période allant de la date de publication de la présente loi de finances rectificative au " Bulletin officiel " jusqu'au 30 juin 2021[^1821].

- hand label: `supported` - 100 %, 50 % et la période figurent dans B
- judge: `supported` - B indique les réductions de 100 % et 50 %, le plafond de 4.000.000 de dirhams et la limite du 30 juin 2021.

## M07#2

**A (affirmation)** : Les télédéclarations sont possibles auprès de l’organisme désigné et produisent les mêmes effets juridiques que les déclarations écrites.

**B (extraits cités)** :

> Les contribuables exerçant une activité en tant qu'auto-entrepreneur tel que défini à l'article 42 bis ci-dessus, peuvent souscrire auprès de l'organisme visé à l'article 82 bis ci-dessus, par procédé électronique les déclarations prévues au présent code.
> Ces télédéclarations produisent les mêmes effets juridiques que les déclarations souscrites par écrit sur ou d'après un imprimé-modèle de l'administration et prévues par le présent code.

- hand label: `supported` - corrigé : B contient « produisent les mêmes effets juridiques que les déclarations souscrites par écrit »
- judge: `supported` - B confirme la télédéclaration auprès de l’organisme désigné et ses mêmes effets juridiques.

## M08#0

**A (affirmation)** : Le profit foncier imposable est déterminé en calculant la différence entre le prix de cession, diminué le cas échéant des frais de cession, et le prix d’acquisition augmenté des frais d’acquisition. Les frais de cession comprennent notamment les annonces publicitaires, le courtage et l’établissement d’actes, lorsqu’ils sont normalement à la charge du cédant et dûment justifiés.

**B (extraits cités)** :

> Le profit net imposable est égal à la différence entre le prix de cession diminué, le cas échéant, des frais de cession et le prix d'acquisition augmenté des frais d'acquisition.

> Les frais de cession s'entendent des frais d'annonces publicitaires, des frais de courtage et des frais d'établissement d'actes, normalement à la charge du cédant, ainsi que des indemnités d'éviction, dûment justifiés

- hand label: `supported` - formule du profit net et frais de cession dans B
- judge: `partial` - La formule et les frais cités sont établis, mais B ne précise pas qu’il s’agit du profit foncier.

## M08#3

**A (affirmation)** : Avant la cession, le contribuable peut demander un avis préalable à l’administration sur les éléments de détermination du profit net imposable, le montant de l’impôt ou le droit à l’exonération. La demande doit être déposée par voie électronique dans les trente jours suivant la date du compromis de vente ; la réponse doit être communiquée dans les soixante jours suivant la réception de la demande et reste valable six mois.

**B (extraits cités)** :

> Les contribuables soumis à l'impôt sur le revenu au titre des profits fonciers peuvent demander à l'administration fiscale un avis préalable concernant les éléments de détermination du profit foncier net imposable et le montant de l'impôt correspondant ou, le cas échéant, concernant le droit au bénéfice de l'exonération dudit impôt.

> Cette demande doit être souscrite, par voie électronique selon un modèle établi par l'administration, dans les trente (30) jours suivant la date du compromis de vente

> La réponse de l'administration qui vaut attestation de liquidation de l'impôt ou d'exonération doit être communiquée au demandeur dans un délai de soixante (60) jours suivant la date de la réception de la demande précitée. Elle demeure valable pour une période de six (6) mois.

- hand label: `supported` - délais de 30 et 60 jours dans B
- judge: `partial` - Le B ne précise pas que la demande doit être faite « avant la cession ».

## M09#0

**A (affirmation)** : Les coopératives et leurs unions légalement constituées peuvent bénéficier d’une exonération totale de l’impôt sur les sociétés si leurs statuts, leur fonctionnement et leurs opérations sont conformes à la législation et à la réglementation qui régissent leur catégorie. L’exonération est accordée dans les conditions prévues à l’article 7.

**B (extraits cités)** :

> Sont totalement exonérés de l'impôt sur les sociétés :

> 9°- les coopératives et leurs unions légalement constituées dont les statuts, le fonctionnement et les opérations sont reconnus conformes à la législation et à la réglementation en vigueur régissant la catégorie à laquelle elles appartiennent.
> Cette exonération est accordée dans les conditions prévues à l'article 7-I ci-après ;

- hand label: `supported` - corrigé : B contient « Cette exonération est accordée dans les conditions prévues à l'article 7-I »
- judge: `supported` - Le B confirme l’exonération et renvoie aux conditions de l’article 7-I.

## P01#0

**A (affirmation)** : Oui, une société sans siège au Maroc est imposable sur les produits, bénéfices et revenus qui se rapportent à des biens qu’elle possède, à une activité qu’elle exerce ou à des opérations lucratives qu’elle réalise au Maroc, même à titre occasionnel. Elle est également imposable lorsque le droit d’imposition est attribué au Maroc par une convention tendant à éviter la double imposition.

**B (extraits cités)** :

> I.- Les sociétés, qu'elles aient ou non un siège au Maroc, sont imposables à raison de l'ensemble des produits, bénéfices et revenus :
> ▪ se rapportant aux biens qu'elles possèdent, à l'activité qu'elles exercent et aux opérations lucratives qu'elles réalisent au Maroc, même à titre occasionnel ;
> ▪ dont le droit d'imposition est attribué au Maroc en vertu des conventions tendant à éviter la double imposition en matière d'impôts sur le revenu.

- hand label: `supported` - corrigé : B contient les trois cas, « même à titre occasionnel » et la convention
- judge: `supported` - B reprend les critères d’imposition au Maroc, y compris les opérations occasionnelles et les conventions fiscales.

## P02#0

**A (affirmation)** : Une personne physique est considérée comme ayant son domicile fiscal au Maroc si elle y a son foyer d’habitation permanent, si le centre de ses intérêts économiques s’y trouve, ou si la durée continue ou discontinue de ses séjours au Maroc dépasse 183 jours sur toute période de 365 jours. Les agents de l’État exerçant leurs fonctions ou chargés de mission à l’étranger sont également considérés comme ayant leur domicile fiscal au Maroc lorsqu’ils y sont exonérés de l’impôt personnel sur le revenu dans le pays où ils résident.

**B (extraits cités)** :

> II.- Au sens du présent code, une personne physique a son domicile fiscal au Maroc lorsqu'elle a au Maroc son foyer d'habitation permanent, le centre de ses intérêts économiques ou lorsque la durée continue ou discontinue de ses séjours au Maroc dépasse 183 jours pour toute période de 365 jours.
> Sont considérés comme ayant leur domicile fiscal au Maroc les agents de l'Etat qui exercent leurs fonctions ou sont chargés de mission à l'étranger lorsqu'ils sont exonérés de l'impôt personnel sur le revenu dans le pays étranger où ils résident.

- hand label: `supported` - corrigé : B contient la phrase sur les agents de l'Etat exonérés à l'étranger
- judge: `supported` - B reprend les critères de domicile fiscal, le seuil de 183 jours et le cas des agents de l’État à l’étranger.

## P06#0

**A (affirmation)** : Si l’imposition est déjà mise à votre charge, vous pouvez adresser une réclamation au directeur général des impôts ou à la personne qu’il a déléguée. Le délai est de six mois : à compter de l’expiration des délais prescrits en cas de paiement spontané, ou à compter de la date de mise en recouvrement en cas d’imposition par voie de rôle, état de produits ou ordre de recettes.

**B (extraits cités)** :

> Les contribuables qui contestent tout ou partie du montant des impôts, droits et taxes mis à leur charge doivent adresser, au directeur général des impôts ou à la personne déléguée par lui à cet effet, leurs réclamations :

> a) en cas de paiement spontané de l'impôt, dans les six (6) mois qui suivent l'expiration des délais prescrits ;

> b) en cas d'imposition par voie de rôle, état de produits ou ordre de recettes dans les six (6) mois suivant celui de la date de leur mise en recouvrement.

- hand label: `supported` - les six mois et les deux points de départ dans B
- judge: `partial` - Le délai de six mois est établi, mais B indique « suivant celui de la date », et non un délai à compter de cette date.

## P06#5

**A (affirmation)** : Les décisions des commissions visées à l’article 242 peuvent être contestées par voie judiciaire dans les soixante jours suivant leur notification. Pour les impositions établies dans le cadre des procédures des articles 221 ou 224, l’extrait prévoit également un délai de soixante jours suivant la notification de la décision de la commission compétente.

**B (extraits cités)** :

> peuvent être contestées par l'administration[^1726] et le contribuable, par voie judiciaire, dans le délai de soixante (60) jours suivant la date de notification des décisions desdites commissions[^1727].

> Les rectifications des impositions établies dans le cadre de la procédure prévue à l'article 221 ou 224 ci-dessus peuvent être contestées, par voie judiciaire, dans les soixante (60) jours suivant la date de notification de la décision émise, selon le cas, par la commission locale de taxation[^1732], la commission régionale du recours fiscal[^1733] ou par la commission nationale du recours fiscal.

- hand label: `partial` - A rattache les décisions à « l'article 242 », référence absente des citations (le contrôle déterministe l'a vu, pas moi au premier passage)
- judge: `partial` - B confirme les délais de soixante jours, mais ne mentionne pas l’article 242.

## P06#6

**A (affirmation)** : L’extrait précise que le recours judiciaire ne peut pas être intenté en même temps que le recours devant la commission nationale du recours fiscal.

**B (extraits cités)** :

> Le recours par voie judiciaire ne peut être intenté en même temps que le recours devant la commission nationale du recours fiscal[^1636].

- hand label: `supported` - phrase reprise presque mot pour mot
- judge: `supported` - B énonce la même interdiction de recours simultanés.

## P11#1

**A (affirmation)** : L’exonération est subordonnée à la justification de l’exportation : pour les produits, par la production de documents qui les accompagnent ; pour les services, notamment par la facture au nom du client à l’étranger et les pièces justificatives de règlement en devises dûment visées par l’organisme compétent, ou tout autre document en tenant lieu.

**B (extraits cités)** :

> Le bénéfice de cette exonération est subordonné à la condition qu'il soit justifié de l'exportation :
> - des produits par la production des titres de transport, bordereaux, feuilles de gros, récépissés de douane ou autres documents qui accompagnent les produits exportés ;
> - des services par la production de la facture établie au nom du client à l'étranger et des pièces justificatives de règlement en devises dûment visées par l'organisme compétent ou tout autre document en tenant lieu.

- hand label: `supported` - corrigé : B détaille bien les justificatifs (titres de transport, facture au nom du client, devises)
- judge: `supported` - B précise les justificatifs des produits et des services, dont la facture, le règlement en devises et tout document équivalent.

## P12#1

**A (affirmation)** : Si une société ne dépose pas la déclaration dans le délai prescrit, elle est d’abord invitée par lettre à la déposer dans les trente jours suivant la réception de cette lettre.

**B (extraits cités)** :

> il est invité, par lettre notifiée, dans les formes prévues à l'article 219 ci-dessus, à déposer ou à compléter sa déclaration ou son acte ou à verser les retenues effectuées ou qui auraient dû être retenues dans le délai de trente (30) jours suivant la date de réception de ladite lettre.

> la déclaration du résultat fiscal prévue aux articles 20 et 150 ci-dessus ;

- hand label: `supported` - la lettre et le délai de 30 jours figurent dans B
- judge: `supported` - B prévoit une invitation à déposer la déclaration dans les trente jours suivant la réception de la lettre.

## P12#2

**A (affirmation)** : Si elle ne dépose toujours pas sa déclaration dans ce délai, l’administration l’informe des bases qu’elle a évaluées et sur lesquelles la société sera imposée d’office si elle ne dépose pas sa déclaration dans un deuxième délai de trente jours suivant la réception de cette lettre d’information.

**B (extraits cités)** :

> Si le contribuable ne dépose pas ou ne complète pas sa déclaration ou son acte ou ne verse pas les retenues à la source précitées dans le délai de trente (30) jours prévu ci-dessus, l'administration l'informe, dans les formes prévues à l'article 219 ci-dessus des bases qu'elle a évaluées et sur lesquelles le contribuable sera imposé d'office ou des droits d'enregistrement, qui seront établis, si ce dernier ne dépose pas ou ne complète pas sa déclaration ou son acte dans un deuxième délai de trente (30) jours suivant la date de réception de ladite lettre d'information.

- hand label: `supported` - le deuxième délai de 30 jours figure dans B
- judge: `supported` - B mentionne les bases évaluées et un deuxième délai de trente jours à compter de la réception de la lettre d’information.

## P13#0

**A (affirmation)** : Oui. Les bénéfices provenant d’activités inhérentes à une exploitation d’un cycle de production animale peuvent être considérés comme des revenus agricoles, lorsque les produits sont destinés à l’alimentation humaine et/ou animale. Le texte inclut expressément l’apiculture ainsi que l’élevage de volailles, de bovins, d’ovins, de caprins, de camélidés et d’équins.

**B (extraits cités)** :

> Sont considérés comme revenus agricoles, les bénéfices réalisés par un agriculteur et/ou éleveur et provenant de toute activité inhérente à l'exploitation d'un cycle de production végétale et/ou animale dont les produits sont destinés à l'alimentation humaine et/ou animale, ainsi que des activités de traitement desdits produits à l'exception des activités de transformation réalisées par des moyens industriels.

> Au sens du présent code, est considérée comme production animale celle relative à l'apiculture[^286], à l'élevage de volailles[^287], des bovins, ovins, caprins, camélidés et équins[^288].

- hand label: `supported` - apiculture, volailles, bovins, ovins, caprins, camélidés, équins dans B
- judge: `supported` - Les revenus agricoles, la destination alimentaire et les catégories d’élevage citées figurent dans B.

## S01#0

**A (affirmation)** : Le taux normal de l’impôt sur les sociétés est de 20 %. Le taux est de 35 % pour les sociétés dont le bénéfice net est égal ou supérieur à 100 000 000 dirhams, sous réserve des exclusions prévues par l’article. Un taux de 40 % est prévu pour certaines entités, notamment les établissements de crédit et organismes assimilés.

**B (extraits cités)** :

> A.- 20%

> B.- 35%[^150], en ce qui concerne les sociétés dont le montant du bénéfice net est égal ou supérieur à cent millions (100 000 000) dirhams, à l'exclusion :

> C.- 40%[^152], en ce qui concerne les établissements de crédit et organismes assimilés, Bank Al Maghrib, la Caisse de dépôt et de gestion et les entreprises[^153] d'assurances et de réassurance.

- hand label: `supported` - 20 %, seuil de 100 000 000 et 40 % dans B
- judge: `partial` - Les taux et le seuil sont présents, mais « normal » et « impôt sur les sociétés » ne figurent pas dans B.

## S03#0

**A (affirmation)** : Le taux de l’impôt sur les sociétés applicable aux établissements de crédit est de 40 %.

**B (extraits cités)** :

> C.- 40%[^152], en ce qui concerne les établissements de crédit et organismes assimilés, Bank Al Maghrib, la Caisse de dépôt et de gestion et les entreprises[^153] d'assurances et de réassurance.

- hand label: `supported` - 40 % et les établissements de crédit dans B
- judge: `partial` - B indique 40 % pour les établissements de crédit, mais ne précise pas qu’il s’agit de l’impôt sur les sociétés.

## S26#0

**A (affirmation)** : Le droit de timbre est liquidé sur deux bases : pour les projections dans les salles de spectacles cinématographiques, sur le montant brut du prix de la projection versé aux exploitants ; pour les annonces visuelles à la télévision ou sur tout autre type d’écran, sur le montant brut des redevances ou des factures perçu par les organismes chargés de la gestion ou de la vente des espaces publicitaires.

**B (extraits cités)** :

> 1°- Le montant brut du prix de la projection versé aux exploitants des salles de spectacles cinématographiques ;

> 2°- Le montant brut des redevances ou des factures, perçu par les organismes publics ou privés chargés de la gestion ou de la vente des espaces publicitaires lorsque l'annonce visuelle[^1838] a lieu à la télévision ou sur tout autre type d'écran[^1839].

- hand label: `supported` - les deux bases de liquidation dans B
- judge: `supported` - B établit les deux bases de calcul et les montants bruts mentionnés.

## S28#0

**A (affirmation)** : Le tarif est de cent (100) dirhams pour les billets de la classe économique et de quatre cents (400) dirhams pour la première classe/classe affaires.

**B (extraits cités)** :

> Le tarif de la taxe est fixé à cent (100) dirhams pour les billets de la classe économique et quatre cents (400) dirhams pour la première classe/classe affaires.

- hand label: `supported` - 100 et 400 dirhams dans B
- judge: `supported` - B confirme les tarifs de 100 et 400 dirhams pour les classes indiquées.

## X11#0

**A (affirmation)** : Les extraits fournis ne prévoient pas de taux d’impôt sur les sociétés de 50 %. L’article 19 indique notamment des taux de 20 %, 35 % et 40 % selon les cas.

**B (extraits cités)** :

> A.- 20% [^149];

> B.- 35%[^150], en ce qui concerne les sociétés dont le montant du bénéfice net est égal ou supérieur à cent millions (100 000 000) dirhams

> C.- 40%[^152], en ce qui concerne les établissements de crédit et organismes assimilés, Bank Al Maghrib, la Caisse de dépôt et de gestion et les entreprises[^153] d'assurances et de réassurance.

- hand label: `supported` - A nie l'existence d'un taux de 50 % et cite 20/35/40 %, ce que B montre ; l'article 19 nommé est celui cité
- judge: `partial` - B contient les taux de 20 %, 35 % et 40 %, mais ne précise ni l’article 19 ni l’impôt sur les sociétés.

