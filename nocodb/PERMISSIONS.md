# Droits Administrateur et Partenaire sans licence NocoDB Business

État au 11 décembre 2026 : testé en local, scripts prêts pour Clever Cloud. Le modèle SMA/OLA du 2 décembre a été remplacé par deux rôles, Administrateur et Partenaire, et la base séparée `cas_libertes` par un schéma `cas` dans la base de NocoDB, car l'add-on ne permet pas de créer une base. Rien n'est déployé en production. Le choix est proposé dans [l'ADR 004](../decisions-architecture/004-schema-sql-et-droits-postgresql.md), pas encore validé par l'équipe.

## Besoin

| | Administrateur | Partenaire |
|---|---|---|
| Voir toutes les tables | oui | oui |
| Créer, modifier, supprimer les cas, auteurs, recensements, sources, structures et leurs liens | oui | oui, pour tous les cas, quelle que soit l'organisation qui les a saisis |
| Changer le statut d'un cas | oui | oui, sauf vers « Validé » |
| Modifier un cas déjà validé, le repasser en brouillon, le supprimer | oui | oui |
| Modifier communes, régions et autres tables de référence | oui | non, sélection seulement |

## Solution

Les données existent une seule fois, dans un schéma `cas` que NocoDB n'a pas créé, à côté de ses propres tables dans l'unique base de l'add-on. Chaque rôle a son projet NocoDB, branché sur cette base avec son propre utilisateur PostgreSQL. C'est PostgreSQL qui applique les droits, tous regroupés dans la section « PERMISSIONS » de `postgres/schema.sql`.

```
membres partenaires ─── projet « Partenaire » ───── utilisateur partenaire ─────┐
                                                                                ├── schéma cas de la base de l'add-on
administrateurs ─────── projet « Administrateur » ─ utilisateur administrateur ─┘
```

- **Un projet et un utilisateur PostgreSQL par rôle**, pas par personne ni par organisation. Les membres sont « Editor » du seul projet de leur rôle ; l'admin NocoDB est propriétaire des deux.
- **Tables de référence** : `partenaire` n'a que `SELECT`.
- **Cas et fiches liées** (auteurs, recensements, sources, structures, tables de liens) : lecture et écriture pour les deux rôles. Pas de notion de propriétaire : un partenaire modifie aussi les cas saisis par une autre organisation.
- **Validation** : un trigger sur `cas` refuse à `partenaire` de passer un cas à « Validé », à la création comme à la modification. Un cas déjà validé reste modifiable.
- **Schéma** (`ALTER`, `DROP`, `TRUNCATE`, nouvelles tables) : réservé au propriétaire, l'utilisateur de l'add-on, même pour `administrateur`.
- **Tables de NocoDB** (comptes, jetons, dans `public`) et **ses autres projets** (un schéma chacun) : aucun droit pour les deux utilisateurs.

## Ce que nous avons appris

| Constat | Conséquence |
|---|---|
| Les droits par champ, par table et par ligne de NocoDB sont payants ; les rôles gratuits valent pour tout un projet | Les droits passent par PostgreSQL |
| Les webhooks sont documentés comme s'exécutant après l'écriture | Ils ne peuvent rien bloquer |
| Avec un seul utilisateur PostgreSQL, la base ne sait pas qui écrit | Un utilisateur par rôle |
| Row-level security : une modification interdite est ignorée, et NocoDB annonce un succès | Triggers, qui renvoient une vraie erreur |
| NocoDB remplace le message des erreurs `42501`, mais affiche celui des `P0001` | `RAISE EXCEPTION` simple, messages en français |
| Avec les colonnes de suivi de NocoDB (`updated_at`…), lier une commune écrit aussi dans `commune` : lien enregistré, mais erreur affichée | Pas de colonnes de suivi dans ce schéma |
| `varchar`, `enum` et clés étrangères deviennent texte court, liste déroulante et lien | Aucun type à régler à la main |
| Une colonne `NOT NULL` devient obligatoire dans le formulaire | `CHECK (… IS NOT NULL)` pour les colonnes remplies par trigger |
| NocoDB refuse de renommer un champ quand la modification du schéma est désactivée | `configure_nocodb.py` l'ouvre le temps du réglage |
| Au tout premier démarrage, une tâche de NocoDB remet les connexions externes sur le schéma `public` | Connecter les projets une fois ce premier démarrage passé. Ensuite, la connexion au schéma `cas` survit aux redémarrages et à une restauration |
| L'add-on ne permet pas de créer une base, et son utilisateur n'a `CREATEROLE` qu'à la demande du support | Un schéma `cas` dans la base de l'add-on ; `installer.py` n'a besoin que de `CREATEROLE` |

## Installer

Étapes détaillées, en local et sur Clever Cloud : [README.md](README.md#installer). Les scripts se connectent de l'extérieur avec `POSTGRESQL_ADDON_URI`, celle de l'utilisateur propriétaire de la base, qui doit avoir `CREATEROLE`.

```sh
python3 nocodb/postgres/installer.py          # schéma cas, utilisateurs, droits, communes
python3 nocodb/postgres/configure_nocodb.py   # projets, titres en français
python3 nocodb/postgres/test_droits.py        # droits des deux rôles par l'API
```

`installer.py` s'arrête si le schéma `cas` existe déjà et génère les mots de passe d'`administrateur` et `partenaire` dans le fichier d'environnement. Le test demande un compte « Editor » par projet (`TEST_ADMINISTRATEUR_EMAIL`, `TEST_ADMINISTRATEUR_PASSWORD`, `TEST_PARTENAIRE_EMAIL`, `TEST_PARTENAIRE_PASSWORD` dans `nocodb/.env`). Sans serveur de mail, créer d'abord le compte par « Sign up », puis l'ajouter au projet.

`schema.sql` ne contient aucune donnée mais le `.gitignore` exclut `*.sql` : l'ajouter avec `git add -f`.

## Vérifié

- **Schéma `cas`, 11 décembre 2026**, NocoDB 2026.10.1 et PostgreSQL 18.6 en local, dans l'ordre de la production :
  - une instance neuve reçoit d'abord l'ancienne base, avec les scripts `nocodb/schema/` de `main` (`apply.py` puis `seed_communes.py`) ;
  - `installer.py` tourne ensuite de l'extérieur, comme l'utilisateur de l'add-on : propriétaire de la base, avec `CREATEROLE` pour seul attribut (ni superutilisateur, ni `CREATEDB`, ni `BYPASSRLS`, membre d'aucun rôle). NocoDB lui-même tourne avec cet utilisateur, comme sur Clever Cloud ;
  - `configure_nocodb.py` crée les deux projets, et `test_droits.py` passe sans échec, puis de nouveau après un redémarrage de NocoDB ;
  - l'ancienne base est intacte : mêmes nombres de lignes, et `apply.py --dry-run` annonce 0 modification ;
  - `administrateur` et `partenaire` ne lisent ni les tables de NocoDB (`nc_users_v2`, `nc_api_tokens`) ni l'ancienne base, et ne créent rien dans `cas` ;
  - avec ce même utilisateur, dump, restauration `--no-privileges` dans une nouvelle base sans les utilisateurs `administrateur` et `partenaire`, puis `installer.py --droits` : utilisateurs recréés, droits appliqués ;
  - `test-restauration.sh` réussit : dump unique, restauration `--no-privileges` comme en production, puis `installer.py --droits`, qui redonne des droits identiques.
- **Modèle SMA/OLA, 2 décembre 2026**, toujours valable pour ce qui ne dépend pas des rôles : recherche d'une commune parmi 34 875 dans l'interface, cloisonnement entre projets (un Editor ne voit que son projet, ne lit pas les mots de passe de connexion, ne peut ni ajouter une connexion ni créer un projet ; l'utilisateur PostgreSQL ne peut ni désactiver un trigger, ni créer une table, ni lire la base de NocoDB), et restauration dans un PostgreSQL vide.

## Limites connues

- « Validé » reste visible dans la liste du partenaire ; le refus arrive à l'enregistrement.
- Après un refus dans le formulaire, la valeur refusée reste affichée jusqu'à l'annulation ou au rechargement.
- Dans le formulaire, les liens ne sont enregistrés qu'avec « Save record ».
- Les refus sur les tables de référence gardent le message générique en anglais.
- Les tables sont sous la source « cas » dans le menu, sous une mention « No tables ».
- Le nom affiché d'un recensement est copié de l'organisation : il ne suit pas un renommage ultérieur de celle-ci.
- Plus de date ni d'auteur de dernière modification, et pas de corbeille NocoDB : une suppression est définitive, y compris celle d'un cas validé par un partenaire.
- Vues et titres se règlent dans chaque projet. Une table ajoutée en SQL doit être resynchronisée dans les deux, et recevoir ses droits.
- `schema.sql` est la seule description du schéma. Les anciens scripts de `nocodb/schema/` ont été supprimés et restent dans l'historique git ; la base de production créée avec eux n'a plus d'outil de mise à jour dans le dépôt.

## Questions avant la production

### Bloquantes

1. **Clever Cloud** : le support accorde `CREATEROLE` à l'utilisateur de l'add-on ; une base séparée reste impossible, d'où le schéma `cas`. À confirmer avec lui :
   - le proxy de l'add-on accepte-t-il les connexions d'`administrateur` et `partenaire` ?
   - l'add-on est-il sur un serveur partagé ? Les noms de rôle valent pour tout le serveur : il faudrait alors des noms propres au projet, aussi dans `garde_validation()` ;
   - le nombre de connexions de l'offre suffit-il à NocoDB et à ses deux projets ?
   - NocoDB atteint-il l'add-on sans `NC_ALLOW_LOCAL_EXTERNAL_DBS` ?
2. **Lecture** : un partenaire peut-il voir et modifier tous les cas, y compris ceux d'une autre organisation, ses brouillons et ses données personnelles ? Le prototype dit oui.
3. **Données existantes** : la copie des cas de production n'est pas scriptée, et celle des liens reste à écrire si la production en contient.
4. **Équipe** : faire valider [l'ADR 004](../decisions-architecture/004-schema-sql-et-droits-postgresql.md), qui retient ce schéma SQL et remplace l'ADR 001.

### À trancher

5. Qui reçoit le rôle Administrateur, dans chaque organisation ?
6. Un partenaire peut modifier, dévalider ou supprimer un cas validé, donc publié : est-ce acceptable sans historique ?
7. Faut-il un historique des modifications et une corbeille ?
8. Les « Editors » peuvent-ils partager une vue publiquement ? À vérifier.

### À faire

9. Outil de migrations SQL, avec un propriétaire dédié des tables (en local, c'est le superutilisateur `nocodb`).
10. Sauvegardes : restaurer vers un nouvel add-on demande `CREATEROLE` sur celui-ci, `installer.py --droits`, et de rebrancher les deux projets sur son hôte (voir `SAUVEGARDE.md`). Pas encore essayé sur Clever Cloud.
11. Fermer l'inscription libre sur NocoDB.
12. Lancer `test_droits.py` après chaque mise à jour de NocoDB, migration et restauration, sur une copie.
13. Tester les modifications simultanées, l'import CSV et les formulaires partagés.
14. Faire essayer l'interface à une personne du SMA et une de l'OLA.

Qui a accès au projet Administrateur, au compte admin NocoDB ou au mot de passe du propriétaire contourne les limites du partenaire.
