# PR 02 AIS Spike Recorder

Throwaway WebSocket recorder for the PR 02 Kiel Canal AIS coverage spike (`spike/02-ais-coverage`).
Its sole purpose is to faithfully record live frames from **aisstream.io** (before its
2026-12-31 UTC shutdown) and **Open Waters `/v0`** in parallel, into hourly rotated `.jsonl.gz`
files with a lifecycle/gap log.

Production ingestion is built separately in PR 06–08.

## What it writes

For each provider (`openwaters`, `aisstream`) under `recordings/<provider>/` (gitignored):

- `<provider>-YYYYMMDD-HH.jsonl.gz` — one JSON line per frame:
  `{"receivedAt":"2026-12-21T17:00:01.234Z","provider":"openwaters","frame":{...}}`
  Files rotate on every UTC hour boundary and open in append mode (RFC 1952 multi-member gzip), so
  restarts mid-hour never overwrite earlier data.
- `<provider>-lifecycle.jsonl` — structured UTC event log (`start`, `connected`,
  `handshake_upgrade`, `subscription_sent`, `subscription_confirmed`, `provider_error`,
  `watchdog_timeout`, `disconnected`, `reconnect_scheduled`, `file_rotated`, `heartbeat`,
  `shutdown_complete`) used to document uptime and gaps.

## Quick start (Node.js locally)

```powershell
cd tools/recorder
npm install

# Optional: mint a free non-commercial Open Waters personal token (ak1...) via Ed25519
npm run mint-token

# PowerShell — Open Waters /v0
$env:AIS_PROVIDER = "openwaters"
$env:AIS_API_KEY = "<your-openwaters-token>"
$env:OUTPUT_DIR = "../../recordings/openwaters"
npm start
```

In a second terminal (if you have an existing aisstream.io key):

```powershell
cd tools/recorder
$env:AIS_PROVIDER = "aisstream"
$env:AIS_API_KEY = "<your-aisstream-key>"
$env:OUTPUT_DIR = "../../recordings/aisstream"
npm start
```

## Unattended 24/7 run (Docker Compose on VPS / Raspberry Pi / host)

```bash
cd tools/recorder
cp .env.example .env
# Edit .env with your token(s); .env is gitignored.

# Open Waters only:
docker compose up -d --build

# Open Waters + aisstream in parallel:
docker compose --profile aisstream up -d --build

# Tail lifecycle logs:
docker compose logs -f
```

## Smoke test (local mock WebSocket server)

Verifies `permessage-deflate` negotiation, subscription within 3 s, binary + text frame capture,
hourly file rotation, reconnect after forced network drop, idle watchdog, and zero secret leakage:

```bash
cd tools/recorder
npm run smoke-test
```

## Shutdown plan for 2027-01-01 & retention note

1. **2027-01-01 (after 00:00 UTC):** stop the `aisstream` container/process cleanly with `SIGTERM`
   (`docker compose stop aisstream`) so the final `.jsonl.gz` member flushes its gzip trailer.
   Keep `openwaters` running for 48–72 hours past midnight UTC on 1 Jan 2027 if possible — this
   directly measures how Open Waters coverage changes once aisstream disappears as an upstream.
2. **Archive privately:** move `recordings/` to encrypted private storage (local external drive or
   private S3 bucket with block-public-access). Never commit recordings to git.
3. **Retention:** delete raw private recordings containing original leisure-craft MMSIs once
   calibration and backtesting are complete (or within 90 days), per ADR-0016.
