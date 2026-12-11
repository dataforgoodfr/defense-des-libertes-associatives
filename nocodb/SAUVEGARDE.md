# Sauvegarder et restaurer la base NocoDB

NocoDB garde tout dans l'add-on PostgreSQL `postgres-nocodb-sma` : ses propres tables (comptes, jetons, métadonnées des bases) et les cas, y compris le schéma `cas` des droits Administrateur et Partenaire. Sauvegarder cette seule base suffit donc à retrouver les données. Le schéma se reconstruit (`postgres/schema.sql`), mais pas les données.

Les utilisateurs `administrateur` et `partenaire` ([PERMISSIONS.md](PERMISSIONS.md)), eux, ne sont dans aucun dump, et la restauration ci-dessous écarte les droits : l'étape 3 les remet.

Un dump contient les cas, donc des données personnelles, et l'URI de l'add-on contient son mot de passe. Ni l'un ni l'autre n'entre dans le dépôt, même temporairement : un fichier retiré reste dans l'historique git. Les dumps restent hors du dépôt, de préférence sur un disque chiffré, et sont supprimés quand ils ne servent plus.

## Sauvegardes automatiques de Clever Cloud

L'add-on est sur le plan payant XXS Tiny Space, qui inclut les [sauvegardes de Clever Cloud](https://www.clever.cloud/developers/doc/deploy/databases/postgresql/#database-daily-backup-and-retention) : une par jour, faite entre 1 h 30 et 4 h UTC, et les 7 dernières conservées. Une erreur remarquée plus de 7 jours après coup ne se rattrape donc pas avec elles.

Avec le [CLI Clever Cloud](https://www.clever.cloud/developers/doc/cli/), connecté avec un compte membre de l'organisation SMA :

```sh
clever addon list --org SMA        # identifiant de l'add-on postgres-nocodb-sma : addon_…
clever database backups addon_…    # liste les sauvegardes : identifiant, date, statut
umask 077 && mkdir -p ~/sauvegardes-sma
clever database backups download addon_… <id-sauvegarde> \
  --output ~/sauvegardes-sma/nocodb-AAAA-MM-JJ.dump
```

Le fichier téléchargé est un dump au format custom de `pg_dump`, qui se restaure comme un dump fait à la main (voir plus bas).

## Faire un dump à la main

Un [`pg_dump`](https://www.postgresql.org/docs/18/app-pgdump.html) passe par une connexion normale à la base. L'URI se trouve sur la page de l'add-on dans la console Clever Cloud (`POSTGRESQL_ADDON_URI`). L'image `postgres:18` fournit un client de la même version que le serveur, sans rien installer :

```sh
read -rs POSTGRESQL_ADDON_URI && export POSTGRESQL_ADDON_URI  # coller l'URI, rien ne s'affiche
umask 077 && mkdir -p ~/sauvegardes-sma  # dossier lisible par soi seul : le dump contient des données personnelles
DUMP=~/sauvegardes-sma/nocodb-$(date +%F).dump
docker run --rm -e POSTGRESQL_ADDON_URI postgres:18 \
  sh -c 'pg_dump --format=custom --no-owner --dbname "$POSTGRESQL_ADDON_URI"' \
  > "$DUMP" || rm -f "$DUMP"
```

`read -s` garde l'URI hors de l'historique du shell, et `-e` la passe au conteneur sans l'écrire dans la ligne de commande. Si `pg_dump` échoue, le fichier à moitié écrit est supprimé, pour qu'il ne passe pas pour une sauvegarde.

## Restaurer

1. Créer une base PostgreSQL vide : un nouvel add-on, ou toute base que Clever Cloud peut joindre.
2. Y restaurer le dump avec [`pg_restore`](https://www.postgresql.org/docs/18/app-pgrestore.html), avant que NocoDB ne démarre dessus. `--exit-on-error` arrête la restauration à la première erreur, pour qu'une restauration partielle ne passe pas pour un succès. `--no-privileges` ignore les droits accordés à l'utilisateur de l'ancienne base : chaque add-on a son propre utilisateur, et un droit accordé à un utilisateur absent ferait échouer la restauration.

   ```sh
   read -rs CIBLE_URI && export CIBLE_URI  # coller l'URI de la base vide, rien ne s'affiche
   docker run --rm -i -e CIBLE_URI postgres:18 \
     sh -c 'pg_restore --no-owner --no-privileges --exit-on-error --dbname "$CIBLE_URI"' \
     < ~/sauvegardes-sma/nocodb-AAAA-MM-JJ.dump
   ```

   Clever Cloud installe une quarantaine d'extensions sur chaque add-on (`postgis`, `postgis_tiger_geocoder`, `vector`, `pgcrypto`…), et le dump les recrée (`CREATE EXTENSION IF NOT EXISTS`). Vers un nouvel add-on, elles existent déjà. Vers un PostgreSQL ordinaire, comme celui de `docker-compose.yaml`, la restauration s'arrête sur `extension "postgis" is not available`. NocoDB n'en utilise aucune : il suffit de les retirer de la liste des objets à restaurer, avec les schémas `tiger` et `topology` qui viennent de PostGIS.

   ```sh
   DUMP=~/sauvegardes-sma/nocodb-AAAA-MM-JJ.dump
   docker run --rm -i postgres:18 pg_restore --list < "$DUMP" \
     | grep -vE ' EXTENSION | SCHEMA - (tiger|topology|tiger_data) | SCHEMA topology | (tiger|topology|tiger_data) [^ ]+ |spatial_ref_sys' \
     > ~/sauvegardes-sma/objets-nocodb.txt
   docker run --rm -i -e CIBLE_URI -v ~/sauvegardes-sma/objets-nocodb.txt:/objets.txt:ro postgres:18 \
     sh -c 'pg_restore --no-owner --no-privileges --exit-on-error -L /objets.txt --dbname "$CIBLE_URI"' \
     < "$DUMP"
   ```

   Pour la base de `docker-compose.yaml` lancée en local : `CIBLE_URI=postgresql://nocodb:nocodb@postgres:5432/nocodb`, et `--network nocodb_default` dans le second `docker run`, avant de démarrer le service `nocodb`.

3. Si le schéma `cas` existe, remettre ses utilisateurs et leurs droits avec `installer.py --droits` (voir [README.md](README.md#installer)). Il faut l'URI de la base restaurée, dont l'utilisateur doit avoir `CREATEROLE`, et le fichier d'environnement où `installer.py` a écrit les mots de passe : les projets NocoDB les ont gardés.

   ```sh
   read -rs POSTGRESQL_ADDON_URI && export POSTGRESQL_ADDON_URI  # URI de la base restaurée
   NOCODB_ENV=~/.config/d4g/nocodb-prod.env python3 nocodb/postgres/installer.py --droits
   ```

   Vers un nouvel add-on, l'hôte change : dans chaque projet (Administrateur et Partenaire), modifier la connexion de la source `cas` pour y mettre l'hôte, le port et la base du nouvel add-on. Pas encore essayé.
4. Faire pointer l'app sur la base restaurée, sans laisser l'ancienne liée : `start-clever.sh` lit les variables `POSTGRESQL_ADDON_*`, et avec deux add-ons liés NocoDB pourrait redémarrer sur l'ancienne base. Deux façons :
   - délier l'ancien add-on (`clever service unlink-addon postgres-nocodb-sma`), puis lier le nouveau (`clever service link-addon <nouvel-add-on>`) ;
   - ou définir `NC_DB` vers la base restaurée : `start-clever.sh` l'utilise en priorité sur les variables de l'add-on. NocoDB attend son propre format, pas une URI `postgresql://` : `pg://HÔTE:PORT?u=UTILISATEUR&p=MOT_DE_PASSE&d=BASE`, mot de passe encodé pour une URL (voir `start-clever.sh`).

   Puis `clever restart`, et vérifier dans NocoDB que les derniers cas saisis avant la sauvegarde sont là.
5. Garder le même `NC_AUTH_JWT_SECRET`. S'il change, les comptes restent valides mais chacun doit se reconnecter.

Qui peut restaurer : toute personne membre de l'organisation SMA sur Clever Cloud avec les droits sur l'app et l'add-on. La liste de ces personnes reste à fixer.

## Tester la restauration en local

`test-restauration.sh` rejoue une perte complète de la base sur un NocoDB local jetable, à partir de `docker-compose.yaml` (même image que sur Clever Cloud, PostgreSQL 18). Il tourne comme un projet compose séparé (`test-restauration`), avec son propre volume, et écrit le dump dans un dossier temporaire hors du dépôt, effacé à la fin.

```sh
sh nocodb/test-restauration.sh   # Docker, psql et python3 requis, ports 8080 et 5433 libres (sinon NOCODB_PORT, POSTGRES_PORT)
```

Le script :

1. démarre une instance neuve, crée un compte administrateur et un jeton d'API, lance `installer.py`, de l'extérieur comme en production, et `configure_nocodb.py` (schéma `cas`, projets Administrateur et Partenaire), et ajoute un cas témoin avec un statut (option de liste) et un motif (lien vers une table de référence) ;
2. arrête NocoDB, compte les lignes de chaque table et fait un `pg_dump` de la base ;
3. détruit le volume PostgreSQL ;
4. restaure la base dans un PostgreSQL vide avec `--no-privileges`, comme en production, remet les utilisateurs et leurs droits avec `installer.py --droits`, recompte les lignes, puis démarre NocoDB dessus ;
5. vérifie que :
   - chaque table, tables internes de NocoDB comprises, a le même nombre de lignes avant et après ;
   - une session ouverte avant la perte reste valide ;
   - l'ancien mot de passe ouvre toujours une session ;
   - l'ancien jeton d'API retrouve le cas témoin, avec son statut et son motif ;
   - le schéma, les triggers et les droits de `cas` sont identiques ;
   - les interdictions du partenaire sont toujours appliquées, et aucun des deux utilisateurs ne lit les comptes de NocoDB.

Le script a besoin d'Internet, pour charger les communes depuis geo.api.gouv.fr.

Dernier passage réussi le 11 décembre 2026, avec NocoDB 2026.10.1 :

```
== 1. instance neuve
34875 communes, 18 régions
cas témoin : test-restauration-1797011634 (Statut À valider, motif Religion)
== 2. sauvegarde
taille du dump : 1.2M
== 3. sinistre : volume détruit
== 4. restauration dans un PostgreSQL vide, puis démarrage de NocoDB
utilisateurs et droits appliqués (permissions.sql)
== 5. vérifications
mêmes nombres de lignes dans les 219 tables : OK
session ouverte avant la perte toujours valide : OK
connexion avec l'ancien mot de passe : OK
cas témoin retrouvé avec l'ancien jeton : OK
option de liste et lien du cas témoin : OK
schéma, triggers et droits identiques : OK
droits du partenaire toujours appliqués : OK
== restauration réussie
```

## Restauration d'une sauvegarde de production

Le 1er décembre 2026, la sauvegarde Clever Cloud du jour (5,2 Mo, `pg_dump` 18.6) a été téléchargée puis restaurée dans le PostgreSQL 18 de `docker-compose.yaml`, avec les commandes ci-dessus :

- sans filtre, `pg_restore` s'arrête sur `extension "postgis" is not available` ;
- avec la liste filtrée, la restauration se termine sans erreur : 230 tables, dont 2 bases NocoDB, 35 tables, 5 comptes, 1 jeton d'API et les tables de référence (34 875 communes) ;
- NocoDB 2026.10.1 démarre sur la base restaurée en 14 s, sans erreur dans ses journaux.

Aucun cas n'était encore saisi : le test montre que la structure et les comptes se restaurent, pas encore des cas réels.

## Limites

- Le test automatique porte sur une petite base locale, avec le même utilisateur et la même version de PostgreSQL des deux côtés.
- La sauvegarde de production a été restaurée en local seulement : la restauration dans un nouvel add-on Clever Cloud, avec ses extensions et un autre utilisateur, n'a pas encore été faite.
- Les nombres de lignes de la copie restaurée n'ont pas été comparés à ceux de la production.
