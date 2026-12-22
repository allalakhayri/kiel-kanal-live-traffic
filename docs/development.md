# Local Development Guide

How to start, inspect, verify, and reset the local platform stack (Apache Kafka 4.2.2 in KRaft
mode, declarative topic provisioning, PostgreSQL 17 + PostGIS 3.5, and optional Kafka UI).

All commands work identically in **Windows PowerShell**, **macOS**, and **Linux** from the
repository root (no `make` required).

## 1. Quick commands

### Start core platform (Kafka + topic init + PostGIS)

```powershell
docker compose -f deploy/compose/docker-compose.yml up -d --wait
```

### Start core platform + Kafka UI (`tools` profile)

```powershell
docker compose -f deploy/compose/docker-compose.yml --profile tools up -d --wait
```

- **Kafka UI:** `http://localhost:8085` (override with `KAFKA_UI_PORT`)

### Check service status & logs

```powershell
docker compose -f deploy/compose/docker-compose.yml ps
docker compose -f deploy/compose/docker-compose.yml logs -f kafka kafka-init postgres
```

### Run the automated smoke test

Checks Compose config syntax, verifies all 7 topics in [deploy/kafka/topics.yaml](../deploy/kafka/topics.yaml)
(partitions + retention/compaction/compression configs), proves `kafka-init` is idempotent,
produces/consumes on both `INTERNAL://kafka:9092` and `EXTERNAL://localhost:9094`, and verifies
PostGIS + `pg_stat_statements`:

```powershell
python deploy/compose/verify-stack.py
```

### Stop (keep data volumes)

```powershell
docker compose -f deploy/compose/docker-compose.yml --profile tools stop
```

### Full reset (remove containers and all local Kafka/Postgres data volumes)

```powershell
docker compose -f deploy/compose/docker-compose.yml --profile tools down -v
```

## 2. Connection endpoints & credentials

| Service | Host / IDE apps | Container-to-container | Defaults |
| --- | --- | --- | --- |
| **Kafka** | `localhost:9094` (`EXTERNAL`) | `kafka:9092` (`INTERNAL`) | Plaintext, `auto.create.topics.enable=false` |
| **PostgreSQL / PostGIS** | `localhost:5432` | `postgres:5432` | DB `kiel_canal`, user `kct`, password `kct_local_dev` |
| **Kafka UI** (`tools` profile) | `http://localhost:8085` | `kafka-ui:8080` | Connects to `kafka:9092` |

### Inspect topics and PostGIS manually

```powershell
# List and describe all provisioned topics
docker exec kct-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --describe

# Re-run topic provisioning (idempotent no-op)
docker compose -f deploy/compose/docker-compose.yml run --rm kafka-init

# Open psql and verify PostGIS + pg_stat_statements
docker exec -it kct-postgres psql -U kct -d kiel_canal -c "SELECT postgis_full_version();"
```

## 3. Local vs production differences

Local and cloud configurations differ **only where single-node development requires it**:

| Setting | Local Compose (PR 04) | Cloud / Strimzi + RDS (PR 42–44) | Why |
| --- | --- | --- | --- |
| Kafka brokers & RF | 1 broker, `RF = 1`, `min.isr = 1` | 1 broker on single-node k3s (or 3 in prod HA with `RF = 3`, `min.isr = 2`) | Single-node EOS requires transaction/offset log `RF = 1` or transactional producers hang |
| `ais.raw.v1` retention | `3 d` (`localOverrides` in `topics.yaml`) | `7 d` (default in `topics.yaml`) | Smaller local disk footprint |
| Listeners & auth | Plaintext `INTERNAL://kafka:9092`, `EXTERNAL://localhost:9094` | Internal cluster listener, NetworkPolicy default-deny | Local IDE debugging convenience |
| Postgres password | Default `kct_local_dev` (overridable via `POSTGRES_PASSWORD`) | AWS SSM Parameter Store → External Secrets | Never commit real secrets |
| Topic provisioning | `kafka-init` container from `deploy/kafka/topics.yaml` | Strimzi `KafkaTopic` CRs rendered from the same `deploy/kafka/topics.yaml` | Single source of truth |
