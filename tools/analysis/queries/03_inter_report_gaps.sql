-- 03_inter_report_gaps.sql
-- Per-vessel inter-report gaps (in seconds) for position reports, split by provider and AIS class.

WITH ordered AS (
  SELECT
    provider,
    ais_class,
    mmsi,
    received_at,
    EPOCH(received_at - LAG(received_at) OVER (PARTITION BY provider, mmsi ORDER BY received_at))
      AS gap_sec
  FROM ais_flat
  WHERE is_position
    AND mmsi_class = 'SHIP'
    AND received_at IS NOT NULL
)
SELECT
  provider,
  ais_class,
  COUNT(*) AS gap_samples,
  ROUND(QUANTILE_CONT(gap_sec, 0.50), 2) AS p50_gap_sec,
  ROUND(QUANTILE_CONT(gap_sec, 0.90), 2) AS p90_gap_sec,
  ROUND(QUANTILE_CONT(gap_sec, 0.95), 2) AS p95_gap_sec,
  ROUND(QUANTILE_CONT(gap_sec, 0.99), 2) AS p99_gap_sec,
  ROUND(MAX(gap_sec), 2) AS max_gap_sec,
  ROUND(100.0 * AVG(CASE WHEN gap_sec > 60 THEN 1.0 ELSE 0.0 END), 2) AS pct_over_60s,
  ROUND(100.0 * AVG(CASE WHEN gap_sec > 300 THEN 1.0 ELSE 0.0 END), 2) AS pct_over_5m,
  ROUND(100.0 * AVG(CASE WHEN gap_sec > 1800 THEN 1.0 ELSE 0.0 END), 2) AS pct_over_30m
FROM ordered
WHERE gap_sec IS NOT NULL AND gap_sec >= 0
GROUP BY 1, 2
ORDER BY provider, ais_class;
