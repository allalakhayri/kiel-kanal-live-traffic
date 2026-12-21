#!/usr/bin/env python3
"""BSH Kiel AIS Archive (.log) Inspector for PR 02.

Supports BOTH:
  1. BSH Kiel semicolon-delimited pre-decoded logs (verified real format on 2026-12-21):
     `MMSI;nav_status;rot;sog_kt;latN/S;lonE/W;cog;hdg;utc_s; YYMMDD HHMMSS;serial#1(A|B)[type]`
  2. Raw NMEA 0183 !AIVDM / !AIVDO logs (multi-fragment reassembly + ITU-R M.1371 6-bit decoder
     for types 1, 2, 3, 5, 18, 19, 24 — useful for AIS-catcher or raw NMEA archives).

Answers two PR 02 / PR 09 questions:
  1. What exact line/timestamp format do BSH Kiel .log files use?
  2. Does the BSH Kiel receiver cover the Kiel-Holtenau locks, the Kiel Canal
     corridor, and/or Brunsbüttel? (Decides PR 09 priority and fixture strategy.)
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

AIVDM_RE = re.compile(r"([!$](?:AI|AB|BS|SA)VD[MO],[^*\r\n]+)\*([0-9A-Fa-f]{2})")
TAG_BLOCK_RE = re.compile(r"\\([^\\]+)\\")
BSH_TAIL_RE = re.compile(r"serial#\d+\(([AB?])\)\[(\d+)\]$")
COORD_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([NSEW])\s*$")
NUM_RE = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")

# Rough reference boxes (same coordinates as DuckDB queries)
BOX_KIEL_FJORD = (54.30, 54.50, 10.12, 10.35)
BOX_HOLTENAU = (54.350, 54.385, 10.105, 10.185)
BOX_EAST_CANAL = (54.31, 54.38, 9.85, 10.15)      # Holtenau -> Sehestedt (~km 75–98)
BOX_MID_CANAL = (54.18, 54.35, 9.45, 9.85)        # Rendsburg area (~km 40–75)
BOX_WEST_CANAL = (53.88, 54.18, 9.10, 9.45)       # Brunsbüttel -> Hochdonn (~km 0–40)
BOX_CANAL_ROUGH = (53.88, 54.38, 9.10, 10.17)
BOX_BRUNSBUETTEL = (53.875, 53.910, 9.100, 9.180)


def in_box(lat: float, lon: float, box: tuple[float, float, float, float]) -> bool:
    lat_min, lat_max, lon_min, lon_max = box
    return lat_min <= lat <= lat_max and lon_min <= lon <= lon_max


def parse_hemisphere_coord(token: str, pos_hemi: str, neg_hemi: str) -> float | None:
    m = COORD_RE.match(token)
    if not m:
        return None
    val = float(m.group(1))
    hemi = m.group(2)
    if hemi == pos_hemi:
        return val
    if hemi == neg_hemi:
        return -val
    return None


def parse_float_prefix(token: str) -> float | None:
    m = NUM_RE.search(token)
    return float(m.group(0)) if m else None


def parse_bsh_semicolon_line(line: str) -> tuple[dict[str, Any], str] | None:
    """Parse one BSH pre-decoded semicolon-delimited AIS log line."""
    parts = line.split(";")
    if len(parts) < 4:
        return None
    tail_m = BSH_TAIL_RE.search(parts[-1].strip())
    if not tail_m:
        return None

    channel = tail_m.group(1)
    msg_type = int(tail_m.group(2))
    mmsi = parts[0].strip()

    if msg_type in (1, 2, 3, 18, 19) and len(parts) >= 11:
        sog = parse_float_prefix(parts[3])
        lat = parse_hemisphere_coord(parts[4], "N", "S")
        lon = parse_hemisphere_coord(parts[5], "E", "W")
        cog = parse_float_prefix(parts[6])
        hdg = parse_float_prefix(parts[7])
        return (
            {
                "msg_type": msg_type,
                "ais_class": "A" if msg_type in (1, 2, 3) else "B",
                "is_position": True,
                "mmsi": mmsi,
                "lat": None if (lat is None or abs(lat - 91.0) < 0.001) else lat,
                "lon": None if (lon is None or abs(lon - 181.0) < 0.001) else lon,
                "sog": None if (sog is None or abs(sog - 102.3) < 0.05) else sog,
                "cog": None if (cog is None or abs(cog - 360.0) < 0.05) else cog,
                "heading": None if (hdg is None or int(hdg) == 511) else int(hdg),
                "nav_status": parts[1].strip(),
                "timestamp_raw": parts[-2].strip(),
            },
            channel,
        )

    if msg_type in (5, 24):
        return (
            {
                "msg_type": msg_type,
                "ais_class": "A" if msg_type == 5 else "B",
                "is_position": False,
                "mmsi": mmsi,
                "timestamp_raw": parts[-2].strip(),
            },
            channel,
        )

    return (
        {
            "msg_type": msg_type,
            "ais_class": "OTHER",
            "is_position": False,
            "mmsi": mmsi,
            "timestamp_raw": parts[-2].strip() if len(parts) >= 2 else "",
        },
        channel,
    )


def verify_checksum(body: str, expected_hex: str) -> bool:
    cs = 0
    for ch in body[1:]:
        cs ^= ord(ch)
    return cs == int(expected_hex, 16)


def payload_to_bits(payload: str, fill_bits: int) -> str:
    bits: list[str] = []
    for ch in payload:
        val = ord(ch) - 48
        if val > 40:
            val -= 8
        if val < 0 or val > 63:
            raise ValueError(f"Invalid 6-bit armor char: {ch!r}")
        bits.append(f"{val:06b}")
    joined = "".join(bits)
    return joined[:-fill_bits] if fill_bits > 0 else joined


def get_uint(bits: str, start: int, length: int) -> int:
    return int(bits[start : start + length], 2)


def get_sint(bits: str, start: int, length: int) -> int:
    val = int(bits[start : start + length], 2)
    if val & (1 << (length - 1)):
        val -= 1 << length
    return val


def decode_ais_payload(bits: str) -> dict[str, Any] | None:
    if len(bits) < 38:
        return None
    msg_type = get_uint(bits, 0, 6)
    mmsi = f"{get_uint(bits, 8, 30):09d}"

    if msg_type in (1, 2, 3):
        if len(bits) < 168:
            return None
        sog = get_uint(bits, 50, 10) / 10.0
        lon = get_sint(bits, 61, 28) / 600000.0
        lat = get_sint(bits, 89, 27) / 600000.0
        cog = get_uint(bits, 116, 12) / 10.0
        heading = get_uint(bits, 128, 9)
        return {
            "msg_type": msg_type,
            "ais_class": "A",
            "is_position": True,
            "mmsi": mmsi,
            "lat": None if abs(lat - 91.0) < 0.001 else lat,
            "lon": None if abs(lon - 181.0) < 0.001 else lon,
            "sog": None if abs(sog - 102.3) < 0.05 else sog,
            "cog": None if abs(cog - 360.0) < 0.05 else cog,
            "heading": None if heading == 511 else heading,
        }

    if msg_type in (18, 19):
        min_len = 168 if msg_type == 18 else 312
        if len(bits) < min_len:
            return None
        sog = get_uint(bits, 46, 10) / 10.0
        lon = get_sint(bits, 57, 28) / 600000.0
        lat = get_sint(bits, 85, 27) / 600000.0
        cog = get_uint(bits, 112, 12) / 10.0
        heading = get_uint(bits, 124, 9)
        return {
            "msg_type": msg_type,
            "ais_class": "B",
            "is_position": True,
            "mmsi": mmsi,
            "lat": None if abs(lat - 91.0) < 0.001 else lat,
            "lon": None if abs(lon - 181.0) < 0.001 else lon,
            "sog": None if abs(sog - 102.3) < 0.05 else sog,
            "cog": None if abs(cog - 360.0) < 0.05 else cog,
            "heading": None if heading == 511 else heading,
        }

    if msg_type in (5, 24):
        return {
            "msg_type": msg_type,
            "ais_class": "A" if msg_type == 5 else "B",
            "is_position": False,
            "mmsi": mmsi,
        }

    return {"msg_type": msg_type, "ais_class": "OTHER", "is_position": False, "mmsi": mmsi}


def open_text_file(path: Path):
    # BSH semicolon logs use ISO-8859-1 / Latin-1 for the '°' degree symbol.
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="latin-1", errors="replace")
    return path.open("r", encoding="latin-1", errors="replace")


def classify_nmea_prefix(line: str, match_start: int) -> str:
    prefix = line[:match_start].strip()
    if not prefix:
        return "nmea_bare"
    if TAG_BLOCK_RE.search(prefix):
        return "nmea_v4_tag_block"
    if re.match(r"^\d{4}-\d{2}-\d{2}", prefix):
        return "nmea_iso_date_prefix"
    if re.match(r"^\d{10}(\.\d+)?$", prefix):
        return "nmea_unix_epoch_prefix"
    return "nmea_custom_prefix"


def is_ship_mmsi(mmsi: str) -> bool:
    return len(mmsi) == 9 and mmsi.isdigit() and "2" <= mmsi[0] <= "7"


def inspect_bsh_files(paths: list[Path], output_dir: Path, max_lines: int | None = None) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)

    total_lines = 0
    matched_nmea = 0
    matched_bsh_semicolon = 0
    checksum_valid = 0
    checksum_invalid = 0
    decode_errors = 0
    decoded_messages = 0

    line_formats: Counter[str] = Counter()
    msg_types: Counter[int] = Counter()
    channels: Counter[str] = Counter()
    sample_formats: dict[str, str] = {}

    mmsis_all: set[str] = set()
    mmsis_ships: set[str] = set()
    mmsis_class_a: set[str] = set()
    mmsis_class_b: set[str] = set()
    mmsis_fjord: set[str] = set()
    mmsis_holtenau: set[str] = set()
    mmsis_east_canal: set[str] = set()
    mmsis_mid_canal: set[str] = set()
    mmsis_west_canal: set[str] = set()
    mmsis_canal: set[str] = set()
    mmsis_brunsbuettel: set[str] = set()

    pos_counts: Counter[str] = Counter()
    coords_sample: list[tuple[float, float]] = []
    frag_buf: dict[tuple[str, str, int], dict[int, tuple[str, int]]] = {}

    def record_decoded(msg: dict[str, Any]) -> None:
        nonlocal decoded_messages
        decoded_messages += 1
        msg_types[msg["msg_type"]] += 1
        mmsi = msg["mmsi"]
        mmsis_all.add(mmsi)
        ship = is_ship_mmsi(mmsi)
        if ship:
            mmsis_ships.add(mmsi)
            if msg["ais_class"] == "A":
                mmsis_class_a.add(mmsi)
            elif msg["ais_class"] == "B":
                mmsis_class_b.add(mmsi)

        if msg.get("is_position") and msg["lat"] is not None and msg["lon"] is not None:
            lat, lon = msg["lat"], msg["lon"]
            if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                pos_counts["valid_positions"] += 1
                if len(coords_sample) < 400_000:
                    coords_sample.append((lat, lon))
                if in_box(lat, lon, BOX_KIEL_FJORD):
                    pos_counts["kiel_fjord"] += 1
                    if ship:
                        mmsis_fjord.add(mmsi)
                if in_box(lat, lon, BOX_HOLTENAU):
                    pos_counts["kiel_holtenau_locks"] += 1
                    if ship:
                        mmsis_holtenau.add(mmsi)
                if in_box(lat, lon, BOX_EAST_CANAL):
                    pos_counts["east_canal_km75_98"] += 1
                    if ship:
                        mmsis_east_canal.add(mmsi)
                if in_box(lat, lon, BOX_MID_CANAL):
                    pos_counts["mid_canal_rendsburg_km40_75"] += 1
                    if ship:
                        mmsis_mid_canal.add(mmsi)
                if in_box(lat, lon, BOX_WEST_CANAL):
                    pos_counts["west_canal_km0_40"] += 1
                    if ship:
                        mmsis_west_canal.add(mmsi)
                if in_box(lat, lon, BOX_CANAL_ROUGH):
                    pos_counts["canal_rough_box"] += 1
                    if ship:
                        mmsis_canal.add(mmsi)
                if in_box(lat, lon, BOX_BRUNSBUETTEL):
                    pos_counts["brunsbuettel_locks"] += 1
                    if ship:
                        mmsis_brunsbuettel.add(mmsi)

    for p in paths:
        with open_text_file(p) as fh:
            for raw_line in fh:
                if max_lines is not None and total_lines >= max_lines:
                    break
                total_lines += 1
                line = raw_line.strip()
                if not line:
                    continue

                # 1. Try real BSH semicolon-delimited pre-decoded format first
                bsh_parsed = parse_bsh_semicolon_line(line)
                if bsh_parsed is not None:
                    msg, ch = bsh_parsed
                    matched_bsh_semicolon += 1
                    line_formats["bsh_semicolon_decoded"] += 1
                    channels[ch] += 1
                    if "bsh_semicolon_decoded" not in sample_formats:
                        parts = line.split(";")
                        parts[0] = "<MMSI>"
                        sample_formats["bsh_semicolon_decoded"] = ";".join(parts)
                    record_decoded(msg)
                    continue

                # 2. Fallback: raw NMEA 0183 !AIVDM / !AIVDO format
                m = AIVDM_RE.search(line)
                if not m:
                    line_formats["unrecognized_line"] += 1
                    continue

                matched_nmea += 1
                fmt = classify_nmea_prefix(line, m.start())
                line_formats[fmt] += 1
                if fmt not in sample_formats:
                    sample_formats[fmt] = f"{line[:m.start()]}<AIVDM_SENTENCE>"

                body, csum = m.group(1), m.group(2)
                if not verify_checksum(body, csum):
                    checksum_invalid += 1
                    continue
                checksum_valid += 1

                fields = body.split(",")
                if len(fields) < 7:
                    decode_errors += 1
                    continue

                try:
                    frag_count = int(fields[1])
                    frag_num = int(fields[2])
                    seq_id = fields[3]
                    channel = fields[4] or "?"
                    payload = fields[5]
                    fill_bits = int(fields[6])
                except ValueError:
                    decode_errors += 1
                    continue

                channels[channel] += 1

                if frag_count == 1:
                    full_payload = payload
                    final_fill = fill_bits
                else:
                    key = (channel, seq_id, frag_count)
                    parts = frag_buf.setdefault(key, {})
                    parts[frag_num] = (payload, fill_bits)
                    if len(parts) < frag_count:
                        continue
                    try:
                        full_payload = "".join(parts[i][0] for i in range(1, frag_count + 1))
                        final_fill = parts[frag_count][1]
                    except KeyError:
                        frag_buf.pop(key, None)
                        decode_errors += 1
                        continue
                    frag_buf.pop(key, None)

                try:
                    bits = payload_to_bits(full_payload, final_fill)
                    msg = decode_ais_payload(bits)
                except ValueError:
                    decode_errors += 1
                    continue

                if msg is None:
                    decode_errors += 1
                    continue

                record_decoded(msg)

    bounds: dict[str, float | None] = {
        "lat_min": None,
        "lat_p05": None,
        "lat_p50": None,
        "lat_p95": None,
        "lat_max": None,
        "lon_min": None,
        "lon_p05": None,
        "lon_p50": None,
        "lon_p95": None,
        "lon_max": None,
    }
    if coords_sample:
        lats = np.array([c[0] for c in coords_sample])
        lons = np.array([c[1] for c in coords_sample])
        bounds = {
            "lat_min": round(float(np.min(lats)), 4),
            "lat_p05": round(float(np.percentile(lats, 5)), 4),
            "lat_p50": round(float(np.percentile(lats, 50)), 4),
            "lat_p95": round(float(np.percentile(lats, 95)), 4),
            "lat_max": round(float(np.max(lats)), 4),
            "lon_min": round(float(np.min(lons)), 4),
            "lon_p05": round(float(np.percentile(lons, 5)), 4),
            "lon_p50": round(float(np.percentile(lons, 50)), 4),
            "lon_p95": round(float(np.percentile(lons, 95)), 4),
            "lon_max": round(float(np.max(lons)), 4),
        }

        fig, ax = plt.subplots(figsize=(10, 5.5), dpi=140)
        hist, xedges, yedges = np.histogram2d(
            lons,
            lats,
            bins=[140, 80],
            range=[[8.95, 10.60], [53.80, 54.65]],
        )
        pcm = ax.pcolormesh(xedges, yedges, np.log1p(hist.T), cmap="viridis", shading="auto")
        fig.colorbar(pcm, ax=ax, label="log(1 + BSH AIS position reports)")
        ax.scatter(
            [9.1398, 9.6650, 10.1455],
            [53.8902, 54.2940, 54.3672],
            color="red",
            marker="x",
            s=75,
            linewidths=2,
            label="Brunsbüttel / Rendsburg / Kiel-Holtenau",
        )
        ax.set_title("BSH Kiel AIS Archive — Spatial Coverage (Kiel Canal + Kiel Fjord)")
        ax.set_xlabel("Longitude (°E)")
        ax.set_ylabel("Latitude (°N)")
        ax.grid(True, alpha=0.25)
        ax.legend(loc="lower right")
        fig.tight_layout()
        fig.savefig(output_dir / "bsh_coverage_map.png")
        plt.close(fig)

    decode_rate = (
        round(100.0 * decoded_messages / max(decoded_messages + decode_errors + checksum_invalid, 1), 2)
        if (decoded_messages + decode_errors + checksum_invalid) > 0
        else 0.0
    )

    summary = {
        "files_inspected": [str(p) for p in paths],
        "total_lines": total_lines,
        "matched_bsh_semicolon": matched_bsh_semicolon,
        "matched_aivdm_sentences": matched_nmea,
        "checksum_valid": checksum_valid,
        "checksum_invalid": checksum_invalid,
        "decoded_messages": decoded_messages,
        "decode_errors": decode_errors,
        "decode_success_rate_pct": decode_rate,
        "incomplete_fragment_groups": len(frag_buf),
        "line_formats": dict(line_formats),
        "sample_line_formats": sample_formats,
        "channels": dict(channels),
        "message_types": {str(k): v for k, v in sorted(msg_types.items())},
        "unique_mmsis": {
            "total": len(mmsis_all),
            "ship_mmsis": len(mmsis_ships),
            "class_a_ships": len(mmsis_class_a),
            "class_b_ships": len(mmsis_class_b),
        },
        "spatial_coverage": {
            "bounds": bounds,
            "positions": dict(pos_counts),
            "unique_mmsis_by_zone": {
                "kiel_fjord": len(mmsis_fjord),
                "kiel_holtenau_locks": len(mmsis_holtenau),
                "east_canal_km75_98": len(mmsis_east_canal),
                "mid_canal_rendsburg_km40_75": len(mmsis_mid_canal),
                "west_canal_km0_40": len(mmsis_west_canal),
                "canal_rough_box": len(mmsis_canal),
                "brunsbuettel_locks": len(mmsis_brunsbuettel),
            },
        },
    }

    (output_dir / "bsh_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    md = [
        "# BSH Kiel AIS Archive Inspection Summary",
        "",
        f"- **Files inspected:** {len(paths)}",
        f"- **Total lines:** {total_lines:,} | **BSH semicolon lines:** {matched_bsh_semicolon:,} | **Raw NMEA lines:** {matched_nmea:,}",
        f"- **Decoded messages:** {decoded_messages:,} ({decode_rate}% decode success rate)",
        f"- **Detected line formats:** `{dict(line_formats)}`",
        f"- **Redacted sample format:** `{sample_formats}`",
        f"- **Unique MMSIs:** {len(mmsis_all):,} total ({len(mmsis_ships):,} ship MMSIs — Class A: {len(mmsis_class_a):,}, Class B: {len(mmsis_class_b):,})",
        f"- **Position bounds (p05..p95):** lat `{bounds['lat_p05']}..{bounds['lat_p95']}` (min/max `{bounds['lat_min']}..{bounds['lat_max']}`), lon `{bounds['lon_p05']}..{bounds['lon_p95']}` (min/max `{bounds['lon_min']}..{bounds['lon_max']}`)",
        "",
        "## Spatial Coverage by Zone (Ship MMSIs)",
        "",
        "| Zone | Position Reports | Unique Ship MMSIs |",
        "| --- | --- | --- |",
        f"| Kiel Fjord | {pos_counts['kiel_fjord']:,} | {len(mmsis_fjord):,} |",
        f"| Kiel-Holtenau Locks | {pos_counts['kiel_holtenau_locks']:,} | {len(mmsis_holtenau):,} |",
        f"| East Canal (km 75–98, Holtenau–Sehestedt) | {pos_counts['east_canal_km75_98']:,} | {len(mmsis_east_canal):,} |",
        f"| Mid-Canal (km 40–75, Rendsburg) | {pos_counts['mid_canal_rendsburg_km40_75']:,} | {len(mmsis_mid_canal):,} |",
        f"| West Canal (km 0–40, Brunsbüttel–Hochdonn) | {pos_counts['west_canal_km0_40']:,} | {len(mmsis_west_canal):,} |",
        f"| Kiel Canal Rough Box (all) | {pos_counts['canal_rough_box']:,} | {len(mmsis_canal):,} |",
        f"| Brunsbüttel Locks | {pos_counts['brunsbuettel_locks']:,} | {len(mmsis_brunsbuettel):,} |",
        "",
        "## Message Types",
        "",
        "| AIS Type | Count |",
        "| --- | --- |",
        *[f"| {k} | {v:,} |" for k, v in sorted(msg_types.items())],
        "",
    ]
    (output_dir / "bsh_report_tables.md").write_text("\n".join(md), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect BSH Kiel AIS .log files for PR 02.")
    parser.add_argument(
        "inputs",
        nargs="+",
        type=Path,
        help="One or more BSH .log / .log.gz files or directories containing them",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("tools/analysis/output"),
        help="Output directory for bsh_summary.json, bsh_report_tables.md, and bsh_coverage_map.png",
    )
    parser.add_argument(
        "--max-lines",
        type=int,
        default=None,
        help="Optional line cap for quick sampling of huge monthly files",
    )
    args = parser.parse_args()

    resolved: list[Path] = []
    for item in args.inputs:
        if item.is_dir():
            resolved.extend(sorted(item.rglob("*.log")))
            resolved.extend(sorted(item.rglob("*.log.gz")))
        elif item.is_file():
            resolved.append(item)

    if not resolved:
        raise FileNotFoundError("No .log or .log.gz files found in the given paths.")

    summary = inspect_bsh_files(resolved, args.output_dir, max_lines=args.max_lines)
    print(
        f"BSH inspection complete: {summary['decoded_messages']:,} decoded messages "
        f"({summary['decode_success_rate_pct']}%) across {len(resolved)} file(s) -> "
        f"{args.output_dir / 'bsh_report_tables.md'}"
    )


if __name__ == "__main__":
    main()
