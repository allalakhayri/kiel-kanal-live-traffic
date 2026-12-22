#!/usr/bin/env python3
"""Cross-platform smoke test for the PR 04 local Docker Compose stack.

Verifies (using Python stdlib only — works on Windows PowerShell and Ubuntu CI):
  1. `docker compose config --quiet` validates cleanly.
  2. All catalog topics in deploy/kafka/topics.yaml exist with exact partition counts
     and topic-level configs (cleanup.policy, compression.type, retention / compaction).
  3. Re-running `kafka-init` is idempotent (exit code 0).
  4. Container-side produce/consume succeeds on INTERNAL listener (kafka:9092).
  5. Host-side TCP Kafka MetadataRequest to 127.0.0.1:9094 verifies EXTERNAL listener
     advertises localhost:9094 and exposes all catalog topics, plus produce/consume on
     EXTERNAL listener (localhost:9094).
  6. PostgreSQL returns a valid `postgis_full_version()` and `pg_stat_statements` works.
"""

from __future__ import annotations

import os
import re
import socket
import struct
import subprocess
import sys
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = REPO_ROOT / "deploy" / "compose" / "docker-compose.yml"
CATALOG_FILE = REPO_ROOT / "deploy" / "kafka" / "topics.yaml"
KAFKA_BIN = "/opt/kafka/bin"


def run(cmd: list[str], *, input_text: str | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(
        cmd,
        input=input_text,
        text=True,
        capture_output=True,
        check=False,
    )
    if check and res.returncode != 0:
        raise RuntimeError(
            f"Command failed (exit {res.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res


def parse_topics_catalog(path: Path, env: str = "local") -> dict[str, dict]:
    topics: dict[str, dict] = {}
    current_name: str | None = None
    section: str | None = None

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = re.sub(r"\s*#.*$", "", raw)
        if not line.strip():
            continue
        m = re.match(r"^\s*-\s+name:\s*(.+?)\s*$", line)
        if m:
            current_name = m.group(1)
            topics[current_name] = {"partitions": 6, "config": {}}
            section = "topic"
            continue
        if current_name is None:
            continue
        mp = re.match(r"^\s+partitions:\s*(\d+)\s*$", line)
        if mp:
            topics[current_name]["partitions"] = int(mp.group(1))
            continue
        if re.match(r"^\s+config:\s*$", line):
            section = "config"
            continue
        if re.match(r"^\s+localOverrides:\s*$", line):
            section = "localOverrides"
            continue
        if re.match(r"^\s{4}[a-zA-Z0-9_.-]+:", line):
            section = "topic"
            continue
        mc = re.match(r"^\s{6}([a-zA-Z0-9_.-]+):\s*(.+?)\s*$", line)
        if mc and (section == "config" or (section == "localOverrides" and env == "local")):
            topics[current_name]["config"][mc.group(1)] = mc.group(2)

    if not topics:
        raise RuntimeError(f"No topics parsed from {path}")
    return topics


def kafka_metadata_check_from_host(host: str, port: int, expected_topics: set[str]) -> None:
    """Send a Kafka MetadataRequest (API key 3, v1) directly from the host OS."""
    correlation_id = 42
    client_id = b"kct-smoke-host"
    # API key 3 (Metadata), version 1, correlation_id, client_id (INT16 len + bytes), topics array len -1 (all)
    body = (
        struct.pack(">hhi", 3, 1, correlation_id)
        + struct.pack(">h", len(client_id))
        + client_id
        + struct.pack(">i", -1)
    )
    frame = struct.pack(">i", len(body)) + body

    with socket.create_connection((host, port), timeout=10) as sock:
        sock.sendall(frame)
        hdr = _recv_exact(sock, 4)
        (resp_len,) = struct.unpack(">i", hdr)
        payload = _recv_exact(sock, resp_len)

    pos = 0
    (resp_corr,) = struct.unpack_from(">i", payload, pos)
    pos += 4
    if resp_corr != correlation_id:
        raise AssertionError(f"Unexpected correlation_id: {resp_corr}")

    # Brokers array: [node_id:int32, host:string, port:int32, rack:nullable_string]
    (broker_count,) = struct.unpack_from(">i", payload, pos)
    pos += 4
    brokers: list[tuple[int, str, int]] = []
    for _ in range(broker_count):
        (node_id,) = struct.unpack_from(">i", payload, pos)
        pos += 4
        bhost, pos = _read_kafka_string(payload, pos)
        (bport,) = struct.unpack_from(">i", payload, pos)
        pos += 4
        _, pos = _read_kafka_string(payload, pos, nullable=True)  # rack
        brokers.append((node_id, bhost, bport))

    if (1, "localhost", port) not in brokers:
        raise AssertionError(f"EXTERNAL listener did not advertise localhost:{port}; got brokers={brokers}")

    # controller_id:int32
    pos += 4
    # Topics array: [error_code:int16, name:string, is_internal:bool, partitions:[...]]
    (topic_count,) = struct.unpack_from(">i", payload, pos)
    pos += 4
    seen_topics: dict[str, int] = {}
    for _ in range(topic_count):
        (err_code,) = struct.unpack_from(">h", payload, pos)
        pos += 2
        tname, pos = _read_kafka_string(payload, pos)
        pos += 1  # is_internal
        (part_count,) = struct.unpack_from(">i", payload, pos)
        pos += 4
        for _ in range(part_count):
            pos += 2 + 4 + 4  # error_code, partition_index, leader_id
            (rep_len,) = struct.unpack_from(">i", payload, pos)
            pos += 4 + (4 * max(rep_len, 0))
            (isr_len,) = struct.unpack_from(">i", payload, pos)
            pos += 4 + (4 * max(isr_len, 0))
        if err_code == 0:
            seen_topics[tname] = part_count

    missing = expected_topics - set(seen_topics)
    if missing:
        raise AssertionError(f"Host metadata missing topics: {sorted(missing)} (saw {sorted(seen_topics)})")
    print(f"[OK] Host listener {host}:{port} advertised localhost:{port} with all {len(expected_topics)} topics.")


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("Unexpected EOF reading Kafka response")
        buf.extend(chunk)
    return bytes(buf)


def _read_kafka_string(buf: bytes, pos: int, nullable: bool = False) -> tuple[str | None, int]:
    (length,) = struct.unpack_from(">h", buf, pos)
    pos += 2
    if length < 0:
        if nullable:
            return None, pos
        raise AssertionError(f"Unexpected negative string length {length}")
    return buf[pos : pos + length].decode("utf-8"), pos + length


def verify_produce_consume(bootstrap: str, label: str) -> None:
    token = f"kct-smoke-{label}-{uuid.uuid4().hex[:10]}"
    key = "211234567"
    run(
        [
            "docker",
            "exec",
            "-i",
            "kct-kafka",
            f"{KAFKA_BIN}/kafka-console-producer.sh",
            "--bootstrap-server",
            bootstrap,
            "--topic",
            "ais.raw.v1",
            "--property",
            "parse.key=true",
            "--property",
            "key.separator=:",
        ],
        input_text=f"{key}:{token}\n",
    )
    out = run(
        [
            "docker",
            "exec",
            "kct-kafka",
            f"{KAFKA_BIN}/kafka-console-consumer.sh",
            "--bootstrap-server",
            bootstrap,
            "--topic",
            "ais.raw.v1",
            "--from-beginning",
            "--timeout-ms",
            "8000",
        ],
        check=False,
    )
    if token not in out.stdout:
        raise AssertionError(
            f"Produce/consume failed on {label} ({bootstrap}): token {token!r} not found.\n"
            f"STDOUT:\n{out.stdout}\nSTDERR:\n{out.stderr}"
        )
    print(f"[OK] Produce + consume succeeded on {label} ({bootstrap}).")


def main() -> None:
    compose = ["docker", "compose", "-f", str(COMPOSE_FILE)]
    external_port = int(os.environ.get("KAFKA_EXTERNAL_PORT", "9094"))
    pg_user = os.environ.get("POSTGRES_USER", "kct")
    pg_db = os.environ.get("POSTGRES_DB", "kiel_canal")

    # 1. Validate compose syntax
    run([*compose, "config", "--quiet"])
    print("[OK] docker compose config validated.")

    # 1b. Wait for one-shot kafka-init container to finish cleanly (docker compose up --wait
    # returns as soon as a restart:no container starts, before it exits).
    init_exit = run(["docker", "wait", "kct-kafka-init"]).stdout.strip()
    if init_exit != "0":
        logs = run(["docker", "logs", "kct-kafka-init"], check=False).stdout
        raise AssertionError(f"kct-kafka-init exited with code {init_exit}:\n{logs}")
    print("[OK] kct-kafka-init completed with exit code 0.")

    # 2. Parse catalog and compare kafka-topics --describe + kafka-configs --describe
    catalog = parse_topics_catalog(CATALOG_FILE, env="local")

    desc = run(
        [
            "docker",
            "exec",
            "kct-kafka",
            f"{KAFKA_BIN}/kafka-topics.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--describe",
        ]
    ).stdout

    for topic, spec in catalog.items():
        m = re.search(
            rf"Topic:\s*{re.escape(topic)}\s+.*PartitionCount:\s*(\d+)\s+ReplicationFactor:\s*(\d+)",
            desc,
        )
        if not m:
            raise AssertionError(f"Topic {topic!r} missing from kafka-topics --describe output:\n{desc}")
        got_parts, got_rf = int(m.group(1)), int(m.group(2))
        if got_parts != spec["partitions"] or got_rf != 1:
            raise AssertionError(
                f"Topic {topic}: expected partitions={spec['partitions']}, rf=1; got {got_parts}, {got_rf}"
            )

        cfg_out = run(
            [
                "docker",
                "exec",
                "kct-kafka",
                f"{KAFKA_BIN}/kafka-configs.sh",
                "--bootstrap-server",
                "kafka:9092",
                "--describe",
                "--entity-type",
                "topics",
                "--entity-name",
                topic,
            ]
        ).stdout
        for k, expected_val in spec["config"].items():
            if f"{k}={expected_val}" not in cfg_out:
                raise AssertionError(
                    f"Topic {topic}: expected config {k}={expected_val} not found in:\n{cfg_out}"
                )
    print(f"[OK] All {len(catalog)} catalog topics match partitions and configs.")

    # 3. Prove kafka-init is idempotent
    run([*compose, "run", "--rm", "kafka-init"])
    print("[OK] Re-running kafka-init is an idempotent no-op.")

    # 4. Verify container (INTERNAL) and host (EXTERNAL) connectivity + produce/consume
    verify_produce_consume("kafka:9092", "INTERNAL")
    verify_produce_consume(f"localhost:{external_port}", "EXTERNAL")
    kafka_metadata_check_from_host("127.0.0.1", external_port, set(catalog.keys()))

    # 5. Verify PostgreSQL + PostGIS + pg_stat_statements
    pg_ver = run(
        [
            "docker",
            "exec",
            "kct-postgres",
            "psql",
            "-U",
            pg_user,
            "-d",
            pg_db,
            "-tAc",
            "SELECT postgis_full_version();",
        ]
    ).stdout.strip()
    if "POSTGIS=" not in pg_ver:
        raise AssertionError(f"Unexpected postgis_full_version(): {pg_ver!r}")

    exts = run(
        [
            "docker",
            "exec",
            "kct-postgres",
            "psql",
            "-U",
            pg_user,
            "-d",
            pg_db,
            "-tAc",
            "SELECT count(*) FROM pg_stat_statements;",
        ]
    ).stdout.strip()
    if not exts.isdigit():
        raise AssertionError(f"pg_stat_statements query failed: {exts!r}")
    print(f"[OK] PostGIS ready ({pg_ver.split()[0]}) and pg_stat_statements active.")
    print("\nLOCAL STACK SMOKE TEST PASSED.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"SMOKE TEST FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
