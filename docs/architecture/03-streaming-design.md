# 03 — Streaming Design (Kafka & Kafka Streams)

This document describes what the event pipeline guarantees, what it does not guarantee, and how it
recovers. Read it together with ADRs [0004](../adr/0004-kafka-and-kafka-streams.md),
[0005](../adr/0005-topic-design-and-partitioning.md), [0006](../adr/0006-event-serialization-json-schema.md),
[0007](../adr/0007-delivery-semantics.md) and [0008](../adr/0008-event-time-and-ordering.md).

## 1. Topic naming convention

```text
<domain>.<stage-or-entity>.v<major>        e.g. ais.raw.v1, vessel.state.v1
```

- `domain`: `ais` (provider-facing, close to the source) or `vessel` (our derived domain).
- The major version is part of the name. A breaking change creates a new topic (see §9).
- Kafka Streams internal topics are prefixed automatically with `application.id`
  (`kct-processor-…-changelog`). They are never consumed by other apps.
- The application IDs and consumer groups are `kct-processor`, `kct-api-projector`, and
  `kct-api-sse-<podName>` (unique, broadcast).

## 2. Topic catalog

All MMSI-keyed topics have **6 partitions** and the same key serialisation (UTF-8 string of the
9-digit MMSI) and the default murmur2 partitioner. They are therefore **co-partitioned**, and
stream-table joins need no repartition topic.

| Topic | Key | Value | Cleanup | Retention | Producer | Consumers |
|-------|-----|-------|---------|-----------|----------|-----------|
| `ais.raw.v1` | MMSI (nullable if not extractable) | provider payload bytes (unchanged) | delete | 7 d (cloud), 3 d (local) | ingestion | processor |
| `ais.position.v1` | MMSI | `VesselPositionV1` (validated, deduplicated, ordered) | delete | 3 d | processor | api (history writer) |
| `ais.static.v1` | MMSI | `VesselStaticReportV1` (one static report) | delete | 3 d | processor | processor (table) |
| `vessel.static.v1` | MMSI | `VesselStaticV1` (merged latest static data) | **compact** | ∞ (compacted) | processor | api |
| `vessel.state.v1` | MMSI | `VesselStateV1` (latest derived state) or tombstone | **compact** | ∞ (compacted; tombstones after eviction) | processor | api (projector, SSE) |
| `vessel.events.v1` | MMSI | `VesselEventV1` (domain events) | delete | 30 d | processor | api (projector) |
| `ais.dlq.v1` | original key | original bytes + error headers | delete | 14 d | processor | humans / tooling |

Topic definitions live in **one catalog file** ([`deploy/kafka/topics.yaml`](../../deploy/kafka/topics.yaml)), rendered into:
a compose init job (PR 04), Strimzi `KafkaTopic` resources (PR 42), and test setup. Apps never
auto-create topics (`auto.create.topics.enable=false`), so a missing topic fails fast.

Size estimate [Assumption, re-measure in PR 02]: 50 msg/s × ~400 B ≈ 1.7 GB/day raw before
compression. zstd brings this to ≈ 0.3–0.5 GB/day, so 7 days is ≈ 3 GB. Fine on a 40 GB volume.

## 3. Partitioning strategy

- **Key = MMSI** gives total order per vessel, and all state for a vessel lives in exactly one
  Streams task. This is the unit of consistency in the whole system.
- **6 partitions:** enough parallelism headroom (up to 6 processor instances), small enough
  for one broker, and divisible by 1, 2, 3 and 6 for even assignment. **The count must not be
  changed later.** Changing it remaps keys to different partitions, breaks co-partitioning, and
  strands state. If it ever had to change, it would be a migration to `*.v2` topics with a
  rebuilt processor ([ADR-0005](../adr/0005-topic-design-and-partitioning.md)).
- Skew: a single chatty MMSI (a base station, or a ferry reporting every 2 s) cannot dominate,
  because volumes are small. Base stations and AtoN are filtered before keying where possible.
- Null-key raw records (unparseable) go to partition 0 by our explicit choice. They end up in
  the DLQ.

## 4. Event schemas (v1, abbreviated)

JSON, camelCase, ISO-8601 UTC instants, SI-adjacent units stated in field names. Full JSON Schemas
live in `libs/events/src/main/resources/schemas/`.

```jsonc
// VesselPositionV1  (topic ais.position.v1)
{
  "schemaVersion": 1,
  "eventId": "3f0c…",                 // UUIDv5(mmsi|eventTime|contentHash) — deterministic
  "mmsi": "211234567",
  "eventTime": "2026-12-10T14:03:21Z", // see §5
  "receivedAt": "2026-12-10T14:03:22.418Z",
  "source": { "provider": "openwaters", "upstream": "aishub", "contentType": "application/vnd.aisstream+json" },
  "aisClass": "A",                     // A | B
  "aisMessageType": 1,
  "position": { "lat": 53.8912, "lon": 9.1405, "accuracyHigh": true },
  "sogKn": 7.4,                        // null if "not available" (102.3)
  "cogDeg": 81.2,                      // null if 360
  "headingDeg": 80,                    // null if 511
  "navStatus": "UNDER_WAY_USING_ENGINE",
  "quality": { "flags": [] }           // e.g. ["SOG_UNAVAILABLE", "POSITION_LOW_ACCURACY"]
}
```

```jsonc
// VesselStateV1  (topic vessel.state.v1, compacted)
{
  "schemaVersion": 1,
  "mmsi": "211234567",
  "asOf": "2026-12-10T14:03:21Z",      // event time of the last applied input (or punctuation time)
  "seq": 0,                            // tie-breaker for (asOf, seq) monotonic version
  "vessel": { "name": "…", "shipType": 70, "category": "CARGO", "lengthM": 180, "beamM": 28 },
  "position": { "lat": 53.8912, "lon": 9.1405 }, "sogKn": 7.4, "cogDeg": 81.2,
  "location": { "kind": "CANAL", "zoneId": "nok-canal", "lock": null, "canalKm": 3.2 },
  "motion": "MOVING",                  // MOVING | SLOW | STATIONARY | UNKNOWN
  "activity": "TRANSITING",            // TRANSITING | WAITING_FOR_LOCK | IN_LOCK | STOPPED_IN_CANAL | MOORED | UNDERWAY_OUTSIDE | UNKNOWN
  "freshness": "LIVE",                 // LIVE | STALE | LOST
  "lastReportAt": "2026-12-10T14:03:21Z",
  "transit": { "transitId": "…", "direction": "EASTBOUND", "startedAt": "…", "entryLock": "BRUNSBUETTEL" },
  "lockWait": null,                    // { "lock": "KIEL_HOLTENAU", "since": "…", "quality": "HIGH" }
  "eta": {
    "target": "KIEL_HOLTENAU", "estimatedAt": "2026-12-10T21:40:00Z",
    "lower": "…", "upper": "…", "method": "DISTANCE_SPEED_V1",
    "computedAt": "…", "excludes": ["LOCK_WAITING"]
  }
}
```

```jsonc
// VesselEventV1  (topic vessel.events.v1)
{
  "schemaVersion": 1,
  "eventId": "…",                      // UUIDv5(mmsi|type|occurredAt|discriminator)
  "type": "LOCK_WAIT_ENDED",           // TRANSIT_STARTED | TRANSIT_COMPLETED | TRANSIT_ABANDONED | TRANSIT_UNRESOLVED
                                       // LOCK_WAIT_STARTED | LOCK_WAIT_ENDED | LOCK_ENTERED | LOCK_EXITED
                                       // VESSEL_LOST | VESSEL_REACQUIRED | FEED_GAP_DETECTED
  "mmsi": "211234567",
  "occurredAt": "2026-12-10T12:31:05Z",
  "transitId": "…",
  "lock": "BRUNSBUETTEL",
  "details": { "waitStartedAt": "…", "durationSeconds": 3720, "endReason": "ENTERED_LOCK", "quality": "HIGH" }
}
```

## 5. Time semantics: event time, stream time, "watermarks"

**What AIS gives us [Verified]:** position reports carry only a "UTC-second timestamp" (0–59,
where 60–63 mean "not available" or special). There is **no full timestamp in the AIS payload**.
aisstream's `MetaData` time field is **not documented** [Verified: absent from the docs].

**Decision ([ADR-0008](../adr/0008-event-time-and-ordering.md)):**

1. `receivedAt` is stamped by ingestion (UTC wall clock, NTP-synced host) and written as the
   Kafka record timestamp (CreateTime) of `ais.raw.v1`.
2. `eventTime` is computed in the processor:
   - if the provider supplies a documented receiver or server timestamp **and** it lies within
     ±5 min of `receivedAt`, use it;
   - else use `receivedAt`, optionally refined by the AIS UTC second (choose the latest instant
     ≤ `receivedAt` whose second matches, if within 60 s). This refinement is guarded by tests and
     can be switched off.
3. Output records are forwarded with `timestamp = eventTime`. Stream time therefore follows the data.

**Kafka Streams has no watermarks** in the Flink sense. It has **stream time** (the maximum record
timestamp seen per task) and **grace periods** for windowed operations. We use:

- **No windowed aggregations in the core path.** Per-vessel logic is a keyed state machine with
  explicit guards. Aggregate statistics (lock-wait medians) are computed in Postgres from closed
  sessions, where late data is just a row.
- **Late or out-of-order positions:** a position with `eventTime < lastAppliedEventTime` for that
  MMSI is **not applied** and is counted (`kct_positions_dropped_total{reason="out_of_order"}`).
  Applying it would make tracks zig-zag and break the state model. The cost: at most one report
  in a reordered pair is lost. That is acceptable at 2–10 s reporting intervals.
- **Stream-time punctuation** (every 60 s of stream time) drives staleness and expiry. This makes
  replay deterministic, and it has an important property: **if our feed is down, stream time
  stops, so vessels are not mass-marked LOST because of our own outage.**
- **Feed-gap handling:** when stream time jumps by more than `feedGapThreshold` (default 5 min) in
  one step, the processor emits `FEED_GAP_DETECTED`. It also gives vessels a grace period of one
  staleness interval after the gap before marking them STALE or LOST, and downgrades any wait
  session spanning the gap to `quality=LOW`.

## 6. Duplicates and idempotency

| Duplicate source | Where handled | Mechanism |
|------------------|---------------|-----------|
| Producer retry in ingestion | Kafka | `enable.idempotence=true`, `acks=all` |
| Same report delivered twice by provider (multiple receivers or provider retries [Not documented by aisstream — handle defensively]) | processor dedup stage | Per-MMSI store of recent content hashes (last 32 hashes or 120 s). Hash = SHA-256 over (mmsi, msgType, lat, lon, sog, cog, heading, navStatus, utcSecond). |
| Replay of the same file twice into a running system | processor + projector | Same content gives the same `eventId`. Order guard drops older positions. |
| Projector redelivery after crash | Postgres | `INSERT … ON CONFLICT (event_id) DO NOTHING`. State upsert guarded by `(as_of, seq) > stored`. |
| Reprocessing after a bug fix | Rebuild procedure | Truncate read models, reset consumers, replay (runbook) |

**Deterministic IDs:** `UUIDv5(namespace, canonical string)`. There are no random UUIDs anywhere
in the derived pipeline. This is a hard rule, enforced by a test that runs the golden replay twice.

## 7. State stores, restoration and expiration

| Store | Type | Key → Value | Purpose | Size bound |
|-------|------|-------------|---------|------------|
| `position-guard-store` | persistent KV (RocksDB) | MMSI → `{lastAppliedEventTime, lastPosition, recentHashes[≤32]}` | dedup, order guard, jump filter | evicted after 24 h without reports |
| `vessel-static-store` | persistent KV (KTable) | MMSI → `VesselStaticV1` | enrichment | tombstoned after 30 d without static reports |
| `vessel-tracker-store` | persistent KV | MMSI → `VesselTrackState` (location, motion window, transit, wait session, ETA inputs) | canal state model | evicted 24 h after LOST (emits a tombstone to `vessel.state.v1`) |

- **Changelogs:** every store is backed by a compacted changelog topic. Restoration replays the
  changelog into RocksDB on a new instance. With fewer than 2,000 keys this takes seconds.
  `num.standby.replicas=0` locally, with 1 documented for multi-instance.
- **Expiration is explicit** (punctuator plus tombstones), not RocksDB TTL. Expiry then becomes a
  domain decision (it emits `VESSEL_LOST`), and it reaches downstream via tombstones.
- **State schema evolution:** the store values are JSON with a `stateVersion` field. Readers
  tolerate unknown fields. An incompatible change means a new store name and a rebuild from
  `ais.raw.v1` (documented in the PR that does it).

## 8. Retries, dead letters and error classes

| Stage | Error class | Handling |
|-------|-------------|----------|
| ingestion → Kafka | transient broker error | producer retries within `delivery.timeout.ms` (120 s) |
| ingestion → Kafka | buffer full (broker down for a long time) | `max.block.ms=100`, drop and count (`kct_ingest_dropped_total{reason}`), readiness DOWN. **Never block the WebSocket read loop.** aisstream drops messages for slow readers [Verified]. |
| processor decode/validate | malformed or invalid payload | explicit branch to `ais.dlq.v1` with headers `error-class`, `error-message`, `stage`, `original-topic/partition/offset` |
| processor domain logic | unexpected exception for one record | caught per record, routed to the DLQ with a `stack-hash` header, metric, processing continues |
| processor infrastructure | fatal (e.g. producer fenced, store failure) | `StreamsUncaughtExceptionHandler` → `REPLACE_THREAD`, alert on `kct_streams_thread_replaced_total` |
| projector → Postgres | transient (connection refused, timeout, serialization failure) | Spring Kafka `DefaultErrorHandler` with exponential backoff, **unbounded retries; never sent to a DLT**. A database outage is not a message problem, and sending records to a DLT would lose ordering and data. The partition simply pauses. |
| projector → Postgres | permanent (constraint violation, unmappable payload) | backoff with 3 attempts → DLT `kct-api-projector.dlt` plus alert |

**DLQ policy:** a DLQ is not a trash bin. Every DLQ record has a metric and an alert threshold
(> 0.5 % of input over 15 min), and the runbook explains how to reprocess it after a fix.

## 9. Schema evolution

- Within a `v1` topic, **only backward- and forward-compatible changes** are allowed: add optional
  fields, never rename, never change a type or unit, never repurpose an enum value. Readers
  ignore unknown fields, and unknown enum values map to `UNKNOWN`.
- A CI check compares every JSON Schema in the PR to the base branch (`develop`) and fails on breaking changes
  (PR 05).
- A breaking change means: create a `*.v2` topic, have the producer dual-write, migrate consumers,
  stop v1 after its retention. This is documented as a runbook, not built speculatively.
- **Why not Avro + Schema Registry?** It is a real option, and its runtime enforcement is stronger.
  But it adds a stateful component and schema-ID coupling for 5 internal topics owned by one
  person. JSON Schema plus contract tests gives the same discipline at lower operating cost.
  The ADR names the trigger to revisit: more than one team or external consumers
  ([ADR-0006](../adr/0006-event-serialization-json-schema.md)).

## 10. Delivery guarantees: what is achievable and what is not

| Segment | Guarantee | Why / caveat |
|---------|-----------|--------------|
| Provider → ingestion | **At most once** | No replay from the provider [Verified for aisstream]. Disconnects lose data. Slow reading loses data. |
| ingestion → `ais.raw.v1` | **At least once per producer session**, no producer-retry duplicates (idempotence) | Records buffered in memory are lost if ingestion crashes. There is no local spool, by decision. |
| `ais.raw.v1` → derived topics (processor) | **Exactly once** (EOS v2: consumed offsets, state-store changelog writes and output records commit in one Kafka transaction) | Holds only inside Kafka. Consumers must use `isolation.level=read_committed`. |
| Derived topics → Postgres (projector) | **At least once delivery + idempotent writes = effectively once state** | The offset commit and DB commit are separate. Redelivery is harmless by design. |
| Postgres → API clients | Read-your-writes not guaranteed; **eventually consistent** (target p95 < 10 s end-to-end) | Responses carry `dataAsOf` so clients know their staleness. |
| SSE | **Best effort** | Clients resync via a snapshot on reconnect |
| LLM answers | None | Grounded by tools plus a groundedness guard; correctness is evaluated, not guaranteed |

> **Exactly-once processing does not mean exactly-once side effects.** EOS v2 makes Kafka
> outputs atomic with input consumption. It cannot make a Postgres write, an HTTP call or an LLM
> request exactly-once. We never perform such side effects inside the Streams topology.

**Single-broker EOS gotcha:** with one broker, `transaction.state.log.replication.factor=1` and
`transaction.state.log.min.isr=1` must be set on the broker, or transactional producers hang.
This is captured in the compose config (PR 04) and in the Strimzi config (PR 42).

## 11. Consumer lag and backpressure

- **Backpressure is natural in pull-based Kafka** for everything downstream of `ais.raw.v1`. The
  only push boundary is the provider WebSocket, which is handled by never blocking the read loop
  (§8).
- **Lag is measured two ways:**
  - offset lag (`records-lag-max` from Streams and consumer metrics; Kafka Exporter in cluster
    environments);
  - **time lag**, which is what users feel: `kct_pipeline_latency_seconds` = projection commit
    time − `receivedAt`, as a histogram. Alerts use time lag. 5,000 records of offset lag is
    harmless during a replay at ×100 but serious in live mode.
- Replay at maximum speed is a built-in load test: it shows the maximum sustainable throughput (NFR-3).

## 12. Kafka Streams fault tolerance (configuration baseline)

```properties
application.id=kct-processor
processing.guarantee=exactly_once_v2
num.stream.threads=2
replication.factor=1                 # 3 in a real multi-broker cluster
num.standby.replicas=0               # 1 with multiple instances
commit.interval.ms=100               # EOS default; latency vs throughput
default.deserialization.exception.handler=LogAndFail   # raw is consumed as bytes; decode errors handled in topology
group.instance.id=${POD_NAME}        # static membership: fewer rebalances on restart
statestore.cache.max.bytes=10485760
topology.optimization=all
```

## 13. Failure scenarios and recovery

```mermaid
flowchart LR
  F1["Provider drops"] -->|watchdog / close| R1["reconnect with backoff + jitter<br/>gap recorded"]
  F2["Broker down"] -->|producer buffer| R2["drop and count after buffer full<br/>readiness DOWN<br/>auto-resume"]
  F3["Processor crash mid-txn"] -->|txn aborted| R3["restart, restore stores from changelog<br/>reprocess from last committed offset"]
  F4["Poison record"] --> R4["DLQ + metric, continue"]
  F5["DB down"] --> R5["projector pauses with backoff<br/>Kafka retains data<br/>resume from committed offset"]
  F6["Logic bug in derived state"] --> R6["fix, reset processor, replay raw<br/>truncate read models, reproject"]
```

| # | Scenario | What happens | Data impact | Recovery steps |
|---|----------|--------------|-------------|----------------|
| 1 | aisstream/Open Waters closes the socket | Watchdog or close frame triggers reconnect (exp. backoff 1 s→60 s, full jitter) and a complete resubscription within 3 s [Verified requirement] | Messages during the gap are lost | Automatic. A gap event is logged and shown on the dashboard. |
| 2 | Half-open TCP (no close frame) | Idle watchdog: no frame for 60 s (configurable) → force close → reconnect | Same as 1 | Automatic |
| 3 | Auth rejected (expired or revoked token) | Do not retry in a tight loop. Back off to 5 min and alert (`kct_ingest_auth_failures_total`). | Feed down | Rotate the secret (runbook) |
| 4 | Ingestion pod crash | Kubernetes restarts it. In-memory unsent records are lost. | Up to `buffer.memory` worth (seconds) | Automatic |
| 5 | Kafka broker restart | Producers retry. The Streams app pauses and resumes. Transactions in flight abort. | None committed is lost | Automatic |
| 6 | Processor crash after writing outputs but before commit | The transaction is aborted. `read_committed` consumers never see the partial output. Reprocessed after restart. | None | Automatic |
| 7 | Processor local state lost (pod rescheduled, no PV) | Stores restored from changelog topics | None | Automatic (seconds at this scale) |
| 8 | Poison record | DLQ plus metric. Partition continues. | That record only | Fix the parser, re-inject from the DLQ (tool script) |
| 9 | Projector crash after the DB commit and before the offset commit | Redelivery. The upsert guard and `ON CONFLICT` make it a no-op. | None | Automatic |
| 10 | Postgres down for 30 min | Projector retries forever with backoff. API DB endpoints return 503. The processor is unaffected. | None (Kafka retains 3–30 d) | Automatic catch-up. Watch the lag drain. |
| 11 | Bug produced wrong states for 2 days | Correct data can be recomputed from `ais.raw.v1` (7 d) or archived recordings | Read models temporarily wrong | Runbook "rebuild derived state" (PR 40) |
| 12 | Disk filling on the broker | Retention by time and by size, plus a disk alert at 75 % | Oldest raw data dropped first | Tune retention |

## 14. Reprocessing and replay

Three replay paths share **one code path**: the ingestion `AisSource` port.

| Mode | How | Determinism | Use |
|------|-----|-------------|-----|
| Unit/golden | `TopologyTestDriver` fed from fixture files; timestamps from the file | Full | Every PR |
| Pipeline replay | ingestion `source=replay`, `speed` = max / xN / realtime, `timeShift` = none / toNow | Full for derived events (given an empty state) | E2E tests, load tests, demo mode |
| Reprocessing | `kafka-streams-application-reset` for `kct-processor` + truncate read models + reset projector, **or** replay archived recordings into a fresh environment | Full | Algorithm changes, bug fixes |

**Deterministic processing rules** (enforced by review checklist and tests):

1. Domain code never calls `Instant.now()`. Time comes from records or stream time, passed in as a parameter.
2. There are no random IDs. Everything is UUIDv5.
3. Ordered iteration only. RocksDB key order is used for punctuation scans, and there is no `HashMap` iteration in outputs.
4. Configuration that affects results (thresholds, geofence version) is versioned and stamped into outputs (`algoVersion`, `geofenceVersion` in `VesselStateV1`).

## 15. Archive (long-term raw data)

Kafka retention is short by design. The ingestion **recorder sink** writes hourly
`raw-YYYYMMDD-HH.jsonl.gz` files (locally, or to S3 in cloud) when enabled. This is the long-term
replay archive. A full Kafka Connect S3 sink would be the production-grade choice, but it is
operationally heavy for this scope. That decision is recorded in ADR-0003.
