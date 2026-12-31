# 05 — Data Model, Geospatial Storage and API

## 1. Persisted versus computed

| Data | Where computed | Persisted where | Why |
|------|----------------|-----------------|-----|
| Raw AIS payloads | — | Kafka `ais.raw.v1` (7 d) + optional archive files | Replay and reprocessing |
| Location, motion, freshness, activity, ETA v1 | processor (stream) | `vessel.state.v1` → `vessel_current_state` | Needs per-vessel history and ordering. Must be identical in replay. |
| Transits, lock-wait sessions, lock events | processor (stream) | `vessel.events.v1` → `transit`, `lock_wait`, `vessel_event` | Facts with long-term value. Basis of statistics. |
| Static vessel data | processor (merge of msg 5/19/24) | `vessel` | Enrichment and search |
| Position history | api history writer (downsampling) | `vessel_position` (30 d, partitioned) | Tracks on the map. Full fidelity lives in Kafka for 7 d. |
| Canal summary, lock queue, arrivals | **query time** (SQL over current state) | — | Cheap, always consistent with current state. No second source of truth. |
| "Waited so far" | query time (`now() − lock_wait_since`) | — | It changes every second. Persisting it would be wrong immediately. |
| Wait statistics (median, p90) | query time (`percentile_cont` over `lock_wait`) | — | Small data. Indexed. |
| ETA v2 segment statistics | hourly refreshed materialised view | `canal_segment_stats` | Expensive aggregation, slowly changing |
| ETA v2 per vessel | query time (current `canal_km` + segment stats) | — | Avoids feeding statistics back into the stream |
| Feed status | query time from `max(as_of)` plus source mode | — | Derivable. No extra writer. |

## 2. Schema (Flyway, PostgreSQL 16+ / PostGIS 3)

The baseline (PR 14) creates `vessel`, `vessel_current_state` and `geo_zone`. Canal tables
arrive with migrations in PR 28 and history in PR 31. **Schema evolution through migrations is
part of the demonstration.**

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pg_trgm;   -- name search

-- Static data (latest known)
CREATE TABLE vessel (
  mmsi            char(9) PRIMARY KEY,
  imo             integer,
  name            text CHECK (length(name) <= 40),
  call_sign       text,
  ship_type       smallint,
  category        text NOT NULL DEFAULT 'UNKNOWN',      -- CARGO, TANKER, PASSENGER, TUG, PILOT, LEISURE, …
  length_m        numeric(6,1),
  beam_m          numeric(5,1),
  draught_m       numeric(4,1),
  destination     text CHECK (length(destination) <= 40),
  ais_class       char(1) NOT NULL,                     -- A | B
  static_as_of    timestamptz NOT NULL,
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX vessel_name_trgm ON vessel USING gin (name gin_trgm_ops);   -- needs pg_trgm

-- Current derived state: one row per vessel, high update rate → fillfactor for HOT updates
CREATE TABLE vessel_current_state (
  mmsi             char(9) PRIMARY KEY,
  as_of            timestamptz NOT NULL,
  seq              integer     NOT NULL,
  source_mode      text        NOT NULL,                 -- LIVE | REPLAY
  position         geometry(Point, 4326) NOT NULL,
  sog_kn           numeric(4,1),
  cog_deg          numeric(4,1),
  heading_deg      smallint,
  location_kind    text NOT NULL,
  zone_id          text,
  lock_code        text,
  canal_km         numeric(5,2),
  direction        text,
  motion           text NOT NULL,
  activity         text NOT NULL,
  freshness        text NOT NULL,
  last_report_at   timestamptz NOT NULL,
  transit_id       uuid,
  lock_wait_lock   text,
  lock_wait_since  timestamptz,
  eta_target       text,
  eta_at           timestamptz,
  eta_lower        timestamptz,
  eta_upper        timestamptz,
  eta_method       text,
  algo_version     text NOT NULL,
  geofence_version text NOT NULL,
  projected_at     timestamptz NOT NULL DEFAULT now()
) WITH (fillfactor = 70);
CREATE INDEX vcs_position_gix ON vessel_current_state USING gist (position);
CREATE INDEX vcs_activity_lock ON vessel_current_state (activity, lock_code);
CREATE INDEX vcs_eta ON vessel_current_state (eta_target, eta_at) WHERE eta_at IS NOT NULL;

-- Idempotent, monotonic upsert used by the projector
-- INSERT … ON CONFLICT (mmsi) DO UPDATE SET …
--   WHERE (EXCLUDED.as_of, EXCLUDED.seq) > (vessel_current_state.as_of, vessel_current_state.seq);
-- Tombstone on vessel.state.v1 → DELETE FROM vessel_current_state WHERE mmsi = ?

-- Domain events (append-only, idempotent)
CREATE TABLE vessel_event (
  event_id     uuid PRIMARY KEY,                         -- deterministic UUIDv5 from the processor
  mmsi         char(9) NOT NULL,
  type         text NOT NULL,
  occurred_at  timestamptz NOT NULL,
  transit_id   uuid,
  lock_code    text,
  payload      jsonb NOT NULL,
  projected_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ve_mmsi_time ON vessel_event (mmsi, occurred_at DESC);
CREATE INDEX ve_type_time ON vessel_event (type, occurred_at DESC);

-- Transits (upserted from TRANSIT_* events)
CREATE TABLE transit (
  transit_id      uuid PRIMARY KEY,
  mmsi            char(9) NOT NULL,
  direction       text NOT NULL,                          -- EASTBOUND | WESTBOUND
  entry_point     text NOT NULL,                          -- BRUNSBUETTEL | KIEL_HOLTENAU | GIESELAU | UNKNOWN
  exit_point      text,
  started_at      timestamptz NOT NULL,
  ended_at        timestamptz,
  status          text NOT NULL,                          -- IN_PROGRESS | COMPLETED | ABANDONED | UNRESOLVED
  size_class      text,
  max_gap_seconds integer,
  last_event_at   timestamptz NOT NULL
);
CREATE INDEX transit_status_started ON transit (status, started_at DESC);
CREATE INDEX transit_mmsi_started   ON transit (mmsi, started_at DESC);

-- Lock waiting sessions
CREATE TABLE lock_wait (
  wait_id          uuid PRIMARY KEY,
  mmsi             char(9) NOT NULL,
  lock_code        text NOT NULL,
  side             text,
  direction        text,
  started_at       timestamptz NOT NULL,
  ended_at         timestamptz,
  duration_seconds integer GENERATED ALWAYS AS (extract(epoch FROM (ended_at - started_at))::integer) STORED,
  end_reason       text,                                  -- ENTERED_LOCK | DEPARTED_AREA | SIGNAL_LOST | RECLASSIFIED
  quality          text NOT NULL,                         -- HIGH | MEDIUM | LOW
  vessel_category  text,
  transit_id       uuid
);
CREATE INDEX lock_wait_stats ON lock_wait (lock_code, ended_at)
  WHERE end_reason = 'ENTERED_LOCK' AND quality IN ('HIGH', 'MEDIUM');

-- Downsampled position history, monthly range partitions
CREATE TABLE vessel_position (
  mmsi        char(9) NOT NULL,
  event_time  timestamptz NOT NULL,
  position    geometry(Point, 4326) NOT NULL,
  sog_kn      numeric(4,1),
  cog_deg     numeric(4,1),
  heading_deg smallint,
  PRIMARY KEY (mmsi, event_time)
) PARTITION BY RANGE (event_time);
-- partitions vessel_position_2027_01 … created ahead by a scheduled job; dropped after 30 days

-- Geofences (loaded from the same GeoJSON the processor uses; version-stamped)
CREATE TABLE geo_zone (
  zone_id          text PRIMARY KEY,
  kind             text NOT NULL,
  lock_code        text,
  side             text,
  geofence_version text NOT NULL,
  geom             geometry(Geometry, 4326) NOT NULL
);
CREATE INDEX geo_zone_gix ON geo_zone USING gist (geom);
```

```mermaid
erDiagram
  vessel ||--o| vessel_current_state : "mmsi"
  vessel ||--o{ vessel_position : "mmsi"
  vessel ||--o{ transit : "mmsi"
  vessel ||--o{ lock_wait : "mmsi"
  vessel ||--o{ vessel_event : "mmsi"
  transit ||--o{ lock_wait : "transit_id"
  transit ||--o{ vessel_event : "transit_id"
```

There are **no foreign-key constraints from projections to `vessel`**, on purpose. Static data
can arrive minutes after positions, and the projector must never block on ordering across topics.
Integrity is guaranteed upstream (one key, one partition).

### 2.1 Design notes a reviewer should check

- **`geometry(Point,4326)` rather than `geography`:** our spatial predicates are bounding-box and
  containment queries, which are fast and exact on geometry with GiST. Metric computations use
  `ST_Transform(…, 25832)` or `::geography` in the few places that need metres.
- **HOT updates:** `vessel_current_state` is updated many times per second in total. `fillfactor=70`
  and not indexing frequently changing columns (e.g. `sog_kn`) keep updates HOT and reduce bloat.
  Autovacuum settings for this table are tuned in PR 36 if needed (evidence first).
- **Transaction boundary in the projector:** one DB transaction per poll batch. Kafka offsets are
  committed **after** the DB commit. A crash between the two causes redelivery, which is
  harmless thanks to the idempotent writes. We do **not** chain Kafka and DB transactions; the
  chained transaction manager pattern only gives an illusion of atomicity.
- **Connection pool:** Hikari max 10 for the api. With virtual threads enabled, the pool, not
  the thread count, is the real concurrency limit, and it must be visible in metrics
  (`hikaricp_connections_pending`).
- **Partition maintenance:** a scheduled job creates next month's partition and drops expired
  ones, guarded by a Postgres advisory lock so that multiple api replicas do not race.
- **Downsampling rule (history writer):** store a point if ≥ 30 s since the last stored point
  for that MMSI, or ≥ 100 m moved, or ≥ 15° course change, or the activity changed. The last
  stored point is cached per MMSI in memory, which works because partitions are keyed by MMSI.
  After a restart, the first point is always stored, which is harmless.

## 3. API architecture

### 3.1 Conventions

| Concern | Convention |
|---------|------------|
| Versioning | URI prefix `/api/v1`. Breaking changes only in `/v2`. |
| Format | JSON. GeoJSON (RFC 7946) for geometry endpoints. |
| Envelope | `{ "data": …, "meta": { "dataAsOf", "feed": {status, mode, lastMessageAt}, "disclaimer"? } }`. Freshness is part of the contract (NFR-12). |
| Errors | RFC 9457 `application/problem+json` (Spring `ProblemDetail`) with a stable `type` URI per error |
| Validation | Jakarta Validation on query and request DTOs. MMSI must match `^\d{9}$`. |
| Pagination | Cursor-based (opaque, base64 of `(sortKey, id)`) for history lists. `limit` ≤ 500. |
| Caching | `Cache-Control: max-age=5` + `ETag` on live endpoints. `max-age=86400` + ETag = geofence version on zones. |
| Time | ISO-8601 UTC everywhere. Durations as ISO-8601 (`PT1H2M`) **and** seconds. |
| Docs | springdoc-openapi. **The generated spec is committed**, and a contract test fails on unreviewed changes. |
| Security | Read API public in demo mode (rate limited at ingress). Assistant requires a demo token. Live-mode data can be gated (ADR-0016). CORS limited to the web origin. Actuator on a separate management port, not exposed by the ingress. |

### 3.2 Endpoints

| Method & path | Purpose | Key params | Notes |
|---------------|---------|-----------|-------|
| `GET /api/v1/vessels` | Current vessels | `bbox`, `location`, `activity`, `lock`, `freshness`, `limit` | Map and lists. The bbox uses the GiST index. |
| `GET /api/v1/vessels/{mmsi}` | Vessel details | — | Static data, state, ETA (v1 + v2 if available), current transit |
| `GET /api/v1/vessels/search` | Find by name or MMSI | `q` (≥ 3 chars) | Trigram index. Used by the assistant for disambiguation. |
| `GET /api/v1/vessels/{mmsi}/track` | Track history | `from`, `to` (≤ 72 h window), `maxPoints` | GeoJSON LineString, server-side simplified (`ST_Simplify` in UTM) |
| `GET /api/v1/vessels/{mmsi}/transits` | Transits of one vessel | `limit`, `cursor` | |
| `GET /api/v1/canal/summary` | Traffic overview | — | In canal by direction, waiting per lock, approaching, stale counts, feed status |
| `GET /api/v1/locks` | Lock metadata | — | Codes, names, positions |
| `GET /api/v1/locks/{lock}/queue` | Vessels waiting now | `side` | Each with `waitingSince`, `waitedSoFar`, `quality` |
| `GET /api/v1/locks/{lock}/arrivals` | Expected arrivals | `horizon` (default PT6H), `limit` | Ordered by ETA, with band and method |
| `GET /api/v1/locks/{lock}/wait-statistics` | Historical waits | `from`, `to`, `direction`, `groupBy` (day / hour) | Median, p90, n. "Insufficient data" when n < 10. |
| `GET /api/v1/transits` | Transit history | `status`, `direction`, `from`, `to`, `cursor`, `limit` | |
| `GET /api/v1/zones` | Geofences | — | GeoJSON FeatureCollection |
| `GET /api/v1/feed` | Feed status | — | Mode (LIVE/REPLAY), provider, last message, status |
| `GET /api/v1/stream/vessels` | **SSE** live updates | `bbox` (optional) | Events: `snapshot`, `vessel-updated`, `vessel-removed`, `heartbeat` (15 s) |
| `POST /api/v1/assistant/conversations` | Start a conversation | — | Returns `conversationId` |
| `POST /api/v1/assistant/conversations/{id}/messages` | Ask a question | `{ "text": "…" }` | Returns `{ answer, toolCalls[], dataAsOf, grounded }` |

Example (`GET /api/v1/locks/BRUNSBUETTEL/queue`):

```json
{
  "data": {
    "lock": "BRUNSBUETTEL",
    "vessels": [
      {
        "mmsi": "211234567", "name": "EXAMPLE", "category": "CARGO", "lengthM": 142,
        "side": "SEAWARD", "waitingSince": "2026-12-10T12:31:05Z",
        "waitedSoFar": "PT52M", "waitedSoFarSeconds": 3120, "quality": "HIGH",
        "freshness": "LIVE"
      }
    ]
  },
  "meta": {
    "dataAsOf": "2026-12-10T13:23:01Z",
    "feed": { "status": "LIVE", "mode": "LIVE", "lastMessageAt": "2026-12-10T13:23:00Z" },
    "disclaimer": "Derived from public AIS data. Not an official lock schedule."
  }
}
```

### 3.3 Internal API structure

```text
apps/api/src/main/kotlin/…/
├── projection/        # Kafka listeners → repositories (state, events, static, history)
├── query/             # TrafficQueryService (read side; used by REST AND assistant tools)
├── web/               # controllers, DTOs, ProblemDetail advice, OpenAPI config
├── stream/            # SSE broadcaster (per-replica consumer)
├── assistant/         # Spring AI ChatClient, tools, guard, memory  (depends ONLY on query/)
├── persistence/       # JdbcClient repositories, SQL in resources/sql/*.sql
└── ops/               # partition maintenance, segment stats refresh, health indicators
```

The `assistant` package may depend only on `query` (verified by an architecture test). This is
how the "LLM never touches the database" rule is enforced in code, not just in prose.
