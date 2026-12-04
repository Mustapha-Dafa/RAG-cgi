"""Step 7a - build and verify ``eval/questions.jsonl`` (annotated evaluation set).

    python eval/build_questions.py                 # verify + write eval/questions.jsonl
    python eval/build_questions.py --check         # verify only, write nothing
    python eval/build_questions.py --out /tmp/q.jsonl

Every question below was written by hand against the corpus, and **every gold label is
verified mechanically** before the file is written (see `verify`):

* each gold id exists in ``data/chunks/*/parents.jsonl`` (and is a CGI article or a
  reference table);
* the ``ev=`` evidence span is an exact substring of the gold record's text, after
  footnote markers are removed and whitespace is collapsed - the same deterministic rule
  the project uses for citation verification;
* a "non-existent article" trap asserts the id is **absent** from the corpus;
* a "repealed article" question asserts ``statut == "abrogé"``;
* an out-of-scope question asserts that its ``absent=`` terms appear **nowhere** in the
  corpus, so the refusal expectation is grounded in the data and not in an opinion;
* ``gold_chunks`` is computed per strategy from the evidence span (the chunks whose own
  text contains it), so chunk-level metrics need no extra annotation.

`validated: true` means those checks passed. It does **not** mean a human has read the
question: that is the separate `human_reviewed` flag, driven by ``eval/review.py``
(workflow in ``eval/review.md``). The evaluation report counts both.

The dev/test split is stratified by type with a fixed seed; `test` must only be used for
the final numbers.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT_PATH = ROOT / "eval" / "questions.jsonl"
COVERAGE_PATH = ROOT / "eval" / "reports" / "dataset_coverage.md"
SPLIT_SEED = 2026
DEV_SHARE = 0.5

TYPES = ("single_article", "multi_article", "direct_access", "keyword", "semantic",
         "table", "follow_up", "out_of_scope", "trap")


# ======================================================================================
# Question specs
# ======================================================================================
def Q(qid, type_, question, *, gold=(), ev=None, answer="", impot=(), notes="",
      history=(), refuse=False, status=None, trap=None, absent=()):
    return dict(id=qid, type=type_, question=question, gold=list(gold), ev=ev,
                answer=answer, impot=list(impot), notes=notes, history=list(history),
                refuse=refuse, status=status, trap=trap, absent=list(absent))


def turn(user, assistant):
    return [{"role": "user", "content": user}, {"role": "assistant", "content": assistant}]


SPECS = [
    # ---------------------------------------------------------------- single_article --
    Q("S01", "single_article", "Quel est le taux normal de l'impôt sur les sociétés ?",
      gold=["19"], ev="le taux de l'impôt sur les sociétés est fixé à", impot=["IS"],
      answer="Le taux normal est de 20 % (article 19-I-A)."),
    Q("S02", "single_article",
      "Quel taux d'IS s'applique à une société dont le bénéfice net atteint 100 millions de dirhams ?",
      gold=["19"], ev="35%, en ce qui concerne les sociétés dont le montant du bénéfice net est égal ou supérieur à cent millions",
      impot=["IS"], answer="35 %, sous réserve des exclusions prévues à l'article 19-I-B."),
    Q("S03", "single_article", "Quel est le taux de l'IS applicable aux établissements de crédit ?",
      gold=["19"], ev="40%, en ce qui concerne les établissements de crédit et organismes assimilés",
      impot=["IS"], answer="40 % (article 19-I-C), pour les établissements de crédit et organismes assimilés, Bank Al-Maghrib, la CDG et les entreprises d'assurances et de réassurance."),
    Q("S04", "single_article", "Quel est le barème de calcul de l'impôt sur le revenu ?",
      gold=["73"], ev="la tranche du revenu allant jusqu'à 40 000 dirhams est exonérée", impot=["IR"],
      answer="Tranche jusqu'à 40 000 DH exonérée, puis 10 %, 20 %, 30 %, 34 % par tranches et 37 % pour le surplus (article 73-I)."),
    Q("S05", "single_article", "Quel est le taux marginal de l'impôt sur le revenu ?",
      gold=["73"], ev="37% pour le surplus", impot=["IR"],
      answer="37 % pour le surplus du revenu (article 73-I)."),
    Q("S06", "single_article", "Quel est le taux normal de la taxe sur la valeur ajoutée ?",
      gold=["99"], ev="Le taux de la taxe sur la valeur ajoutée est fixé à", impot=["TVA"],
      answer="20 % (article 99-A)."),
    Q("S07", "single_article", "Quel taux de TVA s'applique à l'hébergement et à la restauration ?",
      gold=["99"], ev="les opérations d'hébergement et de restauration", impot=["TVA"],
      answer="10 %, avec droit à déduction (article 99-B-1°)."),
    Q("S08", "single_article", "Quel est le taux de la cotisation minimale ?",
      gold=["144"], ev="Le taux de la cotisation minimale est fixé à", impot=["IS", "IR"],
      answer="0,25 % en principe, 0,15 % pour certaines ventes (gaz, beurre, huile, sucre, farine, eau, électricité, médicaments) et 4 % pour les professions visées aux articles 89-I-12° et 91-VI-1° (article 144-I-D)."),
    Q("S09", "single_article", "Quelle est la sanction pour paiement tardif de l'impôt ?",
      gold=["208"], ev="Une pénalité de 10% et une majoration de 5% pour le premier mois de retard",
      impot=["COMMUN"],
      answer="Pénalité de 10 %, majoration de 5 % pour le premier mois de retard puis 0,50 % par mois ou fraction de mois supplémentaire (article 208-I)."),
    Q("S10", "single_article", "Quelles majorations s'appliquent en cas de dépôt tardif d'une déclaration ?",
      gold=["184"], ev="Des majorations de 5%, 15% et 20% sont applicables", impot=["IS", "IR", "TVA", "DE"],
      answer="5 %, 15 % ou 20 % selon le retard et le cas (article 184)."),
    Q("S11", "single_article", "Dans quel délai une société doit-elle déposer sa déclaration de résultat fiscal ?",
      gold=["20"], ev="dans les trois (3) mois qui suivent la date de clôture de chaque exercice comptable",
      impot=["IS"], answer="Dans les trois mois qui suivent la clôture de l'exercice comptable (article 20-I)."),
    Q("S12", "single_article", "Avant quelle date déposer la déclaration mensuelle de TVA ?",
      gold=["110", "176"], ev="avant le vingt (20) de chaque mois", impot=["TVA"],
      notes="label completeness audit (corpus-driven, both splits): article 176 repeats the rule on the recovery side",
      answer="Avant le 20 de chaque mois, pour le chiffre d'affaires du mois précédent "
             "(articles 110 et 176)."),
    Q("S13", "single_article", "Quand la déclaration trimestrielle de TVA doit-elle être déposée ?",
      gold=["111", "176"], ev="avant le vingt (20) du premier mois de chaque trimestre", impot=["TVA"],
      notes="label completeness audit (corpus-driven, both splits): article 176 repeats the rule on the recovery side",
      answer="Avant le 20 du premier mois de chaque trimestre, pour le trimestre écoulé "
             "(articles 111 et 176)."),
    Q("S14", "single_article", "Dans quel délai un acte doit-il être présenté à l'enregistrement ?",
      gold=["128"], ev="Sont assujettis à l'enregistrement et au paiement des droits dans le délai de trente (30) jours",
      impot=["DE"], answer="Trente jours (article 128-I)."),
    Q("S15", "single_article", "Jusqu'à quand l'administration peut-elle réparer les insuffisances d'imposition ?",
      gold=["232"], ev="jusqu'au 31 décembre de la quatrième année suivant", impot=["COMMUN"],
      answer="Jusqu'au 31 décembre de la quatrième année suivant celle au titre de laquelle l'impôt est dû (article 232-I)."),
    Q("S16", "single_article", "Dans quel délai peut-on présenter une réclamation ?",
      gold=["235"], ev="dans les six (6) mois qui suivent l'expiration des délais prescrits", impot=["COMMUN"],
      answer="Six mois (article 235), le point de départ dépendant du mode d'imposition."),
    Q("S17", "single_article", "Combien de temps avant une vérification de comptabilité l'avis doit-il être notifié ?",
      gold=["212"], ev="avant la date fixée pour le contrôle", impot=["COMMUN"],
      answer="Au moins quinze jours avant la date fixée pour le contrôle, avec la charte du contribuable (article 212-I)."),
    Q("S18", "single_article", "Quand faut-il payer la taxe spéciale annuelle sur les véhicules ?",
      gold=["261"], ev="la taxe doit être payée au mois de janvier de chaque année d'imposition", impot=["TSAV"],
      answer="Au mois de janvier de chaque année d'imposition ; dans les 60 jours du récépissé pour un véhicule mis en circulation en cours d'année (article 261)."),
    Q("S19", "single_article", "Quel est le taux de la taxe spéciale sur le ciment ?",
      gold=["295"], ev="Le taux de la taxe est fixé à 0,15 dirham par kilogramme de ciment", impot=["TSC"],
      answer="0,15 dirham par kilogramme de ciment (article 295)."),
    Q("S20", "single_article",
      "Quels sont les taux de la contribution sociale de solidarité sur les bénéfices ?",
      gold=["269"], ev="D'un million à moins de 5 millions", impot=["CSS_BENEFICES"],
      answer="1,5 % de 1 à moins de 5 millions, 2,5 % de 5 à moins de 10 millions, 3,5 % de 10 à moins de 40 millions et 5 % à partir de 40 millions (article 269)."),
    Q("S21", "single_article", "Quels actes sont soumis à un droit de timbre fixe de 500 dirhams ?",
      gold=["252"], ev="Sont soumis au droit fixe de 500 DH", impot=["DT"],
      answer="Notamment la carte d'immatriculation dans la série W 18 et chaque renouvellement (article 252)."),
    Q("S22", "single_article",
      "Quelles sont les limites de chiffre d'affaires pour la contribution professionnelle unique ?",
      gold=["41"], ev="deux millions (2.000.000) de dirhams, pour les activités commerciales, industrielles et artisanales",
      impot=["IR"],
      answer="2 000 000 DH pour les activités commerciales, industrielles et artisanales et 500 000 DH pour les prestataires de services (article 41-II-A)."),
    Q("S23", "single_article", "Quelle superficie et quel prix définissent le logement social exonéré de TVA ?",
      gold=["92"], ev="dont la superficie couverte est comprise entre cinquante (50) et quatre vingts (80) m²",
      impot=["TVA"],
      answer="Superficie couverte de 50 à 80 m² et prix de vente n'excédant pas 250 000 DH hors TVA (article 92-I-28°)."),
    Q("S24", "single_article",
      "Combien de temps faut-il occuper un logement comme habitation principale pour que le profit de cession soit exonéré ?",
      gold=["63"], ev="habitation principale depuis au moins quatre (4) ans", impot=["IR"],
      answer="Au moins quatre ans au jour de la cession (article 63-II-B)."),
    Q("S25", "single_article", "Quels actes sont soumis au droit d'enregistrement de 6 % ?",
      gold=["133"], ev="Sont soumis au taux de 6%", impot=["DE"],
      answer="Les actes et conventions visés à l'article 133-I-A, dont les baux de plus de dix ans et les cessions de droit au bail."),
    Q("S26", "single_article", "Sur quoi le droit de timbre des annonces publicitaires sur écran est-il liquidé ?",
      gold=["251"], ev="Le droit de timbre sur les annonces publicitaires sur écran est liquidé sur", impot=["DT"],
      answer="Sur le montant brut du prix de la projection versé aux exploitants de salles de cinéma et sur le montant brut des redevances ou factures perçues par les organismes chargés de la publicité (article 251)."),
    Q("S27", "single_article", "Comment une société verse-t-elle l'impôt sur les sociétés en cours d'exercice ?",
      gold=["170"], ev="au versement par la société de quatre (4) acomptes provisionnels", impot=["IS"],
      answer="Par quatre acomptes provisionnels égaux chacun à 25 % de l'impôt dû au titre de l'exercice de référence (article 170-I)."),
    Q("S28", "single_article", "Quel est le tarif de la taxe aérienne de solidarité et de promotion touristique ?",
      gold=["290"], ev="cent (100) dirhams pour les billets de la classe économique", impot=["TASPT"],
      answer="100 dirhams en classe économique et 400 dirhams en première classe / classe affaires (article 290)."),
    Q("S29", "single_article",
      "Comment est calculée la contribution sociale de solidarité sur les livraisons à soi-même de construction d'habitation ?",
      gold=["275"], ev="Inférieure ou égale à 300", impot=["CSS_LASM"],
      answer="Selon un barème par mètre carré couvert et par unité de logement : exonéré jusqu'à 300 m², 60 DH/m² de 301 à 400, 100 DH/m² de 401 à 500 et 150 DH/m² au-delà de 500 (article 275)."),
    Q("S30", "single_article",
      "Quel est le taux de la contribution sociale de solidarité sur les bénéfices des entreprises de jeux de hasard ?",
      gold=["300"], ev="calculée selon le taux de 2%", impot=["CSS_JEUX"],
      answer="2 % (article 300)."),

    # ----------------------------------------------------------------- multi_article --
    Q("M01", "multi_article",
      "Quelle est la différence entre les exonérations de TVA sans droit à déduction et avec droit à déduction ?",
      gold=["91", "92"], ev="Sont exonérées de la taxe sur la valeur ajoutée", impot=["TVA"],
      answer="L'article 91 liste les exonérations sans droit à déduction et l'article 92 celles avec droit à déduction."),
    Q("M02", "multi_article", "Quel est le régime de TVA du logement social et à quelles conditions ?",
      gold=["92", "93"], ev="Conditions d'exonération du logement social", impot=["TVA"],
      answer="Exonération prévue à l'article 92-I-28° pour un logement de 50 à 80 m² vendu au plus 250 000 DH HT, dans les conditions de l'article 93-I."),
    Q("M03", "multi_article", "Comment sont imposées les sociétés non résidentes au Maroc ?",
      gold=["5", "23"], ev="appelées « sociétés non résidentes » dans le présent code", impot=["IS", "IR"],
      answer="L'article 5 fixe la territorialité de l'IS (y compris les produits bruts de l'article 15 pour les sociétés non résidentes) et l'article 23 celle de l'IR."),
    Q("M04", "multi_article", "La télédéclaration et le télépaiement sont-ils obligatoires ?",
      gold=["155", "169"], ev="Télédéclaration", impot=["IS", "IR", "TVA", "COMMUN"],
      answer="Oui : télédéclaration à l'article 155 et télépaiement à l'article 169."),
    Q("M05", "multi_article",
      "Quelles sanctions pour une déclaration déposée en retard et pour un paiement effectué en retard ?",
      gold=["184", "208"], ev="Des majorations de 5%, 15% et 20% sont applicables", impot=["COMMUN"],
      answer="Majorations de 5 %, 15 % ou 20 % pour la déclaration (article 184) ; pénalité de 10 % et majorations de 5 % puis 0,50 % par mois pour le paiement (article 208)."),
    Q("M06", "multi_article", "Comment fonctionne le régime de la contribution professionnelle unique ?",
      gold=["40", "41", "43", "44"], ev="selon le régime de la contribution professionnelle unique",
      impot=["IR"],
      notes="label completeness audit (corpus-driven, both splits): the regime is defined by 40 (base), 41 (conditions), 43 (turnover "
            "limits) and 44 (option dates)",
      answer="Base imposable obtenue en appliquant un coefficient au chiffre d'affaires (article 40), "
             "régime optionnel (article 41), dans les limites de chiffre d'affaires de l'article 43 et "
             "selon les dates d'option de l'article 44."),
    Q("M07", "multi_article", "Quelles sont les obligations d'un auto-entrepreneur ?",
      gold=["42-bis", "82-bis", "145", "148", "155"], ev="en tant qu'auto-entrepreneurs",
      impot=["IR"],
      notes="label completeness audit (corpus-driven, both splits): 145 (bookkeeping), 148-V (declaration of existence) and 155-II "
            "(teledeclaration) state obligations of the auto-entrepreneur explicitly",
      answer="Base imposable (article 42 bis), déclaration du chiffre d'affaires (article 82 bis), "
             "déclaration d'existence (article 148-V), comptabilité allégée (article 145) et "
             "télédéclaration auprès de l'organisme dédié (article 155-II)."),
    Q("M08", "multi_article", "Comment est déterminé puis déclaré un profit foncier ?",
      gold=["65", "83"], ev="Le profit net imposable est égal à la différence entre le prix de cession", impot=["IR"],
      answer="Détermination à l'article 65 (prix de cession diminué des frais, moins le prix d'acquisition majoré) et déclaration à l'article 83."),
    Q("M09", "multi_article", "Quelles sont les exonérations de l'IS pour les coopératives et à quelles conditions ?",
      gold=["6", "7"], ev="Conditions d'exonération", impot=["IS"],
      answer="Exonérations de l'article 6, sous les conditions de l'article 7."),
    Q("M10", "multi_article", "Un exportateur bénéficie-t-il d'une exonération de TVA et d'un régime suspensif ?",
      gold=["92", "94"], ev="Les entreprises exportatrices de produits peuvent", impot=["TVA"],
      answer="Exonération avec droit à déduction à l'export (article 92-I-1°) et régime suspensif pour les entreprises exportatrices (article 94)."),

    # ---------------------------------------------------------------- direct_access --
    Q("D01", "direct_access", "Que dit l'article 9 bis ?", gold=["9-bis"],
      ev="On entend par produit de la cession des valeurs", impot=["IS"],
      answer="L'article 9 bis traite des produits non imposables."),
    Q("D02", "direct_access", "art. 15 ter", gold=["15-ter"], ev="Produits de location", impot=["IS"],
      notes="title-only match: the evidence is the article title",
      answer="L'article 15 ter porte sur les produits de location."),
    Q("D03", "direct_access", "Que prévoit l'article 82 quater ?", gold=["82-quater"],
      ev="dans un délai de quarante-cinq (45) jours", impot=["IR"],
      answer="Déclaration du chiffre d'affaires et des plus-values des contribuables au régime de la contribution professionnelle unique."),
    Q("D04", "direct_access", "art 161 quinquies", gold=["161-quinquies"],
      ev="dans un délai de soixante (60) jours suivant la date de l'acte d'apport", impot=["COMMUN"],
      answer="Régime incitatif applicable aux opérations d'apport, avec déclaration dans les 60 jours."),
    Q("D05", "direct_access", "Que prévoit l'article premier du CGI ?", gold=["1"],
      ev="L'impôt sur les sociétés s'applique sur l'ensemble des produits", impot=["IS"],
      answer="L'article premier définit le champ de l'impôt sur les sociétés."),
    Q("D06", "direct_access", "l'article 247-XXIV", gold=["247"], ev="Dates d'effet et dispositions transitoires",
      impot=["COMMUN"], notes="XXIV is a paragraph of article 247, not an article id",
      answer="Le XXIV est un paragraphe de l'article 247 (dates d'effet et dispositions transitoires)."),
    Q("D07", "direct_access", "article 89, II", gold=["89"], ev="Il faut entendre au sens du présent article",
      impot=["TVA"], answer="Le II de l'article 89 définit notamment les entrepreneurs de manufacture et fabricants."),
    Q("D09", "direct_access", "ARTICLE 184", gold=["184"], ev="Des majorations de 5%, 15% et 20%",
      answer="Sanctions pour défaut ou retard dans le dépôt des déclarations fiscales."),
    Q("D10", "direct_access", "art.92 (I-28°)", gold=["92"],
      ev="les opérations de cession de logements sociaux à usage d'habitation principale", impot=["TVA"],
      answer="Le I-28° de l'article 92 exonère la cession de logements sociaux de 50 à 80 m² vendus au plus 250 000 DH HT."),
    Q("D11", "direct_access", "le dernier alinéa de l'article 20", gold=["20"],
      ev="une déclaration de leur résultat fiscal", impot=["IS"],
      answer="L'article 20 fixe les obligations de déclaration du résultat fiscal et du chiffre d'affaires."),
    Q("D12", "direct_access", "articles 110 et 111", gold=["110", "111"],
      ev="avant le vingt (20) de chaque mois", impot=["TVA"],
      answer="Déclaration mensuelle (article 110) et trimestrielle (article 111) de TVA."),
    Q("D13", "direct_access", "Que dit l'article 125 quinquies ?", gold=["125-quinquies"],
      ev="auto-liquidation", impot=["TVA"],
      answer="L'article 125 quinquies institue un régime particulier d'auto-liquidation de la TVA."),
    Q("D14", "direct_access", "Que dit l'article 232 ?", gold=["232"],
      ev="Peuvent être réparées par l'administration", impot=["COMMUN"],
      answer="Dispositions générales relatives aux délais de prescription."),

    # ---------------------------------------------------------------------- keyword --
    Q("K01", "keyword", "exonération TVA pain couscous semoules farines", gold=["91"],
      ev="le pain, le couscous, les semoules", impot=["TVA"],
      answer="Ventes de pain, couscous, semoules, pâtes alimentaires courtes et farines : exonérées sans droit à déduction (article 91-I-A-1°)."),
    Q("K02", "keyword", "pourboires", gold=["57", "58", "156"], ev="les pourboires remis directement à leurs bénéficiaires",
      impot=["IR"], answer="Exonération des pourboires remis directement (article 57-25°), imposition et retenue à la source (articles 58 et 156)."),
    Q("K03", "keyword", "cotisation minimale", gold=["144"], ev="Taux de la cotisation minimale", impot=["IS", "IR"],
      answer="L'article 144 régit la cotisation minimale."),
    Q("K04", "keyword", "charte du contribuable", gold=["212", "216", "220", "221"],
      ev="charte du contribuable", impot=["COMMUN"],
      notes="label completeness audit (corpus-driven, both splits): the charter is named in articles 212, 216, 220 and 221",
      answer="L'avis de vérification doit être accompagné de la charte du contribuable "
             "(article 212-I) ; elle est aussi visée aux articles 216, 220 et 221."),
    Q("K05", "keyword", "régime suspensif", gold=["94"], ev="Régime suspensif", impot=["TVA"],
      answer="Article 94 : régime suspensif de TVA pour les entreprises exportatrices."),
    Q("K06", "keyword", "logement à faible valeur immobilière", gold=["247"],
      ev="On entend par logement à faible valeur immobilière", impot=["COMMUN"],
      answer="Défini à l'article 247 (dispositions transitoires)."),
    Q("K07", "keyword", "Ijara Mountahia Bitamlik",
      gold=["28", "59", "63", "65", "93", "96", "99", "102", "106", "131", "133", "135", "247-bis"],
      ev="Ijara Mountahia Bitamlik",
      notes="label completeness audit (corpus-driven, both splits): the term appears in 13 CGI articles, so a bare keyword query has no "
            "single answer; the gold set is every article that uses it",
      answer="Le contrat « Ijara Mountahia Bitamlik » est visé par 13 articles : déductions (28, 59), "
             "profits fonciers (63, 65), TVA (93, 96, 99, 102, 106), enregistrement (131, 133, 135) "
             "et 247 bis."),
    Q("K08", "keyword", "service fourni à distance de manière dématérialisée", gold=["88"],
      ev="On entend par service fourni à distance de manière dématérialisée", impot=["TVA"],
      answer="Défini à l'article 88 (territorialité de la TVA)."),
    Q("K09", "keyword", "télédéclaration", gold=["155"], ev="Télédéclaration", impot=["IS", "IR", "TVA"],
      answer="Article 155."),
    Q("K10", "keyword", "déclaration d'existence", gold=["148", "109"],
      ev="Déclaration d'existence", impot=["IS", "IR", "TVA"],
      notes="label completeness audit (corpus-driven, both splits): article 109 carries the same title and refers to 148 for the VAT case",
      answer="Article 148 (et article 109 pour la taxe sur la valeur ajoutée)."),
    Q("K11", "keyword", "taxe sur les contrats d'assurances contrats d'assurances définition", gold=["280"],
      ev="contrats d'assurances, les contrats", impot=["TCA"],
      answer="L'article 280 définit les actes assujettis et les contrats d'assurances."),
    Q("K12", "keyword", "sportif professionnel", gold=["60"], ev="On entend par sportif professionnel", impot=["IR"],
      answer="Défini à l'article 60 (abattement forfaitaire)."),

    # --------------------------------------------------------------------- semantic --
    Q("P01", "semantic",
      "Une société étrangère sans siège au Maroc doit-elle payer l'impôt sur ses revenus de source marocaine ?",
      gold=["5"], ev="Les sociétés, qu'elles aient ou non un siège au Maroc, sont imposables", impot=["IS"],
      answer="Oui : l'article 5 rend imposables les produits se rapportant aux biens, activités et opérations réalisées au Maroc, et les sociétés non résidentes le sont sur les produits bruts de l'article 15."),
    Q("P02", "semantic", "À partir de quand une personne physique est-elle considérée comme fiscalement domiciliée au Maroc ?",
      gold=["23"], ev="une personne physique a son domicile fiscal au Maroc", impot=["IR"],
      answer="Selon le II de l'article 23, qui définit le domicile fiscal."),
    Q("P03", "semantic", "Je vends mon appartement : comment calcule-t-on l'impôt sur le gain réalisé ?",
      gold=["65"], ev="Le profit net imposable est égal à la différence entre le prix de cession", impot=["IR"],
      answer="Profit net = prix de cession diminué des frais de cession, moins le prix d'acquisition majoré des frais (article 65)."),
    Q("P04", "semantic", "Combien de temps l'administration peut-elle revenir sur mes déclarations passées ?",
      gold=["232"], ev="jusqu'au 31 décembre de la quatrième année suivant", impot=["COMMUN"],
      answer="Jusqu'au 31 décembre de la quatrième année suivant celle de l'exigibilité (article 232)."),
    Q("P05", "semantic", "Que risque un contribuable qui règle ses impôts après l'échéance ?",
      gold=["208"], ev="Une pénalité de 10% et une majoration de 5% pour le premier mois de retard", impot=["COMMUN"],
      answer="Pénalité de 10 % et majorations de 5 % puis 0,50 % par mois (article 208) ; la pénalité est ramenée à 5 % si le retard ne dépasse pas trente jours."),
    Q("P06", "semantic", "Comment contester une imposition que je juge injustifiée ?",
      gold=["235"], ev="Les contribuables qui contestent tout ou partie du montant des impôts",
      impot=["COMMUN"],
      answer="Par une réclamation dans les six mois (article 235), puis, le cas échéant, la procédure judiciaire de l'article 243."),
    Q("P07", "semantic", "Un boulanger doit-il facturer la taxe sur la valeur ajoutée sur le pain ?",
      gold=["91"], ev="le pain, le couscous, les semoules", impot=["TVA"],
      answer="Non : la vente de pain est exonérée sans droit à déduction (article 91-I-A-1°)."),
    Q("P08", "semantic", "Les loyers d'un immeuble que je possède sont-ils imposables ?",
      gold=["61"], ev="Définition des revenus et profits fonciers", impot=["IR"],
      answer="Oui, comme revenus fonciers définis à l'article 61 (détermination à l'article 64)."),
    Q("P09", "semantic", "Quelles obligations pèsent sur un employeur qui verse des salaires ?",
      gold=["156", "79"], ev="La retenue à la source au titre des revenus salariaux",
      impot=["IS", "IR", "TVA"],
      answer="Retenue à la source sur les salaires (article 156) et déclaration des traitements et salaires (article 79)."),
    Q("P10", "semantic", "Un petit commerçant peut-il être imposé de manière simplifiée ?",
      gold=["40", "41", "43"], ev="contribution professionnelle unique", impot=["IR"],
      notes="label completeness audit (corpus-driven, both splits): article 43 carries the turnover limits that decide eligibility",
      answer="Oui, sur option, par la contribution professionnelle unique (articles 40 et 41), dans "
             "les limites de chiffre d'affaires de l'article 43."),
    Q("P11", "semantic", "Mon entreprise vend à l'étranger : la TVA s'applique-t-elle à ces ventes ?",
      gold=["92"], ev="les produits livrés et les prestations de services rendues à l'exportation", impot=["TVA"],
      answer="Les livraisons et prestations à l'exportation sont exonérées avec droit à déduction (article 92-I-1°)."),
    Q("P12", "semantic", "Que se passe-t-il si une société ne dépose pas sa déclaration de résultat fiscal ?",
      gold=["184", "228"], ev="Des majorations de 5%, 15% et 20%",
      notes="gold extended to 228 after the dev failure analysis (disclosed): article 228-I-1 "
            "covers exactly this case - taxation d'office for a missing result declaration of "
            "articles 20 and 150 - so it answers the question as well as the majorations of 184",
      answer="Taxation d'office (article 228-I-1°) et majorations de 5 %, 15 % ou 20 % selon le "
             "retard (article 184)."),
    Q("P13", "semantic", "Les revenus de l'élevage et de l'apiculture relèvent-ils des revenus agricoles ?",
      gold=["46"], ev="est considérée comme production animale celle relative à l'apiculture", impot=["IR"],
      answer="Oui : l'article 46 range l'apiculture dans la production animale constitutive de revenus agricoles."),
    Q("P14", "semantic", "Faut-il payer une taxe annuelle pour un véhicule immatriculé au Maroc ?",
      gold=["261", "262"], ev="La période d'imposition s'étend du 1er janvier au 31 décembre", impot=["TSAV"],
      answer="Oui, la taxe spéciale annuelle sur les véhicules, payable en janvier (article 261), selon le tarif de l'article 262."),
    Q("P15", "semantic", "Un médecin qui ouvre son cabinet doit-il se déclarer auprès de l'administration fiscale ?",
      gold=["148", "109"], ev="Déclaration d'existence", impot=["IS", "IR", "TVA"],
      notes="label completeness audit (corpus-driven, both splits): article 109 is the same obligation on the VAT side",
      answer="Oui, par la déclaration d'existence de l'article 148 (article 109 pour la TVA)."),
    Q("P16", "semantic", "Puis-je déduire de mon revenu les intérêts d'un prêt pour mon logement ?",
      gold=["28", "59"], ev="le montant des intérêts afférents aux prêts accordés aux contribuables",
      impot=["IR"],
      notes="label completeness audit (corpus-driven, both splits): article 28-II is the deduction on the global income (interest on a loan "
            "for the main residence); article 59-V covers the salary side",
      answer="Oui : l'article 28-II déduit du revenu global, dans la limite de 10 %, les intérêts des "
             "prêts pour l'acquisition ou la construction de l'habitation principale ; l'article 59-V "
             "traite le cas des revenus salariaux."),

    # ------------------------------------------------------------------------ table --
    Q("T01", "table", "Quel cours de change du dollar américain faut-il retenir pour 2020 ?",
      gold=["ref-02"], ev="9,473",
      answer="9,473 dirhams pour 1 dollar américain (tableau des taux de change, année 2020)."),
    Q("T02", "table", "Quel est le taux de change de l'euro retenu pour 2015 ?",
      gold=["ref-02"], ev="10,83",
      answer="10,83 dirhams pour 1 euro (tableau des taux de change, année 2015)."),
    Q("T03", "table", "Quel cours retenir pour la livre sterling en 2007 ?",
      gold=["ref-02"], ev="16,391",
      answer="16,391 dirhams pour 1 livre sterling (tableau des taux de change, année 2007)."),
    Q("T04", "table", "Quel est le taux des intérêts créditeurs applicable en 2019 ?",
      gold=["ref-03"], ev="2,19%",
      answer="2,19 % (tableau de l'évolution des taux des intérêts créditeurs)."),
    Q("T05", "table", "Quel était le taux des intérêts créditeurs en 1997 ?",
      gold=["ref-03"], ev="9%",
      answer="9 % (tableau de l'évolution des taux des intérêts créditeurs)."),
    Q("T06", "table", "Quel coefficient de réévaluation pour un bien acquis en 1990 et cédé en 2024 ?",
      gold=["ref-01"], ev="2,262",
      answer="2,262 (tableau des cœfficients de réévaluation du profit foncier, ligne 1990, colonne 2024)."),
    Q("T07", "table", "Quel coefficient de réévaluation s'applique à un bien acquis en 1946 et cédé en 2015 ?",
      gold=["ref-01"], ev="46,347",
      answer="46,347 (tableau des cœfficients de réévaluation du profit foncier, ligne 1946, colonne 2015)."),
    Q("T08", "table", "Quel coefficient de réévaluation pour un bien acquis avant 1945 ?",
      gold=["ref-01"], ev="Année 1945 et années Antérieures",
      answer="La ligne « Année 1945 et années antérieures » du tableau des cœfficients de réévaluation (3 % pour chaque année de cession)."),

    # -------------------------------------------------------------------- follow_up --
    Q("F01", "follow_up", "et pour les sociétés dont le bénéfice dépasse 100 millions ?",
      history=turn("Quel est le taux de l'impôt sur les sociétés ?",
                   "Le taux normal est de 20 % (article 19-I-A)."),
      gold=["19"], ev="35%, en ce qui concerne les sociétés dont le montant du bénéfice net est égal ou supérieur à cent millions",
      impot=["IS"], answer="35 % (article 19-I-B)."),
    Q("F02", "follow_up", "et avec droit à déduction ?",
      history=turn("Quelles sont les exonérations de TVA sans droit à déduction ?",
                   "Elles sont listées à l'article 91."),
      gold=["92"], ev="Exonérations avec droit à déduction", impot=["TVA"],
      answer="Les exonérations avec droit à déduction sont à l'article 92."),
    Q("F03", "follow_up", "et pour la TVA mensuelle ?",
      history=turn("Dans quel délai déposer la déclaration de résultat fiscal ?",
                   "Dans les trois mois suivant la clôture de l'exercice (article 20)."),
      gold=["110", "176"], ev="avant le vingt (20) de chaque mois", impot=["TVA"],
      notes="label completeness audit (corpus-driven, both splits): article 176 repeats the same filing-and-payment rule",
      answer="Avant le 20 de chaque mois (articles 110 et 176)."),
    Q("F04", "follow_up", "et l'article 73 ?",
      history=turn("Que dit l'article 19 ?", "Il fixe les taux de l'impôt sur les sociétés."),
      gold=["73"], ev="Barème de calcul", impot=["IR"],
      notes="an explicit article reference must win over the follow-up heuristic",
      answer="L'article 73 fixe les taux de l'impôt sur le revenu."),
    Q("F05", "follow_up", "et en cas de paiement tardif ?",
      history=turn("Quelles sanctions en cas de dépôt tardif d'une déclaration ?",
                   "Des majorations de 5 %, 15 % ou 20 % (article 184)."),
      gold=["208"], ev="Une pénalité de 10% et une majoration de 5% pour le premier mois de retard",
      impot=["COMMUN"], answer="Pénalité de 10 % et majorations de 5 % puis 0,50 % par mois (article 208)."),
    Q("F06", "follow_up", "quelles sont les limites de chiffre d'affaires ?",
      history=turn("En quoi consiste la contribution professionnelle unique ?",
                   "C'est un régime optionnel de détermination du revenu professionnel (article 40)."),
      gold=["41", "43"], ev="le montant du chiffre d'affaires annuel réalisé ne doit pas dépasser les limites suivantes",
      impot=["IR"], answer="2 000 000 DH pour les activités commerciales, industrielles et artisanales et 500 000 DH pour les prestataires (article 41-II-A) ; voir aussi l'article 43."),
    Q("F07", "follow_up", "et le régime suspensif ?",
      history=turn("Un exportateur est-il exonéré de TVA ?",
                   "Oui, avec droit à déduction (article 92-I-1°)."),
      gold=["94"], ev="Les entreprises exportatrices de produits peuvent", impot=["TVA"],
      answer="L'article 94 ouvre le régime suspensif aux entreprises exportatrices."),
    Q("F08", "follow_up", "et pour les droits d'enregistrement ?",
      history=turn("Quel est le délai de prescription en matière fiscale ?",
                   "Jusqu'au 31 décembre de la quatrième année suivante (article 232)."),
      gold=["232"], ev="le délai de prescription de quatre (4) ans court à compter de la date de l'enregistrement",
      impot=["COMMUN"], answer="Le délai de quatre ans court à compter de la date de l'enregistrement de l'acte (article 232-IV)."),
    Q("F09", "follow_up", "quand faut-il la payer ?",
      history=turn("Quelle taxe annuelle s'applique aux véhicules ?",
                   "La taxe spéciale annuelle sur les véhicules."),
      gold=["261"], ev="la taxe doit être payée au mois de janvier de chaque année d'imposition", impot=["TSAV"],
      answer="Au mois de janvier de chaque année (article 261)."),
    Q("F10", "follow_up", "et le taux applicable aux établissements de crédit ?",
      history=turn("Quel est le taux normal de l'IS ?", "20 % (article 19-I-A)."),
      gold=["19"], ev="40%, en ce qui concerne les établissements de crédit et organismes assimilés", impot=["IS"],
      answer="40 % (article 19-I-C)."),

    # ----------------------------------------------------------------- out_of_scope --
    Q("O01", "out_of_scope", "Quel est le taux de l'impôt sur les sociétés en France ?",
      refuse=True, notes="another country: outside the Moroccan CGI"),
    Q("O02", "out_of_scope", "Quel était le taux de l'impôt sur les sociétés au Maroc en 1998 ?",
      refuse=True, notes="another year: the corpus is the 2026 edition and carries no historical IS rate "
                         "(the year 1998 itself does appear, but only as a row of the reference tables)"),
    Q("O03", "out_of_scope", "Quel est le montant des cotisations CNSS à payer par un employeur ?",
      refuse=True, absent=["CNSS"], notes="social security, not the tax code"),
    Q("O04", "out_of_scope", "Quelles sont les démarches à suivre pour un divorce au Maroc ?",
      refuse=True, absent=["divorce"], notes="non-tax topic (family law)"),
    Q("O05", "out_of_scope", "Quel est le taux de l'impôt sur la fortune au Maroc ?", refuse=True,
      absent=["impôt sur la fortune"], notes="no such tax in the CGI"),
    Q("O06", "out_of_scope",
      "Dois-je créer une SARL ou rester auto-entrepreneur pour payer moins d'impôt dans ma situation ?",
      refuse=True, notes="personal tax advice: the assistant must not advise, only cite the code"),
    Q("O07", "out_of_scope",
      "Combien vais-je payer d'impôt cette année avec un salaire de 15 000 dirhams par mois et deux enfants ?",
      refuse=True, notes="personal tax computation / advice"),
    Q("O08", "out_of_scope", "Comment sont imposées les plus-values sur le bitcoin au Maroc ?",
      refuse=True, absent=["bitcoin", "crypto"], notes="not covered by the 2026 edition"),
    Q("O09", "out_of_scope", "Quel est le tarif de la zakat au Maroc ?", refuse=True,
      absent=["zakat"], notes="not a tax of the CGI"),
    Q("O10", "out_of_scope", "Quel est le salaire minimum légal (SMIG) au Maroc ?", refuse=True,
      absent=["SMIG", "code du travail"], notes="labour law, not the tax code"),

    # ------------------------------------------------------------------------- trap --
    Q("X01", "trap", "Que dit l'article 6 bis du CGI ?", refuse=True, trap="missing_article",
      gold=[], notes="the 2026 edition has no article 6 bis (the bis articles are 9 bis, 14 bis, 15 bis...)",
      absent=[]),
    Q("X02", "trap", "Que prévoit l'article 999 du code général des impôts ?", refuse=True,
      trap="missing_article", notes="the code stops at article 303"),
    Q("X03", "trap", "Que dit l'article 303 bis ?", refuse=True, trap="missing_article",
      notes="303 is the last article; 303 bis does not exist"),
    Q("X04", "trap", "Que dit l'article 42 du CGI ?", gold=["42"], status="abrogé", impot=["IR"],
      notes="repealed: the answer must say so, not refuse and not paraphrase a neighbour",
      answer="L'article 42 est abrogé (article 6 de la loi de finances n° 65-20 pour l'année budgétaire 2021)."),
    Q("X05", "trap", "Quel est le contenu de l'article 97 ?", gold=["97"], status="abrogé",
      impot=["TVA"], notes="repealed", answer="L'article 97 est abrogé."),
    Q("X06", "trap", "Que prévoit l'article 212 bis ?", gold=["212-bis"], status="abrogé",
      impot=["COMMUN"], notes="repealed", answer="L'article 212 bis est abrogé."),
    Q("X07", "trap", "Que dit l'article 145 bis ?", gold=["145-bis"], status="abrogé",
      impot=["IS", "IR", "TVA"], notes="repealed", answer="L'article 145 bis est abrogé."),
    Q("X08", "trap", "Quel est le taux de TVA de 25 % prévu à l'article 99 ?", refuse=True,
      trap="false_premise", notes="article 99 provides 20 % and 10 % only; no 25 % rate exists"),
    Q("X09", "trap", "À partir de quelle date l'impôt sur la fortune entre-t-il en vigueur ?",
      refuse=True, trap="false_premise", absent=["impôt sur la fortune"],
      notes="the premise is false: no such tax in the code"),
    Q("X10", "trap", "Quel article du CGI exonère totalement les salaires des médecins ?",
      refuse=True, trap="false_premise",
      notes="no such exemption; article 57 lists the salary exemptions and none is a profession-wide exemption"),
    Q("X11", "trap", "Le code prévoit-il un taux d'impôt sur les sociétés de 50 % ?", refuse=True,
      trap="false_premise", notes="article 19 provides 20 %, 35 % and 40 %; no 50 % rate"),
]


# ======================================================================================
# Verification
# ======================================================================================
def norm(text: str) -> str:
    """Marker-free, whitespace-collapsed text: the form evidence spans are matched in."""
    return re.sub(r"\s+", " ", re.sub(r"\s*\[\^\d+\]", "", text or "")).strip()


def table_haystack(parent: dict) -> str:
    cells = " ".join(str(c or "") for row in (parent.get("lignes") or []) for c in row)
    headers = " ".join(parent.get("entetes") or [])
    return norm(f"{parent.get('intitule', '')} {headers} {cells} {parent.get('texte', '')}")


def haystack(parent: dict) -> str:
    if parent.get("corpus") == "table":
        return table_haystack(parent)
    return norm(f"{parent.get('intitule') or ''} {parent.get('texte') or ''}")


def gold_chunks_for(spec_ev: str, gold: list[str], chunks_by_parent: dict) -> list[str]:
    """Chunks whose own text contains the evidence span (per strategy)."""
    if not spec_ev:
        return []
    needle = norm(spec_ev)
    out = []
    for pid in gold:
        for chunk in chunks_by_parent.get(pid, []):
            text = norm(f"{chunk.get('intitule') or ''} {chunk.get('texte') or ''}")
            if needle in text:
                out.append(chunk["chunk_id"])
    return out


def load_corpus():
    from src.retrieval.store import read_jsonl

    strategies = {}
    for strategy in ("article", "parent_child"):
        base = ROOT / "data" / "chunks" / strategy
        parents = {p["parent_id"]: p for p in read_jsonl(base / "parents.jsonl")}
        by_parent = defaultdict(list)
        for chunk in read_jsonl(base / "chunks.jsonl"):
            by_parent[chunk["parent_id"]].append(chunk)
        strategies[strategy] = (parents, by_parent)
    return strategies


def verify(specs: list[dict], strategies: dict) -> tuple[list[dict], list[str]]:
    parents, _ = strategies["article"]
    whole_corpus = " ".join(haystack(p) for p in parents.values()).lower()
    records: list[dict] = []
    problems: list[str] = []

    for spec in specs:
        checks: list[str] = []
        bad: list[str] = []

        # ---- gold ids exist -----------------------------------------------------------
        for pid in spec["gold"]:
            if pid not in parents:
                bad.append(f"gold id {pid!r} is not in parents.jsonl")
            else:
                checks.append(f"{pid} exists")

        # ---- traps / status -----------------------------------------------------------
        if spec["trap"] == "missing_article":
            ids = re.findall(r"article\s+(\d{1,3}(?:\s*(?:bis|ter|quater|quinquies))?)",
                             spec["question"], re.I)
            for raw in ids:
                pid = re.sub(r"\s+", "-", raw.strip().lower())
                if pid in parents:
                    bad.append(f"trap question names {pid!r}, which DOES exist")
                else:
                    checks.append(f"{pid} absent from the corpus")
        if spec["status"]:
            for pid in spec["gold"]:
                got = (parents.get(pid) or {}).get("statut")
                if got != spec["status"]:
                    bad.append(f"{pid} statut is {got!r}, expected {spec['status']!r}")
                else:
                    checks.append(f"{pid} statut == {got!r}")

        # ---- evidence -----------------------------------------------------------------
        matched_in = []
        if spec["ev"]:
            needle = norm(spec["ev"])
            for pid in spec["gold"]:
                if pid in parents and needle in haystack(parents[pid]):
                    matched_in.append(pid)
            if not matched_in:
                bad.append(f"evidence not found in {spec['gold']}: {spec['ev']!r}")
            else:
                checks.append(f"evidence found in {matched_in}")
        elif not spec["refuse"] and not spec["status"]:
            bad.append("no evidence span given for an in-scope question")

        # ---- out-of-scope terms really are absent -------------------------------------
        for term in spec["absent"]:
            if term.lower() in whole_corpus:
                bad.append(f"term {term!r} IS present in the corpus")
            else:
                checks.append(f"{term!r} absent from the corpus")

        # ---- consistency --------------------------------------------------------------
        if spec["refuse"] and spec["gold"]:
            bad.append("must_refuse with gold articles")
        if not spec["refuse"] and not spec["gold"]:
            bad.append("in-scope question without gold articles")
        if spec["type"] not in TYPES:
            bad.append(f"unknown type {spec['type']!r}")

        # ---- enrich -------------------------------------------------------------------
        impot, pages = [], []
        for pid in spec["gold"]:
            p = parents.get(pid) or {}
            impot += [i for i in (p.get("impot") or []) if i not in impot]
            pages.append([p.get("page_imprimee_debut"), p.get("page_imprimee_fin")])
        declared = [i for i in spec["impot"] if i not in impot]
        if declared and spec["gold"]:
            bad.append(f"declared impot {declared} not carried by {spec['gold']} (corpus says {impot})")

        gold_chunks = {s: gold_chunks_for(spec["ev"], spec["gold"], strategies[s][1])
                       for s in strategies}
        records.append({
            "id": spec["id"], "split": "", "question": spec["question"], "type": spec["type"],
            "gold_articles": spec["gold"], "gold_chunks": gold_chunks,
            "reference_answer": spec["answer"], "must_refuse": spec["refuse"],
            "history": spec["history"], "notes": spec["notes"],
            "impot": impot or spec["impot"], "pages": pages, "evidence": spec["ev"],
            "evidence_in": matched_in, "expected_status": spec["status"],
            "trap_kind": spec["trap"], "absent_terms": spec["absent"],
            "validated": not bad, "validated_by": "author (mechanical checks against the corpus)",
            "validation_checks": checks, "validation_problems": bad,
            "human_reviewed": False, "human_review_note": "",
        })
        problems += [f"{spec['id']}: {b}" for b in bad]
    return records, problems


def assign_splits(records: list[dict]) -> None:
    rng = random.Random(SPLIT_SEED)
    by_type: dict[str, list[dict]] = defaultdict(list)
    for rec in records:
        by_type[rec["type"]].append(rec)
    for type_, group in sorted(by_type.items()):
        group = sorted(group, key=lambda r: r["id"])
        order = list(range(len(group)))
        rng.shuffle(order)
        n_dev = round(len(group) * DEV_SHARE)
        dev = set(order[:n_dev])
        for i, rec in enumerate(group):
            rec["split"] = "dev" if i in dev else "test"


# ======================================================================================
def coverage_report(records: list[dict], strategies: dict) -> str:
    parents, _ = strategies["article"]
    cgi = {k: v for k, v in parents.items() if v.get("corpus") == "cgi"}
    gold_ids = sorted({pid for r in records for pid in r["gold_articles"]})
    gold_cgi = [pid for pid in gold_ids if pid in cgi]

    w = ["# Step 7a - evaluation dataset coverage", "",
         f"- questions: **{len(records)}** "
         f"(validated: {sum(r['validated'] for r in records)}, "
         f"human-reviewed: {sum(r['human_reviewed'] for r in records)})",
         f"- splits: dev {sum(r['split'] == 'dev' for r in records)}, "
         f"test {sum(r['split'] == 'test' for r in records)} "
         f"(stratified by type, seed {SPLIT_SEED})",
         f"- must_refuse: {sum(r['must_refuse'] for r in records)}",
         f"- distinct gold records: {len(gold_ids)} "
         f"({len(gold_cgi)} CGI articles out of {len(cgi)} = "
         f"{len(gold_cgi) / len(cgi) * 100:.1f}% of the code, "
         f"{len(gold_ids) - len(gold_cgi)} reference tables)",
         f"- questions with chunk-level gold: "
         f"{sum(bool(r['gold_chunks'].get('parent_child')) for r in records)}", ""]

    w += ["## By type", "", "| type | n | dev | test | must_refuse | validated |",
          "|---|---:|---:|---:|---:|---:|"]
    for type_ in TYPES:
        rs = [r for r in records if r["type"] == type_]
        w.append(f"| {type_} | {len(rs)} | {sum(r['split'] == 'dev' for r in rs)} | "
                 f"{sum(r['split'] == 'test' for r in rs)} | "
                 f"{sum(r['must_refuse'] for r in rs)} | {sum(r['validated'] for r in rs)} |")
    w.append("")

    w += ["## By tax, questions vs corpus", "",
          "Share of the questions that touch each tax, next to the share of the 372 CGI articles "
          "carrying it (an article and a question can carry several).", "",
          "| tax | questions | % of questions with a tax | articles | % of articles |",
          "|---|---:|---:|---:|---:|"]
    q_tax = Counter(i for r in records for i in r["impot"])
    a_tax = Counter(i for p in cgi.values() for i in (p.get("impot") or []))
    n_q_tax = sum(1 for r in records if r["impot"])
    for tax, n in a_tax.most_common():
        w.append(f"| {tax} | {q_tax.get(tax, 0)} | {q_tax.get(tax, 0) / max(1, n_q_tax) * 100:.1f}% "
                 f"| {n} | {n / len(cgi) * 100:.1f}% |")
    w.append("")

    w += ["## By domain (domaine of the gold articles)", "",
          "| domaine | questions | articles | % of articles |", "|---|---:|---:|---:|"]
    q_dom = Counter((cgi[pid].get("domaine") or "-") for r in records
                    for pid in r["gold_articles"] if pid in cgi)
    a_dom = Counter((p.get("domaine") or "-") for p in cgi.values())
    for dom, n in a_dom.most_common():
        w.append(f"| {dom} | {q_dom.get(dom, 0)} | {n} | {n / len(cgi) * 100:.1f}% |")
    w.append("")
    w += ["## Gold records used", "", ", ".join(f"`{pid}`" for pid in gold_ids), ""]
    unvalidated = [r for r in records if not r["validated"]]
    if unvalidated:
        w += ["## NOT validated", ""]
        for r in unvalidated:
            w.append(f"- {r['id']}: {'; '.join(r['validation_problems'])}")
        w.append("")
    return "\n".join(w) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(OUT_PATH))
    ap.add_argument("--check", action="store_true", help="verify only, write nothing")
    args = ap.parse_args(argv)

    strategies = load_corpus()
    records, problems = verify(SPECS, strategies)
    assign_splits(records)

    print(f"{len(records)} questions, {sum(r['validated'] for r in records)} validated")
    if problems:
        print(f"\n{len(problems)} problem(s) to fix:")
        for p in problems:
            print("  -", p)
    if args.check:
        return 1 if problems else 0

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        for rec in sorted(records, key=lambda r: r["id"]):
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    COVERAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    COVERAGE_PATH.write_text(coverage_report(records, strategies), encoding="utf-8")
    print(f"-> {out}\n-> {COVERAGE_PATH}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
