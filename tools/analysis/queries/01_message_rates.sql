-- 01_message_rates.sql
-- Messages/s (mean and p99 per minute) by provider and message type, plus byte sizing.

WITH per_minute AS (
  SELECT
    provider,
    msg_type,
    DATE_TRUNC('minute', received_at) AS minute_utc,
    COUNT(*) AS msgs_in_min,
    SUM(frame_bytes) AS bytes_in_min
  FROM ais_flat
  WHERE received_at IS NOT NULL
  GROUP BY 1, 2, 3
),
provider_totals AS (
  SELECT
    provider,
    DATE_TRUNC('minute', received_at) AS minute_utc,
    COUNT(*) AS msgs_in_min,
    SUM(frame_bytes) AS bytes_in_min
  FROM ais_flat
  WHERE received_at IS NOT NULL
  GROUP BY 1, 2
)
SELECT
  provider,
  COALESCE(msg_type, '<NULL>') AS msg_type,
  SUM(msgs_in_min) AS total_messages,
  COUNT(*) AS active_minutes,
  ROUND(AVG(msgs_in_min) / 60.0, 4) AS mean_msg_per_sec,
  ROUND(QUANTILE_CONT(msgs_in_min, 0.99) / 60.0, 4) AS p99_msg_per_sec,
  ROUND(MAX(msgs_in_min) / 60.0, 4) AS max_msg_per_sec,
  ROUND(SUM(bytes_in_min) * 1.0 / NULLIF(SUM(msgs_in_min), 0), 1) AS mean_frame_bytes
FROM per_minute
GROUP BY 1, 2

UNION ALL

SELECT
  provider,
  'ALL_TYPES' AS msg_type,
  SUM(msgs_in_min) AS total_messages,
  COUNT(*) AS active_minutes,
  ROUND(AVG(msgs_in_min) / 60.0, 4) AS mean_msg_per_sec,
  ROUND(QUANTILE_CONT(msgs_in_min, 0.99) / 60.0, 4) AS p99_msg_per_sec,
  ROUND(MAX(msgs_in_min) / 60.0, 4) AS max_msg_per_sec,
  ROUND(SUM(bytes_in_min) * 1.0 / NULLIF(SUM(msgs_in_min), 0), 1) AS mean_frame_bytes
FROM provider_totals
GROUP BY 1
ORDER BY provider, (msg_type = 'ALL_TYPES') DESC, total_messages DESC;
