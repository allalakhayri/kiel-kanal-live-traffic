-- 05_metadata_time_and_sentinels.sql
-- Presence & skew of MetaData time fields + ITU-R M.1371 sentinel-value rates.

SELECT
  provider,
  COUNT(*) AS total_frames,
  SUM(CASE WHEN is_position THEN 1 ELSE 0 END) AS position_frames,
  -- MetaData time field presence & clock delta (receivedAt - MetaData.time_utc)
  ROUND(100.0 * AVG(CASE WHEN meta_time_raw IS NOT NULL THEN 1.0 ELSE 0.0 END), 2) AS pct_meta_time_present,
  ROUND(100.0 * AVG(CASE WHEN meta_time_utc IS NOT NULL THEN 1.0 ELSE 0.0 END), 2) AS pct_meta_time_parsed,
  ANY_VALUE(meta_time_raw) AS sample_meta_time_format,
  ROUND(QUANTILE_CONT(EPOCH(received_at - meta_time_utc), 0.50) FILTER (WHERE meta_time_utc IS NOT NULL), 2)
    AS p50_clock_delta_sec,
  ROUND(QUANTILE_CONT(EPOCH(received_at - meta_time_utc), 0.99) FILTER (WHERE meta_time_utc IS NOT NULL), 2)
    AS p99_clock_delta_sec,
  ROUND(100.0 * AVG(CASE
    WHEN ABS(EPOCH(received_at - meta_time_utc)) <= 300.0 THEN 1.0 ELSE 0.0
  END) FILTER (WHERE meta_time_utc IS NOT NULL), 2) AS pct_within_5min_adr0008,
  -- ITU-R M.1371 sentinel rates over position reports
  ROUND(100.0 * AVG(CASE WHEN ABS(lat - 91.0) < 0.001 OR lat IS NULL THEN 1.0 ELSE 0.0 END)
    FILTER (WHERE is_position), 3) AS pct_sentinel_lat91,
  ROUND(100.0 * AVG(CASE WHEN ABS(lon - 181.0) < 0.001 OR lon IS NULL THEN 1.0 ELSE 0.0 END)
    FILTER (WHERE is_position), 3) AS pct_sentinel_lon181,
  ROUND(100.0 * AVG(CASE WHEN ABS(sog - 102.3) < 0.05 THEN 1.0 ELSE 0.0 END)
    FILTER (WHERE is_position), 3) AS pct_sentinel_sog102_3,
  ROUND(100.0 * AVG(CASE WHEN ABS(cog - 360.0) < 0.05 THEN 1.0 ELSE 0.0 END)
    FILTER (WHERE is_position), 3) AS pct_sentinel_cog360,
  ROUND(100.0 * AVG(CASE WHEN heading = 511 THEN 1.0 ELSE 0.0 END)
    FILTER (WHERE is_position), 3) AS pct_sentinel_hdg511,
  ROUND(100.0 * AVG(CASE WHEN rot = -128 THEN 1.0 ELSE 0.0 END)
    FILTER (WHERE msg_type = 'PositionReport'), 3) AS pct_sentinel_rot_neg128,
  ROUND(100.0 * AVG(CASE WHEN ais_utc_sec >= 60 THEN 1.0 ELSE 0.0 END)
    FILTER (WHERE is_position), 3) AS pct_sentinel_ts60_63
FROM ais_flat
GROUP BY 1
ORDER BY provider;
