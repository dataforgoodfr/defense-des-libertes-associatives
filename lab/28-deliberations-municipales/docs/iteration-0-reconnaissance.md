# Itération 0 — Reconnaissance des délibérations en open data

Travail `lab/28-deliberations-municipales/` · relevés des 08 et 09/12/2026 · spécification : `lab/docs/specs.md` § 10.

## 1. Objectif

Avant d'écrire le moindre collecteur, savoir ce qu'on peut attendre des délibérations publiées en open data au format SCDL (`scdl/deliberations`) :

- combien de collectivités sont couvertes, de quel type, et où ;
- quelle est la qualité des fichiers ;
- quel est le délai de publication ;
- les liens vers les actes sont-ils présents, et les PDF lisibles ?
- quel volume touche la culture, et un premier tri par mots-clés est-il exploitable ?
- quels autres portails existent, y compris pour les arrêtés et décisions du maire, absents du SCDL ?

## 2. Ce qui a été fait, et comment

Exploration ponctuelle par de petits scripts Python, sans code versionné : la collecte reproductible est l'objet de l'itération 1. Rien n'a été enregistré dans le dépôt : les fichiers ont été lus en flux et seuls des agrégats ont été gardés. Requêtes espacées (0,3 à 1 s), robot identifié.

1. **Inventaire data.gouv.fr** (API `/api/1/datasets/`). Réunion de quatre recherches : jeux qui déclarent le schéma (46), mot-clé `deliberations` (210), recherche « délibérations » (420), recherche « délibérations conseil municipal » (136). Total : **451 jeux distincts**.
2. **Repérage des fichiers SCDL** : première ligne de chaque ressource CSV (495 lues). Un fichier est compté comme SCDL s'il a les colonnes `COLL_NOM`, `COLL_SIRET`, `DELIB_ID`, `DELIB_DATE` et `DELIB_OBJET`.
3. **Lecture complète** des 170 fichiers SCDL distincts (doublons écartés par empreinte), soit 310 Mo, pour compter :
   - les collectivités : SIREN tiré de `COLL_SIRET` ;
   - les communes et leur département : table SIREN → code INSEE de la DGCL (Banatic, sur data.gouv.fr) ;
   - les années, les liens, les votes ;
   - le délai de transmission au contrôle de légalité (`PREF_DATE` − `DELIB_DATE`) ;
   - le volume culture.
4. **Échantillon de 26 liens `DELIB_URL`**, tirés au hasard (12 collectivités de Mégalis, 14 autres producteurs) : nature du document téléchargé.
5. **Réseau OpenDataSoft** (catalogue fédéré `data.opendatasoft.com`) : jeux dont les champs sont ceux du SCDL.
6. **Plateformes mutualisées et arrêtés** : recherches sur data.gouv.fr, OpenDataSoft et le web.

## 3. Résultats

### 3.1 Couverture : des collectivités, pas des jeux

| | Valeur |
|---|---|
| Jeux data.gouv.fr avec au moins un CSV SCDL | 91, dont 29 seulement déclarent le schéma |
| Producteurs (organisations data.gouv.fr) | 54 |
| Fichiers SCDL distincts | 170 (310 Mo) |
| Délibérations distinctes (clé SIREN + `DELIB_ID`) | ≈ 906 500 |
| Collectivités distinctes (SIREN) | 2 338 |
| dont communes (reconnues par la table de la DGCL) | 1 289 |
| dont CCAS / CIAS, syndicats, intercommunalités, départements, régions | 562 / 122 / 79 / 16 / 8 (classement par le nom, approximatif) |
| Délibérations par an, 2022 à 2026 | 135 000 à 157 000 (2021 : 49 600 ; archives jusqu'en 1869 pour quelques villes) |

**Répartition très inégale** : 1 137 des 1 289 communes (88 %) sont en Bretagne (Ille-et-Vilaine 327, Côtes-d'Armor 314, Finistère 265, Morbihan 231), toutes apportées par **Mégalis Bretagne**. Ensuite viennent l'Indre-et-Loire (47), le Loir-et-Cher (18), le Loiret (17) et la Haute-Garonne (14), puis une vingtaine de départements avec 1 à 9 communes.

Mégalis Bretagne, plateforme mutualisée de télétransmission des actes, publie un fichier par an depuis 2021, régénéré chaque jour. 2026 : 130 908 délibérations de 1 952 collectivités, lien vers l'acte pour 91 % des lignes. **C'est l'effet plateforme : quand l'outil de transmission publie lui-même le SCDL, toutes les communes adhérentes sont couvertes, même les plus petites.**

### 3.2 Autres portails

- **Réseau OpenDataSoft** : 173 jeux au format SCDL, 90 producteurs, 165 000 lignes. Ils s'ajoutent en partie à data.gouv.fr ; une partie est moissonnée, donc en double. Les plus utiles sont des agrégations :
  - Haute-Garonne, « délibérations partenaires agrégées » : 12 800 lignes, plusieurs communes ;
  - plateformes de Loire-Atlantique : Cap Atlantique et la CARENE publient un jeu par commune (Guérande, La Baule, Pornichet, Trignac…) ;
  - Grand Paris Sud, Tours Métropole, Nantes Métropole, Angers Loire Métropole ;
  - villes : Cannes, Anglet, Clermont-Ferrand, Issy-les-Moulineaux ;
  - départements de l'Hérault, de l'Eure-et-Loir et de la Loire-Atlantique.
- **Plateformes mutualisées** :
  - repérées : Mégalis Bretagne, **GIP RECIA** (Centre-Val de Loire : actes administratifs des adhérents au format SCDL, sur data.gouv.fr), Haute-Garonne Open Data, plateformes de Loire-Atlantique ;
  - non trouvées à ce stade : Gironde Numérique, Sictiam. À chercher site par site.
- **Arrêtés et décisions du maire en open data** (question du 08/12/2026) : ils existent, rarement. Certains producteurs **réutilisent le format SCDL délibérations** pour leurs arrêtés et décisions :
  - « format SCDL » : Évry-Courcouronnes (arrêtés et décisions 2019-2021), Grand Paris Sud (actes administratifs, 15 000 lignes) ;
  - autres formats : Saint-Nazaire (arrêtés et décisions réglementaires), Anglet (arrêtés réglementaires, 48 100 lignes), Grigny, Les Lilas (arrêtés du maire), Le Croisic et Piriac-sur-Mer (arrêtés et décisions du maire), Dunkerque et Grand Paris Grand Est (actes administratifs).
  
  Ce n'est pas une source nationale, mais la même lecture peut les prendre quand leurs colonnes sont celles du SCDL.

### 3.3 Qualité et fraîcheur

- **Conformité** (validateur de data.gouv.fr, Validata) : sur 170 fichiers, 43 valides, 46 invalides (dont tous les fichiers de Mégalis), 81 sans rapport. Un fichier « invalide » reste exploitable : la lecture doit être tolérante.
- **Fichiers piégés** :
  - un fichier de 1 048 555 lignes, presque toutes vides : limite d'un tableur dépassée à l'export (CC du Val d'Essonne, 2021) ;
  - 61 CSV dont la première ligne n'a pas pu être lue (lien mort, redirection, autre format) ;
  - en-têtes de casse variable ;
  - dates ISO ou JJ/MM/AAAA ;
  - codes matière souvent vides.
- **Délai** :
  - entre la séance et la transmission au contrôle de légalité (`PREF_DATE` − `DELIB_DATE`) : **5 jours en médiane, 14 jours pour 90 %** des actes ;
  - Mégalis publie le lendemain de la transmission : fichier du 08/12, dernière délibération du 07/12.
  
  La note préalable annonçait « des semaines après la séance » : c'est vrai pour les producteurs qui publient à la main (Eure-et-Loir, mis à jour pour la dernière fois en 2022), pas pour une plateforme de télétransmission.
- **Votes** : renseignés dans environ 8 % des lignes, et un vote « contre » dans 3 553 lignes. C'est un indice de désaccord trop rare pour être central.
- **Codes matière ACTES** : 7.5 « Subventions » pour 70 700 lignes ; 8.9 « Culture » pour 12 900 lignes.

### 3.4 Texte des actes (`DELIB_URL`)

Un lien est présent pour environ 86 % des lignes non vides (91 % chez Mégalis). Sur 26 liens tirés au hasard :

| Résultat | Nombre |
|---|---|
| PDF avec texte | 17 |
| PDF scanné (image seule) | 0 |
| PDF indéterminé | 1 |
| Page HTML au lieu du PDF | 3 |
| Échec (lien mort 404, serveur 502 / 503, adresse avec espaces non encodés) | 5 |

L'OCR n'est donc pas une priorité. En revanche, il faut une bibliothèque pour lire le texte des PDF, et des liens propres (encodage des espaces).

### 3.5 Culture et premier tri

- 45 600 lignes touchent la culture (code 8.9 ou lexique : spectacle, théâtre, concert, festival, médiathèque, musée, artiste, compagnie, conservatoire…).
- Parmi elles, **795** contiennent aussi un mot d'entrave pris naïvement : suppression, annulation, retrait, résiliation, fermeture, réduction, dénonciation, reprise en régie, interdiction…
- **Ce tri naïf est presque entièrement du bruit.** Sur 45 lignes tirées au hasard, 2 méritent une relecture : un vœu d'un groupe d'élus contre une exposition, et la reprise en régie des missions d'une association de musée. Les fausses alertes sont toujours les mêmes :
  - « annule et remplace » (correction d'une délibération) ;
  - désherbage des médiathèques (« suppression de documents du fonds ») ;
  - suppression de régies, de tarifs ou de budgets annexes ;
  - résiliation de marchés de travaux ;
  - suppression de postes.

  Ce sont des tournures administratives fixes, faciles à exclure par des règles négatives (itération 2).

### 3.6 Cas connus du SMA : quelle part passe par une délibération ?

Un extrait de cas du SMA a été examiné hors du dépôt le 09/12/2026 (les cas eux-mêmes ne sont pas versionnés). Classement fait d'après les titres des articles, sans lecture du texte. Conclusions :

- **Les délibérations ne voient qu'une petite partie des cas connus**, et un seul type d'entrave : le **retrait ou le refus de subvention** à un festival ou à une structure. La plupart des cas sont des pressions, menaces ou perturbations sans acte public (groupes intégristes, demandes d'annulation restées sans suite, polémiques d'élus d'opposition).
- **Ces subventions sont surtout votées par des départements et des régions, rarement par des communes.** Or départements et régions sont peu présents dans le SCDL (§ 3.1) : il faut les chercher sur leurs propres portails (commission permanente, souvent OpenDataSoft).
- **Un retrait de subvention se voit mal dans l'objet de la délibération** : la ligne n'est pas votée, ou figure sous un intitulé collectif (« subventions culture »). Repérer la structure nommée et lire le texte (itérations 2 et 3) compte plus que les mots d'entrave.
- **Les décisions du maire pèsent autant que les délibérations** (annulation d'un spectacle, salle retirée, cachet non payé) et sont absentes du SCDL délibérations : argument pour la question des arrêtés et décisions (§ 3.2, scénario A3).
- **Les actes de l'État** (arrêtés préfectoraux d'interdiction) existent aussi et sont hors de ce travail.

Limites : classement sur les titres, nature exacte de l'acte (délibération ou décision de l'exécutif) non vérifiée pour une partie des cas ; extrait peut-être partiel ; petit nombre de cas, donc un ordre de grandeur et non un taux.

### 3.7 Recherche des cas du SMA dans le SCDL (09/12/2026)

- **Méthode** :
  - script `src/exploration/chercher_cas_scdl.py`, sur l'export de la requête `src/requetes/cas_sma_actes.sql` ;
  - cas retenus : cas avérés, saisis à la main ou marqués par le SMA ;
  - sources lues : 170 fichiers SCDL de data.gouv.fr et 173 jeux SCDL d'OpenDataSoft, actes en double écartés ;
  - pour chaque cas, délibérations de la commune, des intercommunalités qui portent son nom, de son département et de sa région, sur ±180 jours ;
  - recherche des noms propres du cas dans l'objet (structure, artiste, festival), puis du vocabulaire culture + subvention / annulation.
- **Cas** : 37 lignes, soit environ 20 événements distincts (plusieurs articles par événement), 18 communes.

| Résultat | Événements | Niveau et type d'acte en cause |
|---|---|---|
| Collectivité auteure de l'acte absente du SCDL | 9 | retraits de subvention : régional (2), départemental (1), communal (2) ; refus de cachet : communal, décision de l'exécutif (1) ; annulations : communal, décision du maire (2) ; interdiction : État, arrêté préfectoral (1) |
| Collectivité présente, aucun acte d'entrave trouvé | 9 | surtout des pressions sans acte public (groupes, menaces), et une annulation par des élus (communal) |
| Acte trouvé dans l'objet | 1 | communal, délibération : subvention **maintenue** en 2025 et 2026 à l'association visée par une demande d'annulation (trace d'une NON-entrave) |
| Inexploitable (ni date ni commune) | 1 | départemental, retrait de subvention |

- **Communes des cas** : 7 sur 18 publient leurs délibérations en SCDL. Elles sont en Bretagne (Mégalis) et en Loire-Atlantique, plus Paris. Aucune des communes, aucun des départements et aucune des régions auteurs des retraits de subvention ne publie en SCDL.
- **Correspondances faibles** (culture + subvention dans la fenêtre) : 130 lignes, toutes du bruit. Ce sont des attributions groupées de subventions (« Développement culturel – attribution de subventions ») qui ne nomment pas les bénéficiaires. Trois correspondances « fortes » sont aussi fausses : prénoms courants pris pour un nom de structure (collège Jeanne-d'Arc, collège Paul-Langevin).
- **Conclusion** : le facteur limitant est la **couverture**, pas la méthode. Les actes recherchés sont pris par des collectivités qui ne publient pas en SCDL (régions et départements surtout, et villes hors Bretagne). Quand une ligne de subvention existe, elle est noyée dans un intitulé collectif : il faudrait le texte (PDF) pour voir la structure.

### 3.8 Recherche de l'ensemble des cas avérés dans le SCDL (09/12/2026)

- **Méthode** : même script, appliqué à l'export complet des cas avérés (82 cas, soit 63 événements et 36 communes). Deux passages : fenêtre de ±180 jours, puis de ±450 jours.
- **Résultats** :

| Résultat | Cas (±180 j) | Cas (±450 j) |
|---|---|---|
| Aucune collectivité du cas dans le SCDL | 32 | 32 |
| Collectivité publiée, cas non trouvé | 28 | 19 |
| À relire (culture + subvention / annulation) | 18 | 21 |
| « Trouvé » (nom propre dans l'objet) | 4 | 10 |

- **Les « trouvés » relus un par un** :
  - aucun n'est un acte d'entrave ;
  - une subvention maintenue (communal, délibération) : trace de non-entrave ;
  - délibérations budgétaires sur le lieu où le spectacle a été déprogrammé (communal) : la déprogrammation elle-même relève d'une décision du maire, absente du SCDL ;
  - le reste est faux : prénoms, mot « compagnie », vœu régional sur le même thème.
- **Une piste à vérifier** : une subvention exceptionnelle votée par une commune (délibération) à un festival dont le département avait retiré la sienne. Cette compensation éventuelle n'est visible que parce que la commune publie via Mégalis.
- **Communes des cas** : 12 sur 36 publient en SCDL (Bretagne, Loire-Atlantique, Cher, Paris, Rambouillet, Marseille). Pour les retraits de subvention :
  - les régions et départements auteurs sont absents du SCDL, sauf Occitanie, Centre-Val de Loire et Morbihan, sans résultat ;
  - les communes auteures (4) sont absentes du SCDL.
- **Qualité de l'export** :
  - 11 cas sont datés après le jour de l'export (2027), ce qui indique une erreur de date ;
  - un cas est daté de 2014 ;
  - plusieurs événements apparaissent en doublon sous des titres différents ;
  - certaines structures ciblées sont tronquées (« T », « DJ », « Union »).
- **Conclusion** : elle confirme celle du § 3.7. Le SCDL ne voit pas les décisions du maire (déprogrammations, annulations), et ne couvre pas les collectivités auteures des retraits de subvention.

## 4. Difficultés et limites

- **Biais géographique** : la Bretagne pèse 88 % des communes. Une mesure du rappel sur les cas du SMA sera faussée tant que la couverture ne s'élargit pas.
- **Doublons entre portails** : un même jeu est souvent sur data.gouv.fr, sur un portail OpenDataSoft et parfois copié par un tiers (fichiers Rennes 2021, région Centre-Val de Loire en trois exemplaires).
- **Classement des collectivités** : seules les communes sont reconnues de façon sûre (table de la DGCL). Les autres types sont devinés d'après le nom.
- **Rappel borné** : les délibérations ne couvrent qu'une petite partie des cas connus du SMA (retraits de subvention, § 3.6). Le rappel se mesurera sur ces seuls cas, avec la limite du biais géographique ci-dessus.
- **Non mesuré** : la licence de chaque jeu (à relever à l'itération 1, par l'API).

## 5. Choix à faire et scénarios

**A. Sources lues par le collecteur (itération 1)**

| Scénario | Contenu | Pour | Contre |
|---|---|---|---|
| A1 | Fichiers SCDL de data.gouv.fr | une seule API, empreintes et dates fournies, rapport de validation | 88 % de communes bretonnes |
| A2 (recommandé) | A1 + jeux SCDL du réseau OpenDataSoft | +90 producteurs, dont des agrégations départementales | doublons à gérer, API différente |
| A3 | A2 + arrêtés et actes au format SCDL | répond en partie à l'angle mort des arrêtés | quelques collectivités seulement |

Recommandation : A1 tout de suite, A2 dans la foulée. Pour A3, la lecture garde le titre du jeu, ce qui permet de distinguer délibérations et arrêtés sans code supplémentaire.

**B. Repérage (itération 2)** : un lexique d'entrave seul ne marche pas. Proposition :
- domaine culturel (code 8.9 ou lexique) ;
- puis indice d'entrave ;
- MOINS les tournures administratives fixes ;
- PLUS des bonus : structure tierce nommée (association, compagnie, festival), vœu, vote contre.

Relecture d'un échantillon pour mesurer la précision.

**C. Texte des PDF (itération 3)** : les PDF ont presque tous du texte. Il faut décider d'une dépendance facultative pour les lire (question 3 de specs § 10.6). La reconnaissance de caractères peut attendre.

## 6. Prochaines étapes

1. Itération 1 : collecteur reproductible, d'abord sur data.gouv.fr (catalogue, téléchargement des seuls fichiers modifiés, lecture tolérante, dédoublonnage). Mesures refaites par le code : collectivités, départements, fraîcheur.
2. Ajouter les délibérations des départements et des régions (commissions permanentes), où sont votés la plupart des retraits de subvention repérés dans les cas du SMA (§ 3.6).
3. Ajouter le réseau OpenDataSoft (scénario A2), puis chercher d'autres plateformes mutualisées, région par région.
