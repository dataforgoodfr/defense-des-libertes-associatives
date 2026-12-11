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
- `PERMISSIONS.md` et `postgres/` : droits Administrateur et Partenaire, testés en local, et questions avant la production.

NocoDB stocke tout dans PostgreSQL : ses propres tables (`nc_*`, dans `public`) et
une table de données par schéma de base (un schéma par base NocoDB). Les projets Administrateur et
Partenaire lisent le schéma `cas` de cette même base (voir plus bas). Rien n'est
écrit sur le disque de l'app, qui est effacé à chaque redéploiement.

## Tester en local

```sh
docker compose -f nocodb/docker-compose.yaml up --build
# http://localhost:8080 ; arrêter et tout effacer, y compris le schéma cas :
docker compose -f nocodb/docker-compose.yaml down -v
```

## Droits Administrateur et Partenaire : le fonctionnement

Testé en local, avec un utilisateur propriétaire de la base qui a l'attribut `CREATEROLE`, comme celui de l'add-on une fois l'attribut accordé par le support Clever Cloud. La production attend encore les réponses aux questions de [PERMISSIONS.md](PERMISSIONS.md).

NocoDB gratuit ne sait pas limiter les droits par table ni par champ. C'est donc PostgreSQL qui les applique, et chaque rôle a son projet et son utilisateur PostgreSQL :

| Rôle | Projet NocoDB | Utilisateur PostgreSQL | Droits |
|---|---|---|---|
| Administrateur | Administrateur | `administrateur` | Tout lire, créer, modifier et supprimer, valider |
| Partenaire | Partenaire | `partenaire` | Créer, modifier et supprimer tous les cas et leurs fiches liées, sauf passer un cas à « Validé » ; choisir dans les tables de référence |

- **Un schéma `cas`** dans la base de NocoDB, l'unique base de l'add-on : les deux projets sont deux connexions aux mêmes tables. Un cas modifié dans l'un est modifié dans l'autre. Les deux utilisateurs n'ont aucun droit hors de `cas`, donc ni sur les comptes et jetons de NocoDB ni sur ses autres projets. Une seule sauvegarde couvre tout.
- **Un projet et un utilisateur par rôle**, pas par personne ni par organisation. Chaque membre a son compte NocoDB, « Editor » du seul projet de son rôle. L'admin NocoDB est propriétaire des deux.
- **Les tables** sont en SQL dans `postgres/schema.sql`, **les utilisateurs et leurs droits** dans `postgres/permissions.sql`. **Les titres** affichés sont dans `postgres/configure_nocodb.py`.

### Installer

Il faut Python 3.12, curl et psql. Les scripts se connectent à PostgreSQL de l'extérieur, avec l'URI de l'utilisateur propriétaire de la base (`POSTGRESQL_ADDON_URI`), en local comme sur Clever Cloud.

1. Lancer NocoDB et créer le compte admin.
   - En local : `docker compose -f nocodb/docker-compose.yaml up -d --build`, puis http://localhost:8080. PostgreSQL est publié sur `127.0.0.1:5433`.
   - Sur Clever Cloud : l'app `nocodb-sma`. L'utilisateur de l'add-on doit avoir l'attribut `CREATEROLE` (`SELECT rolcreaterole FROM pg_roles WHERE rolname = current_user`), accordé par le support.
2. Écrire le fichier d'environnement, hors du dépôt pour la production (par exemple `~/.config/d4g/nocodb-prod.env`, nommé par `NOCODB_ENV`), ou `nocodb/.env` en local. Le jeton est celui de l'admin (avatar, « Account settings », « Tokens »).
   ```
   NOCODB_URL=http://localhost:8080
   NOCODB_TOKEN=...
   NOCODB_DB_HOST=postgres:5432   # en local seulement : le nom sous lequel NocoDB joint PostgreSQL
   ```
3. Créer le schéma, les utilisateurs PostgreSQL, les droits, les valeurs de référence et les communes. Les mots de passe d'`administrateur` et `partenaire` sont générés dans le fichier d'environnement : le garder, il sert aussi après une restauration.
   ```sh
   read -rs POSTGRESQL_ADDON_URI && export POSTGRESQL_ADDON_URI   # en local : postgresql://nocodb:nocodb@127.0.0.1:5433/nocodb
   python3 nocodb/postgres/installer.py
   ```
4. Créer les deux projets, les connecter et mettre les titres en français.
   ```sh
   python3 nocodb/postgres/configure_nocodb.py
   ```
5. Créer un compte par membre (« Sign up »), puis l'ajouter comme « Editor » au projet de son rôle, et à lui seul.
6. Vérifier les droits avec un compte de test par projet, voir [PERMISSIONS.md](PERMISSIONS.md#installer). Le test ferme les sessions ouvertes de ces deux comptes.
   ```sh
   python3 nocodb/postgres/test_droits.py
   ```

### Modifier la base

Les tables ne se modifient pas depuis NocoDB, mais en SQL, dans cet ordre :

1. **Sauvegarder** la base, comme dans [SAUVEGARDE.md](SAUVEGARDE.md#faire-un-dump-à-la-main).
2. **Écrire la migration** et reporter le même changement dans `schema.sql`. `schema.sql` ne sert qu'à créer une base neuve, il ne met pas à jour une base existante.
3. **L'appliquer** en une seule transaction :
   ```sh
   docker run --rm -i -e POSTGRESQL_ADDON_URI -e PGOPTIONS='-c search_path=cas' postgres:18 \
     sh -c 'psql -v ON_ERROR_STOP=1 -1 "$POSTGRESQL_ADDON_URI"' < migration.sql
   ```
   Pour une nouvelle table, inclure dans la migration :
   - ses droits, dans `permissions.sql` (et `installer.py --droits` pour les appliquer) : `SELECT` pour les deux rôles, l'écriture pour `administrateur`, et pour `partenaire` seulement si ce n'est pas une table de référence. **Sans droits, NocoDB ne voit pas la table**.
4. **Mettre à jour les projets**, section suivante.
5. **Compléter `test_droits.py`** pour les nouvelles tables, puis le lancer.

Il n'y a pas encore d'outil de migration : l'ordre et l'historique des migrations sont à suivre à la main.

### Mettre à jour les projets

NocoDB ne voit pas seul les changements faits en SQL. Après chaque migration :

1. **Synchroniser les métadonnées** de la source `cas` **dans chacun des deux projets**, depuis l'interface avec le compte admin (réglages du projet, bases externes). Un jeton d'API n'en a pas le droit.
2. **Ajouter les titres français** des nouveaux champs, liens et tables dans `FIELD_TITLES`, `LINK_TITLES` et `TABLE_TITLES` de `configure_nocodb.py`. Une nouvelle table absente de `TABLE_TITLES` arrête le script.
3. **Relancer le script**. Il ne change que ce qui diffère.
   ```sh
   python3 nocodb/postgres/configure_nocodb.py
   ```
4. **Reprendre les vues** (filtres, ordre des champs) dans chaque projet si besoin : elles ne sont pas partagées.

| Changement en SQL | Après synchronisation |
|---|---|
| Nouvelle colonne | Nouveau champ, avec le nom SQL en CamelCase comme titre (`date_x` donne `DateX`) |
| Nouvelle table avec ses droits | Nouvelle table |
| Nouvelle clé étrangère vers une table lisible | Nouveau champ lien |
| Nouvelle valeur d'`enum` | Nouvelle option dans la liste |
| Titres français existants | Conservés |

Types à utiliser : `varchar` (texte court), `text` (texte long), `enum` (liste), `date`, `boolean`, clé étrangère (lien). Éviter les colonnes `created_at` et `updated_at`, et `NOT NULL` sur une colonne remplie par un trigger (voir PERMISSIONS.md).

### Ajouter une organisation partenaire

Rien à changer dans la base : ses membres rejoignent le projet « Partenaire » comme « Editor ». Un nouveau rôle, lui, demande un utilisateur PostgreSQL, ses droits, son projet dans `PROJECTS`, et une révision de `garde_validation()`, qui ne limite que `partenaire`.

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
