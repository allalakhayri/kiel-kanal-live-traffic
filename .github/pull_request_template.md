<!--
PR title = squash commit message (Conventional Commits): type(scope): imperative summary
Feature, fix and docs PRs target `develop`; release and hotfix PRs target `main`.
-->

## Roadmap reference

- **Roadmap PR:** <!-- e.g. PR 06 — link to its spec in docs/roadmap/ -->
- **Milestone:** <!-- e.g. M2 AIS ingestion -->
- **Closes:** <!-- #issue, or N/A with a reason -->

## Design decisions

<!-- One bullet per decision: what was chosen, instead of what, and the ADR link if there is one. -->

-

## Checklist

- [ ] Base branch is `develop` (or `main` for a release or hotfix PR)
- [ ] Standard [Definition of Done](../docs/engineering/definition-of-done.md) met
- [ ] Docs, ADRs and runbooks updated
- [ ] No secrets, and no personal data
- [ ] Observability: new behaviour has metrics and logs where needed
- [ ] PR is reviewable in one sitting (≈ 400 changed lines of production code at most)
