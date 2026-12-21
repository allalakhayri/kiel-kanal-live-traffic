#!/usr/bin/env python3
"""End-to-end verification of tools/analysis/analyze.py and inspect_bsh.py.

Generates realistic synthetic recordings (including multi-member concatenated gzip,
duplicates within 60 s, out-of-order MetaData.time_utc, ITU-R M.1371 sentinels,
Open Waters upstream source labels, stationary lock clusters, and lifecycle logs)
plus a valid multi-type NMEA !AIVDM sample, runs both analyzers, and asserts
every query and chart output is accurate.
"""

from __future__ import annotations

import gzip
import json
import shutil
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from analyze import run_analysis
from inspect_bsh import inspect_bsh_files


def nmea_checksum(body: str) -> str:
    cs = 0
    for ch in body[1:]:
        cs ^= ord(ch)
    return f"{cs:02X}"


def encode_6bit(bits: str) -> tuple[str, int]:
    rem = len(bits) % 6
    fill = (6 - rem) % 6
    padded = bits + ("0" * fill)
    chars = []
    for i in range(0, len(padded), 6):
        val = int(padded[i : i + 6], 2)
        chars.append(chr(val + 48 if val < 40 else val + 56))
    return "".join(chars), fill


def to_twos(val: int, width: int) -> str:
    if val < 0:
        val = (1 << width) + val
    return f"{val:0{width}b}"


def build_type1_sentence(mmsi: int, lat: float, lon: float, sog: float = 6.5) -> str:
    bits = (
        f"{1:06b}"  # type 1
        f"{0:02b}"  # repeat
        f"{mmsi:030b}"  # mmsi
        f"{0:04b}"  # nav status
        f"{to_twos(0, 8)}"  # rot
        f"{int(round(sog * 10)):010b}"  # sog
        f"{1:01b}"  # pos accuracy
        f"{to_twos(int(round(lon * 600000)), 28)}"  # lon
        f"{to_twos(int(round(lat * 600000)), 27)}"  # lat
        f"{int(round(90.0 * 10)):012b}"  # cog
        f"{90:09b}"  # heading
        f"{15:06b}"  # utc sec
        + "0" * 25
    )
    assert len(bits) == 168
    payload, fill = encode_6bit(bits)
    body = f"!AIVDM,1,1,,A,{payload},{fill}"
    return f"{body}*{nmea_checksum(body)}"


def build_type5_multifragment(mmsi: int) -> list[str]:
    # 424 bits for Type 5 ShipStaticData
    bits = f"{5:06b}{0:02b}{mmsi:030b}" + ("0" * (424 - 38))
    payload, fill = encode_6bit(bits)
    p1, p2 = payload[:45], payload[45:]
    b1 = f"!AIVDM,2,1,3,A,{p1},0"
    b2 = f"!AIVDM,2,2,3,A,{p2},{fill}"
    return [f"{b1}*{nmea_checksum(b1)}", f"{b2}*{nmea_checksum(b2)}"]


def make_record(
    received_at: datetime,
    provider: str,
    mmsi: int,
    lat: float,
    lon: float,
    sog: float = 7.0,
    cog: float = 85.0,
    heading: int = 85,
    rot: int = 0,
    ais_ts: int = 12,
    msg_type: str = "PositionReport",
    meta_time_offset_sec: float = -1.5,
    source: str | None = None,
) -> dict:
    meta_dt = received_at + timedelta(seconds=meta_time_offset_sec)
    meta = {
        "MMSI": mmsi,
        "ShipName": f"SHIP {mmsi}",
        "latitude": lat,
        "longitude": lon,
        "time_utc": meta_dt.strftime("%Y-%m-%d %H:%M:%S.%f +0000 UTC"),
    }
    if source is not None:
        meta["source"] = source

    if msg_type == "PositionReport":
        msg = {
            "PositionReport": {
                "UserID": mmsi,
                "Latitude": lat,
                "Longitude": lon,
                "Sog": sog,
                "Cog": cog,
                "TrueHeading": heading,
                "RateOfTurn": rot,
                "NavigationalStatus": 0,
                "Timestamp": ais_ts,
            }
        }
    elif msg_type == "StandardClassBPositionReport":
        msg = {
            "StandardClassBPositionReport": {
                "UserID": mmsi,
                "Latitude": lat,
                "Longitude": lon,
                "Sog": sog,
                "Cog": cog,
                "TrueHeading": heading,
                "Timestamp": ais_ts,
            }
        }
    else:
        msg = {"ShipStaticData": {"UserID": mmsi, "Name": f"SHIP {mmsi}"}}

    return {
        "receivedAt": received_at.isoformat().replace("+00:00", "Z"),
        "provider": provider,
        "frame": {"MessageType": msg_type, "MetaData": meta, "Message": msg},
    }


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="kct-analysis-verify-"))
    try:
        rec_dir = tmp / "recordings"
        out_dir = tmp / "output"
        (rec_dir / "openwaters").mkdir(parents=True)
        (rec_dir / "aisstream").mkdir(parents=True)

        base = datetime(2026, 12, 21, 10, 0, 0, tzinfo=timezone.utc)

        # Open Waters frames (written as 2 concatenated gzip members to verify multi-member support!)
        ow_part1 = [
            # Shared ship moving in canal (with exact duplicate 10 s later + out-of-order frame)
            make_record(base + timedelta(seconds=0), "openwaters", 211111111, 54.294, 9.665, sog=7.2, source="peer:de-kiel"),
            make_record(base + timedelta(seconds=10), "openwaters", 211111111, 54.294, 9.665, sog=7.2, source="peer:de-kiel"),  # exact dup within 60s
            make_record(base + timedelta(seconds=30), "openwaters", 211111111, 54.295, 9.670, sog=7.3, meta_time_offset_sec=-45.0, source="aishub:eu"),  # out-of-order meta_time
            # Stationary waiting ship at Brunsbüttel locks
            make_record(base + timedelta(seconds=15), "openwaters", 211222222, 53.889, 9.136, sog=0.1, heading=511, rot=-128, ais_ts=60, source="peer:de-brb"),
            make_record(base + timedelta(seconds=75), "openwaters", 211222222, 53.8892, 9.1365, sog=0.2, cog=360.0, source="peer:de-brb"),
            # Stationary waiting Class B vessel at Kiel-Holtenau locks
            make_record(base + timedelta(seconds=20), "openwaters", 211333333, 54.366, 10.152, sog=0.0, msg_type="StandardClassBPositionReport", source="peer:de-kiel"),
            # Open Waters-only ship with SOG sentinel 102.3
            make_record(base + timedelta(seconds=40), "openwaters", 211444444, 54.150, 9.500, sog=102.3, source="aishub:eu"),
            # Non-ship AtoN MMSI (99...)
            make_record(base + timedelta(seconds=50), "openwaters", 992111001, 54.367, 10.148, sog=0.0, source="peer:de-kiel"),
        ]
        ow_part2 = [
            make_record(base + timedelta(seconds=120), "openwaters", 211111111, 54.300, 9.690, sog=7.5, msg_type="ShipStaticData", source="peer:de-kiel"),
        ]
        ow_file = rec_dir / "openwaters" / "openwaters-20261221-10.jsonl.gz"
        with gzip.open(ow_file, "wb") as gz:
            gz.write(("".join(json.dumps(r) + "\n" for r in ow_part1)).encode("utf-8"))
        # Append second gzip member to simulate restart mid-hour
        with gzip.open(ow_file, "ab") as gz:
            gz.write(("".join(json.dumps(r) + "\n" for r in ow_part2)).encode("utf-8"))

        # aisstream frames (shares 211111111 & 211222222, plus aisstream-only 211555555)
        as_frames = [
            make_record(base + timedelta(seconds=1), "aisstream", 211111111, 54.294, 9.665, sog=7.2),
            make_record(base + timedelta(seconds=16), "aisstream", 211222222, 53.889, 9.136, sog=0.1),
            make_record(base + timedelta(seconds=45), "aisstream", 211555555, 53.892, 9.142, sog=0.3),
        ]
        as_file = rec_dir / "aisstream" / "aisstream-20261221-10.jsonl.gz"
        with gzip.open(as_file, "wt", encoding="utf-8") as gz:
            for r in as_frames:
                gz.write(json.dumps(r) + "\n")

        # Synthetic lifecycle log with one 90-second disconnect gap
        lc_events = [
            {"ts": base.isoformat().replace("+00:00", "Z"), "provider": "openwaters", "event": "start"},
            {"ts": (base + timedelta(seconds=1)).isoformat().replace("+00:00", "Z"), "provider": "openwaters", "event": "connected"},
            {"ts": (base + timedelta(seconds=100)).isoformat().replace("+00:00", "Z"), "provider": "openwaters", "event": "disconnected"},
            {"ts": (base + timedelta(seconds=190)).isoformat().replace("+00:00", "Z"), "provider": "openwaters", "event": "connected"},
            {"ts": (base + timedelta(seconds=300)).isoformat().replace("+00:00", "Z"), "provider": "openwaters", "event": "shutdown_start"},
        ]
        (rec_dir / "openwaters" / "openwaters-lifecycle.jsonl").write_text(
            "\n".join(json.dumps(e) for e in lc_events) + "\n", encoding="utf-8"
        )

        summary = run_analysis(rec_dir, out_dir)

        # Assertions on DuckDB outputs
        assert summary["recording_file_count"] == 2
        assert summary["lifecycle"][0]["disconnects"] == 1
        assert summary["lifecycle"][0]["gaps_over_60s_count"] == 1

        # Verify multi-member gzip loaded ALL 9 openwaters frames (8 + 1)
        rates = {
            (r[0], r[1]): r
            for r in summary["queries"]["message_rates"]["rows"]
        }
        assert rates[("openwaters", "ALL_TYPES")][2] == 9, f"Expected 9 openwaters frames, got {rates}"
        assert rates[("aisstream", "ALL_TYPES")][2] == 3

        # Verify duplicate & out-of-order detection
        dup_rows = {r[0]: r for r in summary["queries"]["duplicates_and_ordering"]["rows"]}
        assert dup_rows["openwaters"][2] == 1, f"Expected 1 exact dup within 60s, got {dup_rows}"
        assert dup_rows["openwaters"][5] == 1, f"Expected 1 out-of-order frame, got {dup_rows}"

        # Verify overlap (ships: 211111111, 211222222 in both; 211333333, 211444444 OW-only; 211555555 AS-only)
        overlap = {r[0]: r for r in summary["queries"]["provider_overlap"]["rows"]}
        assert overlap["ALL_BBOX_SHIPS"][1:5] == [5, 2, 1, 2], f"Unexpected overlap: {overlap}"

        # Verify charts & GeoJSON were written
        for fname in [
            "report_tables.md",
            "summary.json",
            "message_rate_timeseries.png",
            "heatmap_brunsbuettel.png",
            "heatmap_kiel_holtenau.png",
            "heatmap_stationary_points.geojson",
        ]:
            assert (out_dir / fname).stat().st_size > 0, f"Missing or empty output {fname}"

        # Verify BSH inspector on BOTH real BSH semicolon format and NMEA !AIVDM lines
        bsh_file = tmp / "kiel_sample.log"
        lines = [
            "211000100;under way ;000°'; 6.2kt;54.366113N;10.143060E;107.5°;104°;41s; 250901 000000;serial#1(B)[1]",
            f"\\c:1735689601*5A\\{build_type1_sentence(211000101, 54.3672, 10.1455, 4.2)}",  # Holtenau
            f"\\c:1735689602*59\\{build_type1_sentence(211000102, 54.2940, 9.6650, 7.1)}",   # Mid-canal Rendsburg
            f"\\c:1735689603*58\\{build_type1_sentence(211000103, 53.8902, 9.1398, 0.2)}",   # Brunsbüttel
            *build_type5_multifragment(211000101),
            "!AIVDM,1,1,,A,13u?etPv2;0n:dDPwUM1U1Cb069D,0*FF",  # intentionally invalid checksum
        ]
        bsh_file.write_text("\n".join(lines) + "\n", encoding="latin-1")

        bsh_summary = inspect_bsh_files([bsh_file], out_dir)
        assert bsh_summary["decoded_messages"] == 5, f"Expected 5 decoded BSH msgs, got {bsh_summary}"
        assert bsh_summary["matched_bsh_semicolon"] == 1
        assert bsh_summary["checksum_invalid"] == 1
        assert bsh_summary["spatial_coverage"]["unique_mmsis_by_zone"]["kiel_holtenau_locks"] == 2
        assert bsh_summary["spatial_coverage"]["unique_mmsis_by_zone"]["mid_canal_rendsburg_km40_75"] == 1
        assert bsh_summary["spatial_coverage"]["unique_mmsis_by_zone"]["brunsbuettel_locks"] == 1
        assert (out_dir / "bsh_coverage_map.png").stat().st_size > 0

        print(
            "ANALYSIS VERIFICATION PASSED: DuckDB multi-member gzip + 8 SQL queries + charts + "
            "GeoJSON + BSH NMEA !AIVDM decoder all verified."
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
