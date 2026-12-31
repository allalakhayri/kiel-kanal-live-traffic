-- 07_provider_overlap.sql
-- MMSI overlap between aisstream and openwaters (all ships vs ships inside the canal rough box).

WITH per_mmsi AS (
  SELECT
    mmsi,
    BOOL_OR(provider = 'aisstream') AS in_aisstream,
    BOOL_OR(provider = 'openwaters') AS in_openwaters,
    BOOL_OR(provider = 'aisstream' AND is_position AND in_canal_rough_box) AS canal_aisstream,
    BOOL_OR(provider = 'openwaters' AND is_position AND in_canal_rough_box) AS canal_openwaters
  FROM ais_flat
  WHERE mmsi_class = 'SHIP'
  GROUP BY 1
)
SELECT
  'ALL_BBOX_SHIPS' AS scope,
  COUNT(*) AS total_unique_ships,
  SUM(CASE WHEN in_aisstream AND in_openwaters THEN 1 ELSE 0 END) AS in_both,
  SUM(CASE WHEN in_aisstream AND NOT in_openwaters THEN 1 ELSE 0 END) AS aisstream_only,
  SUM(CASE WHEN NOT in_aisstream AND in_openwaters THEN 1 ELSE 0 END) AS openwaters_only,
  ROUND(100.0 * SUM(CASE WHEN in_aisstream AND in_openwaters THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)
    AS jaccard_overlap_pct
FROM per_mmsi

UNION ALL

SELECT
  'CANAL_ROUGH_BOX_SHIPS' AS scope,
  COUNT(*) FILTER (WHERE canal_aisstream OR canal_openwaters) AS total_unique_ships,
  SUM(CASE WHEN canal_aisstream AND canal_openwaters THEN 1 ELSE 0 END) AS in_both,
  SUM(CASE WHEN canal_aisstream AND NOT canal_openwaters THEN 1 ELSE 0 END) AS aisstream_only,
  SUM(CASE WHEN NOT canal_aisstream AND canal_openwaters THEN 1 ELSE 0 END) AS openwaters_only,
  ROUND(100.0 * SUM(CASE WHEN canal_aisstream AND canal_openwaters THEN 1 ELSE 0 END)
    / NULLIF(COUNT(*) FILTER (WHERE canal_aisstream OR canal_openwaters), 0), 2)
    AS jaccard_overlap_pct
FROM per_mmsi;
