-- 06_provider_overlap_and_sources.sql
-- Query A: Upstream `source` distribution (especially for Open Waters /v0).
-- Query B: MMSI overlap between providers (overall and inside the canal rough box).

-- [PART 1: UPSTREAM_SOURCE_DISTRIBUTION]
SELECT
  provider,
  COALESCE(upstream_source, '<ABSENT>') AS upstream_source,
  COUNT(*) AS frames,
  ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY provider), 2) AS pct_of_provider_frames,
  COUNT(DISTINCT CASE WHEN mmsi_class = 'SHIP' THEN mmsi END) AS unique_ships,
  COUNT(DISTINCT CASE WHEN is_position AND in_canal_rough_box AND mmsi_class = 'SHIP' THEN mmsi END)
    AS unique_ships_in_canal
FROM ais_flat
GROUP BY 1, 2
ORDER BY provider, frames DESC;
