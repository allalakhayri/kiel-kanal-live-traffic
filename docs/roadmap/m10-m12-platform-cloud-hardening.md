# PR Specifications — M10 Kubernetes, M11 AWS & Continuous Delivery, M12 Hardening & Presentation

---

## PR 41 — feat(helm): add Helm chart with probes, resources, ingress/TLS and NetworkPolicies, validated on kind

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M10 | P0 | 3.5 | 18 | `feat/41-helm-chart` |

**1. Objective.** It makes the system deployable on any Kubernetes with production-grade defaults, and
proves it in CI. Principle: *declarative, validated deployment configuration; secure by default*.

**2. Scope.** `deploy/helm/kiel-canal/`:
- Templates per component (ingestion Deployment `replicas: 1`, `strategy: Recreate`; processor;
  api; web), Services, a standard `Ingress` (with an optional cert-manager `ClusterIssuer` annotation),
  ConfigMaps from values, Secrets (plain in dev; `ExternalSecret` arrives in PR 46).
- **Migration Job** (`pre-install,pre-upgrade` hook) running Flyway as `kct_migrator`. The app pods
  never migrate in cluster mode.
- Probes: `startupProbe` (JVM start, Streams restore), `livenessProbe` (liveness group),
  `readinessProbe` (readiness group); management port 8081 only inside the cluster.
- Resources per [08 §4](../architecture/08-deployment-and-cost.md): memory limits set, **no CPU limits** for JVMs.
- `securityContext`: non-root, `readOnlyRootFilesystem`, drop ALL capabilities,
  `seccompProfile: RuntimeDefault`, `automountServiceAccountToken: false`.
- NetworkPolicies (default deny + explicit flows). Namespace label for the PSS `restricted` profile.
- Optional HPA for the api. `values-kind.yaml`, `values-aws.yaml`, `values-minimal.yaml`.
- Dev dependencies for kind: a minimal Kafka and PostGIS (simple StatefulSets in `deploy/dev-k8s/`), replaced by Strimzi in PR 42.
- CI: `helm lint`, `helm unittest` (template tests), `kubeconform -strict` against the target Kubernetes
  version, and `ct install` on **kind** with replay mode + a smoke `curl` of `/api/v1/feed`.

**3. Decisions.** One chart with component toggles vs an umbrella chart of sub-charts (one chart is
simpler for one team). Migrations as a hook Job vs an init container (the Job runs once per release,
with no race). **Avoid:** `latest` tags (values take digests); secrets in values files; liveness probes
that check dependencies; a `RollingUpdate` for ingestion (two instances would overlap briefly and
double-subscribe).

**4. Tests.** helm-unittest: ingestion strategy is `Recreate` and replicas are 1; the security context is present on
every pod; no CPU limits on JVM containers; NetworkPolicies are rendered. kind install: all pods Ready, a smoke
request passes, and NetworkPolicy blocks a forbidden flow (a test pod's curl fails).

**5. Acceptance criteria.**
- [ ] The kind install job passes in CI in < 12 min.
- [ ] The chart renders with all three values files. kubeconform passes.

**6. DoD+.** Chart README with values documentation (generated with helm-docs).

**7. Documentation.** `deploy/helm/kiel-canal/README.md`; [08 §4](../architecture/08-deployment-and-cost.md) as built.

**8. Senior considerations.** Explain the "no CPU limits for JVMs" and "Recreate for the singleton"
choices in the PR. Reviewers will ask about both.

**9. Demo.** `kind create cluster && helm install`. The full system runs on a laptop Kubernetes.

---

## PR 42 — feat(k8s): run Kafka with Strimzi in KRaft mode and manage topics as KafkaTopic resources

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M10 | P1 | 2 | 41 | `feat/42-strimzi-kafka` |

**1. Objective.** It operates Kafka the Kubernetes-native way, with topics declared as resources rendered
from the same catalog. Principle: *operators encode operational knowledge; one topic catalog everywhere*.

**2. Scope.** `deploy/kafka/strimzi/`: the operator install (pinned Helm chart version), `Kafka` +
`KafkaNodePool` (KRaft, 1 combined node, persistent storage), broker config for single-node EOS
(transaction log RF/ISR 1), internal listener only, Kafka Exporter for consumer-lag metrics;
`KafkaTopic` resources generated from `deploy/kafka/topics.yaml` (template or small generator,
validated in CI). kind CI uses Strimzi instead of the dev StatefulSet.

**3. Decisions.** Single node with RF 1 is declared as a demo limitation (the production values file
documents RF 3, `min.insync.replicas` 2 and rack awareness). Authentication: an internal listener plus
NetworkPolicy now; SCRAM or mTLS documented as hardening. **Avoid:** auto-create topics; letting apps
create topics; drift between the catalog and the CRs (CI diff check).

**4. Tests.** CI kind: operator Ready → Kafka Ready → topics `Ready=True` with configs matching the
catalog → app smoke test. The generator has unit tests.

**5. Acceptance criteria.**
- [ ] The Strimzi-based kind install passes. Changing a retention in `topics.yaml` updates the topic after a re-apply.
- [ ] Memory fits the budget: Kafka ≤ 1.5 GiB requested.

**6. DoD+.** A Strimzi upgrade procedure note.

**7. Documentation.** [08 §5.2](../architecture/08-deployment-and-cost.md) as built.

**8. Senior considerations.** Be ready to explain what MSK would do for you (patching, multi-AZ,
storage scaling, monitoring) and why you operate Strimzi here anyway.

**9. Demo.** `kubectl get kafkatopics`: topics as code, reconciled by the operator.

---

## PR 43 — feat(infra): bootstrap Terraform state, budgets, ECR and GitHub OIDC roles

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M11 | P0 | 2 | 18 | `feat/43-terraform-bootstrap` |

**1. Objective.** It gives a secure, cost-guarded AWS foundation with no long-lived credentials anywhere.
Principle: *least privilege, short-lived credentials, and cost controls before resources*.

**2. Scope.** `infra/terraform/bootstrap` (S3 state bucket: versioning, encryption, public access
block; applied once locally); modules `github-oidc` (OIDC provider; roles `ci-plan` (read-only),
`ci-push` (ECR push to named repos), `ci-deploy` (`ssm:SendCommand` limited to instances tagged
`project=kiel-canal`, plus the `AWS-RunShellScript` document), each with trust conditions on
`token.actions.githubusercontent.com:sub` bound to this repository and environment or tag), `ecr`
(repos + lifecycle policy), `budgets` (alerts at $25 forecast / $50 actual + an anomaly monitor);
`envs/dev` composition with the S3 backend and `use_lockfile = true`. CI: `fmt`, `validate`, `tflint`,
`checkov` (or `trivy config`) on `infra/**` PRs; `plan` posted as a PR comment via `ci-plan`; `apply`
only via `workflow_dispatch` with a protected GitHub Environment. `docs/operations/aws-account.md`:
root MFA, IAM Identity Center for human access, no IAM user access keys.

**3. Decisions.** S3 native locking vs a DynamoDB lock table (native, Terraform ≥ 1.10 [Assumption:
verify]). Tag-based IAM scoping. Infracost in PRs (optional). **Avoid:** `*` resources in policies;
wildcard OIDC subject conditions (`repo:*`), which are a known misconfiguration; storing secrets in
Terraform state; applying from laptops after bootstrap.

**4. Tests.** checkov passes (with documented, justified skips). A `plan` in CI shows only the expected resources.
Negative test: a workflow on a fork or another branch cannot assume `ci-deploy` (documented attempt).

**5. Acceptance criteria.**
- [ ] CI pushes an image to ECR via OIDC with no AWS keys in GitHub secrets.
- [ ] A budget alert test email is received (AWS console test notification).

**6. DoD+.** IAM policy JSON reviewed line by line in the PR description.

**7. Documentation.** `infra/terraform/README.md`; ADR-0015 → *Accepted*.

**8. Senior considerations.** The OIDC trust policy is the most security-critical file in the
repo. Explain every condition key.

**9. Demo.** The GitHub Actions log: "Assuming role via OIDC" → push to ECR, and the IAM policy shown side by side.

---

## PR 44 — feat(infra): provision VPC, k3s node with SSM access, RDS PostGIS and scheduled shutdown

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M11 | P0 | 3.5 | 43 | `feat/44-aws-runtime` |

**1. Objective.** It gives a reproducible, low-cost runtime environment in AWS (eu-central-1) that can be stopped
at night. Principle: *cost-aware architecture with documented compensating controls*.

**2. Scope.** Modules: `network` (VPC, 1 public + 2 private subnets, IGW, **no NAT**), `k3s-node`
(t4g.large, an ARM AMI, pinned k3s version via cloud-init, IMDSv2 required, SSM agent + instance
role (ECR read, SSM, S3 archive write), encrypted gp3 40 GiB, EIP, SG allowing 80/443 only),
`rds-postgis` (db.t4g.micro, pinned PG version, private subnets, SG from the node SG only, parameter
group `rds.force_ssl=1` + `pg_stat_statements`, 7-day backups, encryption, deletion protection),
SSM parameter **placeholders** (values set via CLI, `ignore_changes` on value), `scheduler`
(EventBridge Scheduler stop/start for EC2 and RDS), and an S3 archive bucket with lifecycle rules.
A post-apply smoke script via SSM (`kubectl get nodes`, DB connectivity from a pod). PostGIS
extension creation documented (requires the `rds_superuser` grant for the migrator role).

**3. Decisions.** Public subnet without NAT (ADR-0015 compensating controls). AMI choice and patching
(SSM Patch Manager baseline, monthly). **Confirm all prices in the AWS Pricing Calculator** and update
[08 §6](../architecture/08-deployment-and-cost.md). **Avoid:** SSH key pairs; secrets in user-data; RDS
publicly accessible; forgetting that a stopped RDS instance auto-starts after 7 days.

**4. Tests.** CI: fmt, validate, tflint, checkov, plan. Post-apply: the smoke script passes; port 22 is
closed (nmap from CI or a documented check); the scheduler stops the instances (observed once).

**5. Acceptance criteria.**
- [ ] `terraform apply` from scratch builds a working environment. `destroy` removes everything except state, ECR and the archive bucket.
- [ ] Measured cost after 7 days is within ±25 % of the estimate (Cost Explorer screenshot).

**6. DoD+.** A cost table with confirmed prices committed.

**7. Documentation.** `infra/terraform/README.md` (apply/destroy, wake/sleep).

**8. Senior considerations.** Cheap is a requirement, not an excuse. Write the security trade-off of the
public subnet and the controls that make it acceptable.

**9. Demo.** Terraform plan → apply → SSM session onto the node (no SSH) → `kubectl get nodes`.

---

## PR 45 — ci(deploy): add release pipeline with digest-pinned Helm deploys via SSM, smoke tests and rollback

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M11 | P0 | 2.5 | 41, 42, 44 | `ci/45-release-pipeline` |

**1. Objective.** Tagging a release automatically ships tested, scanned, immutable artefacts to AWS,
verifies them, and rolls back on failure. Principle: *continuous delivery with automated
verification and safe rollback*.

**2. Scope.** `release.yml` on `v*` tags (created on `main` after a release PR from `develop`): build + full tests; push images to ECR (`ci-push`) and
record the **digests**; Trivy gate; SBOM attached to the GitHub Release; package the Helm chart and push
it as an **OCI artifact to ECR**; deploy via `ssm send-command` (`ci-deploy`), which runs
`helm upgrade --install --atomic --timeout 10m` with the image digests and `values-aws.yaml` on the
node (it pulls the chart from ECR with the instance role); wait for command completion; smoke tests over
HTTPS from the runner (health, `/api/v1/feed`, `/api/v1/canal/summary`, an optional assistant ping);
**on failure: `helm rollback`** via SSM, with the job failing visibly. A protected GitHub Environment
`aws-dev`. Plus `wake.yml` and `sleep.yml` workflows (start/stop EC2 + RDS), and optional release notes
(release-please).

**3. Decisions.** SSM push vs GitOps pull ([08 §8](../architecture/08-deployment-and-cost.md)).
Atomic Helm upgrades vs a canary (atomic is enough for one replica). **Avoid:** deploying tags instead of
digests; smoke tests that only check `/health`; leaving a failed release half-applied.

**4. Tests.** A dry-run release to the environment. A **deliberately broken release** (a wrong config
value that fails readiness or the smoke test) → automatic rollback demonstrated, with logs in the PR.

**5. Acceptance criteria.**
- [ ] Tag → running in AWS in < 20 min, with no manual steps after approval.
- [ ] The broken-release test rolls back automatically. The previous version keeps serving.

**6. DoD+.** A release checklist in `docs/operations/releasing.md`.

**7. Documentation.** `docs/operations/releasing.md`; runbook `deployment-rollback` updated.

**8. Senior considerations.** "How do you roll back?" is a standard interview question. Here you can
show the failing run and the automatic recovery.

**9. Demo.** **Checkpoint E:** push a tag, watch the pipeline deploy, open the public URL; then the broken-release rollback recording.

---

## PR 46 — chore(security): harden runtime with External Secrets, pod security and a threat-model review

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M12 | P1 | 2 | 45 | `chore/46-security-hardening` |

**1. Objective.** It closes the remaining security gaps and documents the threat model as implemented.
Principle: *security as a reviewed, continuous property*.

**2. Scope.**
- External Secrets Operator + `SecretStore` (AWS SSM). **IMDS access from pods is a classic
  escalation path:** the node hop limit and NetworkPolicy egress to `169.254.169.254` are allowed
  **only** for the ESO namespace, and this is verified with a test pod.
- Verify PSS `restricted` enforcement; read-only root FS everywhere; no ServiceAccount token where unused.
- Executed secret rotation (provider token, LLM key, DB password) without downtime, using the runbook.
- Optional scans: kube-bench (CIS for k3s) and an OWASP ZAP baseline against the public API. Findings are triaged.
- Threat model review: [07 C.1](../architecture/07-quality-observability-security.md) updated as built.
  `SECURITY.md` (how to report issues). Privacy note and attribution page ([ADR-0016](../adr/0016-data-licensing-and-privacy.md)).
- Public demo configuration: REPLAY mode publicly, LIVE behind the demo login, Class B minimisation on.

**3. Decisions.** Which scanner findings to accept (each one documented with a rationale). **Avoid:**
granting the whole node IAM role to every pod; leaving default credentials in dev values reachable in cloud.

**4. Tests.** A test pod cannot reach IMDS; the ESO pod can. Containers fail to write outside `/tmp`. The rotation
runbook executes successfully.

**5. Acceptance criteria.**
- [ ] No secret exists in git, images, Helm values or Terraform state (gitleaks plus a manual state inspection documented).
- [ ] Every finding from the scans is resolved or accepted with a reason.

**6. DoD+.** Updated threat model table.

**7. Documentation.** `SECURITY.md`, privacy note, threat model.

**8. Senior considerations.** Being able to say "here is my threat model and what I accepted, and why"
is more convincing than any list of tools.

**9. Demo.** Show IMDS blocked from a normal pod and the secret-rotation run.

---

## PR 47 — docs: publish final architecture, demo script, results and portfolio README

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M12 | P0 | 1.5 | all P0 | `docs/47-final-documentation` |

**1. Objective.** It makes the project understandable in 2 minutes (README) and convincing in 10 (demo).
Principle: *communication is part of engineering*.

**2. Scope.** README rewrite: a one-paragraph pitch, the architecture diagram, a demo GIF, quick start
(compose), **Results** (numbers from reports: throughput, latency, duplicate rates, wait-detection
agreement, ETA MAE, assistant evaluation, reliability tests), limitations and "what I'd do differently",
and links. `docs/demo-script.md` (10-minute flow). A traceability matrix (FR/NFR → PR → tests). Architecture
docs refreshed "as built". All ADR statuses final. The final roadmap status (done, dropped and why).

**3. Decisions.** What to leave out (it should be readable, not exhaustive). **Avoid:** marketing claims
that the reports don't support.

**4. Tests.** Link check. A fresh-clone quick start tested on a clean machine (or a CI job).

**5. Acceptance criteria.**
- [ ] Someone unfamiliar can run the replay demo from the README in < 10 min.
- [ ] Every number in the README links to its report.

**6. DoD+.** A recorded demo video (≤ 5 min) linked.

**7. Documentation.** This PR is documentation.

**8. Senior considerations.** The limitations section is where seniority shows. Name what is
single-node, approximate or unverified, and what you would change with more time or budget.

**9. Demo.** **Checkpoint F:** the full 10-minute demo script.

---

## PR 48 — feat(infra): add ephemeral EKS environment to prove chart portability *(optional)*

| Milestone | Priority | Effort | Depends on | Branch |
|-----------|----------|--------|------------|--------|
| M12 | P2 | 2 | 41, 43 | `feat/48-ephemeral-eks` |

**1. Objective.** It proves the Helm chart is portable to managed Kubernetes at minimal cost (hours, not
months). Principle: *portability is tested, not assumed*.

**2. Scope.** `infra/terraform/envs/eks-demo` (an EKS cluster, one small managed node group, a gp3
StorageClass, an ingress controller); deploy the same chart with `values-eks.yaml` (Strimzi, plus RDS or
in-cluster Postgres); record a demo; **destroy within the same day**. A cost report for the session.

**3. Decisions.** Node placement without NAT (public subnets with tight SGs) or a temporary NAT for the
session. **Avoid:** leaving it running (add a budget alarm and a scheduled destroy reminder).

**4. Tests.** The chart installs unchanged except for the values file. Smoke tests pass.

**5. Acceptance criteria.**
- [ ] The environment is created, verified and destroyed. Total cost < $5 (billing screenshot).

**6. DoD+.** Differences between k3s and EKS documented (StorageClass, ingress, IAM for service accounts).

**7. Documentation.** A section in [08](../architecture/08-deployment-and-cost.md).

**8. Senior considerations.** It shows you can run on EKS while choosing not to pay for it permanently.
That is a mature trade-off.

**9. Demo.** A short recording of the same system on EKS.
