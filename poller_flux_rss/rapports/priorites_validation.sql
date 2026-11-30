-- rapports/priorites_validation.sql : lu par
--   uv run python rapports/rapports_validation.py --rapport priorites
-- (fichier output/priorites.csv), ou à ouvrir dans DBeaver sur
-- output/libertes_culturelles.db. Lecture seule.
-- Articles à valider en priorité pour améliorer le modèle.
-- Une ligne par article ; valider en renseignant cas_flag_reel (1 = cas
-- réel, 0 = pas un cas) dans la table indiquée (colonne « table_a_valider »).
SELECT * FROM (
  -- 1. Pages du milieu de tranche (« à revoir ») : là où le modèle hésite ;
  --    le modèle des pages a le moins d'exemples, chaque étiquette compte
  SELECT 1 AS priorite, 'page : le modèle hésite' AS raison,
         'sources' AS table_a_valider, s.id, s.score_detection AS score,
         s.statut_detection AS statut, m.nom AS media, s.titre, s.url
  FROM sources s LEFT JOIN fournisseur_source m ON m.id = s.media_id
  WHERE s.statut_detection = 'à revoir'
    AND s.cas_flag_reel IS NULL AND COALESCE(s.cas_sma, 0) = 0
    AND COALESCE(s.titre, '') NOT LIKE 'Google Actualit%'
  ORDER BY ABS(s.score_detection - 50), s.id DESC LIMIT 40)
UNION ALL SELECT * FROM (
  -- 2. Résumé et page en désaccord : l'un dit cas, l'autre l'écarte
  SELECT 2, 'résumé et page en désaccord', 'sources', s.id, s.score_detection,
         'résumé ' || p.statut_detection || ' / page ' || s.statut_detection,
         m.nom, s.titre, s.url
  FROM pre_sources p JOIN sources s ON s.id = p.source_id
  LEFT JOIN fournisseur_source m ON m.id = s.media_id
  WHERE ((p.statut_detection = 'cas probable' AND s.statut_detection = 'écartée')
      OR (p.statut_detection IN ('écartée', 'à revoir', 'à scraper')
          AND s.statut_detection = 'cas confirmé'))
    AND s.cas_flag_reel IS NULL AND p.cas_flag_reel IS NULL
    AND COALESCE(s.cas_sma, 0) = 0
    AND COALESCE(s.titre, '') NOT LIKE 'Google Actualit%'
  ORDER BY s.id DESC LIMIT 30)
UNION ALL SELECT * FROM (
  -- 3. Cas créés automatiquement, pas encore tranchés : mesurent la
  --    précision et donnent des exemples positifs/négatifs nets
  SELECT DISTINCT 3, 'cas créé à valider',
         CASE WHEN cs.source_id IS NOT NULL THEN 'sources' ELSE 'pre_sources' END,
         COALESCE(cs.source_id, cs.pre_source_id),
         COALESCE(s.score_detection, p.score_detection),
         'cas ' || c.id || ' ' || c.statut, m.nom, COALESCE(s.titre, p.titre), cs.url
  FROM cas c JOIN cas_sources cs ON cs.cas_id = c.id
  LEFT JOIN sources s ON s.id = cs.source_id
  LEFT JOIN pre_sources p ON p.id = cs.pre_source_id
  LEFT JOIN fournisseur_source m ON m.id = COALESCE(s.media_id, p.media_id)
  WHERE c.statut = 'à valider' AND c.origine != 'manuel'
    AND COALESCE(s.cas_flag_reel, p.cas_flag_reel) IS NULL
  ORDER BY c.id DESC LIMIT 40)
UNION ALL SELECT * FROM (
  -- 4. Résumés du milieu de tranche jamais scrapés : le modèle des
  --    résumés hésite
  SELECT 4, 'résumé : le modèle hésite', 'pre_sources', p.id, p.score_detection,
         p.statut_detection, m.nom, p.titre, p.url_page
  FROM pre_sources p LEFT JOIN fournisseur_source m ON m.id = p.media_id
  WHERE p.statut_detection IN ('à revoir', 'à scraper') AND p.source_id IS NULL
    AND p.cas_flag_reel IS NULL
  ORDER BY ABS(p.score_detection - 50), p.id DESC LIMIT 30)
UNION ALL SELECT * FROM (
  -- 5. Écartés qui ressemblent à une entrave (mot fort dans le titre) :
  --    pour trouver les vrais cas que le modèle rate
  SELECT 5, 'écarté avec un mot d''entrave dans le titre', 'pre_sources', p.id,
         p.score_detection, p.statut_detection, m.nom, p.titre, p.url_page
  FROM pre_sources p LEFT JOIN fournisseur_source m ON m.id = p.media_id
  WHERE p.statut_detection = 'écartée' AND p.cas_flag_reel IS NULL
    AND (p.titre LIKE '%annul%' OR p.titre LIKE '%déprogramm%'
         OR p.titre LIKE '%censur%' OR p.titre LIKE '%interdi%'
         OR p.titre LIKE '%subvention%' OR p.titre LIKE '%retir%')
  ORDER BY p.score_detection DESC, p.id DESC LIMIT 30)
UNION ALL SELECT * FROM (
  -- 6. Écartés hors périmètre alors que le score était élevé : vérifier
  --    le contrôle langue / étranger. Part des seules lignes « hors
  --    périmètre » de scores_criteres (peu nombreuses) et garde celles
  --    du dernier score v2 de l'article : évite de parcourir tous les
  --    scores.
  SELECT 6, 'hors périmètre : ' || c.valeurs, c.cible_type || 's', c.cible_id,
         sc.score, NULL, NULL,
         COALESCE(s.titre, p.titre), COALESCE(s.url, p.url_page)
  FROM scores_criteres c
  JOIN scores sc ON sc.id = c.score_id
  LEFT JOIN sources s ON c.cible_type = 'source' AND s.id = c.cible_id
  LEFT JOIN pre_sources p ON c.cible_type = 'pre_source' AND p.id = c.cible_id
  WHERE c.critere = 'hors périmètre' AND sc.score >= 50
    AND c.score_id = (SELECT MAX(x.id) FROM scores x
                      WHERE x.cible_type = c.cible_type AND x.cible_id = c.cible_id
                        AND x.moteur_version LIKE 'score_detection%')
    AND COALESCE(s.cas_flag_reel, p.cas_flag_reel) IS NULL
  ORDER BY sc.score DESC LIMIT 20)
ORDER BY priorite;
