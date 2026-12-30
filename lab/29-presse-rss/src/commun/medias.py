"""
medias.py — conventions sur les médias, communes à plusieurs scripts
====================================================================

Colonne fournisseur_source.blocage_anti_bot (le site refuse la lecture
de ses pages) : une valeur qui commence par PREFIXE_BLOCAGE_AUTO est
posée et levée automatiquement par la collecte ; toute autre valeur est
saisie à la main et jamais modifiée.
"""

PREFIXE_BLOCAGE_AUTO = "auto :"


def blocage_automatique(valeur):
    """True si le blocage a été posé par la collecte."""
    return (valeur or "").startswith(PREFIXE_BLOCAGE_AUTO)
