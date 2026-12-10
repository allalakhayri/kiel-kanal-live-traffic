# PR Specifications — M3 Stream Processing Foundation, M4 Walking Skeleton

---

## PR 10 — feat(domain): model AIS messages with validation and data-quality rules

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M3 | P0 | 2 | 03 | `feat/10-domain-ais-validation` |

**1. Objective.** It encodes AIS realities (sentinels, MMSI classes, manual fields, implausible values)
once, as pure, exhaustively tested Kotlin, so every later stage gets the same answers. Principle:
*make illegal states unrepresentable; validation results are data, not exceptions*.

**2. Scope.** `libs/domain`:
- `Mmsi` (value class) with `MmsiClass` = SHIP, COAST_STATION, GROUP, SAR_AIRCRAFT, SART_MOB_EPIRB,
  AUXILIARY_CRAFT, ATON, INVALID (e.g. `000000000`, `123456789`, wrong length).
- `AisMessage` sealed hierarchy: `PositionReport` (class A/B), `StaticReport` (type 5, 19, 24A, 24B), `Unsupported`.
- `Sentinels` → nullable values + `QualityFlag`s (`POSITION_UNAVAILABLE`, `SOG_UNAVAILABLE`,
  `COG_UNAVAILABLE`, `HEADING_UNAVAILABLE`, `POSITION_LOW_ACCURACY`, `SOG_IMPLAUSIBLE` > 60 kn, …).
- `Validator`: `validate(msg): Validated<Valid(msg, flags) | Invalid(reasons)>`.
- `EventTimeResolver`: `(receivedAt, utcSecond?, providerTime?) → eventTime` per ADR-0008.
- `ShipCategory` mapping from type codes (cargo, tanker, passenger, tug, pilot, SAR, law
  enforcement, pleasure, sailing, fishing, dredging, other, unknown) + `isServiceCraft`.

**3. Decisions.** What is *invalid* (→ DLQ) and what is *valid with flags* (→ continue)?
Rule: invalid only if nothing useful remains (no valid MMSI, or a position message without a
usable position). Everything else continues with flags. **Avoid:** throwing exceptions for data
problems; validating with regex soup; putting provider-specific (aisstream JSON) knowledge into the domain.

**4. Tests.** Parameterised tables for every sentinel and every MMSI class. Property-based tests:
any lat outside [−90, 90] is never valid; `eventTime ≤ receivedAt + 1 s`; UTC-second refinement
never moves the time by more than 60 s. Branch coverage ≥ 90 % on this package.

**5. Acceptance criteria.**
- [ ] Every rule in [04 §1](../architecture/04-maritime-domain.md) has at least one test.
- [ ] There are zero dependencies on Spring, Kafka or Jackson in `libs/domain` (the architecture test passes).

**6. DoD+.** A rule table in the module README matches the tests (reviewed).

**7. Documentation.** `libs/domain/README.md` (rules table).

**8. Senior considerations.** Name the domain concepts precisely; reviewers will read the code as
documentation. Keep validation separate from decoding.

**9. Demo.** Run the test report showing the rule tables, and explain two non-obvious rules (UTC
second refinement, MMSI classes).

---

## PR 11 — feat(processor): decode raw AIS into position and static streams with DLQ routing

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M3 | P0 | 2.5 | 05, 07, 10 | `feat/11-processor-decode-dlq` |

**1. Objective.** It gives the first Kafka Streams topology: raw provider payloads become validated
domain messages, and bad input is isolated in a DLQ without stopping the pipeline. Principle:
*isolate poison; never let one bad record halt a partition*.

**2. Scope.**
- `apps/processor`: a Spring Boot app with a `KafkaStreams` bean, EOS v2 config ([03 §12](../architecture/03-streaming-design.md)),
  a state listener → `kct_streams_running` gauge, an uncaught exception handler → `REPLACE_THREAD`.
- `libs/ais-decoder`: `AisStreamJsonDecoder` (aisstream `MessageType` → `AisMessage`) for
  PositionReport, StandardClassBPositionReport, ExtendedClassBPositionReport, ShipStaticData and
  StaticDataReport. Field names are taken from the official message models. **Do not trust the
  provider's `Valid` flag** (Open Waters `/v0` reproduces `Valid: true` on out-of-range values [Verified]).
- Topology (Processor API for header access): `ais.raw.v1` (bytes) → a decoder chosen by
  `content-type` → validator → branches: positions → `ais.position.v1` (deduplication arrives in PR 12),
  static → `ais.static.v1`, unsupported → counted and dropped, invalid or undecodable →
  `ais.dlq.v1` with headers `error-class`, `error-message` (truncated), `stage`, `src-topic`,
  `src-partition`, `src-offset`.
- Lineage headers on outputs. `eventTime` becomes the output record timestamp.

**3. Decisions.** Processor API vs DSL: use the DSL where possible and processors where headers or state
are needed. **Avoid:** using a deserialisation exception handler for business validation
(handle it explicitly in the topology instead); logging full payloads at INFO; catching `Throwable`.

**4. Tests.** TopologyTestDriver: one test per message type with real recorded frames (from PR 02
or the BSH samples); DLQ routing with headers; null key → DLQ; unsupported type counted; output
timestamp = eventTime; JSON Schema validation of every output (contract). Integration (Testcontainers
Kafka): EOS app starts against a single broker, processes, and survives a restart without duplicate outputs
(read_committed consumer count).

**5. Acceptance criteria.**
- [ ] On the PR 02 sample day: decode success ≥ 99.5 % of position/static frames, with the DLQ rate reported.
- [ ] A crafted malformed frame lands in the DLQ with all headers. Processing continues.
- [ ] `kct_streams_running == 1` after startup. Restart test passes.

**6. DoD+.** A topology description (`topology.describe()`) is exported to `docs/architecture/topology.txt` by a test.

**7. Documentation.** `apps/processor/README.md` (topology, config, DLQ handling).

**8. Senior considerations.** The DLQ is part of the product. Decide now who looks at it, how
often, and how records get reprocessed (a script, runbook later).

**9. Demo.** Inject a malformed frame. It appears in the DLQ with an explanation while live positions keep flowing.

---

## PR 12 — feat(processor): deduplicate and order-guard positions per MMSI

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M3 | P0 | 2 | 11 | `feat/12-dedup-order-guard` |

**1. Objective.** It makes `ais.position.v1` a clean, per-vessel ordered stream without duplicates or
GPS teleports. Principle: *idempotency and ordering are designed per key, using local state*.

**2. Scope.** `PositionGuardProcessor` with a persistent store `position-guard-store` (MMSI →
`{lastAppliedEventTime, lastPosition, recentHashes(≤32, ≤120 s)}`).
Rules: drop exact-content duplicates (hash); drop `eventTime < lastApplied` (out of order); drop
an implied speed > 60 kn versus the last applied position when the gap < 10 min (a jump), unless
two consecutive reports confirm the new location (prevents locking onto a wrong first fix).
Store eviction: stream-time punctuator, 24 h without reports. Metrics: `kct_positions_dropped_total{reason}`.

**3. Decisions.** The content hash covers the fields listed in [03 §6](../architecture/03-streaming-design.md).
The jump threshold and the confirmation rule are configurable and stamped into `algoVersion`.
**Avoid:** dedup by `eventTime` only (different vessels or reports can share a second); unbounded hash sets;
wall-clock eviction.

**4. Tests.** TTD: triple duplicate → 1 output; reversed pair → 1 output + counter; a 5 km jump in
10 s → rejected; a genuine relocation after a 2 h gap → accepted; jump + confirmation → accepted;
eviction after 24 h of stream time; the store survives a driver restart with the same contents (state serde).

**5. Acceptance criteria.**
- [ ] Every scenario test passes. The duplicate and out-of-order rates on the PR 02 sample are reported in the PR.
- [ ] Store size stays bounded in a 7-day replay (log the store entry count).

**6. DoD+.** Drop rates appear on the (temporary) Grafana panel or in log metrics.

**7. Documentation.** `03-streaming-design.md` §6 updated with the measured duplicate rates.

**8. Senior considerations.** Dropping data is a product decision. Every drop has a reason label,
and the rates are visible, so a bad rule shows up as a metric, not as a mystery.

**9. Demo.** Replay a sample with artificially duplicated and shuffled lines. The output equals the clean sample.

---

## PR 13 — feat(processor): merge static vessel data into a table and enrich positions

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M3 | P1 | 1.5 | 12 | `feat/13-static-table-enrichment` |

**1. Objective.** It gives every position access to vessel identity and size, which are needed for
exclusions (service craft, ferries) and ETA size classes. Principle: *stream–table joins on
co-partitioned data; never block on missing reference data*.

**2. Scope.** `ais.static.v1` → `groupByKey().aggregate(StaticMerger)` merges types 5, 19, 24A and 24B
(newest wins per field; part A/B combined) → `vessel.static.v1` (compacted) + store
`vessel-static-store`. Positions `leftJoin` the static KTable → an internal `EnrichedPosition` (input to
the tracker in PR 22). The ship category and `isServiceCraft` come from PR 10.

**3. Decisions.** A left join (a position without static data is still processed, with category
UNKNOWN). Re-enrichment when static data arrives later is handled by the tracker (PR 22).
**Avoid:** stream–stream joins with windows (static data is reference data, not an event stream to
correlate); a repartition caused by key-changing operations (check `topology.describe()`: no
`-repartition` topics).

**4. Tests.** TTD: 24A then 24B → merged; type 5 updates the destination only; a position before static →
UNKNOWN, then a known category for later positions; assert no repartition topics in the topology description.

**5. Acceptance criteria.**
- [ ] `vessel.static.v1` contains merged records for > 90 % of Class A vessels within 10 min of a replay (static data is sent about every 6 min).
- [ ] No repartition topics.

**6. DoD+.** —

**7. Documentation.** Topology description updated.

**8. Senior considerations.** Co-partitioning is a contract between topics. Write the test that
breaks if someone changes a key serialiser.

**9. Demo.** The Kafka UI shows `vessel.static.v1` (compacted) and enriched positions in the logs.

---

## PR 14 — feat(db): add Flyway baseline with PostGIS and current-vessel schema

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M4 | P0 | 1.5 | 04 | `feat/14-db-baseline` |

**1. Objective.** It gives a versioned, tested schema foundation, kept minimal on purpose so later migrations
demonstrate evolution. Principle: *forward-only migrations, tested on the real engine*.

**2. Scope.** `apps/api`: Flyway, `V1__baseline.sql` (extensions `postgis` and `pg_trgm`; `vessel`; a
minimal `vessel_current_state`: mmsi, as_of, seq, source_mode, position, sog/cog/heading,
nav_status, last_report_at, projected_at; GiST index). Roles: `kct_migrator` (DDL) and `kct_app`
(DML only), created by a compose init script. The app uses `kct_app`; Flyway uses `kct_migrator`.
Hikari configuration, `JdbcClient` bean, a repository skeleton.

**3. Decisions.** Flyway vs Liquibase (Flyway: plain SQL, simpler). Migrations run at app startup
locally and as a **separate Kubernetes Job / init container** in cluster environments (PR 41).
Two replicas must not race on migrations. **Avoid:** editing an applied migration; using the
superuser at runtime; `CREATE EXTENSION` with an unprivileged role (it fails on RDS unless granted
by `rds_superuser` [Assumption]).

**4. Tests.** Testcontainers `postgis/postgis`: migrate from empty; verify extensions, tables and indexes
exist; `kct_app` cannot `DROP TABLE` (permission test).

**5. Acceptance criteria.**
- [ ] Migration passes on the pinned PostGIS image in CI.
- [ ] Runtime role permissions verified by the test.

**6. DoD+.** A migration conventions section (naming, expand/contract) in `apps/api/README.md`.

**7. Documentation.** [05 §2](../architecture/05-data-and-api.md) marks which tables exist as of V1.

**8. Senior considerations.** The database user model is a security control. Getting it right now is
cheap; retrofitting it is not.

**9. Demo.** `\d vessel_current_state` in psql, and the permission test failing a `DROP` as `kct_app`.

---

## PR 15 — feat(api): project vessel positions and static data into PostgreSQL idempotently

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M4 | P0 | 2 | 13, 14 | `feat/15-projector-positions` |

**1. Objective.** It turns Kafka streams into a queryable read model with correct behaviour under
redelivery, reordering and DB outages. Principle: *at-least-once + idempotent writes = effectively-once
state*.

**2. Scope.** Spring Kafka batch listeners (group `kct-api-projector`, `isolation.level=read_committed`,
manual ack after the DB commit) for `ais.position.v1` → `vessel_current_state` (upsert with the
monotonic guard, `source_mode` from headers) and `vessel.static.v1` → `vessel` (upsert guarded by
`static_as_of`). One DB transaction per batch. `DefaultErrorHandler`: transient SQL errors →
unbounded exponential backoff (max 30 s), never DLT; permanent errors → 3 attempts → DLT.
Metrics: `kct_projection_writes_total{table,outcome}`, `kct_pipeline_latency_seconds{stage="projection"}`.

> This walking-skeleton projector writes current state from **positions**. PR 28 switches it to
> `vessel.state.v1`. That is a deliberate, documented evolution.

**3. Decisions.** Batch size vs latency (`max.poll.records=500`, `fetch.max.wait.ms=100`). Classification of
SQL exceptions as transient or permanent (SQLState classes 08, 40, 53, 57 are transient).
**Avoid:** committing offsets before the DB commit; DLT-ing during a DB outage; per-record transactions
(slow); `ON CONFLICT DO UPDATE` without a guard (old data overwrites new on redelivery).

**4. Tests.** Testcontainers Kafka + PostGIS: (a) deliver the same batch twice → the same final rows,
`duplicate` and `stale_skipped` counters increase; (b) out-of-order delivery across batches → the newest
wins; (c) stop Postgres for 30 s → the listener pauses, then catches up, with no DLT records;
(d) an unmappable record → DLT after 3 attempts.

**5. Acceptance criteria.**
- [ ] All four scenarios pass.
- [ ] A live replay keeps `vessel_current_state` within 5 s of Kafka (p95 latency metric reported).

**6. DoD+.** An idempotency proof in the PR description (the SQL used, test names).

**7. Documentation.** [05 §2.1](../architecture/05-data-and-api.md) (transaction boundaries) linked from the code.

**8. Senior considerations.** Explain in the PR why a DB outage must *not* go to the DLT. This is a
classic interview question, and the code should show you know the answer.

**9. Demo.** `SELECT count(*), max(as_of) FROM vessel_current_state` updating live; stop Postgres; restart it; no gaps.

---

## PR 16 — feat(api): expose live vessel API with OpenAPI and Problem Details

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M4 | P0 | 2.5 | 15 | `feat/16-live-vessel-api` |

**1. Objective.** It gives the first external contract: current vessels with freshness metadata,
documented and versioned. Principle: *API as a product: consistent envelopes, errors and docs*.

**2. Scope.** `TrafficQueryService` (`vessels(filter)`, `vessel(mmsi)`, `feedStatus()`),
`GET /api/v1/vessels` (bbox, freshness, limit), `GET /api/v1/vessels/{mmsi}`, `GET /api/v1/feed`;
envelope `{data, meta{dataAsOf, feed}}`; `ProblemDetail` advice (validation, not found, DB unavailable → 503);
springdoc + a **committed `openapi.json`** + a snapshot test; CORS for the web origin; management port
8081 (actuator) separate from 8080; virtual threads enabled; `Cache-Control` + ETag on the list endpoint.

**3. Decisions.** An envelope vs bare arrays (envelope: freshness is part of the contract). Feed status
from `max(as_of)` (LIVE < 60 s, DEGRADED < 5 min, DOWN otherwise) plus the source mode.
**Avoid:** leaking DB exceptions in responses; unbounded lists; returning `null` for "not found" instead of a 404 Problem.

**4. Tests.** `@WebMvcTest`: validation (bad MMSI → 400 Problem), not found → 404. `@SpringBootTest` +
Testcontainers: seeded rows → bbox filter correctness, envelope meta. OpenAPI snapshot. Manual
`EXPLAIN ANALYZE` evidence for the bbox query on 10k rows (index used).

**5. Acceptance criteria.**
- [ ] The documented endpoints return data during a live replay. p95 < 100 ms locally for the list (measured with a simple load script).
- [ ] An OpenAPI diff is required for any contract change (the snapshot test fails otherwise).

**6. DoD+.** Swagger UI available in the dev profile only.

**7. Documentation.** API section in `apps/api/README.md`; [05 §3](../architecture/05-data-and-api.md) is the reference.

**8. Senior considerations.** Design errors as carefully as successes. Clients write code against your
Problem `type` URIs.

**9. Demo.** Swagger UI: list vessels in a bounding box around Brunsbüttel; show a 400 and a 404 Problem.

---

## PR 17 — feat(web): add live vessel map with MapLibre (polling)

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M4 | P0 | 2.5 | 16 | `feat/17-web-live-map` |

**1. Objective.** It makes the system visible: vessels moving on a map, refreshed every 5 s. This is the
walking skeleton's user-facing end. Principle: *ship a thin end-to-end slice early*.

**2. Scope.** `apps/web` (Vite + React + TypeScript + MapLibre GL JS): a map centred on the canal;
vessels as a GeoJSON source with a symbol layer rotated by heading or COG; a popup (name, MMSI, SOG,
last report, freshness); a feed-status banner (LIVE / REPLAY / DEGRADED / DOWN); polling with
`AbortController`, paused when the tab is hidden; configuration via `import.meta.env` (API base, tile style URL);
an attribution control (tiles, OSM, data source). eslint, Vitest, CI job (`npm ci`, lint, test, build), Dependabot npm.

**3. Decisions.** Tile provider and its terms ([ADR-0014](../adr/0014-frontend-maplibre-sse.md)).
Never render vessel strings as HTML. Scope cap: no state library (React state + a tiny hook).
**Avoid:** re-creating the map on re-render; updating thousands of React markers (use a GeoJSON source);
polling in background tabs.

**4. Tests.** Vitest: API DTO → GeoJSON mapping (rotation, null heading, stale styling). Manual: a
screenshot in the PR. Playwright arrives in PR 19.

**5. Acceptance criteria.**
- [ ] With a replay running, vessels appear and move. The banner shows REPLAY.
- [ ] A vessel name containing `<script>` renders as text (manual test with a seeded row).
- [ ] Production build < 1.5 MB gzipped.

**6. DoD+.** A screenshot or GIF in the PR.

**7. Documentation.** `apps/web/README.md`.

**8. Senior considerations.** Keep the frontend boring. Its job is to make backend behaviour
observable, not to become a second project.

**9. Demo.** **Checkpoint A moment:** a recorded hour of canal traffic replayed at ×30, with ships moving through Brunsbüttel.

---

## PR 18 — build(docker): add hardened multi-arch images with SBOM and vulnerability scanning

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M4 | P0 | 1.5 | 08, 16, 17 | `build/18-container-images` |

**1. Objective.** It gives reproducible, small, non-root, scanned images for all four deployables, built by CI.
Principle: *secure supply chain by default*.

**2. Scope.** Multi-stage Dockerfiles (`apps/*/Dockerfile`) using Spring Boot layered jars; a minimal JRE
runtime; UID 10001; `JAVA_TOOL_OPTIONS` defaults; `web`: nginx-unprivileged with a CSP and security
headers. `docker buildx` for linux/amd64 + linux/arm64. Compose profile `app` runs the full stack.
CI: build on PRs (no push); on `develop` and `main`, push to GHCR with `sha-<short>` tags; Trivy scan (fail on fixable
HIGH/CRITICAL); SBOM (CycloneDX) as a build artefact; Dependabot `docker`.

**3. Decisions.** Dockerfile vs Buildpacks (see [08 §3](../architecture/08-deployment-and-cost.md)).
Distroless vs Temurin JRE (distroless is smaller with no shell; debugging is harder, so use ephemeral
debug containers). GHCR now, ECR later (PR 43). **Avoid:** building the jar outside Docker on the CI host and
copying it in without pinning the JDK; `latest` tags; running as root; baking configuration or secrets into images.

**4. Tests.** CI: Trivy gate; `docker run --read-only` smoke test (the container starts with a read-only root FS
and `/tmp` tmpfs); compose `--profile app up` health check passes.

**5. Acceptance criteria.**
- [ ] Images < 250 MB (JVM) / < 30 MB (web); both architectures build.
- [ ] `docker inspect` shows a non-root user; Trivy shows 0 fixable HIGH/CRITICAL.
- [ ] `docker compose --profile app up` gives the full stack healthy in < 2 min.

**6. DoD+.** Image sizes and scan summary in the PR.

**7. Documentation.** `docs/development.md` (full-stack mode).

**8. Senior considerations.** Image hardening is cheap at creation time and expensive to retrofit.
Treat scanner findings as backlog items with owners, not as noise.

**9. Demo.** `docker compose --profile app up`: the entire system from one command on a clean machine.

---

## PR 19 — test(e2e): add end-to-end replay test across the Compose stack

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M4 | P0 | 2 | 18 | `test/19-e2e-replay` |

**1. Objective.** It proves continuously that the deployed artefacts work together: replay fixture in,
expected API state out. Principle: *test the system the way it runs*.

**2. Scope.** `tests/e2e` (Gradle module, JUnit 5, Testcontainers `ComposeContainer`) using profile `e2e`
(Kafka, Postgres, ingestion in REPLAY mode at `speed=max` with a committed fixture, processor, api).
Assertions poll the API (timeout 3 min): the expected vessel count, a specific pseudo-MMSI's final
position within 10 m, and `meta.feed.mode == REPLAY`. One **Playwright** smoke test: the web page loads and
at least one vessel feature is rendered (queried via the MapLibre API in the page). On failure,
container logs are uploaded as CI artefacts. Runs on `develop`, on release PRs into `main`, nightly, and on PRs labelled `e2e`.

**3. Decisions.** Expectations derived from the fixture (the golden approach) and recomputed by a script when
the fixture changes. **Avoid:** fixed sleeps (poll with a timeout); asserting on wall-clock times; brittle UI selectors.

**4. Tests.** This PR *is* the test. Introduce a deliberate bug locally (e.g. a wrong topic name) and confirm the E2E fails.

**5. Acceptance criteria.**
- [ ] The E2E passes in CI in < 6 min.
- [ ] Failure artefacts (logs) are attached on a forced failure.

**6. DoD+.** Branch protection: the E2E is required on release PRs into `main` and runs after every merge into `develop` (or nightly with an alert, if too slow).

**7. Documentation.** "How to run E2E locally" in `docs/development.md`.

**8. Senior considerations.** A flaky E2E erodes trust faster than having no E2E. Invest in
deterministic inputs and good failure diagnostics.

**9. Demo.** **Checkpoint A:** the CI run showing the green E2E, plus the live map from PR 17.
