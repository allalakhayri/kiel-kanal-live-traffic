-- 02_mmsi_and_canal_coverage.sql
-- Unique MMSIs per day, station class breakdown, and vessels inside the canal rough box
-- and lock areas.

SELECT
  provider,
  CAST(DATE_TRUNC('day', received_at) AS DATE) AS day_utc,
  COUNT(*) AS total_frames,
  COUNT(DISTINCT mmsi) AS unique_mmsis_total,
  COUNT(DISTINCT CASE WHEN mmsi_class = 'SHIP' THEN mmsi END) AS unique_ship_mmsis,
  COUNT(DISTINCT CASE WHEN mmsi_class <> 'SHIP' THEN mmsi END) AS unique_non_ship_mmsis,
  COUNT(DISTINCT CASE WHEN is_position AND in_canal_rough_box AND mmsi_class = 'SHIP' THEN mmsi END)
    AS unique_ships_in_canal_box,
  COUNT(DISTINCT CASE WHEN is_position AND in_brunsbuettel_lock_area AND mmsi_class = 'SHIP' THEN mmsi END)
    AS unique_ships_brunsbuettel,
  COUNT(DISTINCT CASE WHEN is_position AND in_holtenau_lock_area AND mmsi_class = 'SHIP' THEN mmsi END)
    AS unique_ships_holtenau,
  COUNT(DISTINCT CASE WHEN ais_class = 'A' AND mmsi_class = 'SHIP' THEN mmsi END) AS unique_class_a_ships,
  COUNT(DISTINCT CASE WHEN ais_class = 'B' AND mmsi_class = 'SHIP' THEN mmsi END) AS unique_class_b_ships
FROM ais_flat
WHERE received_at IS NOT NULL
GROUP BY 1, 2
ORDER BY provider, day_utc;
