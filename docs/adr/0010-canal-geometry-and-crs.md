# ADR-0010: Canal geometry as a versioned GeoJSON in the repo; JTS in the stream, PostGIS for queries; UTM 32N for metrics

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** R3, PR 20, [04-maritime-domain §2–3](../architecture/04-maritime-domain.md)

## Context

Correct states depend on geofences: canal corridor, lock chambers, forebays, approaches, sidings,
berths and the side entry. There is no verified official machine-readable source we can use
yet. Geofence checks happen for every position, so a database round trip per message in the
stream processor would couple processing to DB availability and latency.

## Decision

- One source of truth: `data/geo/kiel-canal.geojson` with a `geofenceVersion` and
  `data/geo/PROVENANCE.md` (sources, method, licence, review date).
- Prototype geometry is digitised from **OpenStreetMap** (licensed ODbL: attribution and
  share-alike for the derived database) and aerial imagery, then **calibrated against recorded
  data** (a heat map of stationary positions shows the real waiting areas).
- The processor loads the GeoJSON from the classpath into a JTS STR-tree (in memory). The api
  loads the same file into PostGIS `geo_zone` via a versioned migration or loader.
- Metric computation in **EPSG:25832** (ETRS89 / UTM 32N) via proj4j. Storage in EPSG:4326.
- The geofence version is stamped into `VesselStateV1`. Changing it is a reviewed PR with
  before/after golden test diffs and a map screenshot.

## Alternatives considered

| Alternative | Why not chosen |
|-------------|----------------|
| Query PostGIS from the Streams processor | DB in the hot path: latency, coupling, non-deterministic tests |
| Distances in degrees / haversine everywhere | Linear referencing along a curved canal in degrees is error-prone |
| Official WSV data only | Not yet identified in machine-readable form with a clear licence. Pursued in parallel. |

## Consequences

- Positive: deterministic, fast and testable geofencing; geometry changes are code-reviewed.
- Negative: ODbL obligations (attribution, share-alike for the derived GeoJSON); manual
  digitising effort; geometry may be imperfect (mitigated by quality flags and calibration).

## Revisit when

- Official geometry with a compatible licence becomes available.
- Geofences need frequent runtime updates (then load from DB with versioned caching).
