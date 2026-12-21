# ADR-0015: AWS target: Terraform-provisioned single-node k3s on EC2 + RDS PostGIS, no NAT, scheduled shutdown

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** NFR-5, NFR-8, R9, PR 41–45, [08-deployment-and-cost](../architecture/08-deployment-and-cost.md)

## Context

The goals are to demonstrate Kubernetes, Helm, Terraform, IAM and CD on AWS on a personal budget
of roughly €50/month. A reference setup (EKS + MSK + Multi-AZ RDS + NAT + ALB) costs about $300–400/month.
The workload needs about 4–5 GiB RAM and little CPU.

## Decision

- One **EC2 t4g.large** (Graviton) running **k3s** in a public subnet, with only 80/443 open,
  SSM Session Manager instead of SSH, and IMDSv2.
- **Strimzi** Kafka (KRaft, single node) in the cluster. **RDS PostgreSQL db.t4g.micro** (PostGIS)
  in private subnets.
- **No NAT gateway, no ALB:** Traefik (bundled with k3s) and cert-manager (Let's Encrypt) on an Elastic IP.
- GitHub Actions → AWS via **OIDC**. Deploys via **SSM SendCommand** running `helm upgrade --atomic`.
- **EventBridge Scheduler** stops EC2 and RDS outside demo hours. AWS Budgets alerts at $25/$50.
- Optional P2: an ephemeral **EKS** environment created from the same chart for a recorded
  demo, then destroyed.

## Alternatives considered

| Alternative | Approx. monthly | Why not chosen |
|-------------|-----------------|----------------|
| EKS + managed node group + MSK + RDS | $300–400 | Budget. Over-provisioned for the load. |
| EKS + Strimzi + RDS | $180–220 | The control plane, NAT and ALB dominate cost |
| ECS Fargate + EC2 Kafka + RDS | $100+ | No Helm or Kubernetes learning outcome |
| Everything in k3s, including Postgres (CloudNativePG) | $25–60 | Valid budget fallback. Loses the managed-DB backup/PITR story. |

## Consequences

- Positive: real Kubernetes APIs at low cost; stoppable; reproducible with Terraform.
- Negative: single point of failure (no HA, declared); you operate k3s and Strimzi yourself;
  public subnet placement must be defended (documented compensating controls).

## Revisit when

- An employer or sponsor budget makes EKS/MSK reasonable.
- Uptime requirements exceed what a single node can provide.
