"""Paragraphes du corps d'un article dans le HTML d'une page.

Le texte d'une page ne se limite pas à l'article : en-tête, date et
lieu de publication, encadré de l'auteur (« Écrit par … Journaliste,
passée par La Provence à Avignon … »), articles liés, commentaires,
pied de page. Repris dans le texte, ces blocs trompent l'extraction
(des communes de la biographie de l'auteur deviennent des lieux du
cas) et le score.

Lecture avec html.parser (bibliothèque standard), en suivant
l'imbrication des balises :

  * zone de l'article : à partir de l'élément de départ (conteneur
    propre au média, sinon <article>) et jusqu'à SA balise fermante ;
    un <article> imbriqué (carte « à lire aussi ») est ignoré et ne
    termine pas la lecture ;
  * blocs ignorés, avec tout leur contenu : balises hors corps
    (aside, footer, nav, figure, form, header, script…) et éléments
    dont une classe ou l'identifiant désigne un bloc annexe (auteur,
    biographie, articles liés, partage, commentaires, newsletter,
    publicité…) : MOTS_BLOCS_ANNEXES ;
  * seuls les paragraphes <p> sont gardés ; le filtrage des
    paragraphes eux-mêmes (longueur, « lire aussi », signature,
    adresse électronique, paywall) est fait par l'appelant
    (pages.extraire_contenu_page).
"""

import re
from html.parser import HTMLParser

# balises dont le contenu n'est jamais du corps d'article
BALISES_IGNOREES = {
    "aside", "footer", "nav", "figure", "figcaption", "form", "header",
    "script", "style", "noscript", "button", "svg", "template", "iframe",
}
# balises sans fermeture (ne s'empilent pas)
BALISES_VIDES = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "source", "track", "wbr",
}
# morceaux de classe ou d'identifiant d'un bloc annexe ; comparés à
# chaque mot de classe (« author-box », « article__bio »…)
MOTS_BLOCS_ANNEXES = re.compile(
    r"(author|auteur|byline|signature|bio\b|biograph|related|similar|"
    r"recommend|read-?more|lire-?aussi|a-lire|newsletter|subscribe|"
    r"abonn|share|partage|social|comment|footer|breadcrumb|promo|"
    r"advert|\bpub\b|outbrain|taboola|tags?$|keywords?$|sidebar|"
    r"paywall|teaser|most-?read|plus-?lus)", re.I)


# balises qui contiennent toute la page ou tout l'article : jamais un
# bloc annexe, quelles que soient leurs classes (<body class="…
# right-sidebar"> de Place Gre'net faisait ignorer toute la page)
BALISES_JAMAIS_ANNEXES = {"html", "body", "main"}
# mots de classe qui décrivent la page ou l'article et non un bloc :
# classes WordPress de l'article (« category-abonnement », « tag-… »,
# « post-… », « type-post », « status-publish », « format-standard »,
# « postid-… », « single-… ») et mise en page (« right-sidebar »,
# « has-sidebar », « no-sidebar ») ; ignorés dans la recherche des
# blocs annexes
MOTS_DE_PAGE = re.compile(
    r"^(?:category|tag|post|type|status|format|postid|single)-"
    r"|^(?:left|right|has|with|no)-sidebar$", re.I)


def _bloc_annexe(attrs):
    """True si une classe ou l'identifiant désigne un bloc annexe."""
    return any(nom in ("class", "id") and valeur
               and any(MOTS_BLOCS_ANNEXES.search(mot) and not MOTS_DE_PAGE.search(mot)
                       for mot in valeur.split())
               for nom, valeur in attrs)


class _LecteurArticle(HTMLParser):
    """Collecte le texte des <p> du premier élément lu (la zone de
    l'article), hors blocs ignorés, jusqu'à la fermeture de cet
    élément."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pile = []           # [(balise, ignorée ?)] des éléments ouverts
        self.ignore = 0          # nombre d'éléments ignorés ouverts
        self.paragraphe = None   # morceaux du <p> en cours, None hors <p>
        self.paragraphes = []
        self.fini = False

    def handle_starttag(self, tag, attrs):
        if self.fini or tag in BALISES_VIDES:
            if tag == "br" and self.paragraphe is not None:
                self.paragraphe.append(" ")
            return
        # un <article> dans la zone de l'article est une carte (autre
        # article mis en avant) : ignoré avec son contenu
        ignoree = (tag in BALISES_IGNOREES
                   or (tag not in BALISES_JAMAIS_ANNEXES and _bloc_annexe(attrs))
                   or (tag == "article" and bool(self.pile)))
        self.pile.append((tag, ignoree))
        self.ignore += ignoree
        if tag == "p" and not self.ignore:
            self.paragraphe = []

    def handle_endtag(self, tag):
        if self.fini or not any(t == tag for t, _ in self.pile):
            return                       # fermeture orpheline : ignorée
        while self.pile:
            ouvert, ignoree = self.pile.pop()
            self.ignore -= ignoree
            if ouvert == "p" and self.paragraphe is not None:
                self.paragraphes.append("".join(self.paragraphe))
                self.paragraphe = None
            if ouvert == tag:
                break
        if not self.pile:
            self.fini = True             # zone de l'article refermée

    def handle_data(self, data):
        if self.paragraphe is not None and not self.ignore and not self.fini:
            self.paragraphe.append(data)


def paragraphes_article(html_zone):
    """Textes bruts des paragraphes de l'article, html_zone commençant
    par la balise ouvrante de la zone de l'article (ou par le début de
    la page, à défaut)."""
    lecteur = _LecteurArticle()
    lecteur.feed(html_zone)
    lecteur.close()
    if lecteur.paragraphe:
        lecteur.paragraphes.append("".join(lecteur.paragraphe))
    return lecteur.paragraphes
