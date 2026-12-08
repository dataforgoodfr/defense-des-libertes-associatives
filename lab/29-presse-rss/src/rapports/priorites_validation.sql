-- rapports/priorites_validation.sql : lu par
--   uv run python src/rapports/rapports_validation.py --rapport priorites
-- (fichier output/priorites.csv), ou à ouvrir dans DBeaver sur
-- data/libertes_culturelles.db. Lecture seule.
-- Articles à valider en priorité pour améliorer le modèle.
-- Une ligne par article ; valider en renseignant cas_flag_reel (1 = cas
-- réel, 0 = pas un cas) dans la table indiquée (colonne « table_a_valider »).
-- Décision du score : cas_possible = 1 (score au seuil : cas créé) ou 0
-- (écarté). Les groupes 1 et 4 se concentrent autour des seuils par
-- défaut de config/parametres.toml (source 50, pre_source 60) : à
-- ajuster ici si les seuils changent.
SELECT * FROM (
  -- 1. Pages proches du seuil : là où le modèle hésite ; le modèle des
  --    pages a le moins d'exemples, chaque étiquette compte
  SELECT 1 AS priorite, 'page : proche du seuil' AS raison,
         'sources' AS table_a_valider, s.id, s.score_detection AS score,
         CASE s.cas_possible WHEN 1 THEN 'cas possible' ELSE 'écartée' END
           AS decision, m.nom AS media, s.titre, s.url
  FROM sources s LEFT JOIN fournisseur_source m ON m.id = s.media_id
  WHERE s.cas_possible IS NOT NULL
    AND s.cas_flag_reel IS NULL AND COALESCE(s.cas_sma, 0) = 0
    AND COALESCE(s.titre, '') NOT LIKE 'Google Actualit%'
  ORDER BY ABS(s.score_detection - 50), s.id DESC LIMIT 40)
UNION ALL SELECT * FROM (
  -- 2. Résumé et page en désaccord : l'un retient, l'autre écarte
  SELECT 2, 'résumé et page en désaccord', 'sources', s.id, s.score_detection,
         CASE p.cas_possible WHEN 1 THEN 'résumé retenu (' ELSE 'résumé écarté (' END
           || p.score_detection || ') / page '
           || CASE s.cas_possible WHEN 1 THEN 'retenue' ELSE 'écartée' END,
         m.nom, s.titre, s.url
  FROM pre_sources p JOIN sources s ON s.id = p.source_id
  LEFT JOIN fournisseur_source m ON m.id = s.media_id
  WHERE p.cas_possible IS NOT NULL AND s.cas_possible IS NOT NULL
    AND p.cas_possible != s.cas_possible
    AND s.cas_flag_reel IS NULL AND p.cas_flag_reel IS NULL
    AND COALESCE(s.cas_sma, 0) = 0
    AND COALESCE(s.titre, '') NOT LIKE 'Google Actualit%'
  ORDER BY s.id DESC LIMIT 30)
UNION ALL SELECT * FROM (
  -- 3. Cas créés automatiquement, pas encore validés (cas_avere vide) :
  --    mesurent la précision et donnent des exemples positifs/négatifs nets
  SELECT DISTINCT 3, 'cas créé à valider',
         CASE WHEN cs.source_id IS NOT NULL THEN 'sources' ELSE 'pre_sources' END,
         COALESCE(cs.source_id, cs.pre_source_id),
         COALESCE(s.score_detection, p.score_detection),
         'cas ' || c.id || ' à valider', m.nom, COALESCE(s.titre, p.titre), cs.url
  FROM cas c JOIN cas_sources cs ON cs.cas_id = c.id
  LEFT JOIN sources s ON s.id = cs.source_id
  LEFT JOIN pre_sources p ON p.id = cs.pre_source_id
  LEFT JOIN fournisseur_source m ON m.id = COALESCE(s.media_id, p.media_id)
  WHERE c.cas_avere IS NULL AND c.origine != 'manuel'
    AND COALESCE(s.cas_flag_reel, p.cas_flag_reel) IS NULL
  ORDER BY c.id DESC LIMIT 40)
UNION ALL SELECT * FROM (
  -- 4. Résumés écartés juste sous le seuil (jamais scrapés) : les vrais
  --    cas manqués s'y trouvent en premier
  SELECT 4, 'résumé : écarté juste sous le seuil', 'pre_sources', p.id,
         p.score_detection, 'écartée', m.nom, p.titre, p.url_page
  FROM pre_sources p LEFT JOIN fournisseur_source m ON m.id = p.media_id
  WHERE p.cas_possible = 0 AND p.source_id IS NULL
    AND p.cas_flag_reel IS NULL
  ORDER BY ABS(p.score_detection - 60), p.id DESC LIMIT 30)
UNION ALL SELECT * FROM (
  -- 5. Écartés qui ressemblent à une entrave (mot fort dans le titre) :
  --    pour trouver les vrais cas que le modèle rate
  SELECT 5, 'écarté avec un mot d''entrave dans le titre', 'pre_sources', p.id,
         p.score_detection, 'écartée', m.nom, p.titre, p.url_page
  FROM pre_sources p LEFT JOIN fournisseur_source m ON m.id = p.media_id
  WHERE p.cas_possible = 0 AND p.cas_flag_reel IS NULL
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
