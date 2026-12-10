# Délibérations municipales — avancement

Travail `lab/28-deliberations-municipales/`. Spécification : `lab/docs/specs.md` § 10. Plan : `lab/docs/progress.md` § 5. Une ligne par itération, mise à jour à la fin de chacune.

Vue d'ensemble par niveau (communal, intercommunal, départemental, régional, État, justice) et par type d'acte : `synthese-niveaux-actes.md`.

| Itération | État | Résultat clé | Compte rendu |
|---|---|---|---|
| 0 — Reconnaissance | faite (09/12/2026) | 2 338 collectivités au format SCDL sur data.gouv.fr, dont 1 289 communes, à 88 % bretonnes (Mégalis) ; +90 producteurs sur OpenDataSoft ; PDF lisibles ; tri par mots-clés naïf = bruit ; cas du SMA : les délibérations n'en voient qu'une petite partie (retraits de subvention, surtout départements et régions) ; recherche des cas dans le SCDL (09/12) : aucun acte d'entrave trouvé, 7 communes des cas sur 18 publient, aucune collectivité auteure d'un retrait de subvention ne publie en SCDL ; sur l'ensemble des 82 cas avérés (63 événements) : aucun acte d'entrave trouvé, 12 communes sur 36 publient | `iteration-0-reconnaissance.md`, `iteration-0-sources-hors-scdl.md` (arrêtés et décisions du maire, commissions permanentes : 4 grandes villes sur 5 publient, régions et départements chacun à sa façon ; un retrait de subvention ne laisse souvent aucun acte ; listage possible à Toulouse (moteur de recherche) et sur publication-actes.fr (API JSON), aucun acte trouvé pour les deux cas essayés ; brouillons dans `src/exploration/brouillons/` ; tribunaux administratifs, 46 mois lus pour les 82 cas avérés : 4 événements de la base retrouvés (1 cas SMA, 3 cas avérés), environ 15 interdictions absentes de la base ; le référé-liberté contre une interdiction est le meilleur détecteur trouvé ; § 9) |
| 1 — Catalogue et collecte | en pause (09/12/2026) : attend les décisions sur le périmètre et les sources | — | `iteration-1-collecte.md` (à écrire) |
| 2 — Repérage culture et entrave | à faire | — | — |
| 3 — Texte intégral des candidats | à faire | — | — |
| 4 — Polling régulier et intégration | à faire | — | — |
| 5 — Couverture | à faire | — | — |

## Décisions prises

- 08/12/2026 : on commence par le SCDL (data.gouv.fr), Delib'IA dans un second temps.
- 08/12/2026 : un compte rendu par itération et cette page de synthèse.
- 09/12/2026 : stockage en fichiers CSV dans le dossier du travail jusqu'à l'itération 3 ; téléchargements dans `lab/28-deliberations-municipales/cache/`, non versionné. Ce sont les propositions de specs § 10.6, appliquées par défaut au lancement de l'itération 1 et révisables.

- 09/12/2026 : `cache/` rangé par source (`referentiels/`, `datagouv/`, `opendatasoft/`), avec un `_index.csv` par dossier de fichiers ; chaque nouvelle source aura son dossier (`cache/actes/<source>/`).
- 09/12/2026 : les scripts d'essai sur les actes hors SCDL sont gardés en brouillons, non testés, dans `src/exploration/brouillons/`. On ne les implémente pas sans décision.
- 10/12/2026 : les événements trouvés en justice administrative et absents de la base des cas n'y sont pas ajoutés. Ils restent listés dans `outputs/exploration/ta_trouvailles.md` (non versionné).

## Décisions attendues

- Arrêtés et décisions du maire dans le périmètre ? Une partie existe en open data, parfois au format SCDL (itération 0, § 3.2). Dans les cas du SMA, les décisions du maire pèsent autant que les délibérations (itération 0, § 3.6).
- Départements et régions (commissions permanentes) : à ajouter aux sources ? Ce sont eux qui votent la plupart des retraits de subvention (itération 0, § 3.6).
- Lecture des PDF : quelle dépendance facultative (itération 3) ?
- Date du cas : date de la délibération ou de l'événement visé ?
- Actes hors SCDL : quel scénario (grandes villes, commissions permanentes ciblées avec comparaison N / N-1, qualification seulement) ? Recommandation : commissions permanentes sur Île-de-France et Isère (`iteration-0-sources-hors-scdl.md` § 6).
- Justice administrative : scan systématique des référés-liberté contre les interdictions de spectacles (sans partir des cas) ? (liste dans `outputs/exploration/ta_trouvailles.md`, non versionné ; `iteration-0-sources-hors-scdl.md` § 9)
- OCR des PDF scannés : les décisions du maire de certaines communes ne sont publiées que dans des comptes rendus scannés (`iteration-0-sources-hors-scdl.md` § 8).
- Corrections dans la base des cas : dates en 2027, lieu réel d'un festival, doublons d'événements (`iteration-0-reconnaissance.md` § 3.8 ; `iteration-0-sources-hors-scdl.md` § 3.4).
