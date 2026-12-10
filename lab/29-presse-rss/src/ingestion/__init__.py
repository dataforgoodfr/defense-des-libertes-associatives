"""Entrées communes de la base, pour TOUS les parsers.

Le poller (polling/) n'est qu'une entrée parmi d'autres : tout parser
qui repère des articles ou en lit le texte (lettre d'information,
réseau social, import de fichier, API d'un éditeur...) écrit par ces
fonctions, et obtient les mêmes règles de dédoublonnage, de
rattachement au média, de score de détection et de création des cas :

  pre_sources.ajouter_pre_source(conn, url, titre, contenu, ...)
      article repéré (titre, résumé, URL) -> table pre_sources, scoré ;
      ses pages sont ensuite scrapées par le poller s'il est retenu ;
  sources.enregistrer_source(conn, url, page, provenance=...)
      texte complet d'un article -> table sources, scoré ;
  medias  média d'une URL (par domaine, création, nom) ;
  detection  score de détection isolé et traces du journal.

Un nouveau parser se range dans son propre paquet de src/ (comme
polling/), lit ses données, puis appelle ces fonctions ; il
valide lui-même sa transaction (conn.commit()). Exemple minimal :

    from ingestion import pre_sources as PRE_SOURCES
    statut, ident = PRE_SOURCES.ajouter_pre_source(
        conn, "https://www.exemple.fr/article", "Concert annulé",
        "Le maire a annulé le concert...", media_id=12,
        contexte="lettre d'information X")
    conn.commit()
"""
