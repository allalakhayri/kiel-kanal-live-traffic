<!--
PR title = squash commit message (Conventional Commits): type(scope): imperative summary
Feature, fix and docs PRs target `develop`. Release PRs (develop → main) and hotfixes use the release section only.
Write "N/A" with a reason instead of deleting a section.
-->

## Roadmap reference

- **Roadmap PR:** <!-- e.g. PR 06 — link to its spec in docs/roadmap/ -->
- **Milestone:** <!-- e.g. M2 AIS ingestion -->
- **Closes:** <!-- #issue -->

## What and why

<!-- The problem, the approach, and why now. The diff shows *what* changed; explain *why*. -->

## Design decisions

<!-- Decisions made in this PR, alternatives considered, trade-offs. Link new or updated ADRs. -->

## How it was tested

- [ ] Unit tests:
- [ ] Topology / golden-file tests: <!-- explain EVERY golden-file diff -->
- [ ] Integration tests (Testcontainers):
- [ ] Manual verification: <!-- commands, screenshots, logs (secrets redacted) -->

## Evidence

<!-- Measured numbers, query plans (EXPLAIN), screenshots, demo GIF, CI links. -->

## Risk and rollout

<!-- What could break? Migration order? Config or topic changes? Rollback plan? -->

## Acceptance criteria

<!-- Copy the acceptance criteria from the roadmap PR spec and tick each one with evidence. -->

- [ ]

## Checklist

- [ ] Base branch is `develop` (or `main` for a release or hotfix PR)
- [ ] Standard [Definition of Done](../docs/engineering/definition-of-done.md) met
- [ ] Docs, ADRs and runbooks updated where behaviour or decisions changed
- [ ] No secrets, and no personal data in fixtures or logs
- [ ] Observability: new behaviour has metrics and logs where needed
- [ ] PR is reviewable in one sitting (≈ 400 changed lines of production code at most)
