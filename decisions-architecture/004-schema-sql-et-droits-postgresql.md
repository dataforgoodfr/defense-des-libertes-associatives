# 004. La base des cas est un schéma PostgreSQL décrit en SQL, et PostgreSQL applique les droits Administrateur et Partenaire

2026-12-11 · Modèle de données · Proposée · Mathieu Raimbault, avec l'équipe technique

## Contexte

Deux rôles doivent se partager les cas. L'administrateur peut tout faire. Le partenaire modifie tous les cas et leurs fiches liées, mais pas les listes de référence, et ne peut pas passer un cas à « Validé ». NocoDB gratuit ne limite les droits ni par table, ni par champ, ni par ligne. C'est donc PostgreSQL qui doit les appliquer, avec un utilisateur PostgreSQL et un projet NocoDB par rôle.

Sur Clever Cloud, l'add-on PostgreSQL ne permet pas de créer une base. Son utilisateur ne peut créer d'utilisateurs qu'avec l'attribut `CREATEROLE`, que le support accorde à la demande.

Les tables créées par les scripts de [001](001-structure-de-la-base-en-code.md), via l'API de NocoDB, n'ont ni clé étrangère ni `enum`. Les liens et les listes déroulantes n'existent que dans les métadonnées du projet d'origine. Un projet branché sur ces tables avec un autre utilisateur PostgreSQL les voit donc sans aucun lien, avec 18 tables de jointure affichées comme des tables ordinaires et le statut en texte libre (essai local du 11 décembre 2026).

## Décision

- `nocodb/postgres/schema.sql` décrit les tables, les liens (clés étrangères et tables de liens), les listes (`enum`) et les triggers. `nocodb/postgres/permissions.sql` décrit les utilisateurs PostgreSQL et leurs droits. Il remplace `schema_v1.py` et les scripts de `nocodb/schema/`.
- Les tables vivent dans un schéma `cas` de la base de NocoDB, l'unique base de l'add-on. Une seule sauvegarde couvre donc NocoDB et les cas.
- Deux utilisateurs PostgreSQL, `administrateur` et `partenaire`, ont chacun leur projet NocoDB. Ils n'ont de droits que sur `cas`, regroupés dans `permissions.sql`.
- Les changements de structure passent par une migration SQL relue en pull request, reportée dans `schema.sql`, puis par une synchronisation des deux projets.

Ce schéma est plus simple à maintenir et à faire évoluer que les tables de NocoDB, rendues lisibles aux autres projets par des ajouts.

## Options écartées

- **Garder les tables de [001](001-structure-de-la-base-en-code.md) et ajouter des clés étrangères sur leurs 18 tables de jointure.** Essayé sur un lien, ça marche. Mais il faut un script de plus après chaque `apply.py`, et des droits sur les colonnes internes de NocoDB (`updated_at`, `updated_by`, `nc_row_meta`) que celui-ci met à jour à chaque lien. Le statut reste aussi en texte libre, et une mise à jour de NocoDB qui ajoute une colonne interne casserait les liens du partenaire.
- **Copier les métadonnées du projet d'origine vers les projets des rôles.** La fonction prévue pour ça, « Custom Link », demande une licence Enterprise (essayée). La copie directe en SQL dépend de tables internes non documentées, et contourne une fonction payante.
- **Une base séparée, `cas_libertes`.** L'add-on ne permet pas d'en créer une, et les sauvegardes Clever Cloud ne couvrent que la base de l'add-on.
- **Grist**, dont les règles d'accès couvrent ce besoin gratuitement. Écarté pour l'instant : il faudrait changer d'outil et migrer, la connexion SSO demande une clé d'activation renouvelée chaque année, et une instance seule ne se réplique pas.
- **NocoDB Business ou Enterprise**, qui a des droits par table et par champ : payant, prix non étudié.

## Conséquences

- [001](001-structure-de-la-base-en-code.md) est remplacée. La structure reste décrite en code, mais en SQL. Les scripts de `nocodb/schema/` sont supprimés et restent dans l'historique git.
- Il faut `CREATEROLE` sur l'add-on de production et sur tout add-on vers lequel on restaure. Après une restauration, `installer.py --droits` remet les utilisateurs et leurs droits.
- Il n'y a pas encore d'outil de migration : l'ordre et l'historique des migrations se suivent à la main.
- Les cas éventuellement saisis dans la base créée par [001](001-structure-de-la-base-en-code.md) sont à recopier dans `cas`. Ce n'est pas scripté.
- Questions ouvertes : Clever Cloud autorise-t-il la connexion d'utilisateurs créés par nos soins depuis l'extérieur ? Comment mettre en place ce système sur l'environnement de Dev, qui semble être un environnement partagé ? Combien de connexions NocoDB va-t-il créer si nous avons trop de rôles différents ?

Voir `nocodb/PERMISSIONS.md`, `nocodb/README.md`, `nocodb/SAUVEGARDE.md` et `nocodb/postgres/`.
