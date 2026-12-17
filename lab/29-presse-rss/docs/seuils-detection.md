# Seuils de détection : choix, gains et pertes

Ce document explique le seuil qui décide si un article devient un cas,
ce que le choix actuel fait gagner et perdre, et comment le revoir à
chaque réentraînement du modèle. **À mettre à jour à chaque
réentraînement** (§ 4).

## 1. Principe (depuis le schéma v17, 03/12/2026)

Le modèle donne un score de 0 à 100 à chaque article : une estimation
de la probabilité que ce soit un cas d'entrave. Un **seuil unique** par
type d'article transforme ce score en décision :

| Type d'article | Score ≥ seuil | Score < seuil |
|---|---|---|
| pre_source (titre + résumé du flux) | cas possible créé dans la table `cas` (à valider dans NocoDB) ; la page est scrapée en priorité pour compléter le cas | écartée : pas de cas, page jamais scrapée |
| source (page scrapée) | cas possible créé (cas d'une URL saisie sans pre_source) | pas de cas ; si sa pre_source a été retenue, la page complète quand même le cas existant |

La décision est recopiée sur l'article (`cas_possible` = 1 ou 0). La
validation humaine se fait dans NocoDB, sur le cas (`cas.cas_avere` :
1 = avéré, 0 = pas un cas, vide = à valider).

Il n'y a plus de tranche intermédiaire « à revoir » : soit l'article
passe la barrière et un cas est proposé à la validation, soit il est
écarté.

Les seuils sont des **réglages d'exploitation**, pas des paramètres du
modèle : `config/parametres.toml`, section `[detection]`
(`seuil_pre_source`, `seuil_source`). Les changer ne demande pas de
réentraîner ; relancer ensuite `scoring/nlp_scoring.py` pour recalculer
les décisions.

## 2. Choix actuel : pre_source 60, source 50

Choisi le 02/12/2026, modèle n°4, sur la revue des cas du 18 au 29/11
(`revue_cas`, 274 articles traités, 257 vrais cas validés).

### Ce qu'on avait avant (deux seuils, modèle n°4)

| | pre_source | source |
|---|---|---|
| écarté | < 10 | < 5 |
| à revoir (relecture humaine) | 10 à 79 | 5 à 90 |
| cas créé | ≥ 80 | ≥ 91 |

Sur la période : 105 vrais cas signalés sur 257 (rappel 41 %), précision
91 % (105 justes sur 115 vérifiés) ; 148 vrais cas laissés « à revoir »,
4 réellement perdus.

### Ce que donnent les seuils 60 / 50

Simulation sur les 152 vrais cas non signalés de la période :

| Seuils pre_source / source | Vrais cas rattrapés | Rappel estimé |
|---|---|---|
| 70 / 60 | 61 | environ 65 % |
| **60 / 50 (retenu)** | **85** | **environ 74 %** |
| 50 / 40 | 90 | environ 76 % |

Descendre sous 60 / 50 n'apporte presque plus rien (5 cas de plus pour
beaucoup plus d'articles) ; monter à 70 / 60 en perd 24.

### Ce qu'on gagne

- **Rappel** : environ 74 % des vrais cas deviennent un cas à valider,
  contre 41 % ; 85 vrais cas de la période n'auraient plus été
  manqués.
- **Simplicité** : un seul état par article (cas ou pas cas) ; le
  travail des utilisateurs métier se fait au même endroit (NocoDB).
- **Scraping ciblé** : seules les pages des articles retenus sont
  lues, en priorité ; moins de requêtes vers les médias.

### Ce qu'on perd

- **Plus de cas à valider, dont davantage de faux** : la précision au
  seuil 60 / 50 n'est pas mesurable avec la revue des cas (elle ne
  liste pas les non-cas écartés). À mesurer avec la simulation de
  l'entraînement (§ 4) et sur les premières semaines de validation
  dans NocoDB. Ordre de grandeur attendu : nettement sous les 91 %
  du seuil 80.
- **Les vrais cas sous le seuil sont perdus sans relecture** :
  sur la période, environ 63 vrais cas avaient un score pre_source
  entre 10 et 59 (ou une page entre 5 et 49) ; avec l'ancienne
  tranche « à revoir », ils restaient visibles pour une personne ;
  désormais ils sont écartés. Le rapport `priorites` (groupes 4 et 5 :
  écartés juste sous le seuil, écartés avec un mot d'entrave dans le
  titre) sert de contrôle par échantillon.
- **Plus de scraping de la tranche intermédiaire** : une pre_source
  sous 60 n'est jamais scrapée, alors que la page aurait pu révéler un
  cas. C'était le choix « on écarte » (03/12/2026), au profit de la
  simplicité et de la charge sur les médias.

## 3. Historique des seuils

| Date | Modèle | pre_source | source | Base du choix | Rappel | Précision |
|---|---|---|---|---|---|---|
| jusqu'au 03/12/2026 | n°3, n°4 | bas 10, haut 80 | bas 5, haut 91 | seuils calculés par l'entraînement (précision visée 90 %) | 41 % | 91 % |
| 03/12/2026 | n°4 | 60 | 50 | revue des cas 18-29/11 (§ 2) | ~74 % (estimé) | à mesurer |

Ajouter une ligne à chaque changement de seuil ou de modèle.

## 4. À chaque réentraînement : revoir les seuils

1. Réentraîner :
   `uv run python src/scoring/entrainer_score.py`.
   La console donne, pour chaque type d'article, au seuil actuel de
   `config/parametres.toml` : le nombre d'articles retenus, la
   précision et le rappel (sur les articles validés, scores hors pli).
   Le modèle (`scoring/modele_score_v2.json`, rubrique « evaluation »)
   garde un tableau par seuil de 5 en 5 (retenus, précision, rappel).
2. Choisir le seuil : le plus haut seuil qui garde le rappel visé
   (aujourd'hui environ 75 %), à condition que le nombre de cas à
   valider par semaine reste tenable pour l'équipe. Le fichier
   `scoring/modele_score_v2_simulation.csv` donne le score de chaque
   article validé pour refaire le calcul.
3. Modifier `config/parametres.toml` si besoin, puis rescorer :
   `uv run python src/scoring/nlp_scoring.py`.
   Pour changer de seuil SANS changer de modèle, voir d'abord l'effet
   sur la base : `rapports_validation.py --rapport nouveaux_cas
   --seuil-pre-source N --seuil-source M` (cas créés, retirés, gardés ;
   précision estimée sur les articles déjà étiquetés). Après un
   réentraînement, ce rapport n'est juste qu'une fois la base rescorée
   (il lit les scores enregistrés).
4. Contrôler avec `rapports_validation.py --rapport revue_cas` (précision,
   rappel, vrais cas manqués et leur raison) et `--rapport priorites`
   (écartés juste sous le seuil).
5. **Mettre à jour ce document** : § 2 (choix, gains, pertes) et une
   ligne au § 3.

Attention : un nouveau modèle déplace les scores. Un même seuil peut
donner un rappel et une précision très différents d'un modèle à l'autre
(exemple : avec le modèle n°4, un titre typique « Le maire annule le
concert du rappeur sous la pression de militants » passe de 79 à 77).
Ne jamais garder un seuil sans l'avoir revérifié sur le nouveau modèle.
