# Delivery Roadmap — 47 Pull Requests in 13 Milestones

## 1. Sequencing principles

1. **Risk first.** The data-source spike (PR 02) runs before anything else, because the original
   source disappears on 31-Dec-2026.
2. **Vertical slice before depth.** A walking skeleton (live or replayed ships on a map, through
   Kafka and Postgres) exists at **Checkpoint A**, before any canal intelligence is built. The
   canal logic then deepens a system that already works end to end.
3. **Pure domain logic before wiring.** Each rule set lands first as pure Kotlin with exhaustive
   tests, then gets wired into Kafka Streams.
4. **Schema evolution is shown, not avoided.** The database starts small (PR 14) and grows through
   migrations (PR 28, PR 31).
5. **Infrastructure last, but never untested.** Every infrastructure PR has automated validation.
6. **Every PR leaves `develop` releasable:** green CI, a working `docker compose up`, updated docs.
   PRs merge into `develop`; `main` receives release PRs, typically one per checkpoint (A–F), each tagged
   `v0.x.0`.

## 2. Milestones

| # | Milestone | PRs | Goal | Ends with |
|---|-----------|-----|------|-----------|
| M0 | Foundations & discovery | 01–03 | Architecture baseline, data-source evidence, build + CI | Decision on the live source |
| M1 | Local platform & contracts | 04–05 | Kafka + PostGIS locally; event contracts | `docker compose up` works |
| M2 | AIS ingestion | 06–09 | Live and replay sources → `ais.raw.v1` | Raw AIS flowing into Kafka |
| M3 | Stream processing foundation | 10–13 | Clean, ordered, deduplicated, enriched positions | `ais.position.v1` trustworthy |
| M4 | Walking skeleton | 14–19 | Postgres projection → API → map; images; E2E | **Checkpoint A** |
| M5 | Canal model & vessel tracking | 20–24 | Geofences, state model, transits, expiry, golden tests | Transit events correct on fixtures |
| M6 | Lock waits, ETA & canal views | 25–30 | Waiting detection, sessions, ETA v1, canal API and UI | **Checkpoint B (core product)** |
| M7 | History & real time | 31–32 | Track history, SSE | Live updates without polling |
| M8 | AI assistant | 33–35 | Grounded tool-calling assistant + evaluation | **Checkpoint C** |
| M9 | Observability, reliability & accuracy | 36–40 (+C1) | Metrics, dashboards, alerts, fault injection, ETA v2 backtest, game day | **Checkpoint D (production-ready locally)** |
| M10 | Kubernetes | 41–42 | Helm chart validated on kind; Strimzi | Chart installs in CI |
| M11 | AWS & continuous delivery | 43–45 | Terraform, k3s/RDS, OIDC release pipeline | **Checkpoint E (running in AWS)** |
| M12 | Hardening & presentation | 46–47 (+48 optional) | Security review, final docs, demo script | **Checkpoint F (portfolio-ready)** |

## 3. PR index

| PR | Title | M | Prio | Effort (ideal days) | Depends on |
|----|-------|---|------|---------------------|------------|
| 01 | docs(architecture): add architecture baseline, ADRs and delivery roadmap | M0 | P0 | 1 | — |
| 02 | spike(ais): record and analyse AIS coverage for the Kiel Canal before the aisstream shutdown | M0 | P0 | 2.5 | — (urgent) |
| 03 | build: scaffold Gradle Kotlin multi-module build with CI quality gates and repository workflow | M0 | P0 | 2 | 01 |
| 04 | chore(dev): add Docker Compose stack with Kafka (KRaft), PostGIS and declarative topic provisioning | M1 | P0 | 1.5 | 03 |
| 05 | feat(events): define versioned event contracts with JSON Schema and compatibility checks | M1 | P0 | 1.5 | 03 |
| 06 | feat(ingestion): add AIS source port and aisstream-protocol WebSocket adapter with reconnect and idle watchdog | M2 | P0 | 3 | 03, 05 |
| 07 | feat(ingestion): publish raw AIS envelopes to Kafka with idempotent producer and bounded buffering | M2 | P0 | 2 | 04, 06 |
| 08 | feat(ingestion): add JSONL recording sink and deterministic replay source | M2 | P0 | 2 | 07 |
| 09 | feat(ingestion): add NMEA AIVDM source for BSH archives and local receivers | M2 | P1 | 3 | 07, 02 |
| 10 | feat(domain): model AIS messages with validation and data-quality rules | M3 | P0 | 2 | 03 |
| 11 | feat(processor): decode raw AIS into position and static streams with DLQ routing | M3 | P0 | 2.5 | 05, 07, 10 |
| 12 | feat(processor): deduplicate and order-guard positions per MMSI | M3 | P0 | 2 | 11 |
| 13 | feat(processor): merge static vessel data into a table and enrich positions | M3 | P1 | 1.5 | 12 |
| 14 | feat(db): add Flyway baseline with PostGIS and current-vessel schema | M4 | P0 | 1.5 | 04 |
| 15 | feat(api): project vessel positions and static data into PostgreSQL idempotently | M4 | P0 | 2 | 13, 14 |
| 16 | feat(api): expose live vessel API with OpenAPI and Problem Details | M4 | P0 | 2.5 | 15 |
| 17 | feat(web): add live vessel map with MapLibre (polling) | M4 | P0 | 2.5 | 16 |
| 18 | build(docker): add hardened multi-arch images with SBOM and vulnerability scanning | M4 | P0 | 1.5 | 08, 16, 17 |
| 19 | test(e2e): add end-to-end replay test across the Compose stack | M4 | P0 | 2 | 18 |
| 20 | feat(geo): add versioned Kiel Canal geofence dataset with canal-km linear referencing | M5 | P0 | 3 | 03, 02 |
| 21 | feat(domain): implement orthogonal vessel state model and transition rules | M5 | P0 | 3 | 10, 20 |
| 22 | feat(processor): track per-vessel canal state and emit transit events | M5 | P0 | 3 | 13, 21 |
| 23 | feat(processor): expire silent vessels with stream-time punctuation and feed-gap detection | M5 | P0 | 1.5 | 22 |
| 24 | test(processor): add scenario DSL and golden-file replay tests | M5 | P0 | 2.5 | 08, 23 |
| 25 | feat(domain): classify vessel motion and detect waiting at locks | M6 | P0 | 2.5 | 21 |
| 26 | feat(processor): record lock waiting sessions with quality flags | M6 | P0 | 2 | 24, 25 |
| 27 | feat(processor): compute distance-based ETA v1 to locks and canal exits | M6 | P0 | 2 | 22 |
| 28 | feat(db): persist canal state, transits and lock waits (migration V2) | M6 | P0 | 2.5 | 15, 26, 27 |
| 29 | feat(api): expose canal summary, lock queue, arrivals and wait-statistics endpoints | M6 | P0 | 2.5 | 28 |
| 30 | feat(web): add canal zones, lock queue and vessel detail panels | M6 | P1 | 2 | 17, 29 |
| 31 | feat(api): persist downsampled position history with partition retention and track endpoint | M7 | P1 | 2.5 | 15, 28 |
| 32 | feat(api): stream live vessel updates over Server-Sent Events | M7 | P1 | 2 | 16, 30 |
| 33 | feat(assistant): add Spring AI assistant with read-only traffic tools | M8 | P0 | 3 | 29 |
| 34 | feat(assistant): add conversation memory, groundedness guard, rate limits and cost controls | M8 | P0 | 2.5 | 33 |
| 35 | test(assistant): add grounding and no-fabrication evaluation suite | M8 | P0 | 2 | 34 |
| 36 | feat(observability): add domain metrics, structured logging, lineage headers and tracing | M9 | P0 | 2.5 | 29 |
| 37 | feat(observability): add Grafana dashboards, Prometheus alerts and SLOs as code | M9 | P1 | 2 | 36 |
| 38 | test(reliability): inject WebSocket, Kafka and PostgreSQL failures with Toxiproxy | M9 | P1 | 3 | 19, 36 |
| 39 | feat(eta): add historical ETA v2 with backtesting report | M9 | P1 | 3 | 28, 31 |
| 40 | docs(runbooks): run incident game day and publish runbooks | M9 | P1 | 2 | 37, 38 |
| C1 | fix(processor): isolate MMSI collisions that cause position teleports (conditional) | M9 | P1 | 1.5 | 12 (+ evidence) |
| 41 | feat(helm): add Helm chart with probes, resources, ingress/TLS and NetworkPolicies, validated on kind | M10 | P0 | 3.5 | 18 |
| 42 | feat(k8s): run Kafka with Strimzi in KRaft mode and manage topics as KafkaTopic resources | M10 | P1 | 2 | 41 |
| 43 | feat(infra): bootstrap Terraform state, budgets, ECR and GitHub OIDC roles | M11 | P0 | 2 | 18 |
| 44 | feat(infra): provision VPC, k3s node with SSM access, RDS PostGIS and scheduled shutdown | M11 | P0 | 3.5 | 43 |
| 45 | ci(deploy): add release pipeline with digest-pinned Helm deploys via SSM, smoke tests and rollback | M11 | P0 | 2.5 | 41, 42, 44 |
| 46 | chore(security): harden runtime with External Secrets, pod security and a threat-model review | M12 | P1 | 2 | 45 |
| 47 | docs: publish final architecture, demo script, results and portfolio README | M12 | P0 | 1.5 | all P0 |
| 48 | feat(infra): add ephemeral EKS environment to prove chart portability (optional) | M12 | P2 | 2 | 41, 43 |

**Why 47 and not 35?** Several pairs could be merged (e.g. 25 + 26, 31 + 32). They are kept
separate because each one changes a correctness-critical behaviour that deserves its own review
and its own golden-file diff. Review size beats PR count.

## 4. Dependency graph

```mermaid
flowchart LR
  P01[01 docs] --> P03[03 build]
  P02[02 spike] -.-> P09[09 NMEA] & P20[20 geo]
  P03 --> P04[04 compose] & P05[05 events] & P10[10 domain] & P20
  P05 --> P06[06 WS source] --> P07[07 publisher] --> P08[08 replay]
  P04 --> P07
  P07 --> P09
  P10 --> P11[11 decode/DLQ] --> P12[12 dedup] --> P13[13 static]
  P07 --> P11
  P04 --> P14[14 db baseline]
  P13 & P14 --> P15[15 projector] --> P16[16 live API] --> P17[17 map]
  P08 & P16 & P17 --> P18[18 images] --> P19[19 E2E]
  P10 & P20 --> P21[21 state model] --> P22[22 tracker] --> P23[23 expiry] --> P24[24 golden]
  P13 --> P22
  P21 --> P25[25 waiting] --> P26[26 wait sessions]
  P24 --> P26
  P22 --> P27[27 ETA v1]
  P26 & P27 --> P28[28 canal persistence] --> P29[29 canal API] --> P30[30 canal UI]
  P28 --> P31[31 history]
  P30 --> P32[32 SSE]
  P29 --> P33[33 assistant] --> P34[34 guardrails] --> P35[35 eval]
  P29 --> P36[36 metrics] --> P37[37 dashboards]
  P19 & P36 --> P38[38 fault injection]
  P31 --> P39[39 ETA v2]
  P37 & P38 --> P40[40 game day]
  P18 --> P41[41 helm] --> P42[42 strimzi]
  P18 --> P43[43 TF bootstrap] --> P44[44 VPC/k3s/RDS]
  P41 & P42 & P44 --> P45[45 release CD] --> P46[46 security] --> P47[47 final docs]
  P41 & P43 -.-> P48[48 EKS optional]
```

**Parallelisable work** (if you want variety or get blocked): PR 20 (geofences) can start right
after PR 03. PR 10 can run alongside M2. The M10/M11 infrastructure track can start after PR 18
if the domain work stalls.

## 5. Effort and timeline

| Milestone | Ideal days | Cumulative | Checkpoint |
|-----------|-----------:|-----------:|------------|
| M0 | 5.5 | 5.5 | |
| M1 | 3 | 8.5 | |
| M2 | 10 | 18.5 | |
| M3 | 8 | 26.5 | |
| M4 | 12 | 38.5 | **A — walking skeleton** |
| M5 | 13 | 51.5 | |
| M6 | 13.5 | 65 | **B — core product** |
| M7 | 4.5 | 69.5 | |
| M8 | 7.5 | 77 | **C — assistant** |
| M9 | 12.5 (+1.5 C1) | 91 | **D — production-ready locally** |
| M10 | 5.5 | 96.5 | |
| M11 | 8 | 104.5 | **E — running in AWS** |
| M12 | 3.5 (+2 optional) | 108 | **F — portfolio-ready** |

"Ideal day" means 6–7 focused hours including tests, docs and PR write-up, for someone learning
parts of the stack. Add **15–20 % buffer** for rework and life.

| Pace | Checkpoint A | B | C | D | F |
|------|-------------|---|---|---|---|
| Full-time (≈ 5 ideal days/week), start 2026-12-14 | early Feb 2027 | mid-Mar 2027 | early Apr 2027 | mid-Apr 2027 | **mid/late May 2027** |
| Part-time (≈ 3 ideal days/week, 20–25 h) | mid-Mar 2027 | mid-May 2027 | mid-Jun 2027 | mid-Jul 2027 | **mid/late Aug 2027** |

With AI pair programming, implementation is faster than these numbers. **Understanding,
reviewing and debugging are not.** The plan assumes you can explain every line in an interview.

## 6. Cut lines (if time runs short)

- **Minimum credible portfolio:** Checkpoint B + PR 33–35 (assistant) + PR 36 (metrics) +
  PR 41 (Helm on kind). This is roughly 85 ideal days. Cloud deployment is then shown as Terraform
  that passes `plan` plus the kind install, not a running environment.
- **P2/P1 items to drop first:** 48, C1, 42 (use a plain Kafka StatefulSet instead), 39 (keep v1 + a backtest
  of v1 only), 31.
- **Never drop:** PR 02 (evidence), 24 (golden tests), 26 (wait correctness), 35 (assistant
  evaluation), 38 (fault injection). These carry the senior-level signal.

## 7. GitHub organisation

- One **GitHub Milestone** per M0–M12. One **Issue** per PR (the issue holds the spec below; the PR
  links `Closes #n`).
- A **GitHub Project** (board) with columns *Backlog → Ready → In progress → In review → Done*
  and fields *Milestone, Priority, Effort*.
- Larger technical questions become issues labelled `decision` that end in an ADR.
- Labels: `type:feat|fix|test|docs|build|ci|chore|spike`, `area:ingestion|processor|api|web|infra|docs`, `prio:P0|P1|P2`.

## 8. Detailed PR specifications

- [M0–M2: foundations, local platform, ingestion](m00-m02-foundations-ingestion.md)
- [M3–M4: stream processing foundation, walking skeleton](m03-m04-processing-skeleton.md)
- [M5–M6: canal model, lock waits, ETA](m05-m06-canal-intelligence.md)
- [M7–M9: history, real time, assistant, observability, reliability](m07-m09-history-ai-reliability.md)
- [M10–M12: Kubernetes, AWS, hardening](m10-m12-platform-cloud-hardening.md)

Each PR also satisfies the standard [Definition of Done](../engineering/definition-of-done.md).
PR specs list only the **additional** DoD items.
