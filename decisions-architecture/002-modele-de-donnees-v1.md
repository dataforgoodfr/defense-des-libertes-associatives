# 002. Modèle de données V1 : fixer les liens maintenant, ajouter les champs plus tard

2026-11-19 · Modèle de données · Acceptée · Jun Suzuki, avec le SMA pour les vocabulaires

## Contexte

Le premier usage de la base est d'importer l'historique du SMA, puis celui de l'OLA. Le modèle part du document de modèle de données du 2026-10-08, discuté avec le SMA. Une fois des cas saisis, changer un lien entre tables coûte une migration ; ajouter un champ, une table ou une valeur ne coûte presque rien.

## Décision

La V1 est le plus petit schéma qui permet l'import : elle fixe les liens, et les champs manquants arriveront par ajouts.

- **Un cas** a un titre, une description, une date en trois champs (année, mois, et jour quand il est connu), un statut parmi quatre et une case « Médiatisé ».
- **Lieu.** Un cas est lié à une commune, ou à une région quand il n'a pas de commune. Les communes viennent du référentiel officiel (geo.api.gouv.fr), avec leur code INSEE et leurs coordonnées.
- **Vocabulaires.** Types d'entrave, motifs, conséquences, secteurs et types de cible sont des tables de référence liées au cas, plusieurs valeurs par cas. Leurs valeurs reprennent le tableur du SMA, pour que l'import corresponde une à une.
- **Auteurs.** `cas_auteur` contient une ligne par auteur d'un cas : un type d'auteur (la catégorie filtrée sur le site), un échelon pour les élu·es, une orientation politique, un rôle (`Décision`, `Pression`, `Exécution`) et un détail en texte libre (« Préfecture de l'Isère »). Chaque orientation porte une `famille` (extrême droite, droite…) pour les filtres du site.
- **Type d'entrave sur le cas**, pas sur l'auteur : les sources ne disent jamais quel auteur a commis quel type.
- **Structures visées** liées au cas, plusieurs par cas, chacune avec sa commune. La cible (organisateur·ice, artiste) se saisit une seule fois, sur le cas.
- **Sources** liées au cas, plusieurs dans les deux sens : un cas a plusieurs sources, et une source peut couvrir plusieurs cas.
- **Recensement.** `cas_organisation` lie un cas à chaque organisation qui l'a recensé, avec la date de recensement. Un cas vu par le SMA et l'OLA reste un seul cas, avec deux lignes « Recensé par ».
- **Traçabilité.** Pas de champ « Validé par » en V1 : l'historique de NocoDB garde l'auteur, l'ancienne et la nouvelle valeur et la date de chaque changement de statut.
- **Noms.** Tables en snake_case français ; titres de champs en français accentué, tels que les voient les personnes qui saisissent ; colonnes en snake_case ASCII.

## Schéma

Les tables et leurs liens à la date de la décision. Chaque lien se lit de gauche à droite : `}o--o|` relie chaque ligne à une ligne au plus de l'autre table (un cas, une commune), `}o--o{` à plusieurs lignes dans les deux sens (un cas, plusieurs secteurs). Le libellé d'un lien est le titre du champ dans NocoDB.

```mermaid
erDiagram
    direction LR
    region {
        SingleLineText libelle "libelle"
    }
    type_entrave {
        SingleLineText libelle "libelle"
    }
    motif {
        SingleLineText libelle "libelle"
    }
    consequence {
        SingleLineText libelle "libelle"
    }
    secteur {
        SingleLineText libelle "libelle"
    }
    type_cible {
        SingleLineText libelle "libelle"
    }
    type_auteur {
        SingleLineText libelle "libelle"
    }
    echelon {
        SingleLineText libelle "libelle"
    }
    orientation_politique {
        SingleLineText libelle "libelle"
        SingleSelect famille "famille"
    }
    organisation {
        SingleLineText libelle "libelle"
    }
    commune {
        SingleLineText nom "Nom"
        SingleLineText code_insee "Code INSEE"
        SingleLineText departement "Département"
        Decimal latitude "latitude"
        Decimal longitude "longitude"
    }
    source {
        SingleLineText titre "titre"
        URL url "url"
        SingleLineText media "Média"
        Date date_publication "Date de publication"
        SingleSelect type "type"
    }
    structure {
        SingleLineText Nom "Nom"
        Checkbox est_association "est_association"
    }
    cas {
        SingleLineText titre "Titre"
        LongText description "Description"
        Number annee "Année"
        SingleSelect mois "Mois"
        Number jour "Jour"
        SingleSelect statut "Statut"
        Checkbox mediatise "Médiatisé"
    }
    cas_auteur {
        SingleLineText detail_auteur "Détail de l'auteur"
        SingleSelect role "Rôle"
    }
    cas_organisation {
        Date date_recensement "Date de recensement"
        Lookup nom_de_l_organisation "Nom de l'organisation"
        Formula libelle "Libellé"
    }
    commune }o--o| region : "Région"
    structure }o--o| commune : "Commune"
    cas }o--o| commune : "Commune"
    cas }o--o| region : "Région"
    cas }o--o{ structure : "Structures"
    cas }o--o{ source : "Sources"
    cas }o--o{ type_entrave : "Types d'entrave"
    cas }o--o{ motif : "Motifs"
    cas }o--o{ consequence : "Conséquences"
    cas }o--o{ secteur : "Secteurs"
    cas }o--o{ type_cible : "Cibles"
    cas }o--o| orientation_politique : "Couleur de la mairie"
    cas_auteur }o--o| cas : "Cas"
    cas_auteur }o--o| type_auteur : "Type d'auteur"
    cas_auteur }o--o| echelon : "Échelon"
    cas_auteur }o--o| orientation_politique : "Orientation politique"
    cas_organisation }o--o| cas : "Cas"
    cas_organisation }o--o| organisation : "Organisation"
```

## Options écartées

- **Une ligne « entrave » par cas et par type, portant l'auteur et l'orientation** : les sources ne relient pas un type à un auteur. La V1 sépare les types (sur le cas) et les auteurs (`cas_auteur`).
- **Une table des mandats municipaux** (commune, orientation) pour connaître la couleur de la mairie : remplacée par un lien direct du cas vers une orientation, « Couleur de la mairie », en attendant que le SMA tranche.
- **Une table « esthétique » sous chaque secteur** : raison non documentée.
- **Un seul secteur par cas, une source rattachée à un seul cas** : raison non documentée. La V1 permet plusieurs secteurs par cas et plusieurs cas par source.
- **Le nom « Signalements » pour `cas_organisation`** : il évoque les signalements publics adressés à l'OLA.
- **Communes saisies à la main** : le référentiel officiel évite les fautes de frappe et fournit les coordonnées de la carte.
- **Listes déroulantes pour les vocabulaires** : raison non documentée. La question reste ouverte : une liste déroulante empêche les personnes qui saisissent d'ajouter une valeur par erreur, mais ne porte que son libellé.

## Conséquences

- Les auteurs nommés restent en texte libre : un même auteur peut s'écrire différemment d'un cas à l'autre, jusqu'à une table des auteurs.
- Rapprocher un cas d'une fiche du SMA ou de l'OLA demandera un champ de référence externe.
- Le lien vers une seule commune ne couvre pas un cas sur plusieurs communes.
- À trancher : la couleur de la mairie ; un cas par événement ou par structure ; les cas sur plusieurs communes ; la façon de rapprocher deux fiches en doublon ; le statut des cas importés, que le SMA voudrait en `Brouillon` plutôt qu'en `À valider`.

Voir `nocodb/schema/schema_v1.py`.
