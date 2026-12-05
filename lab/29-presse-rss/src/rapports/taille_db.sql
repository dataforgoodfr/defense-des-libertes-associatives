SELECT name, ROUND(SUM(pgsize) / 1048576.0, 1) AS mo
FROM dbstat GROUP BY name ORDER BY mo DESC LIMIT 15;

PRAGMA freelist_count;   -- pages libres (× page_size = place récupérable par VACUUM)