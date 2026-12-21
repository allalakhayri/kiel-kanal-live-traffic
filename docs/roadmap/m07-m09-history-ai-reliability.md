# PR Specifications — M7 History & Real Time, M8 AI Assistant, M9 Observability, Reliability & Accuracy

---

## PR 31 — feat(api): persist downsampled position history with partition retention and track endpoint

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M7 | P1 | 2.5 | 15, 28 | `feat/31-position-history` |

**1. Objective.** It gives vessel tracks for the map and the data basis for ETA v2, with bounded
storage. Principle: *store what you need, at the resolution you need, for as long as you need*.

**2. Scope.** `V3__position_history.sql` (partitioned `vessel_position`, initial partitions);
`PartitionMaintenanceJob` (creates the next 2 months, drops partitions older than the retention;
Postgres advisory lock so a single replica runs it); a `HistoryWriter` listener (group `kct-api-history`) on
`ais.position.v1` with the downsampling rule ([05 §2.1](../architecture/05-data-and-api.md));
`GET /api/v1/vessels/{mmsi}/track` (window ≤ 72 h, `ST_Simplify` in EPSG:25832, `maxPoints`, GeoJSON);
a web track layer for the selected vessel.

**3. Decisions.** Downsampling thresholds; native partitioning vs the pg_partman extension (native + own
job: portable, and pg_partman availability on RDS is an [Assumption]). **Avoid:** a default partition
silently swallowing rows (alert if it is non-empty); unbounded track queries.

**4. Tests.** Unit: downsampling decisions (time, distance, course, activity change). Testcontainers:
partition creation and drop; inserts land in the right partition; idempotent inserts; the track
endpoint simplifies to ≤ `maxPoints`; a query plan uses partition pruning (`EXPLAIN` evidence).

**5. Acceptance criteria.**
- [ ] Storage per day measured on a replay (rows, MB) and extrapolated to 30 days in the PR (must fit a 20 GB RDS volume with headroom).
- [ ] The track endpoint p95 < 300 ms for 24 h windows.

**6. DoD+.** Retention configurable. Default-partition alert defined (it becomes active in PR 37).

**7. Documentation.** [05](../architecture/05-data-and-api.md) "as of V3".

**8. Senior considerations.** Capacity planning in a PR description (measured numbers and an
extrapolation) is something many engineers skip. Do it.

**9. Demo.** Select a vessel to see its last 6 hours through the canal, including the waiting cluster at the lock.

---

## PR 32 — feat(api): stream live vessel updates over Server-Sent Events

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M7 | P1 | 2 | 16, 30 | `feat/32-sse-live-updates` |

**1. Objective.** It replaces polling with push updates that scale horizontally and recover from
disconnects. Principle: *broadcast fan-out with snapshot plus deltas; bounded per-client resources*.

**2. Scope.** `SseBroadcaster`: a per-pod consumer (group `kct-api-sse-${POD_NAME}`,
`auto.offset.reset=latest`) on `vessel.state.v1` that fans out to clients. `GET /api/v1/stream/vessels`
(`SseEmitter`, optional bbox) sends a `snapshot` from the DB on connect, then `vessel-updated` /
`vessel-removed`, plus a `heartbeat` every 15 s. Per-client bounded queues (slow clients are
disconnected and counted), max connections per pod, and the `X-Accel-Buffering: no` header. The web app switches
to `EventSource` with resync on reconnect, keeping polling as a fallback.

**3. Decisions.** SSE vs WebSocket ([ADR-0014](../adr/0014-frontend-maplibre-sse.md)). MVC `SseEmitter`
on virtual threads vs WebFlux (stay on MVC: one stack). **Avoid:** a shared consumer group across
pods (each pod would see only some updates); unbounded emitter queues; proxies buffering the stream.

**4. Tests.** Integration: an SSE client receives the snapshot and then updates produced to Kafka; the bbox
filter works; a slow client is dropped while others are unaffected; heartbeats arrive. Web: Vitest for the
reconnect and resync logic.

**5. Acceptance criteria.**
- [ ] End-to-end latency from a state record to the browser update is < 2 s p95 locally (measured).
- [ ] 200 concurrent SSE clients on one pod with stable memory (simple load script, numbers in the PR).

**6. DoD+.** Polling fallback documented.

**7. Documentation.** API docs for the event types.

**8. Senior considerations.** Every long-lived connection is a resource. Cap it, measure it, and
make it observable (`kct_sse_clients`).

**9. Demo.** Two browser windows update simultaneously. Kill the network in one; it resyncs.

---

## PR 33 — feat(assistant): add Spring AI assistant with read-only traffic tools

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M8 | P0 | 3 | 29 | `feat/33-assistant-tools` |

**1. Objective.** It lets users ask natural-language questions answered **only** from backend data via
typed tools. Principle: *constrain capabilities, not just prompts; one query service for every interface*.

**2. Scope.**
- **Start with a 1-hour spike:** with the chosen Spring AI and provider adapter versions, send one
  tool-calling request to the configured model (default `claude-opus-5-5`) and inspect the wire
  format. Confirm automatic tool choice, no disabled-thinking flag, and tool-result round-tripping. Document it in the PR.
- The `assistant` package in `apps/api`: `ChatClient` configuration (provider via properties;
  API key from an env/secret, never logged), `TrafficTools` with 7 tools ([06 §3](../architecture/06-ai-assistant.md)),
  a versioned system prompt file, `AssistantService`, endpoints `POST /assistant/conversations` and
  `…/{id}/messages`, response DTO `{answer, toolCalls[], dataAsOf, grounded, warnings}`.
- Feature flag `kct.assistant.enabled`. An architecture test: `assistant` depends only on `query`.
- A scripted fake `ChatModel` for deterministic tests.

**3. Decisions.** The tool granularity (7 narrow tools over 1 generic tool). Tool result shapes
include status and freshness. The model choice is a property (owner's decision). **Avoid:** passing
entity objects or DB rows to the model; tools that take free-form SQL or filters; giving the model the current
time through the system prompt (it breaks caching; tools return `dataAsOf`).

**4. Tests.** Unit: each tool (mapping, validation → `INVALID_ARGUMENT`, bounded output). Integration with the
fake `ChatModel` + Testcontainers seed: the scripted tool-call sequence → the correct tool invocations and
final DTO; tool exception → `ERROR` result; assistant disabled → 404 or 503 Problem. Contract snapshot of
the tool JSON schemas.

**5. Acceptance criteria.**
- [ ] With a real provider key locally, the 5 brief questions are answered correctly on the replay fixture (transcripts in the PR).
- [ ] With the assistant disabled, the rest of the API is unaffected (test).

**6. DoD+.** Provider setup documented (env vars, how to switch models). No key in any file.

**7. Documentation.** ADR-0013 → *Accepted*. [06](../architecture/06-ai-assistant.md) updated with verified Spring AI details.

**8. Senior considerations.** The design guarantee is "the model can only see what tools return".
Make it visible in code review: the architecture test, and tool signatures without SQL.

**9. Demo.** "Which ships are waiting at Brunsbüttel?" The answer lists vessels with the data time, and the UI shows the tool call that was used.

---

## PR 34 — feat(assistant): add conversation memory, groundedness guard, rate limits and cost controls

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M8 | P0 | 2.5 | 33 | `feat/34-assistant-guardrails` |

**1. Objective.** It makes the assistant safe to expose: no fabricated identifiers or times, bounded cost,
resilient to provider failures and abuse. Principle: *defence in depth; deterministic checks around
non-deterministic components*.

**2. Scope.** JDBC `ChatMemory` (window 20; cleanup after 24 h); `GroundednessGuard` (MMSIs, clock
times and known vessel names must appear in this turn's tool results; numeric answers without tool calls
are rejected) with one regeneration and then a safe fallback; a max of 6 tool calls per turn; Bucket4j limits
(per IP 10/min, 50/day); a demo-token filter; a daily token budget (`assistant_usage` table) → 503
when exhausted; a Resilience4j circuit breaker and timeouts; refusal handling; the logging policy
(no message bodies by default). Metrics per [06 §9](../architecture/06-ai-assistant.md). Chat UI in `web`
(a simple panel showing tool calls and the data time).

**3. Decisions.** Guard strictness versus false positives (start strict, measure
`guard_failures`). Where to keep budget counters (DB, so all replicas share them). **Avoid:** an
LLM-based judge as the only guard (non-deterministic, costly); logging prompts with user data;
rate limiting only in memory when there are several replicas.

**4. Tests.** Guard table tests (fabricated MMSI, wrong time, unknown name, tool-less digits, a legitimate
answer passes). Fake-model integration: the guard triggers regeneration and then the fallback; tool-call limit;
budget exhaustion → 503; circuit opens after failures; rate limit → 429 Problem with `Retry-After`.

**5. Acceptance criteria.**
- [ ] All guard and limit tests pass. A manual attempt to make the assistant invent an ETA for an unknown vessel fails (transcript).
- [ ] Cost per question measured from usage metadata on 20 real questions and reported in the PR.

**6. DoD+.** Provider spend limit configured (screenshot, with no account details).

**7. Documentation.** [06 §6–7, §9](../architecture/06-ai-assistant.md) updated with measured numbers.

**8. Senior considerations.** LLM features fail in production through cost and trust. This PR is
where you show you thought about both.

**9. Demo.** Ask about a vessel that doesn't exist; ask with the feed set to DOWN; ask an off-topic navigation question. All three are handled correctly.

---

## PR 35 — test(assistant): add grounding and no-fabrication evaluation suite

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M8 | P0 | 2 | 34 | `test/35-assistant-evaluation` |

**1. Objective.** It gives measurable evidence that the assistant does not fabricate maritime information,
repeatable for every prompt, model or tool change. Principle: *evaluate AI features like any other
critical behaviour: with fixtures, cases and pass criteria*.

**2. Scope.** `tests/assistant-eval`: a fixture-world SQL seed ([06 §8](../architecture/06-ai-assistant.md)),
`cases.yaml` (≈ 40 cases: question, expected tools, must-include, must-not-include patterns,
category `no-fabrication|freshness|ambiguity|injection|refusal|general`), a runner calling the real API
with a real provider, deterministic assertions, a JSON report + Markdown summary (pass rate per category, cost,
latency). A GitHub workflow: nightly and `workflow_dispatch`, budget-capped, secret from GitHub
Environments. Release gate: 100 % on `no-fabrication`, ≥ 90 % overall.

**3. Decisions.** Deterministic assertions only (no LLM judge) in v1; add a judge later only for
style categories. The number of runs per case (1 nightly, 3 before a release to estimate variance).
**Avoid:** running on every PR (cost, flakiness); cases that test phrasing instead of facts.

**4. Tests.** The runner's own assertions are unit-tested with canned answers.

**5. Acceptance criteria.**
- [ ] The first full run's report is committed to `docs/reports/assistant-eval-<date>.md`, and any failures are analysed.
- [ ] A deliberately weakened system prompt (no grounding rules) produces measurably worse results (shown once in the PR).

**6. DoD+.** Evaluation results linked from the README.

**7. Documentation.** `tests/assistant-eval/README.md` (how to add a case).

**8. Senior considerations.** "It seemed to work when I tried it" is not evidence. The ablation
(weakened prompt) shows the suite actually detects regressions.

**9. Demo.** **Checkpoint C:** the evaluation report with category pass rates and cost per run.

---

## PR 36 — feat(observability): add domain metrics, structured logging, lineage headers and tracing

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M9 | P0 | 2.5 | 29 | `feat/36-observability-signals` |

**1. Objective.** It makes every component's health and the pipeline's behaviour observable with consistent
signals. Principle: *you can't operate what you can't see; instrument for questions you will ask
during incidents*.

**2. Scope.** Complete the metrics catalogue ([07 B.2](../architecture/07-quality-observability-security.md))
across apps; JSON structured logging (ECS) with `traceId`, `mmsi` and `conversationId` in the MDC; lineage headers
on all processor outputs and the `kct_pipeline_latency_seconds` histogram (with SLO-aligned buckets);
OpenTelemetry tracing (Micrometer Tracing → OTLP) for HTTP, JDBC, Kafka listeners and Spring AI;
sampling configuration; Compose profile `obs` (Prometheus, Grafana, Jaeger or Tempo); `pg_stat_statements` access.

**3. Decisions.** Metric label cardinality (never MMSI as a label). Trace sampling (100 % locally,
10 % in cloud). Log levels and the volume budget. **Avoid:** high-cardinality labels; logging whole
payloads; liveness probes that depend on the DB.

**4. Tests.** Metrics are registered with the expected names and labels (actuator scrape test); the log
output is valid JSON with the required fields (log capture test); an HTTP → JDBC span chain exists (in-memory
span exporter test); latency histogram buckets are present.

**5. Acceptance criteria.**
- [ ] With `--profile obs`, all catalogue metrics are visible in Prometheus during a replay.
- [ ] One assistant request shows a full trace (HTTP → ChatClient → tool → JDBC) in Jaeger or Tempo (screenshot).

**6. DoD+.** A cardinality review in the PR (list of label sets).

**7. Documentation.** `docs/operations/observability.md` (signals, where to look).

**8. Senior considerations.** Lineage headers are a pragmatic substitute for tracing through
Kafka Streams. Explain why you didn't force full distributed tracing there.

**9. Demo.** Follow one vessel update: raw offset → state → DB row → SSE event, using the lineage headers and the latency histogram.

---

## PR 37 — feat(observability): add Grafana dashboards, Prometheus alerts and SLOs as code

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M9 | P1 | 2 | 36 | `feat/37-dashboards-alerts-slos` |

**1. Objective.** It turns signals into operational tools: dashboards for diagnosis and alerts with runbooks for action,
all versioned. Principle: *operations as code; alert on symptoms users feel*.

**2. Scope.** `deploy/observability/`: Grafana provisioning + 5 dashboards
([07 B.3](../architecture/07-quality-observability-security.md)); Prometheus rule files (the alerts
from B.4 + SLO recording rules + multi-window burn-rate alerts for the freshness SLO); **`promtool test rules`
unit tests** in CI; Alertmanager config (local: a webhook receiver that logs, optional email); runbook stubs
linked from every alert.

**3. Decisions.** Alert thresholds from the measured baselines (PR 36 data), not guesses. Severity
levels (critical = wakes you; warning = next working day). **Avoid:** cause-based alert floods
(CPU 80 %); alerts without runbooks; dashboards with 40 panels.

**4. Tests.** `promtool` unit tests per alert (firing and not firing). Grafana dashboards are linted (JSON schema / grafana-dashboard linter if available).

**5. Acceptance criteria.**
- [ ] Every alert has a test and a runbook link. CI validates the rules.
- [ ] Stopping the replay fires `AisFeedSilent` within its `for` window locally (screenshot).

**6. DoD+.** —

**7. Documentation.** `docs/operations/slos.md` (SLIs, objectives, error budget policy).

**8. Senior considerations.** An SLO you never look at is decoration. Write the error-budget policy
(what you'd stop doing when the budget is burned), even for a portfolio project.

**9. Demo.** The pipeline dashboard during a replay, then the alert firing when the feed is stopped.

---

## PR 38 — test(reliability): inject WebSocket, Kafka and PostgreSQL failures with Toxiproxy

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M9 | P1 | 3 | 19, 36 | `test/38-fault-injection` |

**1. Objective.** It proves the recovery claims in [03 §13](../architecture/03-streaming-design.md)
automatically. Principle: *untested recovery paths don't work; verify invariants, not timings*.

**2. Scope.** `tests/reliability` (Testcontainers + Toxiproxy + the stub WS server). Scenarios: WS reset
and latency (reconnect, gap recorded); WS silence (watchdog); Kafka broker restart during a replay (EOS:
no duplicate event IDs, final state equals the reference run); Postgres outage for 60 s (the projector pauses and
catches up, no DLT, row counts equal the reference); processor `SIGKILL` mid-run (restore, no
duplicates); a poison record (DLQ += 1, everything else unaffected). Each scenario asserts **invariants** against a
reference run of the same fixture. Runs nightly; a manual trigger is available.

**3. Decisions.** Reference-run comparison as the oracle. Timeouts generous but bounded.
**Avoid:** sleep-based tests; asserting exact recovery times (assert upper bounds instead).

**4. Tests.** This PR is tests. Each scenario fails if its recovery code is disabled (demonstrated once by
toggling a config).

**5. Acceptance criteria.**
- [ ] All scenarios pass 5 times in a row (flakiness check), with total runtime < 20 min.

**6. DoD+.** Results summary in `docs/reports/reliability-<date>.md`.

**7. Documentation.** [03 §13](../architecture/03-streaming-design.md) failure table links each row to its test.

**8. Senior considerations.** Most portfolio projects *claim* exactly-once. This one tests what it
claims and documents what it doesn't claim.

**9. Demo.** Run the broker-restart scenario live. Show the "no duplicate event IDs" assertion and the lag graph recovering.

---

## PR 39 — feat(eta): add historical ETA v2 with backtesting report

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M9 | P1 | 3 | 28, 31 (needs ≥ 2–3 weeks of transit data, e.g. the December recording replayed) | `feat/39-eta-v2-backtest` |

**1. Objective.** It improves ETAs with historical evidence and **measures** both ETA versions honestly.
Principle: *measure before you optimise; publish error, not only estimates*.

**2. Scope.** Materialised view `canal_segment_stats` (10 km segments × direction × size class: n, p25,
median, p75), refreshed hourly (`REFRESH … CONCURRENTLY`); query-time `EtaV2Calculator` in
`TrafficQueryService` (fallback to v1 if n < 20); the API exposes `eta.v1` and `eta.v2` plus `eta.best`.
**Backtest harness** (offline, TTD-based, fast): replay the archive, sample predictions every 10 min
per in-canal vessel, join with the actual forebay arrival, and produce a CSV + `docs/reports/eta-backtest.md`
(MAE and P90 by distance bucket, band coverage, v1 vs v2, failure analysis).

**3. Decisions.** Segment length and size-class boundaries (justify with data). Train/test split by
time (statistics from weeks 1–2, evaluation on week 3) to avoid leakage. **Avoid:** evaluating on
the same transits used to compute the statistics; reporting only averages.

**4. Tests.** Unit: v2 calculation on synthetic stats; fallback rules. Integration: view refresh and query.
The backtest harness itself is tested on a synthetic dataset with known answers.

**5. Acceptance criteria.**
- [ ] The backtest report is committed with v1 vs v2 numbers. v2 becomes `best` **only if** it beats v1 on MAE in the held-out week; otherwise the report says so and v1 stays.

**6. DoD+.** ADR-0012 amended with the measured results.

**7. Documentation.** The report, linked from the README "Results" section.

**8. Senior considerations.** Accepting that v2 might not win, and publishing that, is the
senior behaviour. The value is in the measurement discipline.

**9. Demo.** The backtest chart: error versus remaining distance for v1 and v2, and band coverage.

---

## PR 40 — docs(runbooks): run incident game day and publish runbooks

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M9 | P1 | 2 | 37, 38 | `docs/40-game-day-runbooks` |

**1. Objective.** It practises diagnosis and recovery under realistic conditions and leaves behind
runbooks that work. Principle: *operational readiness is rehearsed, not assumed*.

**2. Scope.** Run the 5 incidents in [07 B.6](../architecture/07-quality-observability-security.md)
locally (`--profile app,obs,chaos`). For each: timeline, signals observed (screenshots), diagnosis steps,
mitigation, recovery verification. Write `docs/runbooks/`: `ais-feed-silent`, `pipeline-latency-high`,
`db-unavailable`, `dlq-spike`, `deployment-rollback`, `rebuild-derived-state`, `rotate-secrets`,
`restore-database`. Add a blameless **post-incident review** template and one completed example.

**3. Decisions.** Runbook format: Symptoms → Impact → Diagnosis (commands, dashboards) → Mitigation →
Recovery → Verification → Follow-ups. **Avoid:** runbooks that say "investigate"; untested commands.

**4. Tests.** Each runbook's commands are executed during the game day (evidence in the PR).
`rebuild-derived-state` is executed end to end on the compose stack.

**5. Acceptance criteria.**
- [ ] 8 runbooks exist, each used at least once. One post-incident review is written.
- [ ] Rebuilding derived state from raw reproduces identical read models (counts and checksums).

**6. DoD+.** Every alert links to an existing runbook.

**7. Documentation.** Runbooks plus `docs/reports/game-day-<date>.md`.

**8. Senior considerations.** The game-day report is one of the strongest artefacts for interviews:
"tell me about an incident you handled" has a concrete, documented answer.

**9. Demo.** **Checkpoint D:** walk through one incident from alert to recovery using the runbook.

---

## C1 — fix(processor): isolate MMSI collisions that cause position teleports *(conditional)*

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M9 | P1, **only if evidence appears** (`kct_positions_dropped_total{reason="jump"}` storms for specific MMSIs in recorded data) | 1.5 | 12 | `fix/c1-mmsi-collisions` |

**1. Objective.** It fixes a realistic data-quality bug: two transmitters sharing an MMSI make the jump
filter reject alternating reports, and the vessel appears to freeze or teleport. Principle: *bug fixes start
with a failing test built from real evidence*.

**2. Scope.** First commit: a failing golden scenario built from the real (pseudonymised) sequence. Fix:
the guard keeps up to 2 candidate tracks per MMSI (assigned by proximity); a collision flag on the state;
`kct_mmsi_collisions_total`; colliding MMSIs are excluded from statistics. Golden diffs are explained.

**3. Decisions.** Separate the tracks or quarantine the MMSI (separating is better for the map;
quarantining is simpler). **Avoid:** special-casing a single MMSI in code.

**4. Tests.** The failing test now passes. No unrelated golden changes.

**5. Acceptance criteria.**
- [ ] The issue links the evidence (a metric screenshot). The test reproduces the bug before the fix.

**6. DoD+.** A post-incident note in the issue.

**7. Documentation.** [04 §1](../architecture/04-maritime-domain.md) data-quality table updated.

**8. Senior considerations.** Keep bug-fix PRs minimal and evidence-driven. Do not bundle refactors.

**9. Demo.** Before and after on the map for the affected vessel.
