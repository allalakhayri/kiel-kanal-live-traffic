# Kiel Canal Live Traffic — Engineering Documentation

> Status: **DRAFT for review** (planning phase, before any implementation).
> Owner: project author. Reviewer role: Staff Engineer / architecture mentor.

This folder is the planning baseline for the project. The plan is designed so that every
decision can be traced to a requirement, a risk or an ADR.

## Reading order

| # | Document | What it answers |
|---|----------|-----------------|
| 0 | [planning/00-executive-summary.md](planning/00-executive-summary.md) | What we build, the main changes to the original brief, key decisions, **urgent actions** |
| 1 | [planning/01-requirements-and-risks.md](planning/01-requirements-and-risks.md) | Functional/non-functional requirements, boundaries, dependencies, risks, failure scenarios, trade-offs |
| 2 | [architecture/02-system-architecture.md](architecture/02-system-architecture.md) | Architecture, diagrams, component responsibilities |
| 3 | [architecture/03-streaming-design.md](architecture/03-streaming-design.md) | Kafka topics, keys, schemas, event time, guarantees, failure recovery, replay |
| 4 | [architecture/04-maritime-domain.md](architecture/04-maritime-domain.md) | AIS domain, data quality, geofencing, vessel state model, lock waits, ETA |
| 5 | [architecture/05-data-and-api.md](architecture/05-data-and-api.md) | Database schema, geospatial model, persisted vs computed, REST API |
| 6 | [architecture/06-ai-assistant.md](architecture/06-ai-assistant.md) | Spring AI tool-calling design, grounding, evaluation |
| 7 | [architecture/07-quality-observability-security.md](architecture/07-quality-observability-security.md) | Testing strategy, observability, security |
| 8 | [architecture/08-deployment-and-cost.md](architecture/08-deployment-and-cost.md) | Docker → Kubernetes → AWS roadmap, options comparison, monthly cost |
| 9 | [roadmap/README.md](roadmap/README.md) | Milestones, PR dependency graph, effort, timeline, checkpoints |
| 10 | `roadmap/m*.md` | Full specification of every PR |
| 11 | [engineering/workflow.md](engineering/workflow.md) | Branching, commits, PR template, review checklist, merge strategy |
| 12 | [engineering/definition-of-done.md](engineering/definition-of-done.md) | Definition of Done + production-readiness checklist |
| 13 | [engineering/learning-objectives.md](engineering/learning-objectives.md) | What to understand deeply per milestone, and how the project proves it |
| 14 | [engineering/portfolio-strategy.md](engineering/portfolio-strategy.md) | How to present the project to German hiring managers |
| — | [adr/](adr/) | Architecture Decision Records |
| — | [spikes/](spikes/0001-ais-coverage.md) | Time-boxed discovery spikes (starting with PR 02 AIS coverage) |

## Epistemic labels used throughout

Every non-trivial statement is tagged so a reviewer can tell facts from choices:

- **[Verified]** — checked against an external source on 2026-12-10 (source linked).
- **[Assumption]** — believed true, not yet verified; each has a verification step in the roadmap.
- **[Decision]** — a choice we made; the rationale lives in an ADR.
- **[To verify]** — explicitly open; blocking for a specific PR.

## External sources checked on 2026-12-10

- aisstream.io documentation — https://aisstream.io/documentation
- Open Waters AIS — https://openwaters.io/ais/ , https://openwaters.io/api/ais/ , https://openwaters.io/ais/alternatives/aisstream/
- AISHub — https://www.aishub.net/
- Kystverket open AIS — https://www.kystverket.no/en/sea-transport-and-ports/ais/access-to-ais-data/
- BSH Kiel AIS datasets (GDI-DE Geodatenkatalog) — e.g. https://gdk.gdi-de.org/geonetwork/srv/api/records/601c4f55-d64a-4d5d-b01a-25b1ee961e2a (catalogue was unreliable to fetch; details partly from search snippets)
- AIS-catcher — https://github.com/jvde-github/AIS-catcher , https://jvde-github.github.io/AIS-catcher-docs/
- Spring AI / Spring Boot project pages — https://spring.io/projects/spring-ai , https://spring.io/projects/spring-boot
