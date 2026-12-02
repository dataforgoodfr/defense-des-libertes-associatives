# Droits SMA et OLA sans licence NocoDB Business

État au 2 décembre 2026 : prototype complet, vérifié en local avec NocoDB 2026.10.1 et PostgreSQL 18.6. Rien n'est déployé en production, et l'équipe n'a pas encore validé ce choix.

## Besoin

| | Admin | SMA | OLA |
|---|---|---|---|
| Voir tous les cas | oui | oui | oui (à confirmer, question 2) |
| Modifier les fiches du SMA et ce qui leur est lié | oui | oui | non |
| Modifier les fiches de l'OLA | oui | oui | oui, tant que le cas n'est pas validé |
| Passer un cas à « Validé » | oui | oui | non |
| Modifier communes, régions et autres tables de référence | oui | oui (à confirmer, question 5) | non, sélection seulement |

## Solution

Les données existent une seule fois, dans une base PostgreSQL que NocoDB n'a pas créée. Chaque organisation a son projet NocoDB, branché sur cette base avec son propre utilisateur PostgreSQL. C'est PostgreSQL qui applique les droits.

```
compte OLA ── projet « Cas OLA » ── utilisateur ola ─┐
                                                     ├── base cas_libertes
compte SMA ── projet « Cas SMA » ── utilisateur sma ─┘
```

- **Un projet et un utilisateur PostgreSQL par organisation**, pas par personne. Les membres sont « Editor » de leur seul projet ; l'admin est propriétaire des deux.
- **Tables de référence** : l'OLA n'a que `SELECT`.
- **Fiches** (`cas`, auteurs, recensements, sources, structures) : une colonne `proprietaire`, remplie automatiquement, et des triggers qui refusent les écritures interdites.
- **Liens** : les triggers vérifient le cas. Une source ou une structure utilisée par un cas du SMA, ou par un cas validé, est verrouillée pour l'OLA.
- **Base interne de NocoDB** (comptes, jetons) : inaccessible à `sma` et `ola`.

## Ce que nous avons appris

| Constat | Conséquence |
|---|---|
| Les droits par champ, par table et par ligne de NocoDB sont payants ; les rôles gratuits valent pour tout un projet | Les droits passent par PostgreSQL |
| Les webhooks sont documentés comme s'exécutant après l'écriture | Ils ne peuvent rien bloquer |
| Avec un seul utilisateur PostgreSQL, les tables de liens ne disent pas qui écrit | Un utilisateur par organisation |
| Row-level security : une modification interdite est ignorée, et NocoDB annonce un succès | Triggers, qui renvoient une vraie erreur |
| NocoDB remplace le message des erreurs `42501`, mais affiche celui des `P0001` | `RAISE EXCEPTION` simple, messages en français |
| Avec les colonnes de suivi de NocoDB (`updated_at`…), lier une commune écrit aussi dans `commune` : lien enregistré, mais erreur affichée | Pas de colonnes de suivi dans ce schéma |
| `varchar`, `enum` et clés étrangères deviennent texte court, liste déroulante et lien | Aucun type à régler à la main |
| Une colonne `NOT NULL` devient obligatoire dans le formulaire | `CHECK (… IS NOT NULL)` pour les colonnes remplies par trigger |
| NocoDB refuse de renommer un champ quand la modification du schéma est désactivée | `configure_nocodb.py` l'ouvre le temps du réglage |
| Au tout premier démarrage, une tâche de NocoDB remet les connexions externes sur le schéma `public` | Les tables sont dans `public` |

## Installer en local

Prérequis : `docker compose -f nocodb/docker-compose.yaml up -d --build`, un compte admin, et `NOCODB_URL` et `NOCODB_TOKEN` (jeton de l'admin) dans `nocodb/.env`, ignoré par git.

```sh
python3 nocodb/postgres/installer.py                                  # base, utilisateurs, droits, communes
python3 nocodb/postgres/configure_nocodb.py   # projets, titres en français
python3 nocodb/postgres/test_droits.py                                # 90 vérifications, environ 30 s
```

`installer.py` s'arrête si la base existe déjà et génère les mots de passe de `sma` et `ola` dans `nocodb/.env`. Le test demande un compte « Editor » par projet (`TEST_SMA_EMAIL`, `TEST_SMA_PASSWORD`, `TEST_OLA_EMAIL`, `TEST_OLA_PASSWORD` dans `nocodb/.env`). Sans serveur de mail, créer d'abord le compte par « Sign up », puis l'ajouter au projet.

`schema.sql` ne contient aucune donnée mais le `.gitignore` exclut `*.sql` : l'ajouter avec `git add -f`.

## Vérifié

- **90 vérifications sur 90** par l'API de NocoDB, connecté avec les deux comptes « Editor ». Chaque refus vérifie aussi que les données n'ont pas bougé. Triggers de `cas` désactivés, le test échoue bien.
- **Dans l'interface, côté OLA** : création d'un cas (statut et propriétaire remplis seuls), recherche d'une commune parmi 34 875, ajout d'un motif, création d'un auteur depuis le cas, refus de « Validé », refus de modifier un cas du SMA (« Cette fiche appartient au SMA », et la cellule reprend sa valeur).
- **Dans l'interface, côté SMA** : validation d'un cas de l'OLA depuis la grille.
- **Cloisonnement** : l'OLA ne voit que son projet, ne lit pas les mots de passe de connexion, ne peut ni ajouter une connexion ni créer un projet ; l'utilisateur `ola` ne peut ni désactiver un trigger, ni créer une table, ni lire la base de NocoDB.
- **Restauration** dans un PostgreSQL vide, par `test-restauration.sh` : mêmes données, schéma, triggers et droits, et refus toujours appliqués.

## Limites connues

- « Validé » reste visible dans la liste de l'OLA ; le refus arrive à l'enregistrement.
- Après un refus dans le formulaire, la valeur refusée reste affichée jusqu'à l'annulation ou au rechargement.
- Dans le formulaire, les liens ne sont enregistrés qu'avec « Save record ».
- Les refus sur les tables de référence gardent le message générique en anglais.
- Les tables sont sous « Cas_libertes » dans le menu, sous une mention « No tables ».
- Le nom affiché d'un recensement est copié de l'organisation : il ne suit pas un renommage ultérieur de celle-ci.
- Plus de date ni d'auteur de dernière modification, et pas de corbeille NocoDB : une suppression est définitive.
- Vues et titres se règlent dans chaque projet. Une table ajoutée en SQL doit être resynchronisée dans les deux, et recevoir ses droits et ses triggers.
- `schema.sql` est la seule description du schéma. Les anciens scripts de `nocodb/schema/` ont été supprimés et restent dans l'historique git ; la base de production créée avec eux n'a plus d'outil de mise à jour dans le dépôt.

## Questions avant la production

### Bloquantes

1. **Clever Cloud** : l'add-on permet-il de créer les utilisateurs `sma` et `ola`, et une base ou un schéma séparé de NocoDB ? Sans cela, cette solution ne fonctionne pas telle quelle. NocoDB y atteint-il la base sans `NC_ALLOW_LOCAL_EXTERNAL_DBS`, et le nombre de connexions de l'offre suffit-il ?
2. **Lecture** : l'OLA peut-elle voir tous les cas du SMA, y compris les brouillons et les données personnelles ? Le prototype dit oui.
3. **Données existantes** : qui est propriétaire de l'historique ? En local, les 2 cas ont été attribués au SMA. La copie des cas n'est pas scriptée, et celle des liens reste à écrire si la production en contient.
4. **Équipe** : ce choix remplace « le schéma comme du code » par du SQL. Il mérite un ADR.

### À trancher

5. Le SMA peut-il modifier les tables de référence, ou seulement l'admin ?
6. Un cas validé doit-il rester verrouillé pour l'OLA ? Qui le dévalide ?
7. Un cas recensé par les deux organisations : qui en est propriétaire ? L'OLA ne peut pas ajouter son recensement à un cas du SMA.
8. Une source de l'OLA liée à un cas du SMA se verrouille pour l'OLA : est-ce voulu ?
9. Faut-il un historique des modifications et une corbeille ?
10. Les « Editors » peuvent-ils partager une vue publiquement ? À vérifier.

### À faire

11. Outil de migrations SQL, avec un propriétaire dédié des tables (en local, c'est le superutilisateur `nocodb`).
12. Sauvegardes : le test local couvre les deux bases et les utilisateurs. La procédure de production de `SAUVEGARDE.md` est à adapter : les utilisateurs ne sont pas dans `pg_dump`, `--no-privileges` supprime les droits, et ceux posés sur la base elle-même (`CONNECT`, `TEMP`) sont à refaire.
13. Fermer l'inscription libre sur NocoDB.
14. Lancer `test_droits.py` après chaque mise à jour de NocoDB, migration et restauration, sur une copie.
15. Tester les modifications simultanées, l'import CSV et les formulaires partagés.
16. Faire essayer l'interface à une personne du SMA et une de l'OLA.

Qui a accès au projet SMA, au compte admin ou au mot de passe du propriétaire contourne les limites de l'OLA.
