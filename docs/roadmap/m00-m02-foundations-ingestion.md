# PR Specifications — M0 Foundations & Discovery, M1 Local Platform, M2 Ingestion

Conventions: **Effort** in ideal days. **DoD+** lists only the items added to the
[standard Definition of Done](../engineering/definition-of-done.md). The branch name follows
`<type>/<pr-number>-<slug>`.

---

## PR 01 — docs(architecture): add architecture baseline, ADRs and delivery roadmap

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M0 | P0 | 1 | — | `docs/01-architecture-baseline` |

**1. Objective.** It establishes a reviewed, shared understanding of the problem, the constraints and the
plan before any code exists. It shows the principle *decide deliberately, record the reasoning*.

**2. Scope.** `docs/**` (this document set), `.markdownlint.jsonc`. Review comments are resolved in
the documents. ADR statuses move from *Proposed* to *Accepted* (or are rejected) as a result of review.

**3. Decisions.** Which ADRs to accept now and which to leave *Proposed* until evidence arrives
(ADR-0003 waits for PR 02). Avoid documenting implementation details that will change; document
decisions and constraints instead.

**4. Tests.** markdownlint locally. Mermaid diagrams render in GitHub's preview. Relative links
resolve (manual check now; automated link check arrives in PR 03).

**5. Acceptance criteria.**
- [ ] Every ADR has context, decision, alternatives, consequences and revisit triggers.
- [ ] Every risk in the register maps to at least one PR.
- [ ] Every functional requirement maps to at least one PR (traceability table in PR 47 at the latest).
- [ ] The owner has reviewed and approved the roadmap.

**6. DoD+.** ADR statuses updated after review.

**7. Documentation.** This PR *is* the documentation.

**8. Senior considerations.** A plan is a hypothesis. Mark assumptions explicitly, and plan the
work that tests them (PR 02) before the work that depends on them.

**9. Demo.** A 10-minute walkthrough: problem → constraints (aisstream shutdown) → architecture →
milestones → what makes it senior-level.

---

## PR 02 — spike(ais): record and analyse AIS coverage for the Kiel Canal before the aisstream shutdown

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M0 | **P0, URGENT (start 2026-12-11)** | 2.5 (≈ 0.5 to start recording, 2 for analysis after ≥ 7 days) | — | `spike/02-ais-coverage` |

**1. Objective.** It replaces assumptions with evidence before building on them: whether live AIS
covers the canal, at what volume, with what quality, and which source to use after 31-Dec-2026. It also
captures a private multi-week dataset while aisstream still exists. It shows the principle
*risk-driven development; spikes are time-boxed and produce decisions*.

**2. Scope.**
- `tools/recorder/`: a deliberately small, isolated recorder (Node.js + `ws`, or a single-file
  Kotlin script). It connects with `permessage-deflate`, sends the subscription within 3 s,
  reconnects with backoff, and writes **hourly rotated `.jsonl.gz`** files of
  `{receivedAt, provider, frame}`. Two instances run: **aisstream** (if an existing key is
  available) and **Open Waters `/v0`** (personal token). Both use the same bounding boxes covering
  the canal and its approaches (start with one box, roughly lat 53.80–54.50, lon 8.95–10.30, then
  refine). `FilterMessageTypes` covers position and static types only.
- Runs unattended until 31-Dec on an always-on host (a small VPS, a free-tier VM or a
  Raspberry Pi). Tokens are in environment variables. Recordings are `.gitignore`d and never committed.
- `tools/analysis/`: DuckDB SQL (or a notebook) over the files, plus a download and inspection of
  one month of the **BSH Kiel AIS archive**.
- `docs/spikes/0001-ais-coverage.md`: the report.

**3. Decisions.**
- The recorder is **throwaway**: no production code quality, no reuse. Its only job is to record
  faithfully. The production ingestion (PR 06–08) is built properly later.
- What to measure (the report's required numbers): messages/s (mean, p99 per minute) by type and
  provider; unique MMSIs per day; vessels seen inside the canal polygon (rough box); per-vessel
  inter-report gaps; exact duplicate rate within 60 s; presence and format of `MetaData` time
  fields; out-of-order rate; sentinel-value rates; Open Waters `source` distribution; MMSI
  overlap between providers; a heat map of stationary points near both locks.
- Decide: primary live source after Jan 1; whether BSH data covers the canal or locks (which
  decides PR 09's priority and the fixture strategy); geofence calibration inputs; sizing numbers
  for the topic configuration.
- **Mistakes to avoid:** committing tokens or recordings; letting the spike grow into the product;
  reading slowly (aisstream drops messages for slow readers [Verified]); assuming the lat/lon
  order in bounding boxes (aisstream uses `[lat, lon]` corners [Verified]).

**4. Tests.** A manual smoke test (one hour of recording, files rotate, a reconnect after a
forced network drop). No automated tests by design. Analysis queries are reviewed for correctness.

**5. Acceptance criteria.**
- [ ] Recording runs ≥ 7 consecutive days (target: until 31-Dec), with a documented uptime and gap log.
- [ ] The report contains all required numbers above, for each provider.
- [ ] The report concludes with explicit decisions: primary live source; PR 09 priority; fixture source.
- [ ] ADR-0003 is updated to *Accepted* (or amended) with the evidence.
- [ ] `git grep` finds no secrets. Recordings are excluded by `.gitignore`.

**6. DoD+.** Recorder shutdown plan for 1-Jan-2027. Data stored in a private location with a written retention note.

**7. Documentation.** `docs/spikes/0001-ais-coverage.md`; ADR-0003; sizing numbers copied into `03-streaming-design.md`.

**8. Senior considerations.** Time-box the analysis (2 days). Write the conclusion first and the
evidence second. Separate "the data shows" from "we assume". If coverage is poor, say so early:
that is a successful spike.

**9. Demo.** The heat map of waiting positions at Brunsbüttel and Holtenau, a message-rate chart, and
the decision table.

---

## PR 03 — build: scaffold Gradle Kotlin multi-module build with CI quality gates and repository workflow

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M0 | P0 | 2 | 01 | `build/03-gradle-ci-scaffold` |

**1. Objective.** It gives a reproducible build, enforced module boundaries and automatic quality gates
from day one, so quality never depends on discipline alone. Principle: *make the right thing
the easy thing*.

**2. Scope.**
- Gradle (Kotlin DSL, wrapper pinned), `gradle/libs.versions.toml` version catalog,
  `build-logic/` convention plugins: `kct.kotlin-library`, `kct.spring-boot-app`, `kct.testing`
  (JUnit 5, Testcontainers BOM, Kover).
- Empty modules: `libs/{domain,geo,events,ais-decoder}`, `apps/{ingestion,processor,api}`. Each app
  has a context-loads test.
- Static analysis: ktlint (formatting) + detekt (code smells). Kover report.
- Architecture test (Konsist or ArchUnit): `libs/domain` and `libs/geo` must not import Spring,
  Kafka or JDBC packages; apps must not depend on each other.
- GitHub: `.github/workflows/ci.yml` (build + test with Gradle cache; concurrency cancels
  superseded runs); `dependency-review`; `gitleaks`; `semantic-pull-request` (PR title follows
  Conventional Commits); markdownlint + lychee link check on `docs/**`; `codeql.yml` (weekly/nightly);
  `dependabot.yml` (gradle, github-actions; docker and npm added later).
- Issue templates (feature, bug, decision) (the PR template already exists since PR 01), `CONTRIBUTING.md`,
  `.editorconfig`, `.gitattributes` (`* text=auto eol=lf`; important on Windows), `CODEOWNERS`.
- `docs/engineering/branch-protection.md` (manual GitHub settings for `develop` and `main`: `develop`
  as default branch, require PR, required checks, squash merge into `develop`, merge commits only for
  release PRs into `main`).

**3. Decisions.**
- **Java toolchain 21 vs 25:** pick the newest LTS that the chosen Kotlin, Spring Boot and Spring AI
  versions officially support. Verify against the Spring Boot system requirements and the
  Spring AI version mapping page. Record it in the version catalog with a comment.
- **Spring Boot line:** must be compatible with the Spring AI release you will use in PR 33. Verify
  now to avoid a framework upgrade mid-project.
- **ktlint via plugin vs Spotless:** either works. Spotless also formats Markdown, JSON and YAML.
- Pin GitHub Actions to commit SHAs (supply-chain hygiene). Dependabot keeps them updated.
- **Mistakes:** a `common` module that becomes a dumping ground; versions declared outside the
  catalog; CI that takes 20 minutes on an empty project; `allprojects {}` configuration blocks
  instead of convention plugins.

**4. Tests.** The architecture test fails on a deliberately added forbidden import (prove it once,
then remove the import). CI runs green on the PR.

**5. Acceptance criteria.**
- [ ] `./gradlew build` passes locally on Windows and in CI (Ubuntu).
- [ ] CI time ≤ 5 min on this PR.
- [ ] A PR titled `update stuff` fails the title check. A forbidden import fails the architecture test.
- [ ] gitleaks, dependency review and markdownlint run on PRs.
- [ ] Branch protection on `develop` and `main` is configured and documented; `develop` is the default branch.

**6. DoD+.** Screenshot of the branch-protection settings in the PR description.

**7. Documentation.** `CONTRIBUTING.md` (build commands, conventions), `docs/engineering/workflow.md` (linked).

**8. Senior considerations.** Builds are products. Fast feedback and deterministic dependency
resolution matter more than plugin count. Every gate you add should catch a real class of mistake.

**9. Demo.** Open a PR with a bad title and a forbidden import. Show both checks failing with clear messages.

---

## PR 04 — chore(dev): add Docker Compose stack with Kafka (KRaft), PostGIS and declarative topic provisioning

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M1 | P0 | 1.5 | 03 | `chore/04-compose-local-stack` |

**1. Objective.** It gives one command to a working local platform, with topics created from a single
declarative catalog. Principle: *infrastructure as code from the first day; one source of truth
for topic configuration*.

**2. Scope.**
- `deploy/compose/docker-compose.yml`: `kafka` (official `apache/kafka`, KRaft combined mode,
  pinned version), `kafka-init` (idempotent topic creation from `deploy/kafka/topics.yaml`),
  `postgres` (`postgis/postgis`, pinned, `pg_stat_statements`), and profile `tools` with a Kafka UI.
- `deploy/kafka/topics.yaml`: the topic catalog from [03 §2](../architecture/03-streaming-design.md)
  (partitions, cleanup policy, retention, compression, `min.compaction.lag.ms`).
- Listeners: `INTERNAL://kafka:9092` for containers and `EXTERNAL://localhost:9094` for IDE-run apps.
- Broker settings for single-node EOS: `transaction.state.log.replication.factor=1`,
  `transaction.state.log.min.isr=1`, `offsets.topic.replication.factor=1`,
  `auto.create.topics.enable=false`.
- Healthchecks for all services. Named volumes. `docs/development.md` (start, stop, reset) and a
  cross-platform task runner (`justfile` or documented `docker compose` commands; `make` is not
  a given on Windows).
- CI job: `docker compose config` validation, plus a bring-up smoke test (topics described ==
  catalog).

**3. Decisions.**
- **Official `apache/kafka` vs vendor images:** use the official image to avoid licensing and
  distribution changes of third-party images [Assumption: re-check at implementation time].
- **Topic creation:** an init container now, Strimzi `KafkaTopic` resources later (PR 42), both
  rendered from the same catalog.
- **Mistakes:** `latest` tags; advertised-listener confusion (the #1 local Kafka bug); leaving
  auto-create on (which hides missing-topic bugs); forgetting the transaction log RF (EOS apps then hang).

**4. Tests.** A CI smoke test compares `kafka-topics --describe` and `kafka-configs --describe` output with
the catalog. Postgres `SELECT postgis_full_version()` succeeds.

**5. Acceptance criteria.**
- [ ] `docker compose up -d` gives a healthy Kafka and Postgres in < 60 s on a laptop.
- [ ] All catalog topics exist with the specified partitions, cleanup policy and retention. Re-running init is a no-op.
- [ ] A producer on the host (`localhost:9094`) and one in a container (`kafka:9092`) can both produce and consume.
- [ ] The CI smoke job passes.

**6. DoD+.** A reset command documented and tested (`down -v`).

**7. Documentation.** `docs/development.md`; the topic table in `03-streaming-design.md` links to the catalog file.

**8. Senior considerations.** Local and production configuration should differ only where it must
(replication factor). Write those differences down.

**9. Demo.** `docker compose up`, the Kafka UI showing the topics with their configs, and `psql` showing PostGIS.

---

## PR 05 — feat(events): define versioned event contracts with JSON Schema and compatibility checks

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M1 | P0 | 1.5 | 03 | `feat/05-event-contracts` |

**1. Objective.** It makes event contracts explicit, versioned and machine-checked before producers
and consumers exist. Principle: *contracts first; evolution rules enforced by CI, not memory*.

**2. Scope.**
- `libs/events`: Kotlin data classes `VesselPositionV1`, `VesselStaticReportV1`, `VesselStaticV1`,
  `VesselStateV1`, `VesselEventV1` (+ nested types, enums with an `UNKNOWN` fallback).
- `RawHeaders` (header-name constants), `ContentTypes`, `TopicNames` (generated from or validated
  against `topics.yaml`).
- Jackson `ObjectMapper` factory: Kotlin module, JavaTimeModule, ISO instants, unknown properties
  ignored, unknown enums → `UNKNOWN`.
- Kafka `Serde`s per event type.
- `src/main/resources/schemas/*.schema.json` (JSON Schema 2020-12) + `examples/*.json`.
- A schema compatibility checker (a small Kotlin tool + Gradle task `checkSchemaCompatibility`) that
  compares against the version on the PR's base branch (`origin/develop`) and fails on breaking changes.

**3. Decisions.**
- **Hand-written classes + schema tests vs code generation from schemas:** hand-written is simpler
  in Kotlin. Tests guarantee the classes and schemas agree (round-trip plus validation).
- Units in field names (`sogKn`, `lengthM`), nullable for "not available", never magic numbers.
- `eventId` generation lives here (`DeterministicIds.uuidV5(namespace, parts)`) so every module uses one implementation.
- **Mistakes:** `Double` NaN serialisation; default values that hide missing data; schemas that
  allow additional properties to change silently; time zone–dependent formatting.

**4. Tests.** Unit: round-trip serialisation per type; every example validates against its schema;
tolerant-reader tests (an unknown field and an unknown enum value parse fine); UUIDv5 golden values.
Compatibility checker: table-driven tests with crafted compatible and breaking schema pairs.

**5. Acceptance criteria.**
- [ ] All five event types have a class, a schema, an example and serdes.
- [ ] Removing a field in a schema makes `checkSchemaCompatibility` fail in CI. Adding an optional field passes.
- [ ] Deterministic IDs are stable across runs and platforms (golden test).

**6. DoD+.** The schema change policy is documented in `libs/events/README.md`.

**7. Documentation.** `libs/events/README.md`; ADR-0006 → *Accepted*.

**8. Senior considerations.** Schemas are APIs. Treat a field rename like a public API break even
though you own both sides. Future-you is another team.

**9. Demo.** A PR that adds an optional field passes. A PR that renames one fails with a readable message.

---

## PR 06 — feat(ingestion): add AIS source port and aisstream-protocol WebSocket adapter with reconnect and idle watchdog

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M2 | P0 | 3 | 03, 05 | `feat/06-ingestion-websocket-source` |

**1. Objective.** It gives a resilient, provider-agnostic connection to the live AIS feed that survives
disconnects, half-open sockets and auth failures, and never blocks the read loop. Principle:
*design for failure at system boundaries; ports and adapters*.

**2. Scope.**
- `apps/ingestion`: `AisSource` port (`fun messages(): Flow<RawAisMessage>`, where
  `RawAisMessage(receivedAt, provider, contentType, payload: ByteArray, sessionSeq)`).
- `AisStreamProtocolSource`: WebSocket client with **permessage-deflate**, a subscription message
  sent within 3 s, handling of `SubscriptionConfirmation` (logs `CompressionEnabled`), binary *and*
  text frames (aisstream sends binary frames containing UTF-8 JSON [Verified]), and Open Waters' `{"error": …}` close frame.
- `ReconnectPolicy`: exponential backoff 1 s → 60 s with full jitter; resets after 60 s stable;
  auth errors back off to 5 min and increment `kct_ingest_auth_failures_total`.
- `IdleWatchdog`: no frame for `idleTimeout` (60 s) → force close → reconnect.
- `AisSourceProperties` (`@ConfigurationProperties`, `@Validated`): `url`, `apiKey` (masked in
  `toString`, never logged), `boundingBoxes` (validated lat/lon ranges and `[lat, lon]` order),
  `messageTypes`, `idleTimeout`, backoff bounds.
- A bounded hand-off `Channel` (capacity 10k) to the downstream sink. On overflow, drop and count.
  The publisher arrives in PR 07; this PR's sink logs and counts.
- Metrics: `kct_ingest_ws_connected`, `kct_ingest_messages_total`, `kct_ingest_reconnects_total{reason}`,
  `kct_ingest_last_message_age_seconds`.

**3. Decisions.**
- **WebSocket client library:** it must support permessage-deflate. aisstream requires it, and
  uncompressed connections face bandwidth limits [Verified]. Candidates: Ktor client
  (deflate extension), OkHttp, Reactor Netty. **[To verify in the PR]** with a test that asserts
  the negotiated `Sec-WebSocket-Extensions`.
- Coroutines + `Flow` vs Reactor: coroutines are idiomatic Kotlin. Spring supports both.
- Never parse fully in ingestion. Only the MMSI is extracted (PR 07).
- **Mistakes:** blocking I/O on the read thread; retry storms without jitter; logging the API key
  or the full subscription message; treating an auth error like a network error; ignoring binary frames.

**4. Tests.**
- Unit: backoff sequence with a seeded random number generator; watchdog with a virtual-time test
  dispatcher; property validation (invalid bounding box rejected at startup).
- Integration: a **stub WebSocket server** (Ktor test server or MockWebServer) implementing the
  aisstream protocol. Scenarios: the subscription arrives within 3 s and has the exact shape; frames
  flow; abrupt close → reconnect; silence → watchdog reconnect; auth error → long backoff; binary
  and text frames; compression negotiated.
- Edge cases: a frame > 1 MB; malformed JSON is still forwarded raw; rapid connect/disconnect.

**5. Acceptance criteria.**
- [ ] Connected to the real Open Waters `/v0` endpoint locally, messages flow and metrics update.
  (Manual evidence: a screenshot or log excerpt with the token redacted.)
- [ ] All stub-server scenarios pass in CI.
- [ ] Killing the network for 2 min leads to reconnection within the backoff bound, with no thread leak (verified by a test).
- [ ] The key never appears in logs (a test captures logs and asserts its absence).

**6. DoD+.** The provider switch (aisstream ↔ Open Waters) is a configuration-only change, documented.

**7. Documentation.** `apps/ingestion/README.md` (configuration, failure behaviour); ADR-0003 link.

**8. Senior considerations.** The provider is an unreliable dependency you don't control. Make every
failure mode observable (metric + log reason) and every retry bounded. Under-promise: the README
states that data during disconnects is lost.

**9. Demo.** A live connection with a metric graph. Kill the network, watch it reconnect, and see the gap recorded.

---

## PR 07 — feat(ingestion): publish raw AIS envelopes to Kafka with idempotent producer and bounded buffering

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M2 | P0 | 2 | 04, 06 | `feat/07-raw-publisher` |

**1. Objective.** It gets every received frame durably into `ais.raw.v1`, keyed by MMSI with provenance,
without ever stalling the WebSocket. Principle: *never let a slow dependency back-pressure an
external push source; be explicit about what is lost*.

**2. Scope.**
- `RawEnvelopePublisher`: consumes the hand-off channel and sends asynchronously
  (Spring `KafkaTemplate` or a plain producer).
- `MmsiExtractor`: streaming JSON (Jackson `JsonParser`) reads `MetaData.MMSI` without full
  deserialisation. NMEA comes in PR 09. Failure → null key + counter.
- Record: key = MMSI string, value = raw bytes, timestamp = `receivedAt`, headers
  `provider`, `content-type`, `received-at`, `ingest-instance`, `session-seq`.
- Producer: `acks=all`, `enable.idempotence=true`, `compression.type=zstd`, `linger.ms=20`,
  `delivery.timeout.ms=120000`, **`max.block.ms=100`**, `buffer.memory=32MB`.
- Readiness: connected (or within a 2-min reconnect grace) **and** the last send succeeded or there are no
  failures in 60 s. Liveness: process only.
- Graceful shutdown: stop the source, drain the channel, `flush()` with a 10 s timeout.
- Metrics: `kct_ingest_published_total`, `kct_ingest_dropped_total{reason}`, producer metrics via Micrometer.

**3. Decisions.**
- **Drop vs block when Kafka is down:** drop and count. Blocking would make the provider drop
  messages anyway [Verified behaviour] and might get us disconnected. Write this down in the README.
- **Null keys:** go to partition 0 explicitly (not round-robin), so they are easy to find. The processor sends them to the DLQ.
- **Mistakes:** sync `send().get()` on the hot path; `max.block.ms` left at 60 s (the default);
  forgetting `flush` on shutdown; computing the key from a full parse (CPU waste).

**4. Tests.**
- Unit: MMSI extraction (valid, missing, malformed, number vs string).
- Integration (Testcontainers Kafka): N frames from the stub source → N records with the correct
  key, headers and timestamp; the same MMSI always lands on the same partition.
- Failure: stop the Kafka container mid-stream → the source keeps reading (assert the stub server
  frames are still acknowledged), drops are counted, readiness goes DOWN. Restart → publishing
  resumes and readiness goes UP.

**5. Acceptance criteria.**
- [ ] Live frames from Open Waters appear in `ais.raw.v1` with headers (visible in the Kafka UI).
- [ ] The Kafka outage test passes. The read loop is never blocked for > 200 ms (measured in the test).
- [ ] A shutdown during load loses no acknowledged records (records up to the flush are present).

**6. DoD+.** README section "Data loss window", stating exactly when data can be lost.

**7. Documentation.** `apps/ingestion/README.md`; `03-streaming-design.md` §8 updated with measured numbers.

**8. Senior considerations.** Be honest about the guarantees. At-least-once with an in-memory buffer is
still at-most-once across crashes. The reviewer should find this stated, not discover it.

**9. Demo.** Stop Kafka during live ingestion. The dashboard shows drops and readiness DOWN.
Restart Kafka and watch it recover.

---

## PR 08 — feat(ingestion): add JSONL recording sink and deterministic replay source

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M2 | P0 | 2 | 07 | `feat/08-record-replay` |

**1. Objective.** It makes any feed recordable and any recording replayable, through the **same
pipeline** as live data. This is the foundation of deterministic tests, demos and reprocessing.
Principle: *design for testability; replay is a first-class source*.

**2. Scope.**
- `RecordingSink`: tees the hand-off channel and writes hourly rotated `raw-YYYYMMDD-HH.jsonl.gz`
  files of `{receivedAt, provider, contentType, payloadBase64 | payloadText}`. Configurable
  directory, enabled by a flag. In cloud, files go to S3 later (PR 44).
- `ReplaySource` (`AisSource` implementation): reads files in name and line order. Options `speed`
  = `max` | `xN` | `realtime`, `timeShift` = `none` | `toNow`, `loop` (for the demo), `exitOnEnd`
  (for E2E). Each record keeps its recorded `receivedAt` as the Kafka timestamp (shifted if
  `toNow`) and carries the header `replay=true`.
- `IngestionMode` = `LIVE` | `REPLAY`, exposed in `/actuator/info` and forwarded in headers.
- Conversion tool: PR 02 recordings → the canonical recording format (one-off Gradle task).

**3. Decisions.**
- **gzip vs zstd:** gzip (JDK built-in, no native library, Windows-friendly) is chosen.
  Compression ratio is secondary for fixtures.
- Time-shift semantics: shift by `now − firstReceivedAt` at start. Relative spacing is preserved.
- **Mistakes:** sleeping on the wall clock in `max` mode; non-deterministic file ordering
  (sort explicitly); losing the original timestamp; replaying into a live environment by accident
  (it requires an explicit profile and a visible mode flag).

**4. Tests.** Unit: speed scheduling with a fake clock; time-shift arithmetic; file ordering across hour
boundaries; a corrupted line is skipped and counted. Integration: record N live-stub frames → replay
at `max` → Kafka contains N records whose values equal the originals. The same replay twice → identical
keys, values and timestamps.

**5. Acceptance criteria.**
- [ ] Round trip record → replay is lossless and byte-identical in payloads.
- [ ] `speed=x60` replays one hour in about one minute (±10 %).
- [ ] The E2E mode (`exitOnEnd`) terminates with exit code 0.

**6. DoD+.** A small fixture (`data/fixtures/synthetic/smoke-10min.jsonl.gz`) is committed and used by a test.

**7. Documentation.** "Replay modes" section in `apps/ingestion/README.md`; [03 §14](../architecture/03-streaming-design.md).

**8. Senior considerations.** Determinism is a property you must protect continuously. Add the
"replay twice, compare" test now, while it is cheap.

**9. Demo.** Replay a recorded hour of canal traffic at ×60 into Kafka while the live feed is off.

---

## PR 09 — feat(ingestion): add NMEA AIVDM source for BSH archives and local receivers

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M2 | **P1 (becomes P0 if PR 02 shows BSH data covers the canal/locks)** | 3 | 07, 02 | `feat/09-nmea-source` |

**1. Objective.** It unlocks licence-clean historical data (BSH, dl-de/by-2.0) and a future own receiver
(AIS-catcher) by supporting the standard NMEA 0183 AIS format. Principle: *open standards over
provider lock-in*.

**2. Scope.**
- `NmeaSource`: reads lines from files (BSH `.log`) or a TCP stream (AIS-catcher). It validates
  checksums, assembles **multi-fragment messages** (fragment count, number and sequential ID per
  channel, 2 s timeout), extracts the MMSI from the 6-bit payload (bits 8–37) for the key, and parses
  optional timestamp prefixes or NMEA 4.x tag blocks (`\c:<unix>*hh\`) for `receivedAt`.
  **[To verify: the BSH `.log` line format, from PR 02.]**
- Publishes the sentence group as `text/x-nmea-aivdm`.
- `libs/ais-decoder`: an NMEA payload decoder for types **1, 2, 3, 5, 18, 19, 24** into the same
  internal `AisMessage` model the aisstream decoder produces (PR 11). Either via a library or
  an own implementation; decide in the PR.
- A BSH fixture conversion task: slice, pseudonymise MMSIs (HMAC with a secret not in git, or a
  documented fixed salt for public fixtures), replace Class B names, and write
  `data/fixtures/bsh/*.jsonl.gz` + `ATTRIBUTION.md`.

**3. Decisions.**
- **Library vs own decoder:** check licence compatibility (it must allow redistribution in a public
  repo), maintenance and Kotlin/Java interoperability. An own decoder for 7 message types is about
  300–500 lines with exhaustive tests and is a solid learning artefact. A library saves time.
  Record the choice in a short ADR.
- Pseudonymisation must be **consistent** (the same vessel keeps the same pseudo-MMSI) and keep the MID prefix, so classification still works.
- **Mistakes:** ignoring fragment interleaving across channels A and B; signed/unsigned bit-field
  errors (lat/lon are signed, in 1/10000 min); assuming every line has a timestamp.

**4. Tests.** Unit: checksum validation; fragment assembly (in order, out of order, missing
fragment, timeout); decoder golden vectors per message type (from public reference sentences
and cross-checked against the aisstream JSON for the same MMSI where possible); sentinel values.
Integration: a BSH sample file → `ais.raw.v1` → (after PR 11) decoded positions.

**5. Acceptance criteria.**
- [ ] One BSH sample day ingests without crashing. The decode success rate is reported (target ≥ 99 % of position messages).
- [ ] Decoded positions match an independent decoder on 1,000 sampled messages (tolerance 1e-5°).
- [ ] Public fixtures contain no original MMSIs of Class B vessels and carry an attribution file.

**6. DoD+.** Licence and attribution files reviewed. ADR for the decoder choice.

**7. Documentation.** `libs/ais-decoder/README.md`; `data/fixtures/ATTRIBUTION.md`; ADR-0016 updated.

**8. Senior considerations.** Parsing binary protocols is where silent data corruption hides.
Golden vectors from an independent source are worth more than 100 % line coverage.

**9. Demo.** Replay a 2018–2025 BSH day through the pipeline: "historical traffic at Kiel on <date>".
