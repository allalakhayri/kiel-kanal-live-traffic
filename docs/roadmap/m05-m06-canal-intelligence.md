# PR Specifications — M5 Canal Model & Vessel Tracking, M6 Lock Waits, ETA & Canal Views

---

## PR 20 — feat(geo): add versioned Kiel Canal geofence dataset with canal-km linear referencing

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M5 | P0 | 3 | 03 (02 for calibration data) | `feat/20-canal-geofences` |

**1. Objective.** It gives a correct, reviewable and versioned spatial model of the canal: the foundation
of every canal-specific fact. Principle: *data is code: versioned, validated, reviewed, attributed*.

**2. Scope.**
- `data/geo/kiel-canal.geojson`: features per [04 §3.2](../architecture/04-maritime-domain.md), with
  properties `kind`, `id`, `lock`, `side`, and a top-level `geofenceVersion`.
- `data/geo/PROVENANCE.md`: sources (OSM ways/relations with IDs and access date; imagery used for
  visual checks), method, ODbL attribution, the known limitations list, reviewer and date.
- `libs/geo`: `CrsTransformer` (proj4j, EPSG:4326 ↔ 25832), `GeofenceIndex` (JTS STR-tree in UTM,
  priority resolution, 15 m tolerance query), `CanalCenterline` (`locate(point) → canalKm, lateralOffsetM`,
  `bearingAt(km)`, `distanceAlong(kmA, kmB)`), and `GeofenceLoader` (classpath GeoJSON → index; fails fast on invalid data).
- Gradle task `validateGeofences`: valid geometries (no self-intersection), required properties
  present, chambers inside their lock area, centreline length plausible (≈ 98 km ± 2 % [Assumption]),
  km 0 at the Brunsbüttel end.
- Calibration: overlay of the PR 02 stationary-point heat map on the forebay polygons (an image
  in the PR). Adjust the polygons to where ships actually wait.

**3. Decisions.** Polygon granularity (enough to separate forebay, chamber and corridor; not
berth-level precision). Where to draw the "approach" boundary (trade-off: earlier ETA versus false
"approaching" for Elbe through-traffic). Tolerance width. **Avoid:** computing in degrees;
inconsistent ring orientation; one giant polygon for the canal and locks (priority resolution needs
separate features); copying OSM data without attribution.

**4. Tests.** Known-point table (≥ 20 points picked from the map: the chamber centre of each lock, forebay,
Rendsburg corridor, Elbe fairway, Kiel Fjord, inland points, the Gieselau junction) → expected
kind and km ± 0.3 km. Property test: sampled points along the centreline have monotonic km.
Cross-check test (Testcontainers PostGIS): the JTS/proj4j centreline length equals PostGIS
`ST_Length(ST_Transform(geom, 25832))` within 0.1 %.

**5. Acceptance criteria.**
- [ ] `validateGeofences` passes in CI. All known-point tests pass.
- [ ] Calibration overlay image attached. At least one owner review of each lock area.
- [ ] Classification of 10k points takes < 50 ms (micro-benchmark log).

**6. DoD+.** PROVENANCE and attribution complete. `geofenceVersion = 2027.1`.

**7. Documentation.** PROVENANCE.md; ADR-0010 → *Accepted*.

**8. Senior considerations.** The most dangerous bugs in this system are not exceptions. They
are a polygon 80 m too small. Make geometry changes visible in review (images, golden diffs).

**9. Demo.** The map with zones overlaid, a click on a point showing its classification and canal km.

---

## PR 21 — feat(domain): implement orthogonal vessel state model and transition rules

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M5 | P0 | 3 | 10, 20 | `feat/21-vessel-state-model` |

**1. Objective.** It encodes the vessel state model ([ADR-0009](../adr/0009-orthogonal-vessel-state-model.md))
as pure functions: location with hysteresis, direction, the transit lifecycle, and events. Principle:
*a functional core with an imperative shell; deterministic transitions*.

**2. Scope.** `libs/domain/tracking`: `VesselTrackState` (immutable, serialisable), `LocationTracker`
(2 reports or 30 s hysteresis), `DirectionEstimator` (km trend over 10 min, else COG vs centreline
bearing), `TransitLifecycle` (start rules incl. `entry = UNKNOWN` mid-canal, completion,
abandonment, side entry), `ActivityDeriver` v1 (IN_LOCK, TRANSITING, STOPPED_IN_CANAL (basic),
UNDERWAY_OUTSIDE, UNKNOWN), and `Tracker.apply(state, position, ctx) → Transition(newState, events)`
where `ctx` holds the geofences, config and stream time. Deterministic event IDs.

**3. Decisions.** What triggers `TRANSIT_STARTED` (leaving the chamber canal-side is the cleanest
signal; the first canal-corridor fix is the fallback). Direction when stationary (keep the last known).
**Avoid:** clock reads; mutable state shared across keys; mixing static-data lookups into the
transition function (pass them in).

**4. Tests.** Table-driven: every location pair (from → to) with the expected events. Scenario
tests built with simple builders: eastbound and westbound transit; turn back; side entry;
mid-canal start; boundary jitter (no flapping); a ferry crossing pattern (no transit, given the ferry
flag from PR 25; stub it for now).

**5. Acceptance criteria.**
- [ ] 100 % of location-pair transitions covered (tests generated over the enum product).
- [ ] Boundary jitter of ±15 m produces zero spurious events in the scenario test.

**6. DoD+.** A state diagram in `04-maritime-domain.md` updated if the rules changed during implementation.

**7. Documentation.** KDoc on the public functions explaining each rule's maritime rationale.

**8. Senior considerations.** If you can't write a table-driven test for a transition, the rule
isn't specified yet. Go back to the domain document, not to the debugger.

**9. Demo.** Run the scenario tests and walk one through: the input track and the emitted events.

---

## PR 22 — feat(processor): track per-vessel canal state and emit transit events

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M5 | P0 | 3 | 13, 21 | `feat/22-processor-tracker` |

**1. Objective.** It wires the domain tracker into Kafka Streams with durable state, EOS and controlled
emission. Principle: *stateful stream processing with changelog-backed recovery*.

**2. Scope.** `VesselTrackerProcessor` (Processor API) on enriched positions with store
`vessel-tracker-store` (JSON serde with `stateVersion`). It outputs `vessel.state.v1` and
`vessel.events.v1`. **Emission policy:** emit state when location, activity, freshness, transit or
lockWait changed, or position moved > 50 m, or 30 s passed since the last emission. `algoVersion`
and `geofenceVersion` are stamped. Metrics: `kct_vessels_active{activity,freshness}` (from a
periodic store scan), events emitted by type.

**3. Decisions.** Emission throttling (load versus freshness). State serde evolution (version field,
tolerant reader). Restore time is measured and documented. **Avoid:** side effects in the processor;
non-deterministic iteration; large state values (cap the motion window at 64 points).

**4. Tests.** TTD with scenario inputs → expected events. Integration (Testcontainers Kafka):
process half a fixture, kill the app, restart, finish → **no duplicate event IDs** (read_committed)
and the same final state as an uninterrupted run. State store restore time logged.

**5. Acceptance criteria.**
- [ ] On the BSH or recorded fixture, transit counts per day are plausible, checked against a manual
  sample of 10 vessels on the map. The method is written down in the PR.
- [ ] The kill-and-restart test passes. Restore takes < 30 s.

**6. DoD+.** `topology.txt` updated.

**7. Documentation.** `apps/processor/README.md` (state stores, emission policy, restore behaviour).

**8. Senior considerations.** Choose emission frequency consciously. Every state change is a
DB write downstream. Measure the write rate in the PR.

**9. Demo.** Replay one hour: `vessel.events.v1` shows TRANSIT_STARTED and LOCK_ENTERED for real vessels.

---

## PR 23 — feat(processor): expire silent vessels with stream-time punctuation and feed-gap detection

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M5 | P0 | 1.5 | 22 | `feat/23-expiry-feed-gaps` |

**1. Objective.** It makes the system tell "the vessel went silent" apart from "our feed went down", and
keeps state bounded. Principle: *time is an input; design timers for replay determinism*.

**2. Scope.** Stream-time punctuator (60 s) in the tracker: freshness transitions per
[04 §6.3](../architecture/04-maritime-domain.md); `VESSEL_LOST` / `VESSEL_REACQUIRED`; transit →
`UNRESOLVED` after 6 h LOST; eviction 24 h after LOST with a tombstone to `vessel.state.v1`;
**feed-gap detection** (stream time jumps > 5 min → `FEED_GAP_DETECTED`, grace period, gap
recorded in state for the quality evaluation in PR 26).

**3. Decisions.** Punctuation interval versus cost (a store scan per task every 60 s is fine for
< 2k keys). Grace period length. **Avoid:** `PunctuationType.WALL_CLOCK_TIME`; deleting state
without a tombstone downstream; emitting LOST for vessels that left the area normally (they go
OUTSIDE → evicted silently after the TTL, without a LOST event).

**4. Tests.** TTD: vessel A silent while B reports → STALE then LOST at the thresholds; no records
at all → nothing; a single record after 2 h → FEED_GAP, no mass LOST, vessels get the grace period; LOST
for 24 h → tombstone; reacquired within 24 h → same transit continues.

**5. Acceptance criteria.**
- [ ] All scenarios pass. Store size is bounded over a 7-day replay.

**6. DoD+.** —

**7. Documentation.** [03 §5](../architecture/03-streaming-design.md) updated with the implemented thresholds.

**8. Senior considerations.** This is a good interview story: "why stream time, and what happens
when your own feed dies". Write the explanation into the PR description.

**9. Demo.** Stop the replay for 20 min of data time, then resume: a FEED_GAP event, and ships stay visible.

---

## PR 24 — test(processor): add scenario DSL and golden-file replay tests

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M5 | P0 | 2.5 | 08, 23 | `test/24-scenario-dsl-golden` |

**1. Objective.** It makes correctness regression-proof: the same inputs give the same domain events,
checked on every PR and reviewed as diffs. Principle: *executable specifications; determinism as
a tested property*.

**2. Scope.**
- `libs/domain` testFixtures: a Kotlin **scenario DSL** generating realistic tracks (report
  intervals per class and motion, GPS jitter with a seeded RNG, gaps), output as **aisstream-format
  raw frames** (so the whole topology including decoding is exercised) or as domain positions.
- A golden harness in `apps/processor` tests: fixture → TTD → outputs sorted by (topic, partition order,
  timestamp, key) → compared with `src/test/resources/golden/<scenario>.expected.jsonl`. A readable
  diff on failure. `./gradlew goldenUpdate` regenerates the files. **Every run happens twice**, and the outputs must be identical.
- Scenarios: everything from the [scenario catalogue](../architecture/07-quality-observability-security.md)
  that exists so far (transit, siding, turn-back, side entry, mid-canal start, ferry stub,
  duplicates, out-of-order, teleport, feed gap) + one real fixture (BSH or synthetic smoke).

**3. Decisions.** What goes into golden files (events + final states, not every state emission;
this keeps the diffs reviewable). **Avoid:** golden files nobody reads (the PR template requires
an explanation of every golden diff); random seeds that vary per run; timestamps from the wall clock.

**4. Tests.** This PR is tests. Meta-test: change a threshold slightly → the golden test fails with a
readable diff (demonstrate in the PR, then revert).

**5. Acceptance criteria.**
- [ ] ≥ 10 scenarios with golden files. The determinism double run passes.
- [ ] Golden tests run in < 60 s in CI.

**6. DoD+.** The PR template gets a "Golden file changes explained" section.

**7. Documentation.** `docs/testing.md` (how to write a scenario, how to update goldens responsibly).

**8. Senior considerations.** Golden tests are powerful and dangerous. They catch everything,
including intended changes. The discipline is in reviewing diffs, not in regenerating them blindly.

**9. Demo.** Show a scenario DSL snippet next to its generated track on the map and its golden events.

---

## PR 25 — feat(domain): classify vessel motion and detect waiting at locks

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M6 | P0 | 2.5 | 21 | `feat/25-motion-waiting-detection` |

**1. Objective.** It tells "waiting at the lock" apart from slow movement, mooring, post-exit stops and
service craft, which is the core semantic challenge of the product. Principle: *physical evidence
(displacement) over self-reported fields; hysteresis against noise*.

**2. Scope.** `MotionWindow` (≤ 64 points, 10 min) + `MotionClassifier` (STATIONARY / SLOW / MOVING
with hysteresis per [04 §6.1](../architecture/04-maritime-domain.md)); `ActivityDeriver` v2 with
`WAITING_FOR_LOCK`, `MOORED` and refined `STOPPED_IN_CANAL`; exclusion rules (service craft
categories, `BERTH_EXCLUSION` polygons, post-exit within 30 min, ferry heuristic with a crossing counter,
unknown type and < 20 m). Every derived activity carries an `evidence` structure (for the UI and debugging).

**3. Decisions.** Thresholds (50 m / 100 m, 3 min, 5 min, 24 h) as configuration with documented
rationale, versioned in `algoVersion`. **Avoid:** SOG-only rules; navigation status as a primary
signal; magic numbers in code.

**4. Tests.** Property tests: shuffling points within the window doesn't change STATIONARY;
jitter ≤ 20 m never yields MOVING. Table tests for every activity rule. DSL scenarios: wait in
the forebay; berth near the lock (not waiting); post-exit stop (not waiting); a tug stationary in the
forebay (not waiting); a slow approach at 0.4 kn (SLOW, not waiting until stationary).

**5. Acceptance criteria.**
- [ ] All rule tests pass. On a recorded day, the owner manually labels 20 forebay stops
  (waiting or not, from track shapes on the map). The classifier agrees on ≥ 18/20, and the
  confusion is documented in the PR.

**6. DoD+.** Thresholds documented in `04-maritime-domain.md` (if changed).

**7. Documentation.** An evidence-structure explanation in the domain README.

**8. Senior considerations.** A small hand-labelled sample is the cheapest form of ground truth.
Report precision honestly. It is a strength, not a weakness.

**9. Demo.** The map with waiting vessels highlighted. Click one to see its evidence ("stationary 23 min within 31 m, in seaward forebay").

---

## PR 26 — feat(processor): record lock waiting sessions with quality flags

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M6 | P0 | 2 | 24, 25 | `feat/26-lock-wait-sessions` |

**1. Objective.** It measures lock waiting durations that are correct and honest about their quality.
Principle: *derived metrics need explicit start/end semantics and data-quality metadata*.

**2. Scope.** A `WaitSession` lifecycle in the tracker per [04 §6.2](../architecture/04-maritime-domain.md):
back-dated start, merge within 20 min, end reasons, quality (gaps, feed gaps); `LOCK_WAIT_STARTED` /
`LOCK_WAIT_ENDED` events (with `durationSeconds`, `endReason`, `quality`, `category`); `lockWait`
in `VesselStateV1`; golden scenarios extended.

**3. Decisions.** Which sessions count for statistics (only ENTERED_LOCK with HIGH or MEDIUM quality, and non-excluded categories).
**Avoid:** starting at the detection time (5 min bias); ending on "first movement" (step-wise movement
up the forebay); silently dropping sessions (emit them all; filter at query time).

**4. Tests.** DSL + golden: a 70-min wait → enters the lock (duration within one report interval);
repositioning merge; departure without entering; signal lost; > 24 h → reclassified; a 25-min gap →
MEDIUM; overlapping a feed gap → LOW; post-exit stop → no session.

**5. Acceptance criteria.**
- [ ] All scenarios pass with exact expected durations.
- [ ] On recorded data: the distribution of waits per lock is reported in the PR (median, p90, n) with a sanity discussion.

**6. DoD+.** Golden diffs explained.

**7. Documentation.** "How we measure waiting" in the user-facing docs (it later feeds the API disclaimer and the assistant prompt).

**8. Senior considerations.** Anyone can compute an average. Show that you know which samples to
trust, and say so in the output (`quality`, `n`).

**9. Demo.** A vessel's waiting session timeline: detection, back-dated start, lock entry, duration and quality.

---

## PR 27 — feat(processor): compute distance-based ETA v1 to locks and canal exits

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M6 | P0 | 2 | 22 | `feat/27-eta-v1` |

**1. Objective.** It gives a transparent, testable ETA baseline with explicit uncertainty and exclusions.
Principle: *ship the measurable simple thing first; state limitations in the data contract*.

**2. Scope.** `libs/domain/eta`: `EtaV1Calculator` (target selection, along-canal distance, EWMA
speed in state, clamps, band, approach ETA, `etaUnavailableReason`); `VesselStateV1.eta` populated;
metric `kct_eta_unavailable_total{reason}`.

**3. Decisions.** Speed clamp bounds and band width (config). Whether to recompute on every
position or only on emission (on emission, by the throttling policy). **Avoid:** using the AIS
"ETA" field; an ETA when the direction is unknown; implying lock entry time (the target is the
**forebay arrival**, and lock waiting is excluded).

**4. Tests.** Unit: the formula, `lower ≤ eta ≤ upper`, clamps, null cases. DSL: a constant 7 kn
transit → ETA error < 2 % on the synthetic track; a siding stop → band widened, then
recovers; westbound symmetry.

**5. Acceptance criteria.**
- [ ] All unit and scenario tests pass. Over 95 % of moving in-canal vessels in a replay have an ETA.

**6. DoD+.** ADR-0012 → *Accepted*.

**7. Documentation.** [04 §7.1](../architecture/04-maritime-domain.md) matches the implementation.

**8. Senior considerations.** Name things honestly: `etaToForebay`, not `arrivalTime`.

**9. Demo.** The vessel panel: "ETA Kiel-Holtenau forebay 21:40 UTC (21:05–22:35), method: distance/speed, excludes lock waiting".

---

## PR 28 — feat(db): persist canal state, transits and lock waits (migration V2)

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M6 | P0 | 2.5 | 15, 26, 27 | `feat/28-persist-canal-state` |

**1. Objective.** It evolves the read model to the full canal state and switches the current-state
projection source from positions to `vessel.state.v1`, without downtime or data loss. Principle:
*expand/contract migrations; switching projection sources safely*.

**2. Scope.**
- `V2__canal_state.sql`: new nullable columns on `vessel_current_state`; new tables `transit`,
  `lock_wait`, `vessel_event`, `geo_zone` + indexes ([05 §2](../architecture/05-data-and-api.md)).
- `GeoZoneLoader`: GeoJSON → `geo_zone`, idempotent per `geofenceVersion`.
- Projector: a new listener for `vessel.state.v1` (upsert / tombstone → delete) and `vessel.events.v1`
  (insert events `ON CONFLICT DO NOTHING`; upsert `transit` and `lock_wait` from events). The
  positions → current-state listener is **removed** (`ais.position.v1` stays for history in PR 31).
- Rollout notes: the migration first (expand), then the code switch. The new listener starts from
  `earliest` on the compacted state topic, so the full state is rebuilt automatically.

**3. Decisions.** Upserting `transit` from events. Event order per key is guaranteed (same partition),
but a guard on `last_event_at` is kept anyway. **Avoid:** NOT NULL columns without defaults in an expand
step; dropping old columns in the same PR (contract later, if ever); reusing the old consumer
group for a different topic set (use a new group ID and document it).

**4. Tests.** Testcontainers: migrate V1 → V2 with existing rows; project an event fixture twice → identical rows;
tombstone → row deleted; `transit` lifecycle from STARTED → COMPLETED; `lock_wait` from events;
`geo_zone` loaded once per version.

**5. Acceptance criteria.**
- [ ] E2E (PR 19) is extended to assert transits and lock waits from the fixture, and passes.
- [ ] Upgrade from a V1 database with data works without manual steps (test).

**6. DoD+.** A rollout and rollback note in the PR.

**7. Documentation.** [05 §2](../architecture/05-data-and-api.md) "as of V2" markers.

**8. Senior considerations.** Projection source switches are where data silently goes missing.
Prove completeness: count states in Kafka versus rows in the DB after the switch.

**9. Demo.** `SELECT * FROM transit ORDER BY started_at DESC LIMIT 5` during a replay.

---

## PR 29 — feat(api): expose canal summary, lock queue, arrivals and wait-statistics endpoints

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M6 | P0 | 2.5 | 28 | `feat/29-canal-api` |

**1. Objective.** It exposes the canal-specific product features through a stable, documented, honest API,
which is also the foundation of the assistant tools. Principle: *one query service shared by every interface*.

**2. Scope.** `TrafficQueryService` extended: `canalSummary()`, `locks()`, `lockQueue(lock, side?)`,
`arrivals(lock, horizon, limit)`, `waitStatistics(lock, from, to, direction, groupBy)`,
`transits(filter, cursor)`, `zones()`; vessel filters `location/activity/lock`; vessel detail
with transit and ETA. Endpoints per [05 §3.2](../architecture/05-data-and-api.md) with disclaimers,
cursor pagination and the GeoJSON zones endpoint (ETag = geofence version). OpenAPI snapshot updated.

**3. Decisions.** Statistics `n < 10` → `sufficientData: false` with null values. Durations as
ISO-8601 + seconds. **Avoid:** computing "waited so far" in the DB at write time; offset pagination on growing tables.

**4. Tests.** Seeded DB: summary counts; queue ordering; arrivals ordering and horizon; statistics against
hand-computed percentiles; insufficient-data branch; cursor pagination stability with inserts in
between; Problem responses for an unknown lock code.

**5. Acceptance criteria.**
- [ ] All endpoints documented in OpenAPI with examples. p95 < 150 ms locally on seeded data (1 year of synthetic waits).
- [ ] `EXPLAIN ANALYZE` evidence for the statistics and transits queries (indexes used).

**6. DoD+.** —

**7. Documentation.** An API usage examples section (curl).

**8. Senior considerations.** These endpoints become tool contracts for the LLM. Keep the
shapes small, typed and self-describing.

**9. Demo.** `curl /api/v1/locks/BRUNSBUETTEL/queue` during a replay, side by side with the map.

---

## PR 30 — feat(web): add canal zones, lock queue and vessel detail panels

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M6 | P1 | 2 | 17, 29 | `feat/30-web-canal-panels` |

**1. Objective.** It makes the canal intelligence visible and explainable to a non-technical viewer.
Principle: *show uncertainty and provenance in the UI, not just in docs*.

**2. Scope.** A zones overlay layer; vessel styling by activity and freshness; a side panel with the
canal summary and lock tabs (queue with waited-so-far and quality badges); a vessel detail panel (state,
evidence, transit, ETA with band, method and disclaimer); filters (activity, lock); an attribution and
disclaimer footer. The Playwright smoke test is extended (the queue panel renders entries from the fixture).

**3. Decisions.** The colour scheme must remain readable for colour-blind users (use shape or label as well
as colour). **Avoid:** fake precision ("ETA 21:43:17"); hiding stale vessels (grey them out instead).

**4. Tests.** Vitest for formatters (durations, bands, relative times); the Playwright smoke test extended.

**5. Acceptance criteria.**
- [ ] A reviewer unfamiliar with the project can answer "which ships wait at Brunsbüttel and for how long" from the UI in < 30 s (hallway test, noted in the PR).

**6. DoD+.** Screenshots in the PR.

**7. Documentation.** `apps/web/README.md` (features).

**8. Senior considerations.** UI disclaimers are part of the product's integrity, not legal decoration.

**9. Demo.** **Checkpoint B:** a full canal view during a replay. Explain one waiting vessel's evidence and ETA band.
