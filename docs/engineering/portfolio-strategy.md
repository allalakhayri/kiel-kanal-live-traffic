# Portfolio and CV Presentation Strategy

## 1. Positioning

**Do say:** "A solo project, built with production engineering practices: explicit delivery
guarantees, deterministic replay tests, fault injection, SLOs, IaC and CD, and a grounded AI
assistant with an evaluation suite."

**Don't say:** "production system", "exactly-once end to end", "real-time lock schedules",
"scalable to millions". None of these is true, and each will be probed.

German engineering cultures tend to reward thoroughness, honest limitations, documentation, tests and
data-protection awareness (DSGVO). This project is built to show exactly those.

## 2. What hiring managers will look at (in this order)

1. **README (2 minutes):** pitch, architecture diagram, demo GIF, "Results" with numbers, limitations.
2. **One or two ADRs:** do you reason about trade-offs?
3. **One PR:** size, description, tests, evidence. Pin 2–3 exemplary PRs in the README
   (suggested: PR 15 idempotent projector, PR 26 lock wait sessions, PR 38 fault injection).
4. **Tests:** golden files and the reliability suite.
5. **Infra:** Terraform OIDC trust policy, Helm security context.

## 3. CV entries (use real numbers from your reports, not these placeholders)

**English**

> **Kiel Canal Live Traffic**: real-time maritime traffic platform (Kotlin, Spring Boot, Kafka Streams, PostgreSQL/PostGIS, Spring AI, Kubernetes, Terraform, AWS)
> - Designed an event-driven pipeline (3 deployables, Kafka Streams with EOS v2, idempotent Postgres projections) processing live AIS data with **p95 end-to-end latency of N s**. Verified recovery from broker, database and WebSocket failures with Toxiproxy-based fault-injection tests.
> - Built per-vessel stateful processing (geofencing in UTM 32N, lock-waiting detection, transit tracking) with deterministic golden-file replay tests. Wait detection matched hand-labelled samples in **N/20** cases.
> - Implemented a transparent ETA model and **backtested** it (MAE **N min** at 50–100 km). Published the error bands instead of point estimates.
> - Added a Spring AI assistant restricted to read-only backend tools, with a deterministic groundedness guard and an evaluation suite (**100 % no-fabrication pass rate**, ~$N per question).
> - Delivered on AWS for **≈ $N/month** (Terraform, k3s, Strimzi, RDS, GitHub OIDC, SSM-based deploys with automatic rollback).
> - Re-architected ingestion behind a provider-agnostic port after discovering the original data provider's shutdown during planning.

**Deutsch (Kurzfassung für Lebenslauf / Anschreiben)**

> **Kiel Canal Live Traffic**: Echtzeit-Plattform für Schiffsverkehr im Nord-Ostsee-Kanal (Kotlin, Spring Boot, Kafka Streams, PostgreSQL/PostGIS, Spring AI, Kubernetes, Terraform, AWS). Ereignisgetriebene Architektur mit Exactly-once-Verarbeitung innerhalb von Kafka und idempotenten Projektionen. Deterministische Replay-Tests, Fehlerinjektion, SLOs und Runbooks. Ein KI-Assistent mit werkzeugbasierter Faktenbindung und Evaluationssuite. Kostenbewusstes AWS-Deployment per Terraform und GitHub-OIDC. DSGVO-bewusster Umgang mit AIS-Daten.

## 4. Interview stories (STAR) the project gives you

| Story | Situation → Action → Result |
|-------|-----------------------------|
| **Pivot on evidence** | The planned data source was shutting down in 3 weeks → recorded two sources in parallel, abstracted ingestion behind a port, made replay first-class → the system survived the provider change; the public demo is licence-clean. |
| **"Our feed died, not the ships"** | Wall-clock timeouts would have marked every vessel lost during our own outages → stream-time punctuation plus feed-gap detection → no false alarms, and deterministic replay. |
| **Effectively-once** | Duplicate rows after consumer restarts are a classic bug → deterministic IDs, a monotonic upsert guard, offsets committed after the DB commit → proven by a broker-restart test with zero duplicates. |
| **Honest ETA** | A naive ETA would mislead → v1 with bands, v2 historical, a backtest with a time-split → published error, kept v1 where v2 didn't win (if that's what the data says). |
| **Safe AI** | The LLM must not invent ships → read-only tools, a groundedness guard, an evaluation suite with an ablation → measurable no-fabrication rate. |
| **Incident** | Game-day database outage → alert → runbook → verified catch-up without duplicates → post-incident review. |

## 5. Publishing plan

| When | What |
|------|------|
| Checkpoint A | LinkedIn post: "Walking skeleton: replayed AIS traffic through Kafka to a live map" + GIF |
| Checkpoint B | Article: "Detecting ships waiting at the Kiel Canal locks: why SOG isn't enough" |
| Checkpoint C | Article: "Making an LLM assistant that refuses to invent ships" |
| Checkpoint D | Article: "Game day on a one-person project" |
| Checkpoint F | README final, 5-min demo video, pinned repo, CV updated |

Publish under your own name. Mention the Kiel Canal in German as well (Nord-Ostsee-Kanal), since it is
relevant for employers in Schleswig-Holstein and Hamburg (maritime and logistics companies).

## 6. Being honest about AI assistance

Use AI as a pair programmer and reviewer, and say so if asked. The defence is understanding:
every design choice is in an ADR you can explain, every test is one you can modify live, and every
number comes from a report you can reproduce. That is why the plan budgets time for understanding,
not just for typing.
