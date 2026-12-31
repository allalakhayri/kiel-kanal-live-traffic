# Branch Protection & Repository Settings

Manual GitHub repository configuration for `allalakhayri/kiel-kanal-live-traffic` matching
[Engineering Workflow](workflow.md).

## 1. General repository settings

Under **Settings → General**:

- **Default branch:** set to **`develop`** (so all new PRs target `develop` automatically).
- **Pull Requests:**
  - Allow squash merging: **enabled** (default commit message: *Pull request title and description*
    — ensures PR titles become Conventional Commit messages on `develop`).
  - Allow merge commits: **enabled** (used exclusively for release PRs `develop → main` so both
    branches keep a shared history).
  - Allow rebase merging: **disabled**.
  - Automatically delete head branches: **enabled**.
- **Code security & analysis** (**Settings → Code security**):
  - Dependency graph: **enabled** (required by `dependency-review-action`).
  - Dependabot alerts & security updates: **enabled**.
  - Secret scanning & push protection: **enabled**.

## 2. Branch protection rules (or Rulesets)

Configure under **Settings → Branches** (or **Settings → Rules → Rulesets**):

### Branch: `develop` (integration branch)

- Require a pull request before merging: **enabled**
  - Dismiss stale pull request approvals when new commits are pushed: **enabled**
- Require status checks to pass before merging: **enabled**
  - Require branches to be up to date before merging: **enabled**
  - **Required status checks** (exact job names from `.github/workflows/ci.yml`):
    - `Build & Test`
    - `PR Title (Conventional Commits)`
    - `Gitleaks Secret Scan`
    - `Dependency Review`
    - `Docs Lint & Link Check`
    - `Local Stack (Compose Smoke)`
- Require conversation resolution before merging: **enabled**
- Do not allow bypassing the above settings: **enabled** (or allow admin override only for emergencies)
- Allow force pushes: **disabled**
- Allow deletions: **disabled**

### Branch: `main` (release branch)

All rules from `develop`, plus:

- Restrict merge method to **merge commits** for `develop → main` release PRs (squash merge allowed
  only for `hotfix/*` PRs).
- Once PR 19 lands (Checkpoint A), add the **`E2E Smoke`** status check as required on `main`.
- Tag protection rule for `v*`: prevent tag deletion or force-updating release tags.

## 3. Verification checklist (for PR 03 DoD+)

- [ ] `develop` is configured as the default branch.
- [ ] Branch protection rules are active on both `develop` and `main`.
- [ ] Screenshot of GitHub branch-protection settings attached to the PR 03 description.
