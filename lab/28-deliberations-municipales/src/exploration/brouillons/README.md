# Brouillons d'exploration

Scripts écrits pendant l'exploration des actes hors SCDL (arrêtés, décisions du maire), le
09/12/2026. Compte rendu : `docs/iteration-0-sources-hors-scdl.md` § 8.

**Ce ne sont pas des outils du projet.** Ils servent à refaire les essais et à s'en inspirer le
jour où l'on implémente un relevé propre. Ce qui leur manque :
- aucun test ;
- lecture du HTML par expressions régulières, qui casse si le site change ;
- aucun état entre deux passages, donc pas de polling ;
- reprise sur erreur minimale.

Bibliothèque standard seulement. Les sorties vont dans `outputs/exploration/` (non versionné).
Une pause d'une seconde sépare deux requêtes.

| Script | Rôle |
|---|---|
| `sonder_portail.py` | page d'une commune : liens vers les actes, cadres (`iframe`) et scripts qui révèlent la plateforme utilisée |
| `toulouse_lister_actes.py` | liste des actes de Toulouse (arrêtés, décisions du maire, autorisations, ou délibérations) par année, mois ou mot-clé, en CSV |
| `megalis_lister_actes.py` | liste des actes d'une collectivité sur la plateforme publication-actes.fr (Mégalis et partenaires), par SIREN, période, type ou mot-clé, en CSV |
| `ta_chercher_decisions.py` | archives mensuelles des tribunaux administratifs (téléchargées dans `cache/justice_administrative/ta/`) : repérage culture + entrave, ou termes donnés |
| `ta_chercher_cas.py` | décisions des tribunaux administratifs rapprochées des cas (nom propre, lieu, période) ; lit seulement les mois en cache ; écrit au fil de l'eau et reprend après un arrêt (`--recommencer` pour tout refaire) ; journal dans `logs/` |
| `lire_pdf.py` | télécharge un PDF d'acte et en affiche le texte, avec `pdftotext` (Poppler) s'il est installé |

Exemples, depuis `lab/28-deliberations-municipales/` :

```
uv run python src/exploration/brouillons/sonder_portail.py https://www.ville-vierzon.fr/publication-des-actes-administratifs.html
uv run python src/exploration/brouillons/toulouse_lister_actes.py --annee 2023 --mois 09
uv run python src/exploration/brouillons/toulouse_lister_actes.py --mot spectacle --annee 2023
uv run python src/exploration/brouillons/megalis_lister_actes.py --siren 211802798 --debut 2026-08-15 --fin 2026-11-30
uv run python src/exploration/brouillons/megalis_lister_actes.py --siren 211802798 --mot spectacle
uv run python src/exploration/brouillons/lire_pdf.py https://deliberations.toulouse.fr/data/archive/20231108_VILLE_ARRETE_ARVT-23-1200.pdf
uv run python src/exploration/brouillons/ta_chercher_decisions.py --mois 2023-11
uv run python src/exploration/brouillons/ta_chercher_decisions.py --mois 2023-11 --mot "sous bracelet"
uv run python src/exploration/brouillons/ta_chercher_cas.py --cas inputs/cas_reel.csv --sma inputs/cas_sma.csv
```

Ce qu'on a appris des sources (détail dans le compte rendu) :

| Source | Point d'accès | Pièges |
|---|---|---|
| Toulouse | requête POST `https://deliberations.toulouse.fr/?p=ajaxRechercheDocument&nomDuSite=1`, celle du formulaire de recherche ; la réponse est un fragment HTML encodé en JSON | les mots-clés ne cherchent que dans les titres ; les autorisations de voirie font 97 % des actes ; jusqu'à 500 lignes par page |
| publication-actes.fr | API JSON `https://data-api.publication-actes.fr/mq_apis/actes/v1/search`, décrite par `swagger.json` | dates au format `AAAA-MM-JJTHH:MM:SSZ` (sinon erreur 500) ; `query` cherche dans le texte (OCR), avec un OU entre les mots ; pagination par `page_suivante` ; le total annoncé compte aussi les annexes |
| Carpentras | portail DematDOC (`carpentras.dematdoc.eu`), application JavaScript | appels non étudiés |
| Justice administrative (tribunaux administratifs) | archives mensuelles `https://opendata.justice-administrative.fr/DTA/AAAA/MM/TA_AAAAMM.zip` (une décision XML par fichier, texte intégral) | 55 à 95 Mo par mois, depuis 06/2022 ; `DTA_` = décisions, `ORTA_` = ordonnances (référés) ; noms des personnes physiques pseudonymisés ; l'API du moteur de recherche (`/recherche/api/`) renvoie 0 résultat sur les recherches par mot-clé ; « L. 521-2 » s'écrit aussi avec un tiret insécable ; décisions ajoutées après coup listées dans `TA_documents_reverses.csv` |
