# Pistes : Google actualités et médias qui bloquent le scraping

Note de réflexion (30/11/2026), sans modification du code à ce stade. À
reprendre dans une session dédiée (voir `docs/progress.md`, § 3 « À
faire », point 12).

## 1. Google actualités

### Constat

- Google bloque régulièrement (refus HTTP 429, page « unusual traffic »),
  surtout pendant la résolution des liens. Retrouver l'URL d'un article
  demande une lecture de page Google **par article** (signature), puis
  une requête groupée « batchexecute » par flux. Ce sont ces lectures
  article par article qui déclenchent le plus souvent les 429.
- Google ne publie aucun plafond : le blocage dépend du rythme des
  requêtes, de l'empreinte du client et de la réputation de l'adresse IP.
- Aujourd'hui, le poller résout jusqu'à 60 liens par passage
  (`config/poller.toml`, `[google_news] max_a_resoudre_par_passage`),
  sans tri préalable, et interroge les recherches Google à chaque
  passage (15 min).

### Pistes d'amélioration

1. **Résoudre seulement les liens utiles.** Le flux Google donne déjà
   le titre et le nom du média : scorer d'abord sur le titre, et ne
   résoudre le lien que pour les articles non écartés (la grande
   majorité est écartée).
2. **Dédoublonner avant de résoudre.** Un article de même titre et du
   même média, déjà arrivé par un flux RSS ou un sitemap, n'a pas besoin
   d'être résolu.
3. **Interroger Google moins souvent.** FAIT (04/12/2026) : toutes les
   4 heures par défaut (`[frequences]` de `config/poller.toml`). Reste
   à ajouter : un filtre de date dans la requête (`when:7d` ou
   `when:1d`) pour ne plus récupérer d'articles anciens.
4. **Vraie pause après un 429.** Pause croissante pour tout Google
   (exponentielle avec part aléatoire, `Retry-After` respecté s'il est
   présent), au lieu de recommencer dès le passage suivant. Une page
   « unusual traffic » peut aussi arriver avec un code 200 : contrôler le
   contenu de la réponse.

### Cibler les médias français dans les requêtes

- Les recherches utilisent déjà l'édition France
  (`hl=fr&gl=FR&ceid=FR:fr`) : langue et pays de l'édition, pas la
  nationalité des médias. Des médias belges, suisses ou québécois
  francophones remontent quand même.
- Google actualités accepte dans la requête l'opérateur `site:`,
  l'exclusion par `-` et `when:`. Pistes :
  - **exclure les domaines étrangers les plus fréquents** (fiable) :
    `-site:lesoir.be -site:rtbf.be -site:lalibre.be -site:rts.ch
    -site:letemps.ch -site:ledevoir.com -site:lapresse.ca
    -site:radio-canada.ca` ; garder la liste courte (10 à 20 domaines,
    requête limitée en longueur), choisie d'après le comptage ci-dessous ;
  - **exclure des extensions entières** (`-site:.be -site:.ch -site:.ca`) :
    fonctionne en recherche Google classique, non documenté pour Google
    actualités : à tester sur une recherche avant de l'adopter ;
  - **ne garder que `site:.fr`** : déconseillé, perd les médias français
    en `.com` (bfmtv.com, reprises sur msn.com) et une partie de la
    presse locale, qui fait l'intérêt de Google.
- FAIT (04/12/2026) : filtre de la presse étrangère à la lecture du
  flux Google (`polling/flux/presse_etrangere.py`), sur le média annoncé
  par Google avant toute résolution, puis sur l'URL finale ; même
  règle au scoring. Les exclusions `-site:` dans la requête restent
  utiles pour économiser des résultats, pas pour filtrer.
- Le contrôle du périmètre (`scoring/perimetre.py`) reste le filet de
  sécurité ; filtrer dans la requête sert surtout à économiser des appels
  à Google (donc des blocages) et du scraping.

Comptage des articles Google par média, avec la part écartée hors
périmètre (pour choisir les domaines à exclure) :

```sql
SELECT fs.nom, fs.domaine_principal, COUNT(*) AS articles,
  SUM(EXISTS (SELECT 1 FROM scores_criteres sc
              WHERE sc.cible_type = 'pre_source' AND sc.cible_id = p.id
                AND sc.critere = 'hors périmètre')) AS hors_perimetre
FROM pre_sources p
JOIN flux f ON f.id = p.flux_id
JOIN fournisseur_source fs ON fs.id = p.media_id
WHERE f.url LIKE '%news.google.%'
GROUP BY fs.id
ORDER BY articles DESC
LIMIT 50;
```

### Doublon avec les flux RSS et les sitemaps ?

Probablement en partie pour les grands médias déjà suivis. L'intérêt de
Google est la **longue traîne** : la presse locale et régionale non
suivie. Piste d'organisation : utiliser Google comme **radar** pour
découvrir des médias (déjà en place : nouveaux médias créés
automatiquement, liste dans le rapport `bilan`), puis ajouter leur flux
RSS (`fournisseurs/ajouter_fournisseur.py`) et réduire la part de Google.
C'est aussi le choix de Media Cloud, qui collecte surtout par les flux
RSS des médias suivis, complétés par leurs sitemaps.

### Mesure à faire avant de décider

Part des articles Google déjà vus par un autre flux, et cas trouvés
seulement grâce à Google :

```sql
WITH g AS (SELECT p.* FROM pre_sources p JOIN flux f ON f.id = p.flux_id
           WHERE f.url LIKE '%news.google.%'),
autres AS (SELECT DISTINCT p.url_norm FROM pre_sources p JOIN flux f ON f.id = p.flux_id
           WHERE f.url NOT LIKE '%news.google.%' AND p.url_norm IS NOT NULL)
SELECT COUNT(*) AS articles_google,
  SUM(g.url_norm IN (SELECT url_norm FROM autres)) AS deja_vus_ailleurs,
  SUM(g.url_page LIKE 'https://news.google.%') AS liens_non_resolus,
  SUM(g.cas_possible = 1) AS cas_possibles,
  SUM(g.cas_possible = 1
      AND g.url_norm NOT IN (SELECT url_norm FROM autres)) AS cas_possibles_google_seul,
  SUM(g.cas_flag_reel = 1
      AND g.url_norm NOT IN (SELECT url_norm FROM autres)) AS vrais_cas_google_seul
FROM g;
```

Limite : la comparaison se fait sur l'URL nettoyée ; un même article
publié par deux médias (reprise de dépêche) n'est pas compté comme
doublon.

## 2. Médias qui bloquent le scraping

### Diagnostiquer d'abord

Le rapport `etat_medias` classe tous les médias (bon, partiel,
mauvais, bloqué, sans activité) avec leurs taux de réussite et les cas
apportés ; le rapport `erreurs_media` donne les codes d'erreur par média :

- **403 dès la première page** : identité du client refusée (en-têtes,
  empreinte TLS) ;
- **429 après quelques pages** : rythme trop élevé ;
- **paywall / contenu coupé** : autre problème (pas un blocage).

### Pistes, de la plus simple à la plus discutable

1. **En-têtes complets par média.** Envoyer l'ensemble des en-têtes d'un
   vrai navigateur (Accept, Accept-Language `fr-FR`, Referer), avec un
   profil par média dans `config/` si besoin. Les sites ne regardent pas
   seulement le User-Agent : des en-têtes absents suffisent à être
   repéré. Coût faible.
2. **Rythme par média.** Délai minimum entre deux pages d'un même site
   réglable par média (aujourd'hui commun à tous :
   `delai_min_meme_site_s`).
3. **Empreinte TLS.** Les anti-robots (Cloudflare, Akamai) identifient
   la bibliothèque TLS : même avec des en-têtes parfaits, l'empreinte de
   Python se reconnaît. La bibliothèque `curl_cffi` imite l'empreinte
   TLS / HTTP/2 d'un navigateur. Efficace, mais dépendance externe (le
   code de collecte n'utilise que la bibliothèque standard), et contourne
   une protection voulue par l'éditeur : à réserver à un média important.
4. **Demander l'accès aux éditeurs.** Pour un site partenaire, la voie la
   plus propre est que l'éditeur autorise l'adresse IP ou le User-Agent du
   robot. Pour un observatoire des libertés culturelles, quelques demandes
   ciblées aux médias clés peuvent aboutir. Les lecteurs de flux
   (Inoreader, Feedly) s'identifient clairement et documentent leur robot.
5. **Changer d'adresse IP** (proxys résidentiels tournants) : payant,
   contraire aux conditions des sites ; **non recommandé** pour ce
   projet.
6. **Ne pas scraper.** Pour un média bloqué, la décision reste prise sur
   le résumé du flux (déjà en place). Pour le texte complet, voie légale :
   Europresse (plus de 1 500 titres, majoritairement français), souvent
   accessible par une bibliothèque ou une université ; licence « veille »
   du CFC pour une veille sous forme de liens et d'extraits.

## 3. Ordre proposé

1. Lancer les requêtes SQL du § 1 et le rapport `erreurs_media`.
2. Résolution Google sélective (pistes 1 et 2 du § 1), fréquence
   réduite des recherches Google (piste 3) et exclusion des domaines
   étrangers les plus fréquents dans les requêtes.
3. En-têtes et rythme par média (pistes 1 et 2 du § 2).
4. Seulement si un média important reste bloqué : `curl_cffi` ou demande
   d'accès à l'éditeur.

## Références

- Opérateurs des recherches Google actualités (`site:`, `-`, `when:`) :
  https://serpapi.com/blog/filtering-google-news-results/

- googlenewsdecoder et refus 429 :
  https://www.techbloat.com/how-can-googlenewsdecoder-batch-links-and-handle-429s.html
- Refus « unusual traffic » de Google :
  https://apiserpent.com/blog/fix-429-unusual-traffic-scraping
- Media Cloud, collecte par RSS et sitemaps :
  https://mediacloud.org/documentation/faqs
- Causes des refus 403 (en-têtes, empreinte TLS) :
  https://scrapfly.io/blog/posts/403-forbidden-web-scraping
- En-têtes manquants : https://www.scrapeless.com/en/blog/403-web-scraping
- curl_cffi : https://github.com/lexiforest/curl_cffi
- Robot identifié, Inoreader : https://www.inoreader.com/feed-fetcher
- Europresse (BnF) : https://www.bnf.fr/fr/ressources-electroniques-de-presse
- Licence veille web du CFC :
  https://cfcopies.com/media/524/download/CFC-LICENCE-VEILLE-WEB.pdf
