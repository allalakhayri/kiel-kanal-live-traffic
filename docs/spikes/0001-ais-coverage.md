# Spike 0001: Kiel Canal AIS Coverage Before the aisstream.io Shutdown

- **PR:** PR 02 (`spike/02-ais-coverage`)
- **Status:** In progress — **Phase 1 (recorder, analysis suite & smoke tests complete on 2026-12-21)**; awaiting ≥ 7 consecutive days of live recording (target: through 2026-12-31 UTC) and one-month BSH archive inspection before closing decisions.
- **Related:** [ADR-0003](../adr/0003-ais-source-strategy.md), [ADR-0008](../adr/0008-event-time-and-ordering.md), [ADR-0010](../adr/0010-canal-geometry-and-crs.md), [ADR-0016](../adr/0016-data-licensing-and-privacy.md), [03-streaming-design.md](../architecture/03-streaming-design.md)

## 1. Conclusions and Decisions (Summary First)

> **Status note:** No live measurements have been fabricated. Decisions below are **Pending** until
> `tools/analysis/analyze.py` has run over ≥ 7 consecutive days of live recordings and
> `tools/analysis/inspect_bsh.py` has run over one monthly BSH Kiel `.log` file.

| Decision | Candidate options | Current status | Evidence trigger |
| --- | --- | --- | --- |
| **Primary live source after 2027-01-01** | Open Waters `/v0` · Open Waters `/v1` · Own AIS-catcher receiver · REPLAY-only | **Pending** | Open Waters `/v0` canal coverage, non-AISHub upstream share, and post-Dec-31 continuity |
| **PR 09 (`NmeaSource`) priority & scope** | P0 BSH parser (semicolon-decoded, **not** raw NMEA) · P1 raw NMEA `!AIVDM` (only needed for own AIS-catcher receiver) | **Preliminary evidence ready** | Verified on BSH `2025-09-01` (399,764 lines): BSH is semicolon-delimited pre-decoded text covering Kiel-Holtenau + eastern ~15–20 km of canal (`0` Brunsbüttel reports). Finalize after full-month check + live run. |
| **Public demo fixture source (ADR-0016)** | BSH-derived (`dl-de/by-2-0`) + synthetic full-canal hybrid | **Preliminary evidence ready** | BSH covers Kiel-Holtenau locks densely (160 ships/day) but cannot cover Brunsbüttel or full 98 km transits alone; hybrid (BSH + synthetic full transits) is indicated. |
| **ADR-0003 status** | *Proposed* → *Accepted* (or amended) | **Proposed (awaiting evidence)** | Updated once the rows above are decided |

## 2. What Is Verified So Far vs What Remains to Be Measured

### Verified in Phase 1 (2026-12-21)

- **Recorder (`tools/recorder/recorder.mjs`):** smoke-tested against both a local mock WebSocket
  server (`npm run smoke-test`) and the live Open Waters `/v0` endpoint (`wss://ais.openwaters.io/v0/stream`,
  2026-12-21). Verified: `permessage-deflate` negotiation, `User-Agent` header accepted,
  subscription confirmed in < 1 s with `[lat, lon]` bounding box order and `FilterMessageTypes`,
  binary and text frame handling, clean `.jsonl.gz` rotation (append-safe RFC 1952 multi-member
  gzip), automatic reconnect after forced network drop, idle watchdog reconnect, durable
  `shutdown_complete` flush, and zero secret leakage across stdout, stderr, lifecycle logs, and
  recordings.
- **Preliminary live Open Waters `/v0` schema check (2.6-minute smoke sample, 379 frames):**
  - `MetaData.time_utc` is 100% present in Go format (`2026-12-21 17:24:06 +0000 UTC`).
  - **Upstream `source` field is absent on 100% of `/v0` frames** (because `/v0/stream` is frozen to
    `aisstream.io`'s legacy JSON schema). Evaluating upstream source distribution (`aishub` vs
    `aisstream` vs `peer:*` for ADR-0016) will require Open Waters `/v1/stream` if needed.
- **Analysis pipeline (`tools/analysis/`):** DuckDB SQL suite (`00_normalize_view.sql` through
  `08_lock_stationary_heatmap.sql`), `analyze.py`, and dual-format BSH inspector `inspect_bsh.py`
  verified end-to-end against synthetic data, the real 2.6-minute live Open Waters sample, and
  one real BSH Kiel day (`2025-09-01`, 399,764 lines).

### Remaining to measure (Phase 2 — 2026-12-21 to 2027-01-02)

- Run `openwaters` (and `aisstream`, if an existing key is available) continuously for ≥ 7
  consecutive days before 2026-12-31 23:59 UTC, and ideally keep `openwaters` running 48–72 h into
  January 2027 to observe the direct impact of aisstream disappearing as an upstream.
- Download one monthly BSH Kiel `.log` file (*"AIS-Daten zur Schiffsabgasmessung an der Messstation
  Kiel"*, `dl-de/by-2-0`) into `data/bsh-raw/` and run `inspect_bsh.py`.
- Paste the generated Markdown tables from `tools/analysis/output/report_tables.md` and
  `tools/analysis/output/bsh_report_tables.md` into Sections 4 and 5 below, update the Decision
  table in Section 1, copy sizing numbers into [03-streaming-design.md](../architecture/03-streaming-design.md),
  and update [ADR-0003](../adr/0003-ais-source-strategy.md) to *Accepted*.

## 3. Recording Setup and Methodology

- **Providers:**
  - `openwaters`: `wss://ais.openwaters.io/v0/stream` (personal token via `OPENWATERS_API_KEY`)
  - `aisstream`: `wss://stream.aisstream.io/v0/stream` (existing key via `AISSTREAM_API_KEY`, if available)
- **Bounding box (`[lat, lon]` corners):** `[[[53.80, 8.95], [54.50, 10.30]]]` (covers the entire
  Nord-Ostsee-Kanal plus the Elbe approach off Brunsbüttel and Kiel Fjord off Kiel-Holtenau).
- **Subscribed `FilterMessageTypes`:** `PositionReport`, `ShipStaticData`,
  `StandardClassBPositionReport`, `ExtendedClassBPositionReport`, `StaticDataReport`.
- **Storage format:** hourly rotated `recordings/<provider>/<provider>-YYYYMMDD-HH.jsonl.gz`
  (gitignored; never committed), each line `{receivedAt, provider, frame}`, plus
  `<provider>-lifecycle.jsonl` for uptime and gap tracking.
- **Reference boxes used in analysis:**
  - Canal rough box: lat `53.88..54.38`, lon `9.10..10.17`
  - Brunsbüttel lock area: lat `53.875..53.910`, lon `9.100..9.180`
  - Kiel-Holtenau lock area: lat `54.350..54.385`, lon `10.105..10.185`

## 4. Live Recording Evidence (Populate After ≥ 7 Days)

Run:

```powershell
tools/analysis/.venv/Scripts/python tools/analysis/analyze.py --recordings-dir recordings --output-dir tools/analysis/output
```

### 4.1 Uptime and Gap Log

_Pending ≥ 7-day recording run. Paste `Uptime & Gap Summary` from `tools/analysis/output/report_tables.md`._

### 4.2 Message Rates (mean, p99 per minute) and Frame Sizing

_Pending. Paste `Message Rates` and `Storage & Kafka Sizing Estimate` tables here, attach
`message_rate_timeseries.png` in the PR description, and copy the measured sizing numbers into
[03-streaming-design.md](../architecture/03-streaming-design.md) §2._

### 4.3 Unique MMSIs per Day and Canal Coverage

_Pending. Paste `Unique MMSIs per Day & Canal Coverage` table here._

### 4.4 Per-Vessel Inter-Report Gaps (Class A vs Class B)

_Pending. Paste `Per-Vessel Inter-Report Gaps` table here._

### 4.5 Exact Duplicate Rate (60 s) and Out-of-Order Rate

_Pending. Paste `Exact Duplicate Rate (60 s) & Out-of-Order Rate` table here._

### 4.6 `MetaData` Time Fields and Sentinel-Value Rates

_Pending. Paste `MetaData Time Fields & ITU-R M.1371 Sentinel Rates` table here. Confirm exact
`MetaData.time_utc` format and fraction within ADR-0008's ±5 min threshold._

### 4.7 Open Waters Upstream `source` Distribution

_Pending. Paste `Upstream Source Distribution` table here. Note whether `/v0` exposes `source` or
omits it (if absent on `/v0`, note whether `/v1` is required to comply with ADR-0016 attribution)._

### 4.8 Provider MMSI Overlap (`aisstream` vs `openwaters`)

_Pending. Paste `MMSI Overlap Between Providers` table here (if both providers ran in parallel)._

### 4.9 Stationary Heat Maps Near Brunsbüttel and Kiel-Holtenau Locks

_Pending. Attach `heatmap_brunsbuettel.png` and `heatmap_kiel_holtenau.png` to the PR and keep
`heatmap_stationary_points.geojson` as calibration input for `data/geo/kiel-canal.geojson` (PR 20)._

## 5. BSH Kiel AIS Archive Inspection (Verified on 2025-09-01 Sample)

Command run:

```powershell
tools/analysis/.venv/Scripts/python tools/analysis/inspect_bsh.py data/bsh-raw/ship_emissions_Kiel_AIS_shipdata_20250901.log --output-dir tools/analysis/output
```

- **Dataset downloaded:** `ship_emissions_Kiel_AIS_shipdata_20250901.log` (43.2 MB, 1 full UTC day from the monthly dataset *"AIS-Daten zur Schiffsabgasmessung an der Messstation Kiel 2025 09"*, `gdi.bsh.de`, `dl-de/by-2-0`).
- **Critical format discovery (overturns planning assumption for PR 09):**
  - BSH `.log` files are **NOT raw NMEA 0183 `!AIVDM` sentences**. All **399,764 lines** (100.0%) are **pre-decoded semicolon-delimited text logs** (`ISO-8859-1` encoding for `°`), with full UTC reception timestamps (`YYMMDD HHMMSS`), VHF channel (`(A)`/`(B)`), and AIS message type (`[1]`, `[3]`, `[5]`, `[18]`, `[24]`, etc.).
  - Redacted position line format (`[1]`, `[3]`, `[18]`, `[19]`):
    `<MMSI>;under way ;000°'; 0.0kt;54.366113N;10.143060E;107.5°;104°;41s; 250901 000000;serial#1(B)[1]`
  - **Architectural consequence for PR 09:** parsing BSH archives requires a lightweight semicolon-delimited parser (not a 6-bit NMEA binary decoder); raw `!AIVDM` decoding is only needed for local receivers (AIS-catcher).
- **Decode & volume summary (1 day):**
  - **399,764** lines decoded (**100.0%** parse rate); **306** unique MMSIs (**300** ship MMSIs: **146** Class A, **179** Class B; plus edge cases like `999999999` military/placeholder MMSI and `511°` / `128°'` sentinels).
  - Message types: Type 1 (`217,058`), Type 3 (`56,685`), Type 5 (`55,764`), Type 18 (`38,199`), Type 24 (`28,647`), Type 8 (`3,030`), Type 15 (`362`), Type 9 (`17`), Type 4 (`1`), Type 19 (`1`).
- **Spatial coverage by zone (2025-09-01, Ship MMSIs):**

| Zone | Position Reports | Unique Ship MMSIs |
| --- | --- | --- |
| Kiel Fjord | 290,626 | 287 |
| Kiel-Holtenau Locks | 122,476 | 160 |
| East Canal (km 75–98, Holtenau–Sehestedt) | 92,332 | 125 |
| Mid-Canal (km 40–75, Rendsburg) | 2 | 2 |
| West Canal (km 0–40, Brunsbüttel–Hochdonn) | 0 | 0 |
| Kiel Canal Rough Box (all) | 155,333 | 168 |
| Brunsbüttel Locks | 0 | 0 |

- **Westward reach drop-off inside the canal:** `53,247` reports west of Holtenau (`lon ≤ 10.14`), `7,220` at `lon ≤ 10.10` (~3 km west), `2,912` at `lon ≤ 10.00` (~10 km west, Landwehr), `95` at `lon ≤ 9.90` (~17 km west, Sehestedt), and `3` west of `9.85°E`.
- **Conclusion on BSH:** physically consistent with a single VHF antenna at the Kiel-Holtenau station (~15–20 km horizon). BSH provides **rich, real, licence-clean data for Kiel-Holtenau lock queues, lock transits, Kiel Fjord approaches, and eastern-canal traffic**, but **zero coverage of Rendsburg or Brunsbüttel**. Public demo fixtures will therefore need a **hybrid strategy** (pseudonymised BSH for Kiel-Holtenau + synthetic full-canal transits, unless a licence-clean live source covers the whole canal).

## 6. Shutdown Plan for 2027-01-01 and Private Data Retention Note

### Shutdown plan (2027-01-01)

1. **Before 2027-01-01 00:30 UTC:** stop the `aisstream` recorder cleanly via `SIGTERM`
   (`docker compose stop aisstream` or `Ctrl+C`) so the active `.jsonl.gz` stream flushes its gzip
   trailer cleanly and writes `shutdown_complete` to `aisstream-lifecycle.jsonl`.
2. **2027-01-01 to 2027-01-03 UTC:** keep the `openwaters` recorder running for 48–72 hours after
   the aisstream shutdown so we can compare pre-Jan-1 vs post-Jan-1 canal coverage directly in the
   same dataset, then stop `openwaters` cleanly via `SIGTERM`.
3. **Host cleanup:** remove the spike containers (`docker compose down`) and revoke or rotate any
   temporary host credentials.

### Private storage and retention note (ADR-0016)

- **Storage location:** archive `recordings/` to a private, encrypted local drive or a private cloud
  bucket with public access blocked. Raw recordings are excluded by `.gitignore` and must **never**
  be committed to git or published.
- **Data minimisation & retention:** raw recordings contain live MMSIs (including Class B leisure
  craft). They are retained strictly for spike analysis, geofence calibration (PR 20), and private
  backtesting, and will be deleted within **90 days** of recording completion (or immediately once
  calibration/backtesting finishes). Public repository fixtures will only be derived from
  licence-clean, pseudonymised sources per [ADR-0016](../adr/0016-data-licensing-and-privacy.md).
