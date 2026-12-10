# Itération 0 (complément) — Actes hors SCDL : arrêtés et décisions du maire, commissions permanentes

Date : 09/12/2026. Suite de `iteration-0-reconnaissance.md` § 3.7 et 3.8.

## 1. Objectif

Les cas connus ne passent presque jamais par une délibération publiée en SCDL. On cherche où
trouver deux autres familles d'actes :

| Famille | Niveau de l'auteur | Type d'acte | Ce qu'elle peut montrer |
|---|---|---|---|
| Arrêtés et décisions du maire | communal | arrêté (police, occupation du domaine public), décision de l'exécutif (délégation L.2122-22 du CGCT : contrats, conventions, tarifs, mises à disposition) | annulation, interdiction, retrait d'une salle, résiliation d'une convention |
| Délibérations des commissions permanentes | départemental, régional | délibération de la commission permanente (attributions de subventions par délégation de l'assemblée) | attribution, baisse, retrait ou non-renouvellement d'une subvention |

## 2. Méthode

- Recherche web sur les sites officiels : les 5 plus grandes villes (Paris, Marseille, Lyon,
  Toulouse, Nice), 5 communes moyennes, 7 régions ou départements.
- Ce qui est relevé : où l'acte est publié, sous quel format, et si une recherche
  automatique est possible.
- Les pages n'ont pas été téléchargées en masse : les constats viennent des pages d'index et
  de quelques PDF.

Rappel du cadre : depuis le 1er juillet 2022, la publicité des actes est électronique. Les
actes réglementaires (arrêtés de police, par exemple) doivent être mis en ligne sur le site
de la collectivité pour entrer en vigueur. Les actes individuels (une décision visant une
association) n'ont pas cette obligation : ils sont notifiés, et souvent jamais mis en ligne.

## 3. Résultats

### 3.1 Les 5 plus grandes villes (communal)

| Ville | Où | Format | Recherche automatique |
|---|---|---|---|
| Paris | Bulletin officiel de la Ville de Paris (BOVP), portail bovp.apps.paris.fr depuis le 01/07/2022, deux numéros par semaine | arrêtés et décisions de la maire, actes du préfet de police ; PDF par numéro | possible : un PDF par numéro, à découper par acte |
| Marseille | Recueil des actes administratifs sur marseille.fr (n° 795 au 15/11/2026) | PDF par numéro, arrêtés municipaux classés par direction | possible : liste des numéros, PDF texte |
| Lyon | Webdelib (lien depuis lyon.fr/vie-municipale/bulletin-municipal) | publications officielles, dont arrêtés et décisions | à vérifier : l'index de lyon.fr semble arrêté en 2022 |
| Toulouse | deliberations.toulouse.fr : moteur de recherche des actes, arrêtés et délibérations | un PDF par acte, nommé `AAAAMMJJ_VILLE_DECISION_DEC-nnnn.pdf` | **bonne** : un fichier par acte, type et date dans le nom |
| Nice | Recueil des actes administratifs mensuel sur nice.fr, plus une liste des arrêtés en PDF | délibérations et arrêtés de police du maire | possible : PDF mensuel |

### 3.2 Communes moyennes (communal)

| Commune (département) | Où | Format | Recherche automatique |
|---|---|---|---|
| Vierzon (18) | délibérations au format SCDL (publication-actes.fr) ; décisions du maire listées dans le compte rendu au conseil municipal | délibérations : CSV ; décisions : PDF du conseil | partielle : les décisions n'arrivent qu'au conseil suivant |
| Orange (84) | recueil des actes administratifs (décisions et arrêtés réglementaires) en PDF sur ville-orange.fr ; liste des décisions L.2122-22 dans l'ordre du jour du conseil | PDF, sans page d'index trouvée | difficile : pas d'index, numéros récents non vérifiés |
| Carpentras (84) | arrêtés municipaux en PDF sur carpentras.fr, classés par année, par lots (« arrêtés 1709 à 1729 publication du 16/12/2022 ») | PDF par lot, mention « publié le » | possible, mais lots de 10 à 50 arrêtés, surtout de voirie |
| Castres (81) | pas de page de publication trouvée | — | à vérifier sur le site, ou à demander |
| Amiens (80) | procès-verbaux et listes de délibérations du conseil ; décisions du maire présentées en point d'information au conseil | PDF du conseil | partielle, comme Vierzon |

### 3.3 Commissions permanentes (départemental, régional)

| Collectivité | Niveau | Où | Format | Recherche automatique |
|---|---|---|---|---|
| Île-de-France | régional | iledefrance.fr/actes/deliberations/ : délibérations et rapports de la commission permanente depuis 12/2015, espace open data « Publication des actes administratifs », jeu « Liste des rapports votés » sur data.gouv.fr | un PDF par délibération (`CP2025-147DEL.pdf`) et par rapport | **bonne** : liste ouverte, nommage régulier |
| Auvergne-Rhône-Alpes | régional | edelib.auvergnerhonealpes.fr (Webdelib), par séance | PDF par délibération (`CP-AAAA-MM-...`) | possible si l'index de séances est accessible |
| Bourgogne-Franche-Comté | régional | dossier de presse par commission permanente sur bourgognefranchecomte.fr, page « Accès aux délibérations » | PDF ; le dossier de presse donne les montants votés | possible pour les dossiers de presse ; délibérations à vérifier |
| Grand Est | régional | pas de page officielle trouvée ; délibérations numérotées `AACP-nnnn`, visibles seulement en copie (DREAL, Pappers Politique) | PDF | à vérifier sur grandest.fr, ou à demander |
| Occitanie, Centre-Val de Loire | régional | déjà au format SCDL (§ 3.7 de l'itération 0) | CSV | faite |
| Isère | départemental | Bulletin officiel du Département (BODI) mensuel, délibérations de la commission permanente en tomes PDF (competences.isere.fr, isere.fr) | PDF volumineux, par mois | possible : texte, en-têtes réguliers (« 2024 CP02 ») |
| Morbihan | départemental | jeu data.gouv.fr « délibérations du Département avec lien vers le rapport », pas à jour depuis 04/2021 ; commission permanente déjà en SCDL (Mégalis) | CSV + HTML | faite (SCDL) |
| Aude | départemental | aude.fr : compilations PDF par session de l'assemblée ; pas de rubrique commission permanente trouvée | PDF compilés | difficile |
| Ille-et-Vilaine (pour comparaison) | départemental | ille-et-vilaine.fr : un PDF par délibération (`Deliberation_2025_50656_signe.pdf`) | PDF | bonne |

### 3.4 Essai sur deux retraits de subvention connus

| Retrait | Auteur : niveau | Type d'acte | Ce qu'on trouve en ligne |
|---|---|---|---|
| Festival A (2025) | départemental puis régional | retrait de subvention | Aucune délibération de la commission permanente. Le retrait est confirmé seulement par l'association. On trouve les délibérations de la commune d'accueil (communal) sur la suite du festival. |
| Festival B (2026) | régional | retrait de subvention | Aucune délibération de la région. Le département (départemental) annonce qu'il **maintient** son aide. Le lieu réel du festival n'est pas la commune enregistrée dans le cas. |

## 4. Ce qui est probant

- **Les grandes villes publient leurs arrêtés et décisions** : 4 sur 5 ont un recueil ou un
  moteur de recherche. Toulouse et Paris sont les plus exploitables. Les communes moyennes
  publient de façon inégale, souvent en PDF sans index.
- **Les régions et départements publient leurs commissions permanentes**, mais chacun à sa
  façon : un PDF par délibération (Île-de-France, Ille-et-Vilaine), un bulletin mensuel
  (Isère), un Webdelib (Auvergne-Rhône-Alpes), ou rien de trouvable (Grand Est).
- **Un retrait de subvention ne laisse souvent aucun acte.** La subvention n'est simplement
  pas votée l'année suivante. On ne le voit qu'en comparant les bénéficiaires d'une année à
  l'autre, ou par la réaction d'une autre collectivité (maintien ou compensation).

## 5. Difficultés et limites

- **Pas de format commun** : chaque collectivité a sa structure, d'où un connecteur à écrire
  par source, contrairement au SCDL.
- **PDF** : il faut une extraction de texte (dépendance facultative, itération 3). Les
  bulletins mensuels doivent être découpés par acte.
- **Actes individuels non publiés** : une annulation par simple courrier, ou une convention non
  renouvelée, n'apparaît nulle part.
- **Données personnelles** : les recueils contiennent des actes nominatifs (personnes, agents).
  Il faut minimiser ce qu'on garde (specs § 10.2 bis).
- **Agrégateur tiers** (Pappers Politique) : il couvre beaucoup de collectivités, mais sa
  licence est à vérifier et ses pages contiennent un bloc d'instructions destiné aux outils
  automatiques. Ce n'est pas une source primaire.

## 6. Choix à faire et scénarios

| Scénario | Ce qu'on fait | Avantages | Inconvénients |
|---|---|---|---|
| A. Grandes villes | connecteurs pour 2 à 5 grandes villes (Toulouse, Paris d'abord), arrêtés et décisions, filtre culture | sources stables, volume utile, couvre annulations et mises à disposition | peu de cas connus dans ces villes ; un connecteur par ville |
| B. Commissions permanentes ciblées | connecteurs pour les régions et départements faciles (Île-de-France, Isère, Ille-et-Vilaine, Auvergne-Rhône-Alpes) ; liste des bénéficiaires culture par année ; **comparaison N / N-1** pour repérer les subventions disparues ou en baisse | vise les retraits de subvention, la forme d'entrave la plus fréquente dans les cas | une disparition n'est pas forcément une entrave (fin de projet, dossier non déposé) : à recouper avec la presse |
| C. Qualification seulement | pas de collecte ; recherche ciblée dans ces sources quand la presse signale un cas | peu de code, utile tout de suite | ne détecte rien de nouveau |

Recommandation : commencer par B sur une ou deux sources faciles (Île-de-France, Isère), avec
la comparaison N / N-1, et garder C comme usage immédiat. A vient ensuite, si des cas sont
signalés dans les grandes villes.

## 7. Prochaines étapes

1. Vérifier les sources non trouvées : Grand Est (délibérations de la commission permanente),
   Castres, Lyon (Webdelib).
2. Prototype B :
   - liste des délibérations culture de la commission permanente d'Île-de-France sur 2 ans ;
   - bénéficiaires extraits du PDF ;
   - comparaison d'une année à l'autre ;
   - mesure : combien de « disparitions », et combien correspondent à un cas connu.
3. Corriger dans la base les points relevés : dates en 2027, lieu réel d'un festival,
   doublons d'événements (itération 0, § 3.8).

## 8. Lister, cibler une période et poller : essai sur des villes de cas (09/12/2026)

Scripts des essais (brouillons non testés, pour refaire les essais et s'en inspirer) :
`src/exploration/brouillons/`, avec leur README.

Question : pour une commune, comment obtenir la **liste** des actes (pas un PDF isolé),
la restreindre à la période d'un cas, puis la relever régulièrement et ne télécharger que
les nouveaux ?

| Source | Niveau | Comment lister | Filtre de période | Identifiant stable | Texte |
|---|---|---|---|---|---|
| Toulouse, deliberations.toulouse.fr | communal | requête POST `?p=ajaxRechercheDocument` (celle du formulaire de recherche) : `typePublication=arretes` (arrêtés, décisions du maire, autorisations) ou `deliberations` ; réponse en tableau HTML (référence, titre, type, date de publication, lien PDF) ; jusqu'à 500 lignes par page | `annee` et `mois` (de publication) | référence de l'acte (`ARVT-23-1200`, `DEC-7715`) | PDF texte ; recherche limitée aux titres |
| Plateformes Mégalis et partenaires (publication-actes.fr), par ex. Vierzon | communal, intercommunal | API JSON `data-api.publication-actes.fr/mq_apis/actes/v1/search` (schéma `swagger.json`) : `siren`, `types_actes`, `classifications`, `query`, pagination par `page_suivante` | `date_debut` / `date_fin` (date de l'acte), `date_de_publication_debut` / `_fin`, au format `AAAA-MM-JJTHH:MM:SSZ` | `id` et `hash` du document | PDF, souvent scannés ; la recherche `query` porte sur le texte (OCR côté plateforme), en OU sur les mots |
| Carpentras (carpentras.dematdoc.eu) | communal | portail DematDOC (application JavaScript) ; actes de moins de deux mois, archive depuis le 11/10/2024, liens PDF plus anciens sur le site | à étudier (appels de l'application) | à étudier | PDF |

Contenu observé :
- Toulouse : en septembre 2023, 2 160 actes publiés, dont 2 104 autorisations de voirie,
  29 décisions du maire, 21 arrêtés et 6 arrêtés temporaires. Les autorisations se filtrent
  par type. Le titre seul suffit souvent à trier : « Arrêté d'interdiction d'un spectacle »
  (arrêté de police du maire, 11/2023) est un acte du type recherché.
- Vierzon : 96 actes en 3 mois et demi, dont 13 arrêtés (type 2, `99_AT`), classés selon la
  nomenclature ACTES (6.1.7 police, 5.4 délégations). Les décisions du maire n'y sont pas
  publiées une par une : elles le sont dans le « compte rendu des décisions prises par le
  Maire », un PDF scanné du conseil suivant.

Polling proposé, le même pour toutes les sources :
1. **Lister** la période (Toulouse : année et mois ; Mégalis : dates de publication), puis
   écrire un état `cache/actes/<source>/liste.csv` (référence, titre, type, date, URL, vu le).
2. **Comparer** à l'état précédent : les références nouvelles sont à télécharger. Au premier
   passage, on remonte la période voulue mois par mois.
3. **Télécharger** seulement les PDF des actes nouveaux et retenus : pas les autorisations de
   voirie, et seulement les titres ou classifications qui touchent à la culture, la police
   ou les mises à disposition. Ils vont dans `cache/actes/<source>/pdf/`.
4. **Relever** chaque jour les publications des 30 derniers jours (une publication peut
   arriver en retard), avec une pause entre les requêtes.

Essai sur les cas :

| Cas | Niveau, type d'acte | Ce que la liste montre |
|---|---|---|
| Annulation d'un concert (09/2023) | communal, annulation par la mairie | aucun arrêté ni décision dans les titres de septembre 2023 : l'annulation est passée sans acte publié, ou dans un acte au titre neutre |
| Déprogrammation d'un spectacle (automne 2026) | communal, décision du maire | aucun arrêté ; recherche plein texte sans résultat ; à lire : comptes rendus des décisions du maire et procès-verbaux des conseils (PDF scannés, OCR nécessaire) |

## 9. Justice administrative : tribunaux administratifs (essai du 09/12/2026, passage complet du 10/12/2026)

- **Source** : open data de la justice administrative.
  - Archives ZIP mensuelles des tribunaux administratifs, depuis 06/2022 : 55 à 95 Mo et 15 000 à 26 000 décisions XML par mois, avec le texte intégral.
  - Deux familles de fichiers : décisions (`DTA_`) et ordonnances, dont les référés (`ORTA_`).
  - Noms des personnes physiques pseudonymisés.
- **Accès** : l'API du moteur de recherche (`/recherche/api/`) est interne et non documentée, et toutes les recherches par mot-clé essayées ont renvoyé 0 résultat. On garde les archives.
- **Ce qui a été lu** :
  - essai : 12 mois ;
  - passage complet : 46 mois, de 06/2022 à 12/2026, soit 3 Go, environ 800 000 décisions et 62 minutes de traitement local.
  - Cas cherchés : les 82 cas avérés, dont 37 SMA, d'un mois avant à deux mois après la date du cas.
- **Méthode** : `src/exploration/brouillons/ta_chercher_cas.py`.
  - Correspondance forte : un nom propre du cas (titre de spectacle, festival, structure), et le lieu ou un terme culture.
  - Correspondance faible : le lieu, un terme culture et un terme d'entrave.
  - Les termes présents dans plus de 60 décisions (prénoms, mots courants) sont écartés.
  - Écriture au fil de l'eau et reprise possible après un arrêt.

| Résultat | Nombre | Niveau de l'auteur, type d'acte | Juridiction, décision |
|---|---|---|---|
| Événements de la base retrouvés | 4 (1 cas SMA, 3 cas avérés ; l'un est saisi 8 fois dans la base) | État : arrêtés préfectoraux d'interdiction (2) ; régional : refus de subvention (1) ; communal : décision du maire, résiliation d'un contrat de cession (1) | tribunal administratif : référés-liberté (suspension, satisfaction partielle) ; jugement au fond (région condamnée) ; désistements (référé et fond) |
| Événements absents de la base | environ 15 | communal et État : arrêtés d'interdiction de spectacles et de concerts ; régional : subventions conventionnées non versées | tribunal administratif : surtout des référés-liberté (suspensions, satisfactions partielles, rejets) ; un jugement au fond |
| Demande d'interdiction portée par des associations contre un concert | 1 | aucun acte (abstention du préfet) | tribunal administratif, référé-liberté : demande rejetée |
| Cas non retrouvés | la plupart des cas SMA | pressions, disqualification, entraves physiques : sans acte | — |

- **Ce qui est probant** :
  - Les interdictions par arrêté (maire, préfet) sont presque toujours contestées en référé-liberté. Le référé est jugé en quelques jours, ce qui donne à la fois l'acte, sa date, son auteur et l'issue.
  - Les refus ou retraits de subvention apparaissent au fond, 1 à 4 ans après les faits.
  - La justice administrative fait apparaître beaucoup plus d'interdictions que la base n'en contient.
- **Limites** :
  - Les correspondances fortes restent bruitées, même après le filtre de fréquence.
  - Les cas sans acte n'ont pas de trace en justice administrative. Les entraves physiques relèvent du juge judiciaire.
  - Les noms d'artistes qui sont parties à l'instance sont pseudonymisés, alors que les titres de spectacles et les noms de festivals ou de structures restent lisibles.
  - Les dates erronées de l'export (2014, 2027) empêchent de chercher certains cas.
  - Les recours au fond jugés après 12/2026 ne sont pas encore publiés.
- Liste nominative des décisions trouvées : `outputs/exploration/ta_trouvailles.md`, non versionné. Décision du 10/12/2026 : ces événements ne sont pas ajoutés à la base des cas.
- **Prochaines étapes possibles** :
  - Scan systématique, sans partir des cas : référé-liberté (article L. 521-2 du code de justice administrative) + interdiction + concert, spectacle, festival, représentation, sur les 46 mois.
  - Recours contre les refus de subvention : par nom de structure, sans fenêtre de dates.
  - Plus tard : les cours administratives d'appel et le Conseil d'État (appels des référés).

## Sources

- Paris : [publications administratives](https://www.paris.fr/bmo)
- Marseille : [recueil des actes administratifs](https://www.marseille.fr/mairie/conseil-municipal/recueil-des-actes-administratifs)
- Lyon : [bulletin municipal](https://www.lyon.fr/vie-municipale/bulletin-municipal)
- Toulouse :
  - [consulter un arrêté municipal](https://metropole.toulouse.fr/demarches/consulter-un-arrete-municipal)
  - [exemple de décision](https://deliberations.toulouse.fr/data/archive/20250109_VILLE_DECISION_DEC-8303.pdf)
- Nice : [recueil des actes administratifs](https://www.nice.fr/fr/le-conseil-municipal/le-recueil-des-actes-administratifs)
- Carpentras : [exemple d'arrêtés publiés](https://www.carpentras.fr/fileadmin/mediatheque/carpentras/pdf/arretes_-_decrets/Arretes_municipaux/ARRETES_2022/ARRETES_1709_A_1729-PUBLICATION_16122022.pdf)
- Orange : [exemple de recueil](https://www.ville-orange.fr/IMG/pdf/raa__aout_2021_ville___orange.pdf)
- Amiens : [exemple de procès-verbal](https://www.amiens.fr/Media/services/Assemblees/Conseil-municipal/2025/2025_12_11/2025_12_11-Proces-verbal)
- Île-de-France :
  - [site des délibérations](https://www.iledefrance.fr/toutes-les-actualites/le-site-des-deliberations-cp-et-cr-et-autres-actes-administratifs-de-la-region-ile-de-france)
  - [liste des rapports votés](https://data.gouv.fr/es/datasets/liste-des-rapports-votes)
- Auvergne-Rhône-Alpes : [exemple Webdelib](https://edelib.auvergnerhonealpes.fr/webdelib/files/unzip/seance_758/235_d1538665780909.pdf)
- Bourgogne-Franche-Comté : [exemple de dossier de presse](https://www.bourgognefranchecomte.fr/sites/default/files/2026-06/DP%20-%20Commission%20permanente%20du%2029%2005%202026.pdf)
- Isère : [exemple de BODI](https://competences.isere.fr/sites/default/files/bodi-n407-mars2024-deliberations-t2.pdf)
- Morbihan : [délibérations sur data.gouv.fr](https://www.data.gouv.fr/en/datasets/6081708f919885c0fa68885c/)
- Ille-et-Vilaine : [exemple de délibération](https://www.ille-et-vilaine.fr/sites/iev/files/rapports/Deliberation_2025_50656_signe.pdf)
- Cadre de publication : [Ville de Bordeaux](https://www.bordeaux.fr/publication-des-actes-de-la-ville-de-bordeaux)
