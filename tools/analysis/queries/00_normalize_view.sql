-- 00_normalize_view.sql
-- Normalizes hourly rotated .jsonl.gz spike recordings into a flat analytical view.
-- Expects a DuckDB table/view named `raw_lines(receivedAt VARCHAR, provider VARCHAR, frame JSON)`
-- to be registered by analyze.py (or created manually in DuckDB CLI).
--
-- Keeps raw frames as JSON so sparse message types or provider-specific fields
-- (such as Open Waters `source`) never trigger schema inference errors.

CREATE OR REPLACE VIEW ais_flat AS
WITH extracted AS (
  SELECT
    TRY_CAST(receivedAt AS TIMESTAMPTZ) AS received_at,
    LOWER(provider) AS provider,
    LENGTH(CAST(frame AS VARCHAR)) AS frame_bytes,
    json_extract_string(frame, '$.MessageType') AS msg_type,
    -- MMSI may arrive as integer or string in MetaData
    COALESCE(
      json_extract_string(frame, '$.MetaData.MMSI'),
      json_extract_string(frame, '$.MetaData.MMSI_String'),
      json_extract_string(frame, '$.Message.PositionReport.UserID'),
      json_extract_string(frame, '$.Message.StandardClassBPositionReport.UserID'),
      json_extract_string(frame, '$.Message.ExtendedClassBPositionReport.UserID'),
      json_extract_string(frame, '$.Message.ShipStaticData.UserID'),
      json_extract_string(frame, '$.Message.StaticDataReport.UserID')
    ) AS mmsi_raw,
    TRIM(COALESCE(
      json_extract_string(frame, '$.MetaData.ShipName'),
      json_extract_string(frame, '$.Message.ShipStaticData.Name'),
      json_extract_string(frame, '$.Message.StaticDataReport.ReportA.Name')
    )) AS ship_name,
    COALESCE(
      json_extract_string(frame, '$.MetaData.time_utc'),
      json_extract_string(frame, '$.MetaData.TimeUtc'),
      json_extract_string(frame, '$.MetaData.timestamp')
    ) AS meta_time_raw,
    -- Open Waters upstream source attribution (check top-level and MetaData variants)
    COALESCE(
      json_extract_string(frame, '$.source'),
      json_extract_string(frame, '$.Source'),
      json_extract_string(frame, '$.MetaData.source'),
      json_extract_string(frame, '$.MetaData.Source')
    ) AS upstream_source,
    -- Coordinates: prefer message payload over MetaData, fall back to MetaData
    COALESCE(
      TRY_CAST(json_extract(frame, '$.Message.PositionReport.Latitude') AS DOUBLE),
      TRY_CAST(json_extract(frame, '$.Message.StandardClassBPositionReport.Latitude') AS DOUBLE),
      TRY_CAST(json_extract(frame, '$.Message.ExtendedClassBPositionReport.Latitude') AS DOUBLE),
      TRY_CAST(json_extract(frame, '$.MetaData.latitude') AS DOUBLE)
    ) AS lat,
    COALESCE(
      TRY_CAST(json_extract(frame, '$.Message.PositionReport.Longitude') AS DOUBLE),
      TRY_CAST(json_extract(frame, '$.Message.StandardClassBPositionReport.Longitude') AS DOUBLE),
      TRY_CAST(json_extract(frame, '$.Message.ExtendedClassBPositionReport.Longitude') AS DOUBLE),
      TRY_CAST(json_extract(frame, '$.MetaData.longitude') AS DOUBLE)
    ) AS lon,
    COALESCE(
      TRY_CAST(json_extract(frame, '$.Message.PositionReport.Sog') AS DOUBLE),
      TRY_CAST(json_extract(frame, '$.Message.StandardClassBPositionReport.Sog') AS DOUBLE),
      TRY_CAST(json_extract(frame, '$.Message.ExtendedClassBPositionReport.Sog') AS DOUBLE)
    ) AS sog,
    COALESCE(
      TRY_CAST(json_extract(frame, '$.Message.PositionReport.Cog') AS DOUBLE),
      TRY_CAST(json_extract(frame, '$.Message.StandardClassBPositionReport.Cog') AS DOUBLE),
      TRY_CAST(json_extract(frame, '$.Message.ExtendedClassBPositionReport.Cog') AS DOUBLE)
    ) AS cog,
    COALESCE(
      TRY_CAST(json_extract(frame, '$.Message.PositionReport.TrueHeading') AS INTEGER),
      TRY_CAST(json_extract(frame, '$.Message.StandardClassBPositionReport.TrueHeading') AS INTEGER),
      TRY_CAST(json_extract(frame, '$.Message.ExtendedClassBPositionReport.TrueHeading') AS INTEGER)
    ) AS heading,
    TRY_CAST(json_extract(frame, '$.Message.PositionReport.RateOfTurn') AS INTEGER) AS rot,
    TRY_CAST(json_extract(frame, '$.Message.PositionReport.NavigationalStatus') AS INTEGER) AS nav_status,
    COALESCE(
      TRY_CAST(json_extract(frame, '$.Message.PositionReport.Timestamp') AS INTEGER),
      TRY_CAST(json_extract(frame, '$.Message.StandardClassBPositionReport.Timestamp') AS INTEGER),
      TRY_CAST(json_extract(frame, '$.Message.ExtendedClassBPositionReport.Timestamp') AS INTEGER)
    ) AS ais_utc_sec,
    CASE
      WHEN json_extract_string(frame, '$.MessageType') IN ('PositionReport', 'ShipStaticData') THEN 'A'
      WHEN json_extract_string(frame, '$.MessageType') IN (
        'StandardClassBPositionReport', 'ExtendedClassBPositionReport', 'StaticDataReport'
      ) THEN 'B'
      ELSE 'OTHER'
    END AS ais_class,
    json_extract_string(frame, '$.MessageType') IN (
      'PositionReport', 'StandardClassBPositionReport', 'ExtendedClassBPositionReport'
    ) AS is_position
  FROM raw_lines
  WHERE frame IS NOT NULL
),
parsed_time AS (
  SELECT
    *,
    LPAD(REGEXP_REPLACE(COALESCE(mmsi_raw, ''), '\.0$', ''), 9, '0') AS mmsi,
    -- Handle both ISO-8601 and aisstream's Go-style "2026-12-21 17:00:01.123 +0000 UTC"
    COALESCE(
      TRY_CAST(meta_time_raw AS TIMESTAMPTZ),
      TRY_CAST(
        REGEXP_REPLACE(
          REGEXP_REPLACE(meta_time_raw, ' \+0000 UTC$', 'Z'),
          ' UTC$', 'Z'
        ) AS TIMESTAMPTZ
      )
    ) AS meta_time_utc
  FROM extracted
)
SELECT
  *,
  CASE
    WHEN LENGTH(mmsi) <> 9 OR NOT REGEXP_MATCHES(mmsi, '^[0-9]{9}$') THEN 'INVALID'
    WHEN STARTS_WITH(mmsi, '00') THEN 'COAST_STATION'
    WHEN STARTS_WITH(mmsi, '111') THEN 'SAR_AIRCRAFT'
    WHEN SUBSTR(mmsi, 1, 3) IN ('970', '972', '974') THEN 'SART_MOB_EPIRB'
    WHEN STARTS_WITH(mmsi, '98') THEN 'AUXILIARY_CRAFT'
    WHEN STARTS_WITH(mmsi, '99') THEN 'ATON'
    WHEN SUBSTR(mmsi, 1, 1) BETWEEN '2' AND '7' THEN 'SHIP'
    ELSE 'OTHER'
  END AS mmsi_class,
  -- Rough Kiel Canal bounding box (from Brunsbüttel to Kiel-Holtenau)
  (lat BETWEEN 53.88 AND 54.38 AND lon BETWEEN 9.10 AND 10.17) AS in_canal_rough_box,
  -- Tighter Brunsbüttel & Kiel-Holtenau lock/forebay approach boxes
  (lat BETWEEN 53.875 AND 53.910 AND lon BETWEEN 9.100 AND 9.180) AS in_brunsbuettel_lock_area,
  (lat BETWEEN 54.350 AND 54.385 AND lon BETWEEN 10.105 AND 10.185) AS in_holtenau_lock_area
FROM parsed_time;
