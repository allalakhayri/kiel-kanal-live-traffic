# 08 — Deployment, Infrastructure and Cost

## 1. Incremental infrastructure roadmap

```mermaid
flowchart LR
  L1["M1: Docker Compose<br/>Kafka KRaft + PostGIS + Kafka UI"] --> L2["M4: app images<br/>multi-stage, non-root, scanned"]
  L2 --> L3["M4: full stack in Compose<br/>E2E replay in CI"]
  L3 --> L4["M10: Helm chart<br/>installed on kind in CI"]
  L4 --> L5["M10: Strimzi Kafka<br/>KafkaTopic CRs"]
  L5 --> L6["M11: Terraform<br/>state, OIDC, ECR, budgets"]
  L6 --> L7["M11: VPC + k3s EC2 + RDS PostGIS"]
  L7 --> L8["M11: release pipeline<br/>SSM + Helm + smoke + rollback"]
  L8 -. optional .-> L9["P2: ephemeral EKS<br/>chart portability proof"]
```

**Everything up to M9 runs locally.** Cloud work starts only after the product works end to end.
This sequence is deliberate. A hiring manager learns more from a working system with honest
infrastructure than from an EKS cluster with nothing meaningful on it.

## 2. Local development (Compose)

| Service | Image (pin digests in PR 04) | Notes |
|---------|------------------------------|-------|
| kafka | `apache/kafka` (KRaft, single node) | `transaction.state.log.replication.factor=1`, `min.isr=1`, `auto.create.topics.enable=false` |
| kafka-init | same image | Creates topics from `deploy/kafka/topics.yaml` (idempotent) |
| postgres | `postgis/postgis` | `pg_stat_statements` enabled |
| kafka-ui (profile `tools`) | a Kafka web UI | Local inspection only |
| prometheus + grafana (profile `obs`) | official images | Dashboards and alerts mounted from `deploy/observability` |
| ingestion, processor, api, web (profile `app`) | built locally | Full-stack run and E2E |
| toxiproxy (profile `chaos`) | `ghcr.io/shopify/toxiproxy` | Failure injection |

Developer loop: `docker compose up -d kafka postgres` and run the apps from the IDE
(`./gradlew :apps:processor:bootRun`), or run the full stack with `--profile app`.

## 3. Containers

- Multi-stage Dockerfile per app (Gradle build stage → JRE runtime stage), using Spring Boot
  layered jars for cache-friendly layers. **Alternative considered:** Cloud Native Buildpacks
  (`bootBuildImage`), which give less boilerplate and less control. Dockerfiles are chosen because
  they make the hardening reviewable.
- Runtime: a minimal JRE base (Eclipse Temurin JRE or distroless Java), **ARM64 + AMD64**
  multi-arch (the cloud node is Graviton), non-root UID 10001, read-only root FS
  (`/tmp` as emptyDir), `JAVA_TOOL_OPTIONS=-XX:MaxRAMPercentage=75 -XX:+ExitOnOutOfMemoryError`.
- Health: `HEALTHCHECK` in Compose via the actuator endpoint. Kubernetes uses probes instead.
- Supply chain: Trivy scan (fail on fixable HIGH/CRITICAL), SBOM (CycloneDX via Syft), image
  digests pinned in Helm values for releases.

## 4. Kubernetes design (Helm chart `deploy/helm/kiel-canal`)

| Workload | Kind | Replicas | Strategy | Requests → limits | Probes | Notes |
|----------|------|----------|----------|-------------------|--------|-------|
| ingestion | Deployment | **1 (fixed)** | `Recreate` | 100m/256Mi → 512Mi | startup, liveness, readiness | Must never run twice (connection limits, duplicate data). Documented HA option: leader election via a Kubernetes Lease. |
| processor | Deployment + `emptyDir` for RocksDB | 1 (max 6) | RollingUpdate, maxSurge 0 | 250m/512Mi → 1Gi | startup (restore can take time), liveness, readiness (`RUNNING`) | State restores from changelogs. A StatefulSet with PVC is documented as the choice for large state. |
| api | Deployment | 1 (HPA 1–3 on CPU, optional) | RollingUpdate | 250m/512Mi → 1Gi | startup, liveness, readiness (DB) | Stateless. The SSE broadcaster consumer group is per pod. |
| web | Deployment | 1 | RollingUpdate | 25m/32Mi → 64Mi | HTTP | nginx-unprivileged, CSP headers |
| kafka | Strimzi `Kafka` + `KafkaNodePool` (KRaft) | 1 broker/controller | operator-managed | 500m/1.5Gi | operator | RF = 1 is a declared limitation of the demo |

- **Configuration:** non-secret values in ConfigMaps (rendered from `values-*.yaml`). Secrets are
  synced by External Secrets Operator from SSM Parameter Store. Locally and in kind they come
  from a plain Secret.
- **CPU limits:** no CPU limits on JVM pods (requests only), to avoid CFS throttling. Memory
  limits are always set. The rationale is documented in the chart README; it is a common review topic.
- **NetworkPolicies:** default deny. Allow ingress→web/api, api→postgres/kafka,
  processor→kafka, ingestion→kafka and egress 443 to the provider, api→egress 443 to the LLM
  provider, prometheus→management ports.
- **Pod security:** `restricted` Pod Security Standard on the `kct` namespace.
- **Horizontal scaling considerations:** ingestion does not scale (singleton by design). The
  processor is capped by partitions (6). The api scales freely, but SSE fan-out multiplies
  broadcast consumers, which is acceptable at this scale and documented.

## 5. AWS: options compared

### 5.1 Compute / orchestration

| Option | Monthly cost (approx.) | Pros | Cons | Verdict |
|--------|------------------------|------|------|---------|
| **EKS** + 2 small nodes + NAT + ALB | ≈ $180–220 | Industry standard. Managed control plane. IRSA. | The control plane alone is ≈ $73. NAT and ALB add more. Overkill for 4 small pods. | **Optional, ephemeral only** (P2 PR: create, demo, destroy in hours) |
| **ECS Fargate** + ALB | ≈ $80–120 (+ Kafka) | No nodes. Simple. Good IAM per task. | No Helm or Kubernetes story. Kafka still needs a home. | Good real-world choice; does not serve the learning goal |
| **k3s on one EC2 (t4g.large)** | ≈ $20–60 (scheduled vs 24/7) | Real Kubernetes API, Helm and operators. Cheap. Stoppable. | Single node (no HA). You operate the control plane. | **Chosen** ([ADR-0015](../adr/0015-cloud-deployment-target.md)) |
| Lightsail / plain Docker on a VM | ≈ $10–20 | Cheapest | No Kubernetes | Rejected for the learning goal |

### 5.2 Kafka

| Option | Monthly cost (approx.) | Verdict |
|--------|------------------------|---------|
| MSK provisioned (2 × kafka.t3.small) | ≈ $70–90 + storage | The right call in a company with real load. Disproportionate here. |
| MSK Serverless | cluster-hours alone ≈ $500+ | Rejected |
| Managed SaaS free tiers / trials | $0 for a limited time | Not sustainable; adds an external dependency |
| **Strimzi on k3s (KRaft, 1 node)** | included in EC2 | **Chosen.** It also demonstrates understanding of what a managed service takes off your hands. |

### 5.3 PostgreSQL

| Option | Monthly cost (approx.) | Verdict |
|--------|------------------------|---------|
| **RDS PostgreSQL db.t4g.micro, single-AZ, 20 GB gp3** | ≈ $15–18 (24/7), ≈ $6–8 if stopped at night | **Chosen.** Managed backups/PITR, PostGIS extension supported [Assumption, verify], realistic production pattern. |
| CloudNativePG in k3s | included | Fallback (`values-minimal.yaml`) if the budget gets tight |
| Aurora Serverless v2 | variable | More complexity than value at this size |

## 6. Cost estimate (eu-central-1 Frankfurt, on-demand, USD, approximate)

> All prices are [Assumption] estimates. They must be confirmed in the AWS Pricing Calculator in
> PR 44, and the confirmed figures go into this table.

| Item | 24/7 | Scheduled (≈ 60 h/week) | Notes |
|------|------|-------------------------|-------|
| EC2 t4g.large (2 vCPU, 8 GiB) | ≈ $56 | ≈ $20 | t4g.medium (4 GiB) ≈ half, tight with Kafka + 3 JVMs |
| EBS gp3 40 GiB | ≈ $4 | ≈ $4 | Billed while stopped |
| RDS db.t4g.micro + 20 GiB | ≈ $16 | ≈ $8 | RDS stop lasts at most 7 days, then it auto-starts; the scheduler re-stops it |
| Public IPv4 (Elastic IP) | ≈ $3.6 | ≈ $3.6 | Charged even when idle |
| ECR, S3 (state, archive), SSM | ≈ $1–2 | ≈ $1–2 | SSM Parameter Store standard tier: free |
| Route 53 zone + domain | ≈ $1.5 | ≈ $1.5 | Optional (sslip.io/nip.io for testing) |
| Data transfer out | ≈ $0 | ≈ $0 | Within the free egress allowance at demo volumes |
| Monitoring | $0 | $0 | Grafana Cloud free tier [Assumption: verify limits] or self-hosted |
| **AWS total** | **≈ $82** | **≈ $38** | |
| LLM usage (assistant) | ≈ $10–25 | ≈ $10–25 | Hard spend limit at the provider |
| Optional ephemeral EKS demo (4 h) | — | ≈ $2–4 per session | Destroyed right after recording |

**For comparison, a "reference production" setup** (EKS + 2 nodes + MSK + Multi-AZ RDS + NAT + ALB)
costs ≈ $300–400/month. Being able to explain why you did **not** build that is a senior signal.

### 6.1 Budget controls (PR 43–44)

- AWS Budgets: alerts at $25 (forecast) and $50 (actual), sent by email. Cost Anomaly Detection on.
- EventBridge Scheduler: stop the EC2 instance and RDS at 22:00, start them on demand (a
  `workflow_dispatch` "wake up demo" action) or on a weekday schedule.
- Tag everything with `project=kiel-canal`, `env=dev`, `owner=…`. Cost Explorer filtered by tag.
- **Keep running:** S3 state bucket, ECR, Route 53, SSM parameters (cents per month).
- **Stop when not in use:** EC2, RDS. **Destroy after use:** any EKS demo environment.

## 7. Terraform

```text
infra/terraform/
├── bootstrap/            # one-time: S3 state bucket (versioned, encrypted), run locally once
├── modules/
│   ├── network/          # VPC, 1 public + 2 private subnets, IGW, NO NAT gateway, VPC endpoints only if needed
│   ├── k3s-node/         # EC2 (IMDSv2, SSM role, cloud-init installs k3s), EIP, SG (80/443 only)
│   ├── rds-postgis/      # RDS PG, parameter group (force_ssl, pg_stat_statements), subnet group, SG
│   ├── ecr/              # repos with lifecycle policy (keep last 20)
│   ├── github-oidc/      # OIDC provider + roles: ci-plan (read-only), ci-push (ECR), ci-deploy (ssm:SendCommand on tag)
│   ├── budgets/          # AWS Budgets + anomaly monitor
│   └── scheduler/        # EventBridge Scheduler stop/start for EC2 and RDS
└── envs/dev/             # composition, variables, outputs; backend "s3" with use_lockfile = true
```

- State: S3 backend with native S3 locking (`use_lockfile`, Terraform ≥ 1.10 [Assumption: verify]),
  so no DynamoDB table is needed.
- CI: `fmt -check`, `validate`, `tflint`, `checkov` (or `trivy config`) on every PR touching
  `infra/`. `plan` posted as a PR comment using the read-only role. `apply` only through
  `workflow_dispatch` with a protected GitHub Environment (manual approval).
- **Why the instance is in a public subnet without NAT:** a NAT gateway costs ≈ $35/month plus
  data. The node needs outbound internet anyway (provider WebSocket, LLM API, image pulls).
  The security group only allows 80/443 in, SSH is disabled, and IMDSv2 is enforced. RDS stays
  private. This trade-off is documented in ADR-0015.

## 8. Continuous delivery

```mermaid
sequenceDiagram
  autonumber
  participant Dev as Developer
  participant GH as GitHub Actions
  participant ECR as Amazon ECR
  participant SSM as AWS SSM
  participant K as k3s node
  Dev->>GH: push tag v0.x.y
  GH->>GH: build, test, Trivy, SBOM
  GH->>ECR: push images (OIDC role ci-push), record digests
  GH->>SSM: SendCommand (OIDC role ci-deploy): helm upgrade --atomic --set image digests
  SSM->>K: run helm upgrade
  K-->>SSM: rollout status
  GH->>K: smoke test via public HTTPS (health, /api/v1/feed, /api/v1/canal/summary)
  alt smoke test fails
    GH->>SSM: helm rollback
  end
```

Alternatives considered: **GitOps with Argo CD or Flux** (pull-based, nothing reaches into the cluster,
which is an excellent fit for private clusters, but it uses ~0.5–1 GiB of RAM on an 8 GiB node),
and **SSH deploys** (rejected: open port, long-lived keys). The SSM approach needs no inbound
access and uses short-lived credentials. Argo CD is the documented next step.

## 9. Backup and recovery

| Data | Backup | RPO / RTO (target) | Test |
|------|--------|--------------------|------|
| Postgres (RDS) | Automated backups 7 d + PITR | RPO 5 min / RTO 1 h | Quarterly restore drill to a new instance + smoke queries (runbook) |
| Kafka topics | Not backed up: reproducible from sources within retention. Raw archive files in S3. | Derived state can be rebuilt from raw | Rebuild drill (runbook "rebuild derived state") |
| Terraform state | S3 versioning | — | — |
| Secrets | SSM (source of truth) | — | Rotation runbook |
| Geofences, fixtures, config | Git | — | — |
