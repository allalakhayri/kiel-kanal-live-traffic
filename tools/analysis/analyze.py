#!/usr/bin/env python3
"""PR 02 AIS Coverage Analysis Runner (DuckDB + Matplotlib).

Executes the SQL queries in tools/analysis/queries/ over hourly rotated
.jsonl.gz recordings produced by tools/recorder/, summarizes lifecycle logs
(uptime & gaps), computes Kafka/storage sizing numbers, and writes:
  - report_tables.md            (Markdown tables ready for docs/spikes/0001-ais-coverage.md)
  - summary.json                (machine-readable results)
  - message_rate_timeseries.png (messages/s over time per provider)
  - heatmap_brunsbuettel.png    (stationary vessel heat map near Brunsbüttel locks)
  - heatmap_kiel_holtenau.png   (stationary vessel heat map near Kiel-Holtenau locks)
  - heatmap_stationary_points.geojson (for geofence calibration in PR 20)
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

QUERIES_DIR = Path(__file__).resolve().parent / "queries"

QUERY_SPECS = [
    ("message_rates", "01_message_rates.sql", "Message Rates (mean & p99 msg/s) and Frame Sizes"),
    ("mmsi_and_canal_coverage", "02_mmsi_and_canal_coverage.sql", "Unique MMSIs per Day & Canal Coverage"),
    ("inter_report_gaps", "03_inter_report_gaps.sql", "Per-Vessel Inter-Report Gaps (seconds)"),
    ("duplicates_and_ordering", "04_duplicates_and_ordering.sql", "Exact Duplicate Rate (60 s) & Out-of-Order Rate"),
    ("metadata_time_and_sentinels", "05_metadata_time_and_sentinels.sql", "MetaData Time Fields & ITU-R M.1371 Sentinel Rates"),
    ("upstream_sources", "06_upstream_sources.sql", "Upstream Source Distribution (Open Waters /v0)"),
    ("provider_overlap", "07_provider_overlap.sql", "MMSI Overlap Between Providers"),
    ("lock_stationary_heatmap", "08_lock_stationary_heatmap.sql", "Stationary Points Near Both Locks (Top Bins)"),
]


def parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def summarize_lifecycle_logs(recordings_dir: Path) -> list[dict[str, Any]]:
    summaries: list[dict[str, Any]] = []
    for log_path in sorted(recordings_dir.rglob("*-lifecycle.jsonl")):
        events = []
        with log_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        if not events:
            continue

        provider = events[0].get("provider", log_path.parent.name)
        start_ts = parse_iso(events[0]["ts"])
        end_ts = parse_iso(events[-1]["ts"])
        total_span_sec = max((end_ts - start_ts).total_seconds(), 0.0)

        connected_since: datetime | None = None
        disconnected_since: datetime | None = None
        connected_sec = 0.0
        disconnects = 0
        watchdog_trips = 0
        auth_errors = 0
        gaps_over_60s: list[dict[str, Any]] = []

        for ev in events:
            et = ev.get("event")
            ts = parse_iso(ev["ts"])
            if et == "connected":
                if disconnected_since is not None:
                    gap_sec = (ts - disconnected_since).total_seconds()
                    if gap_sec > 60.0:
                        gaps_over_60s.append(
                            {
                                "from": disconnected_since.isoformat(),
                                "to": ts.isoformat(),
                                "duration_sec": round(gap_sec, 1),
                            }
                        )
                    disconnected_since = None
                connected_since = ts
            elif et in ("disconnected", "shutdown_start"):
                if connected_since is not None:
                    connected_sec += max((ts - connected_since).total_seconds(), 0.0)
                    connected_since = None
                if et == "disconnected":
                    disconnects += 1
                    disconnected_since = ts
            elif et == "watchdog_timeout":
                watchdog_trips += 1
            elif et == "provider_error" and ev.get("isAuth"):
                auth_errors += 1

        if connected_since is not None:
            connected_sec += max((end_ts - connected_since).total_seconds(), 0.0)

        uptime_pct = (100.0 * connected_sec / total_span_sec) if total_span_sec > 0 else 0.0
        summaries.append(
            {
                "provider": provider,
                "log_file": str(log_path),
                "first_event_utc": start_ts.isoformat(),
                "last_event_utc": end_ts.isoformat(),
                "span_hours": round(total_span_sec / 3600.0, 2),
                "connected_hours": round(connected_sec / 3600.0, 2),
                "uptime_pct": round(uptime_pct, 2),
                "disconnects": disconnects,
                "watchdog_trips": watchdog_trips,
                "auth_errors": auth_errors,
                "gaps_over_60s_count": len(gaps_over_60s),
                "gaps_over_60s": gaps_over_60s[:20],
            }
        )
    return summaries


def compute_storage_sizing(
    con: duckdb.DuckDBPyConnection, recordings_dir: Path
) -> list[dict[str, Any]]:
    disk_bytes_by_provider: dict[str, int] = {}
    for gz in recordings_dir.rglob("*.jsonl.gz"):
        prov = gz.parent.name.lower()
        disk_bytes_by_provider[prov] = disk_bytes_by_provider.get(prov, 0) + gz.stat().st_size

    rows = con.execute(
        """
        SELECT
          provider,
          COUNT(*) AS total_frames,
          MIN(received_at) AS first_ts,
          MAX(received_at) AS last_ts,
          GREATEST(EPOCH(MAX(received_at) - MIN(received_at)), 1.0) AS span_sec,
          SUM(frame_bytes) AS raw_frame_bytes
        FROM ais_flat
        WHERE received_at IS NOT NULL
        GROUP BY 1
        ORDER BY 1
        """
    ).fetchall()

    results = []
    for provider, total_frames, first_ts, last_ts, span_sec, raw_bytes in rows:
        days = max(span_sec / 86400.0, 1.0 / 86400.0)
        gz_bytes = disk_bytes_by_provider.get(provider, 0)
        raw_gb_per_day = (raw_bytes / days) / (1024**3)
        gz_gb_per_day = (gz_bytes / days) / (1024**3) if gz_bytes else raw_gb_per_day * 0.25
        # zstd on repetitive AIS JSON typically matches or beats gzip by ~10-20%
        est_zstd_7d_gb = gz_gb_per_day * 0.9 * 7.0
        results.append(
            {
                "provider": provider,
                "total_frames": int(total_frames),
                "span_hours": round(span_sec / 3600.0, 2),
                "mean_msg_per_sec_overall": round(total_frames / span_sec, 4),
                "mean_frame_bytes": round(raw_bytes / max(total_frames, 1), 1),
                "disk_gzip_mb": round(gz_bytes / (1024**2), 2),
                "projected_raw_gb_per_day": round(raw_gb_per_day, 4),
                "projected_gzip_gb_per_day": round(gz_gb_per_day, 4),
                "projected_kafka_zstd_7d_gb": round(est_zstd_7d_gb, 4),
            }
        )
    return results


def to_markdown_table(columns: list[str], rows: list[tuple[Any, ...]], max_rows: int = 50) -> str:
    if not rows:
        return "_No rows returned._\n"
    shown = rows[:max_rows]
    lines = [
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join(["---"] * len(columns)) + " |",
    ]
    for row in shown:
        formatted = []
        for val in row:
            if val is None:
                formatted.append("—")
            else:
                formatted.append(str(val).replace("|", "\\|"))
        lines.append("| " + " | ".join(formatted) + " |")
    if len(rows) > max_rows:
        lines.append(f"\n_Showing top {max_rows} of {len(rows)} rows (see `summary.json` for full data)._")
    return "\n".join(lines) + "\n"


def plot_message_rates(con: duckdb.DuckDBPyConnection, out_path: Path) -> None:
    rows = con.execute(
        """
        SELECT
          provider,
          DATE_TRUNC('minute', received_at) AS minute_utc,
          COUNT(*) / 60.0 AS msg_per_sec
        FROM ais_flat
        WHERE received_at IS NOT NULL
        GROUP BY 1, 2
        ORDER BY 1, 2
        """
    ).fetchall()
    if not rows:
        return

    by_provider: dict[str, tuple[list[datetime], list[float]]] = {}
    for prov, minute_ts, rate in rows:
        xs, ys = by_provider.setdefault(prov, ([], []))
        xs.append(minute_ts)
        ys.append(float(rate))

    fig, ax = plt.subplots(figsize=(10, 4.5), dpi=140)
    for prov, (xs, ys) in sorted(by_provider.items()):
        ax.plot(xs, ys, label=prov, linewidth=1.3, alpha=0.9)
    ax.set_title("Kiel Canal Bounding Box — AIS Message Rate (msg/s, 1-minute buckets)")
    ax.set_xlabel("Time (UTC)")
    ax.set_ylabel("Messages / second")
    ax.grid(True, alpha=0.3)
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def plot_lock_heatmap(
    points: list[tuple[float, float, int]],
    title: str,
    extent: tuple[float, float, float, float],
    lock_marker: tuple[float, float, str],
    out_path: Path,
) -> None:
    lon_min, lon_max, lat_min, lat_max = extent
    fig, ax = plt.subplots(figsize=(7.5, 6.0), dpi=140)

    if points:
        lons = np.array([p[1] for p in points], dtype=float)
        lats = np.array([p[0] for p in points], dtype=float)
        weights = np.array([p[2] for p in points], dtype=float)
        hist, xedges, yedges = np.histogram2d(
            lons,
            lats,
            bins=[60, 50],
            range=[[lon_min, lon_max], [lat_min, lat_max]],
            weights=weights,
        )
        # Log scale makes both heavy wait areas and smaller anchorages visible
        img = np.log1p(hist.T)
        pcm = ax.pcolormesh(xedges, yedges, img, cmap="inferno", shading="auto")
        cbar = fig.colorbar(pcm, ax=ax)
        cbar.set_label("log(1 + stationary AIS reports)")
    else:
        ax.text(
            0.5,
            0.5,
            "No stationary points (SOG <= 0.5 kn) in this area",
            ha="center",
            va="center",
            transform=ax.transAxes,
        )

    mlat, mlon, mlabel = lock_marker
    ax.scatter([mlon], [mlat], marker="x", color="cyan", s=80, linewidths=2, label=mlabel)
    ax.set_xlim(lon_min, lon_max)
    ax.set_ylim(lat_min, lat_max)
    ax.set_title(title)
    ax.set_xlabel("Longitude (°E)")
    ax.set_ylabel("Latitude (°N)")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="upper right")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def export_heatmap_geojson(
    rows: list[tuple[Any, ...]], out_path: Path
) -> None:
    features = []
    for lock_area, provider, lat_bin, lon_bin, stationary_points, unique_vessels in rows:
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [float(lon_bin), float(lat_bin)]},
                "properties": {
                    "lockArea": lock_area,
                    "provider": provider,
                    "stationaryPoints": int(stationary_points),
                    "uniqueVessels": int(unique_vessels),
                },
            }
        )
    out_path.write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, indent=2),
        encoding="utf-8",
    )


def run_analysis(recordings_dir: Path, output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    gz_files = sorted(str(p.resolve()) for p in recordings_dir.rglob("*.jsonl.gz"))
    if not gz_files:
        raise FileNotFoundError(
            f"No .jsonl.gz recording files found under {recordings_dir}. "
            "Run tools/recorder first or pass --recordings-dir."
        )

    con = duckdb.connect(database=":memory:")
    # DuckDB DDL (CREATE VIEW) does not accept prepared parameters, so format
    # the file list as SQL string literals with single-quote escaping.
    files_sql = ", ".join(
        "'" + Path(p).as_posix().replace("'", "''") + "'" for p in gz_files
    )
    con.execute(
        f"""
        CREATE VIEW raw_lines AS
        SELECT receivedAt, provider, frame
        FROM read_json(
          [{files_sql}],
          format = 'newline_delimited',
          columns = {{receivedAt: 'VARCHAR', provider: 'VARCHAR', frame: 'JSON'}},
          ignore_errors = true
        )
        """
    )
    con.execute((QUERIES_DIR / "00_normalize_view.sql").read_text(encoding="utf-8"))

    summary: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "recordings_dir": str(recordings_dir),
        "recording_file_count": len(gz_files),
        "lifecycle": summarize_lifecycle_logs(recordings_dir),
        "storage_sizing": compute_storage_sizing(con, recordings_dir),
        "queries": {},
    }

    md_sections = [
        "# PR 02 AIS Coverage Analysis Output",
        "",
        f"- **Files analysed:** {len(gz_files)} `.jsonl.gz` files under `{recordings_dir}`",
        "",
    ]

    # Lifecycle summary table
    if summary["lifecycle"]:
        lc_cols = [
            "provider",
            "span_hours",
            "connected_hours",
            "uptime_pct",
            "disconnects",
            "watchdog_trips",
            "auth_errors",
            "gaps_over_60s_count",
        ]
        lc_rows = [tuple(item[c] for c in lc_cols) for item in summary["lifecycle"]]
        md_sections.extend(["## Uptime & Gap Summary (from lifecycle logs)", "", to_markdown_table(lc_cols, lc_rows)])

    # Storage sizing table
    if summary["storage_sizing"]:
        sz_cols = [
            "provider",
            "total_frames",
            "span_hours",
            "mean_msg_per_sec_overall",
            "mean_frame_bytes",
            "disk_gzip_mb",
            "projected_raw_gb_per_day",
            "projected_kafka_zstd_7d_gb",
        ]
        sz_rows = [tuple(item[c] for c in sz_cols) for item in summary["storage_sizing"]]
        md_sections.extend(["## Storage & Kafka Sizing Estimate", "", to_markdown_table(sz_cols, sz_rows)])

    heatmap_rows: list[tuple[Any, ...]] = []
    for key, filename, title in QUERY_SPECS:
        sql = (QUERIES_DIR / filename).read_text(encoding="utf-8")
        rel = con.execute(sql)
        cols = [d[0] for d in rel.description]
        rows = rel.fetchall()
        summary["queries"][key] = {
            "columns": cols,
            "rows": [[str(v) if not isinstance(v, (int, float, bool, type(None))) else v for v in r] for r in rows],
        }
        if key == "lock_stationary_heatmap":
            heatmap_rows = rows
        md_sections.extend([f"## {title}", "", to_markdown_table(cols, rows)])

    # Charts & GeoJSON
    plot_message_rates(con, output_dir / "message_rate_timeseries.png")

    brb_pts = [(float(r[2]), float(r[3]), int(r[4])) for r in heatmap_rows if r[0] == "BRUNSBUETTEL"]
    hol_pts = [(float(r[2]), float(r[3]), int(r[4])) for r in heatmap_rows if r[0] == "KIEL_HOLTENAU"]

    plot_lock_heatmap(
        brb_pts,
        "Brunsbüttel Lock Area — Stationary AIS Reports (SOG ≤ 0.5 kn)",
        extent=(9.100, 9.180, 53.875, 53.910),
        lock_marker=(53.8902, 9.1398, "Brunsbüttel locks (approx)"),
        out_path=output_dir / "heatmap_brunsbuettel.png",
    )
    plot_lock_heatmap(
        hol_pts,
        "Kiel-Holtenau Lock Area — Stationary AIS Reports (SOG ≤ 0.5 kn)",
        extent=(10.105, 10.185, 54.350, 54.385),
        lock_marker=(54.3672, 10.1455, "Kiel-Holtenau locks (approx)"),
        out_path=output_dir / "heatmap_kiel_holtenau.png",
    )
    export_heatmap_geojson(heatmap_rows, output_dir / "heatmap_stationary_points.geojson")

    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    (output_dir / "report_tables.md").write_text("\n".join(md_sections), encoding="utf-8")
    con.close()
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyse PR 02 AIS spike recordings with DuckDB.")
    parser.add_argument(
        "--recordings-dir",
        type=Path,
        default=Path("recordings"),
        help="Directory containing provider subdirectories with .jsonl.gz files (default: recordings)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("tools/analysis/output"),
        help="Directory where summary.json, report_tables.md and PNG/GeoJSON outputs are written",
    )
    args = parser.parse_args()
    summary = run_analysis(args.recordings_dir, args.output_dir)
    print(
        f"Analysis complete: {summary['recording_file_count']} files processed -> "
        f"{args.output_dir / 'report_tables.md'}"
    )


if __name__ == "__main__":
    main()
