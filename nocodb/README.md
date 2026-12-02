# NocoDB

Back-office de saisie et de qualification des cas, déployé sur Clever Cloud
(organisation SMA, app `nocodb-sma`, taille S) au-dessus de l'add-on PostgreSQL
`postgres-nocodb-sma` : https://nocodb-sma.cleverapps.io

- `Dockerfile` : image officielle NocoDB, version épinglée.
- `start-clever.sh` : construit `NC_DB` à partir des variables `POSTGRESQL_ADDON_*`
  injectées par Clever Cloud (mot de passe encodé), puis lance NocoDB. S'arrête en
  erreur si aucune base n'est configurée, plutôt que de démarrer sur SQLite.
- `.env.example` : les variables à définir sur l'app.
- `docker-compose.yaml` : test local contre un PostgreSQL 18.
- `SAUVEGARDE.md` et `test-restauration.sh` : sauvegardes, restauration et test local de restauration.
- `PERMISSIONS.md` et `postgres/` : prototype local des droits SMA et OLA, et questions avant la production.

NocoDB stocke tout dans PostgreSQL : ses propres tables (`nc_*`, dans `public`) et
une table de données par schéma de base (un schéma par base NocoDB). Les projets SMA et
OLA lisent une base à part (voir plus bas). Rien n'est
écrit sur le disque de l'app, qui est effacé à chaque redéploiement.

## Tester en local

```sh
docker compose -f nocodb/docker-compose.yaml up --build
# http://localhost:8080 ; arrêter et tout effacer, y compris la base cas_libertes :
docker compose -f nocodb/docker-compose.yaml down -v
```

## Droits SMA et OLA : le fonctionnement

En local seulement pour l'instant ; la production attend les réponses aux questions de [PERMISSIONS.md](PERMISSIONS.md).

NocoDB gratuit ne sait pas limiter les droits par fiche. C'est donc PostgreSQL qui les applique, et chaque organisation a son projet et son utilisateur PostgreSQL :

| Organisation | Projet NocoDB | Utilisateur PostgreSQL | Droits |
|---|---|---|---|
| SMA | Cas SMA | `sma` | Tout modifier, valider |
| OLA | Cas OLA | `ola` | Modifier ses fiches non validées, choisir dans les tables de référence |

- **Une seule base de données**, `cas_libertes` : les deux projets sont deux connexions aux mêmes tables. Un cas modifié dans l'un est modifié dans l'autre.
- **Un projet et un utilisateur par organisation**, pas par personne. Chaque membre a son compte NocoDB, « Editor » de son seul projet. L'admin est propriétaire des deux.
- **Les tables et les droits** sont en SQL dans `postgres/schema.sql`. **Les titres** affichés sont dans `postgres/configure_nocodb.py`.

### Installer

Il faut Docker, Python 3.12 et curl.

1. Lancer NocoDB et créer le compte admin sur http://localhost:8080.
   ```sh
   docker compose -f nocodb/docker-compose.yaml up -d --build
   ```
   Au tout premier démarrage, attendre une dizaine de secondes de plus avant l'étape 4.
2. Copier `.env.example` en `.env` dans `nocodb/` et y ajouter les lignes suivantes. Le jeton est celui de l'admin (avatar, « Account settings », « Tokens »).
   ```
   NOCODB_URL=http://localhost:8080
   NOCODB_TOKEN=...
   ```
3. Créer la base, les utilisateurs PostgreSQL, les droits, les valeurs de référence et les communes. Les mots de passe sont générés dans `nocodb/.env`.
   ```sh
   python3 nocodb/postgres/installer.py
   ```
4. Créer les deux projets, les connecter et mettre les titres en français.
   ```sh
   python3 nocodb/postgres/configure_nocodb.py
   ```
5. Créer un compte par membre (« Sign up »), puis l'ajouter comme « Editor » à son projet, et à lui seul.
6. Vérifier les droits avec un compte de test par projet, voir [PERMISSIONS.md](PERMISSIONS.md#installer-en-local). Le test ferme les sessions ouvertes de ces deux comptes.
   ```sh
   python3 nocodb/postgres/test_droits.py
   ```

### Modifier la base

Les tables ne se modifient pas depuis NocoDB, mais en SQL, dans cet ordre :

1. **Sauvegarder** la base `cas_libertes`.
   ```sh
   umask 077 && mkdir -p ~/sauvegardes-sma
   docker compose -f nocodb/docker-compose.yaml exec -T postgres \
     pg_dump -U nocodb -Fc cas_libertes > ~/sauvegardes-sma/cas_libertes-$(date +%F-%H%M).dump
   ```
2. **Écrire la migration** et reporter le même changement dans `schema.sql`. `schema.sql` ne sert qu'à créer une base neuve, il ne met pas à jour une base existante.
3. **L'appliquer** en une seule transaction :
   ```sh
   docker compose -f nocodb/docker-compose.yaml exec -T postgres \
     psql -U nocodb -d cas_libertes -v ON_ERROR_STOP=1 -1 < migration.sql
   ```
   Pour une nouvelle table, inclure dans la migration :
   - ses droits (`GRANT SELECT … TO sma, ola`, plus l'écriture si besoin). **Sans droits, NocoDB ne voit pas la table** ;
   - ses triggers, si l'OLA peut y écrire, sur le modèle de `schema.sql`. **Sans eux, l'OLA pourrait modifier les fiches du SMA.**
4. **Mettre à jour les projets**, section suivante.
5. **Compléter `test_droits.py`** pour les nouvelles tables, puis le lancer.

Il n'y a pas encore d'outil de migration : l'ordre et l'historique des migrations sont à suivre à la main.

### Mettre à jour les projets

NocoDB ne voit pas seul les changements faits en SQL. Après chaque migration :

1. **Synchroniser les métadonnées** de la source `cas_libertes` **dans chacun des deux projets**, depuis l'interface avec le compte admin (réglages du projet, bases externes). Un jeton d'API n'en a pas le droit.
2. **Ajouter les titres français** des nouveaux champs, liens et tables dans `FIELD_TITLES`, `LINK_TITLES` et `TABLE_TITLES` de `configure_nocodb.py`. Une nouvelle table absente de `TABLE_TITLES` arrête le script.
3. **Relancer le script**. Il ne change que ce qui diffère.
   ```sh
   python3 nocodb/postgres/configure_nocodb.py
   ```
4. **Reprendre les vues** (filtres, ordre des champs) dans chaque projet si besoin : elles ne sont pas partagées.

| Changement en SQL | Après synchronisation |
|---|---|
| Nouvelle colonne | Nouveau champ, avec le nom SQL comme titre |
| Nouvelle table avec ses droits | Nouvelle table |
| Nouvelle clé étrangère vers une table lisible | Nouveau champ lien |
| Nouvelle valeur d'`enum` | Nouvelle option dans la liste |
| Titres français existants | Conservés |

Types à utiliser : `varchar` (texte court), `text` (texte long), `enum` (liste), `date`, `boolean`, clé étrangère (lien). Éviter les colonnes `created_at` et `updated_at`, et `NOT NULL` sur une colonne remplie par un trigger (voir PERMISSIONS.md).

### Ajouter une organisation

Un nouvel utilisateur PostgreSQL, sa valeur dans l'enum `proprietaire`, ses droits, son projet dans `PROJECTS`, et **une révision des triggers**, qui ne connaissent que `sma` et `ola` : un autre utilisateur ayant le droit d'écrire ne serait pas limité.

## Premier déploiement

Depuis la racine du dépôt, avec [clever-tools](https://www.clever-cloud.com/developers/doc/cli/) :

```sh
clever create --type docker --org SMA --region par nocodb-sma
clever service link-addon postgres-nocodb-sma
clever env set CC_APP_FOLDER nocodb
clever env set NC_AUTH_JWT_SECRET "$(openssl rand -hex 32)"
clever env set NC_PUBLIC_URL https://nocodb-sma.cleverapps.io
clever env set NC_DISABLE_TELE true
clever domain add nocodb-sma.cleverapps.io
clever scale --flavor S
clever deploy
clever logs
```

`clever create` écrit un `.clever.json` à la racine du dépôt, qui relie le dossier
local à l'app. Il ne contient pas de secret mais reste propre à chacun : ne pas le
committer (par exemple `echo .clever.json >> .git/info/exclude`). Pour relier un
autre poste à l'app existante : `clever link nocodb-sma --org SMA`.

Dès que l'app répond, créer le compte administrateur : le premier compte inscrit
devient super admin. Puis inviter les autres utilisateurs depuis NocoDB.

## Taille de l'instance

NocoDB utilise environ 600 à 750 Mo de mémoire au repos (mesuré en local). Sur une
instance XS (1 Go, partagé avec le système et Docker), Node.js plafonne sa mémoire
vers 330 Mo et NocoDB plante au démarrage (`JavaScript heap out of memory`). La
taille S (2 Go) suffit avec les réglages par défaut.

## Redéployer

- Après un changement de variable (`clever env set`) : `clever restart`. Les
  variables ne sont lues qu'au démarrage.
- Après un merge sur `main` : `clever deploy` depuis `main` à jour.

## Mettre à jour NocoDB

1. Lire les notes de version : https://github.com/nocodb/nocodb/releases
2. Changer le tag dans `Dockerfile` et tester en local.
3. Merger, puis `clever deploy` depuis `main`. NocoDB migre ses tables au démarrage :
   vérifier qu'une sauvegarde récente de l'add-on existe avant.

## Limites connues

- Pas de stockage de pièces jointes : tant qu'un bucket Cellar n'est pas configuré
  (`NC_S3_*`), un fichier téléversé dans NocoDB est perdu au redéploiement.
- Le support de PostgreSQL 18 n'est pas documenté par NocoDB ; il a été vérifié
  en local avec la version 2026.10.1 (démarrage, création de base et de table,
  sessions conservées après redémarrage).
