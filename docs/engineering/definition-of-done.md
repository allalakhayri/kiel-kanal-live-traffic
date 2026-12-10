# Definition of Done and Production-Readiness Checklist

## 1. Standard Definition of Done (every PR)

A PR is done when **all** of the following hold. PR specs list only the additional items (DoD+).

**Code**
- [ ] Implements the PR spec's scope; nothing unrelated is included.
- [ ] Builds without warnings treated as errors; ktlint and detekt are clean (or each suppression is justified inline).
- [ ] No TODOs without a linked issue.

**Tests**
- [ ] New behaviour is covered at the right level of the pyramid (unit first).
- [ ] Failure paths and edge cases from the spec are tested.
- [ ] Tests are deterministic (no sleeps, no wall-clock dependencies, seeded randomness).
- [ ] CI is green, including golden tests, with every golden diff explained in the PR.

**Contracts and data**
- [ ] Event schema changes pass the compatibility check; API changes update the OpenAPI snapshot.
- [ ] DB migrations are forward-only, tested on Testcontainers, and expand/contract-safe.

**Security and privacy**
- [ ] No secrets in code, config, logs or fixtures; gitleaks passes.
- [ ] Inputs validated; least privilege preserved; no new personal data without a retention rule.

**Operability**
- [ ] New failure modes have a metric and/or log line with a reason; health semantics unchanged or updated.
- [ ] Configuration is documented with defaults and validation.

**Documentation**
- [ ] README/module docs updated; ADR added or updated if a decision was made or changed.
- [ ] PR description completed using the template, with evidence.

**Process**
- [ ] Self-review done after a break; Staff review comments resolved.
- [ ] The acceptance criteria from the spec are copied into the PR and ticked with evidence.
- [ ] `develop` is releasable after merge (compose up works; E2E green on `develop`).

## 2. Production-readiness checklist (final, Checkpoint F)

### Functionality and correctness
- [ ] All P0 functional requirements implemented and traceable (FR → PR → test).
- [ ] Golden scenario suite covers the catalogue in [07 A.3](../architecture/07-quality-observability-security.md).
- [ ] Wait detection agreement on a hand-labelled sample is reported.
- [ ] ETA backtest report published; ETA wording and bands verified in API, UI and assistant.
- [ ] Assistant evaluation: 100 % on no-fabrication cases on the release run.

### Reliability
- [ ] Fault-injection suite green 5× in a row (WS, Kafka, Postgres, processor kill, poison record).
- [ ] Rebuild-from-raw procedure executed and verified (identical read models).
- [ ] Feed-gap behaviour verified (no mass LOST).
- [ ] Restore of RDS from backup tested once.

### Observability
- [ ] Dashboards: feed, pipeline, domain, API/DB, assistant.
- [ ] Alerts tested with promtool; every alert links a runbook; runbooks rehearsed in the game day.
- [ ] SLOs defined, with burn-rate alerts for freshness.

### Security
- [ ] Threat model reviewed as built; accepted risks documented.
- [ ] OIDC-only CI access to AWS; no static keys; IAM policies reviewed.
- [ ] Images non-root, read-only FS, scanned; SBOMs published.
- [ ] NetworkPolicies default-deny; PSS restricted; IMDS restricted to ESO.
- [ ] Secrets in SSM → External Secrets; rotation runbook executed.
- [ ] Rate limits and the assistant budget active; demo token required.

### Data, licensing and privacy
- [ ] Public demo runs on licence-clean data with attribution (BSH dl-de/by-2.0, OSM ODbL, tiles).
- [ ] Live mode access-restricted until the redistribution terms are confirmed.
- [ ] Retention jobs active (positions 30 d, raw 7 d, conversations 24 h); privacy note published.

### Operations and cost
- [ ] One-command local demo works from a fresh clone.
- [ ] Release pipeline with automatic rollback demonstrated.
- [ ] Budgets and scheduled shutdown active; measured monthly cost documented.

### Documentation
- [ ] README with pitch, architecture, quick start, results, limitations.
- [ ] ADRs final; architecture docs "as built"; demo script and video.
