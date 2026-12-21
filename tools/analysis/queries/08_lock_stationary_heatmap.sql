-- 08_lock_stationary_heatmap.sql
-- Binned stationary points (SOG <= 0.5 kn) near Brunsbüttel and Kiel-Holtenau locks
-- (~55 m lat x ~65 m lon grid cells at 0.0005 deg x 0.001 deg) for geofence calibration.

SELECT
  CASE
    WHEN in_brunsbuettel_lock_area THEN 'BRUNSBUETTEL'
    WHEN in_holtenau_lock_area THEN 'KIEL_HOLTENAU'
  END AS lock_area,
  provider,
  ROUND(lat * 2000.0) / 2000.0 AS lat_bin,
  ROUND(lon * 1000.0) / 1000.0 AS lon_bin,
  COUNT(*) AS stationary_points,
  COUNT(DISTINCT mmsi) AS unique_vessels
FROM ais_flat
WHERE is_position
  AND mmsi_class = 'SHIP'
  AND (in_brunsbuettel_lock_area OR in_holtenau_lock_area)
  AND sog IS NOT NULL
  AND sog <= 0.5
  AND lat BETWEEN -90 AND 90
  AND lon BETWEEN -180 AND 180
GROUP BY 1, 2, 3, 4
ORDER BY lock_area, stationary_points DESC;
