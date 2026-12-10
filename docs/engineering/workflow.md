# Engineering Workflow

How work moves from idea to `develop` and then to a release on `main`, written to match how professional
teams work, scaled to one person.

## 1. Flow

```mermaid
flowchart LR
  I[Issue with PR spec<br/>from roadmap] --> B[Short-lived branch]
  B --> C[Small commits<br/>Conventional Commits]
  C --> D[Draft PR early<br/>CI runs]
  D --> S[Self-review after a break<br/>+ mentor review]
  S --> R[Ready for review<br/>checklist complete]
  R --> M[Squash merge into develop<br/>PR title = commit message]
  M --> V[develop green<br/>E2E + images]
  V --> RP[Release PR<br/>develop → main]
  RP --> T[Tag vX.Y.Z on main<br/>release pipeline]
```

- **Two long-lived branches:** `develop` is the integration branch that every feature PR targets; `main`
  holds released code only and changes only through release PRs (and hotfixes). Feature branches start
  from `develop`, live ≤ 3 days and integrate continuously.
- **`develop` is always releasable:** green CI, a working `docker compose up`, updated docs.
- **Draft PRs early:** CI feedback starts on the first push, and the PR description is written while the context is fresh.
- **Review with fresh eyes:** re-read your own diff the next day before marking it ready. Then ask
  your mentor (me) for a Staff-level review using the checklist in §5.

## 2. Naming conventions

| Item | Convention | Example |
|------|-----------|---------|
| Branch | `<type>/<pr-number>-<short-slug>` | `feat/06-ingestion-websocket-source` |
| Commit | Conventional Commits `type(scope): imperative summary` | `feat(ingestion): add idle watchdog for half-open sockets` |
| PR title | Same as the squash commit | `feat(processor): deduplicate and order-guard positions per MMSI` |
| Tag | SemVer `vMAJOR.MINOR.PATCH`, `v0.x` until Checkpoint F | `v0.4.0` |

**Types:** `feat`, `fix`, `test`, `docs`, `refactor`, `perf`, `build`, `ci`, `chore`, `spike`.
**Scopes:** `ingestion`, `processor`, `api`, `web`, `domain`, `geo`, `events`, `db`, `assistant`,
`observability`, `helm`, `k8s`, `infra`, `ci`, `deploy`, `security`, `architecture`.
**Breaking changes:** `!` after the scope plus a `BREAKING CHANGE:` footer (e.g. a new `v2` topic or an API v2).

Commit body: *why* the change is needed, not *what* changed (the diff shows that).

## 3. Merge strategy

| Change | From → into | Merge method |
|--------|-------------|--------------|
| Feature, fix, docs, infra PR | `<type>/<nn>-<slug>` → `develop` | **Squash merge**, branch deleted after merge |
| Release (at each checkpoint, or when something is worth deploying) | `develop` → `main` | **Merge commit** (not squash, so `main` and `develop` keep a shared history), then tag `vX.Y.Z` on `main` |
| Hotfix for a released bug | `hotfix/<slug>` from `main` → `main` | Squash merge, tag a patch release, then merge `main` back into `develop` |

- `develop` is the repository's **default branch**, so new PRs target it automatically.
- Branch protection on **both** branches: PR required, no direct pushes, no force pushes. Required checks
  on `develop`: build + tests, the PR-title lint, gitleaks, dependency review, and the path-specific checks
  (Helm, Terraform, web) when those paths change. `main` additionally requires the E2E run.
- **PR size:** aim for ≤ 400 changed lines of production code (tests, fixtures and golden files
  excluded). If larger, split it: refactor first (a separate PR), then the feature.
- Refactoring is never mixed with behaviour changes in one PR.

## 4. Pull request template (`.github/pull_request_template.md`, added in PR 03)

```markdown
## What and why
<!-- Problem, approach, link to the issue (Closes #) and the roadmap PR number -->

## Design decisions
<!-- Decisions made in this PR, alternatives considered, ADR links (new/updated) -->

## How it was tested
- [ ] Unit tests:
- [ ] Topology / golden tests: <!-- explain EVERY golden-file diff -->
- [ ] Integration tests (Testcontainers):
- [ ] Manual verification: <!-- commands, screenshots, logs (secrets redacted) -->

## Evidence
<!-- Metrics, query plans (EXPLAIN), screenshots, demo GIF, measured numbers -->

## Risk and rollout
<!-- What could break? Migration order? Config changes? Rollback plan? -->

## Checklist
- [ ] Acceptance criteria of the roadmap PR spec are met (copy and tick them)
- [ ] Standard Definition of Done met (docs/engineering/definition-of-done.md)
- [ ] Docs / ADRs / runbooks updated
- [ ] No secrets, no personal data in fixtures or logs
- [ ] Observability: new behaviour has metrics/logs where needed
```

## 5. Code review checklist (Staff-level)

**Correctness and domain**
- Does the code implement the spec, including the edge cases listed in the PR spec?
- Are maritime assumptions explicit (constants named, documented, versioned in `algoVersion`)?

**Streaming**
- Keys and partitioning unchanged or intentionally changed? No accidental repartition (`topology.describe()`)?
- Determinism: no `Instant.now()`, no random IDs, no unordered iteration in domain or processor code?
- Idempotency of every new sink? What happens on redelivery? On reordering?
- New state: bounded? Expiry defined? Serde versioned?

**Database**
- Migration forward-only and expand/contract-safe? Locks taken on large tables?
- Indexes for new queries, with `EXPLAIN` evidence? Transaction boundaries correct?

**API**
- Contract change reviewed (OpenAPI diff)? Errors as Problem Details? Freshness metadata present?

**Security and privacy**
- Input validation, output encoding, least privilege, no secrets, no new personal data?

**Operability**
- Metrics, logs and alerts for new failure modes? Runbook updated?

**Tests**
- Do the tests prove the behaviour (would they fail if the code were wrong)? Are they deterministic?

**Simplicity**
- Is there a simpler design? Any abstraction without a second use? Any dead code?

## 6. Evidence expectations

| Change type | Evidence in the PR |
|-------------|-------------------|
| Domain/processor logic | Test names + golden diffs explained |
| Performance-sensitive SQL | `EXPLAIN (ANALYZE, BUFFERS)` output |
| UI | Screenshot or GIF |
| Infrastructure | `terraform plan` summary, Helm diff, checkov/kubeconform output |
| Reliability | Test run output, before/after metrics |
| AI | Transcripts, evaluation report deltas, cost per question |

## 7. Issues and project tracking

- One **issue per roadmap PR**, created from the spec (title = PR title). Labels:
  `type:*`, `area:*`, `prio:P0|P1|P2`. Milestones M0–M12.
- **GitHub Project board:** Backlog → Ready → In progress → In review → Done, with fields Milestone,
  Priority and Effort. WIP limit: 2 in progress.
- `decision` issues for open questions. Each one closes with an ADR or a comment that references one.
- Bugs found during development become issues with reproduction steps before they are fixed.

## 8. Dependency management and automated security

| Concern | Tool | Cadence |
|---------|------|---------|
| Library and action updates | Dependabot (gradle, npm, docker, github-actions), grouped minor/patch | Weekly |
| Major upgrades | A separate PR each, with release notes reviewed | When needed |
| Vulnerable dependencies in PRs | `actions/dependency-review-action` | Every PR |
| Secrets | gitleaks | Every PR + push |
| Code scanning | CodeQL (Java/Kotlin, JS/TS) | Nightly/weekly |
| Images | Trivy (fail on fixable HIGH/CRITICAL), SBOM (CycloneDX) | Every main build + release |
| IaC | checkov / trivy config, tflint, kubeconform | Every infra/helm PR |
| Actions supply chain | Actions pinned to commit SHAs | Always |

## 9. Working with the mentor (per implementation PR)

For each PR we follow the agreed 12-step loop: objective → relevant decisions → exact files →
approach → implementation → tests → validation run → Staff review → bug/edge-case hunt → PR
description → acceptance criteria check → merge readiness verdict. Nothing is marked done without
the acceptance criteria verified and the test output shown.
