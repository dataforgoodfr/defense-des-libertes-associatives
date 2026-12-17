"""Tests de la lecture du corps d'un article (polling/scraping/contenu.py
et pages.extraire_contenu_page) : encadré de l'auteur, articles liés,
pied de page et texte après la fin de l'article écartés ; signature
et adresse électronique écartées ; article imbriqué (carte « à lire
aussi ») sans effet sur la fin de lecture."""

import unittest

from polling.scraping import contenu as C
from polling.scraping import pages as P

PAGE = """<html><head><title>t</title></head><body>
<header><p>Toulouse, le 4 décembre 2026 - Rubrique Culture et spectacles</p></header>
<article class="post">
  <header><h1>Le maire annule le spectacle</h1>
    <p class="meta">Publié le 4 décembre 2026 à Toulouse par la rédaction</p></header>
  <p>Le maire de Castres a annulé par arrêté le spectacle prévu samedi au théâtre
  municipal, invoquant un risque de troubles à l'ordre public.</p>
  <figure><figcaption><p>Le théâtre municipal de Castres, photo prise à Albi en 2019 par un lecteur.</p></figcaption></figure>
  <p>La compagnie dénonce une censure et annonce un recours devant le tribunal
  administratif de Toulouse dans les prochains jours.</p>
  <article class="carte"><p>Un autre article à Marseille sur un sujet différent qui ne compte pas.</p></article>
  <p>Écrit par Camélia BALISTROU, journaliste de la rédaction toulousaine depuis 2024.</p>
  <div class="author-box">
    <p>Journaliste web et print, Camélia est passée par la rédaction de La Provence à
    Avignon, par le groupe Milan Presse à Toulouse et par un média web à Barcelone.</p>
  </div>
  <p>Contact : c.balistrou@lopinion.com pour toute information complémentaire sur l'article.</p>
  <aside class="related"><p>À Lyon, un festival a lui aussi été déprogrammé en novembre dernier.</p></aside>
</article>
<footer><p>L'Opinion Indépendante, 12 rue des Arts à Toulouse, tous droits réservés.</p></footer>
<p>Texte après l'article, dans la page, à Nantes, qui ne doit pas être lu non plus.</p>
</body></html>"""


class TestContenuPage(unittest.TestCase):

    def test_corps_seul(self):
        texte, coupe = P.extraire_contenu_page(PAGE, "L'Opinion Indépendante")
        self.assertFalse(coupe)
        self.assertIn("maire de Castres a annulé", texte)
        self.assertIn("recours devant le tribunal", texte)
        for absent in ("Avignon", "Barcelone", "Albi", "Marseille", "Lyon",
                       "Nantes", "lopinion.com", "Écrit par", "Publié le",
                       "droits réservés"):
            self.assertNotIn(absent, texte, absent)

    def test_fin_d_article_renvois_et_morceaux(self):
        """Pages du scraping du 08/12/2026 : franceinfo (titres d'autres
        articles après « Vous pouvez désormais privilégier… »), ActuaLitté
        (« À LIRE - »), Ici (date seule), La Dépêche (lien interne, « Fb »,
        commentaires)."""
        page = """<article>
  <p>Publié le vendredi 17 juillet 2026 à 14h57</p>
  <p>La ville de Toulouse annonce annuler un concert du rappeur, invoquant le
  manque de forces de sécurité ce soir-là, indique l'arrêté consulté par l'AFP
  et repris par plusieurs médias régionaux dans la soirée, sans autre précision
  sur les suites que la maison de quartier entend donner à cette décision.</p>
  <p>À LIRE - À Brest, les médiathèques prises pour cible par un parti</p>
  <p>Le Homefest est un festival apolitique et ouvert à tous. Fb Pourtant, face
  à la polémique, l'association a annoncé l'annulation. Lien interne vers
  l'article n°13315852</p>
  <p>Vous pouvez désormais privilégier l'affichage des articles de franceinfo
  dans les résultats de recherche Google. Comment ça marche ?</p>
  <p>Un nouvel espoir de retrouver l'avion d'Amelia Earhart, disparu en 1937</p>
</article>"""
        texte, _ = P.extraire_contenu_page(page, "France Info")
        self.assertTrue(texte.startswith("La ville de Toulouse"))
        self.assertIn("consulté par l'AFP", texte)
        self.assertIn("ouvert à tous. Pourtant, face", texte)
        for absent in ("Publié le", "À LIRE", "Lien interne", "privilégier", "Earhart"):
            self.assertNotIn(absent, texte)

    def test_commentaires_arretent_la_lecture(self):
        page = """<article><p>Le maire a annulé le concert prévu au théâtre
  municipal pour des raisons de sécurité publique, selon la préfecture.</p>
  <p>Envie de donner votre avis ? (7 commentaires) J'ai déjà un compte</p>
  <p>Pierre : ces élus pratiquent l'entrisme afin de répandre leur idéologie.</p>
</article>"""
        texte, _ = P.extraire_contenu_page(page, "La Dépêche du Midi")
        self.assertNotIn("entrisme", texte)
        self.assertIn("Le maire a annulé", texte)

    def test_page_wordpress_elementor(self):
        """Place Gre'net (08/12/2026) : <body class="… right-sidebar"> et
        article classé « category-abonnement » faisaient ignorer toute la
        page ; le premier <article> est un commentaire ; corps dans le
        widget Elementor du contenu ; légende « © » écartée."""
        page = """<html><body class="single single-post right-sidebar">
<div class="elementor post-653067 type-post category-abonnement tag-medine">
 <div class="elementor-widget elementor-widget-theme-post-content">
  <div class="elementor-widget-container">
   <p>C'est un retrait de subvention qui fait grand bruit au festival de Gresse-en-Vercors.</p>
   <p>Jean-Pierre Barbier, président du Département. © Florent Mathieu – Place Gre'net</p>
   <p>La raison de ce retrait ? La présence du rappeur parmi les artistes programmés.</p>
  </div>
 </div>
 <div class="related-posts"><p>Le Samu social de Grenoble lance une collecte pour ses véhicules.</p></div>
</div>
<article id="comment-1" class="comment article-comment"><p>Un commentaire d'un lecteur sur cette décision.</p></article>
</body></html>"""
        texte, _ = P.extraire_contenu_page(page, "Place Gre'net")
        self.assertEqual(texte, "C'est un retrait de subvention qui fait grand bruit au festival "
                                "de Gresse-en-Vercors. La raison de ce retrait ? La présence du "
                                "rappeur parmi les artistes programmés.")

    def test_conteneur_repere_dans_un_attribut(self):
        """« entry-content » trouvé dans l'attribut : la lecture commence à
        la balise qui le porte, pas au milieu de la balise."""
        page = """<html><body><div class="site"><div class="entry-content">
  <p>Le maire a annulé le concert prévu au théâtre pour des raisons de sécurité.</p>
  <p>La compagnie annonce un recours devant le tribunal administratif de Lyon.</p>
  <p>Elle dénonce une décision prise sans concertation, à quelques jours de la date,
  alors que les billets étaient vendus et que l'équipe technique était engagée.</p>
  <p>La mairie n'a pas répondu à nos questions sur les motifs précis de l'annulation.</p>
</div><p>Texte hors de l'article, en bas de la page, qui ne doit pas être lu.</p></div></body></html>"""
        texte, _ = P.extraire_contenu_page(page, "L'Humanité")
        self.assertIn("recours devant le tribunal", texte)
        self.assertNotIn("hors de l'article", texte)

    def test_zone_trop_courte(self):
        """Premier <article> de la page = une simple carte : toute la page
        est relue (hors blocs annexes)."""
        corps = "<p>" + "Le conseil municipal a retiré la subvention du festival. " * 8 + "</p>"
        page = ("<html><body><article><p>Carte courte vers un autre article du site.</p>"
                f"</article><main>{corps}<footer><p>Pied de page à Nantes, droits réservés "
                "pour tous les contenus.</p></footer></main></body></html>")
        texte, _ = P.extraire_contenu_page(page, "Média inconnu")
        self.assertIn("retiré la subvention", texte)
        self.assertNotIn("Nantes", texte)

    def test_blocs_annexes(self):
        self.assertTrue(C._bloc_annexe([("class", "article__author-box")]))
        self.assertTrue(C._bloc_annexe([("id", "lire-aussi")]))
        self.assertFalse(C._bloc_annexe([("class", "article__content")]))

    def test_page_sans_article(self):
        paragraphes = C.paragraphes_article(
            "<html><body><p>Premier paragraphe.</p><footer><p>Pied</p></footer>"
            "<p>Second paragraphe.</p></body></html>")
        self.assertEqual(paragraphes, ["Premier paragraphe.", "Second paragraphe."])


if __name__ == "__main__":
    unittest.main()
