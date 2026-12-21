# PR 02 AIS Coverage Analysis Tools

DuckDB SQL queries, Python report/chart generator, and a pure-Python BSH Kiel AIS NMEA `.log`
inspector for `spike/02-ais-coverage`.

## Setup

```powershell
cd tools/analysis
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 1. Analyse live recordings (`recordings/<provider>/*.jsonl.gz`)

```powershell
python tools/analysis/analyze.py --recordings-dir recordings --output-dir tools/analysis/output
```

Outputs written to `tools/analysis/output/` (gitignored):

- `report_tables.md` — Markdown tables for all required PR 02 metrics (copy directly into `docs/spikes/0001-ais-coverage.md`)
- `summary.json` — full machine-readable results
- `message_rate_timeseries.png` — messages/s over time per provider
- `heatmap_brunsbuettel.png` and `heatmap_kiel_holtenau.png` — stationary point (SOG ≤ 0.5 kn) heat maps near both locks
- `heatmap_stationary_points.geojson` — binned stationary coordinates for geofence calibration in PR 20

The underlying SQL queries live in `tools/analysis/queries/` (`00_normalize_view.sql` through
`08_lock_stationary_heatmap.sql`) and can also be inspected or run directly in the DuckDB CLI.

## 2. Inspect one month of the BSH Kiel AIS archive

Download one monthly `.log` file from the BSH open-data catalogue (Geoportal.de / GeoSeaPortal,
search *"AIS-Daten zur Schiffsabgasmessung an der Messstation Kiel"*, licence `dl-de/by-2-0`) into
`data/bsh-raw/` (gitignored), then run:

```powershell
python tools/analysis/inspect_bsh.py data/bsh-raw --output-dir tools/analysis/output
```

This reports the exact `.log` line/timestamp format (needed for PR 09), checksum & decode success
rates, message type breakdown, unique Class A/B MMSIs, spatial coverage across Kiel Fjord,
Kiel-Holtenau locks, mid-canal (Rendsburg), and Brunsbüttel, and writes `bsh_coverage_map.png`.

## 3. Run the verification suite (synthetic data)

```powershell
python tools/analysis/verify_analysis.py
```
