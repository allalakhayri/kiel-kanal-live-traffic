-- 04_duplicates_and_ordering.sql
-- Exact duplicate rate within 60 s and MetaData.time_utc out-of-order rate per provider.

WITH seq AS (
  SELECT
    provider,
    mmsi,
    msg_type,
    received_at,
    meta_time_utc,
    ROUND(lat, 5) AS lat5,
    ROUND(lon, 5) AS lon5,
    sog,
    cog,
    ais_utc_sec,
    LAG(received_at) OVER (
      PARTITION BY provider, mmsi, msg_type, ROUND(lat, 5), ROUND(lon, 5), sog, cog, ais_utc_sec
      ORDER BY received_at
    ) AS prev_same_received_at,
    MAX(meta_time_utc) OVER (
      PARTITION BY provider, mmsi
      ORDER BY received_at
      ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
    ) AS max_prior_meta_time
  FROM ais_flat
  WHERE is_position AND received_at IS NOT NULL
)
SELECT
  provider,
  COUNT(*) AS total_position_frames,
  SUM(CASE
    WHEN prev_same_received_at IS NOT NULL
      AND EPOCH(received_at - prev_same_received_at) <= 60.0
    THEN 1 ELSE 0
  END) AS exact_dups_within_60s,
  ROUND(100.0 * AVG(CASE
    WHEN prev_same_received_at IS NOT NULL
      AND EPOCH(received_at - prev_same_received_at) <= 60.0
    THEN 1.0 ELSE 0.0
  END), 3) AS exact_dup_rate_pct,
  SUM(CASE WHEN meta_time_utc IS NOT NULL THEN 1 ELSE 0 END) AS frames_with_parsed_meta_time,
  SUM(CASE
    WHEN meta_time_utc IS NOT NULL
      AND max_prior_meta_time IS NOT NULL
      AND meta_time_utc < max_prior_meta_time
    THEN 1 ELSE 0
  END) AS out_of_order_frames,
  ROUND(100.0 * SUM(CASE
    WHEN meta_time_utc IS NOT NULL
      AND max_prior_meta_time IS NOT NULL
      AND meta_time_utc < max_prior_meta_time
    THEN 1.0 ELSE 0.0
  END) / NULLIF(SUM(CASE WHEN meta_time_utc IS NOT NULL THEN 1 ELSE 0 END), 0), 3)
    AS out_of_order_rate_pct
FROM seq
GROUP BY 1
ORDER BY provider;
