#!/bin/sh
# Idempotent Kafka topic provisioner reading deploy/kafka/topics.yaml.
# Runs inside the official apache/kafka image (no external tools required).
# Re-running is a safe no-op that creates any missing topics and reconciles configs.

set -eu

BOOTSTRAP_SERVER="${KAFKA_BOOTSTRAP_SERVER:-kafka:9092}"
CATALOG_FILE="${TOPICS_CATALOG:-/catalog/topics.yaml}"
REPLICATION_FACTOR="${KAFKA_TOPIC_REPLICATION_FACTOR:-1}"
ENV_PROFILE="${TOPICS_ENV:-local}"
KAFKA_BIN="/opt/kafka/bin"

if [ ! -f "$CATALOG_FILE" ]; then
  echo "ERROR: Topic catalog not found at $CATALOG_FILE" >&2
  exit 1
fi

echo "Waiting for Kafka Admin API at $BOOTSTRAP_SERVER..."
ATTEMPTS=0
EXISTING=""
until EXISTING="$("$KAFKA_BIN/kafka-topics.sh" --bootstrap-server "$BOOTSTRAP_SERVER" --list 2>/dev/null)"; do
  ATTEMPTS=$((ATTEMPTS + 1))
  if [ "$ATTEMPTS" -ge 15 ]; then
    echo "ERROR: Kafka broker at $BOOTSTRAP_SERVER did not become ready in time." >&2
    exit 1
  fi
  sleep 2
done

echo "Provisioning Kafka topics from $CATALOG_FILE (bootstrap=$BOOTSTRAP_SERVER, env=$ENV_PROFILE, rf=$REPLICATION_FACTOR)..."

# Parse topics.yaml into tab-separated records: name \t partitions \t key=val,key=val...
PARSED="$(awk -v env="$ENV_PROFILE" '
  function flush() {
    if (name != "") {
      cfg = ""
      for (k in merged) {
        cfg = (cfg == "" ? "" : cfg ",") k "=" merged[k]
      }
      print name "\t" partitions "\t" cfg
    }
    name = ""
    partitions = 6
    section = ""
    delete merged
  }
  {
    sub(/[[:space:]]*#.*/, "")
    if ($0 ~ /^[[:space:]]*$/) next

    if ($0 ~ /^[[:space:]]*-[[:space:]]+name:[[:space:]]*/) {
      flush()
      val = $0
      sub(/^[[:space:]]*-[[:space:]]+name:[[:space:]]*/, "", val)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
      name = val
      section = "topic"
      next
    }
    if (name == "") next

    if ($0 ~ /^[[:space:]]+partitions:[[:space:]]*/) {
      val = $0
      sub(/^[[:space:]]+partitions:[[:space:]]*/, "", val)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
      partitions = val
      next
    }
    if ($0 ~ /^[[:space:]]+config:[[:space:]]*$/) {
      section = "config"
      next
    }
    if ($0 ~ /^[[:space:]]+localOverrides:[[:space:]]*$/) {
      section = "localOverrides"
      next
    }
    if ($0 ~ /^[[:space:]]{4}[a-zA-Z0-9_.-]+:/) {
      section = "topic"
      next
    }
    if (section == "config" && $0 ~ /^[[:space:]]{6}[a-zA-Z0-9_.-]+:[[:space:]]*/) {
      line = $0
      sub(/^[[:space:]]+/, "", line)
      idx = index(line, ":")
      k = substr(line, 1, idx - 1)
      v = substr(line, idx + 1)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", v)
      merged[k] = v
      next
    }
    if (section == "localOverrides" && env == "local" && $0 ~ /^[[:space:]]{6}[a-zA-Z0-9_.-]+:[[:space:]]*/) {
      line = $0
      sub(/^[[:space:]]+/, "", line)
      idx = index(line, ":")
      k = substr(line, 1, idx - 1)
      v = substr(line, idx + 1)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", v)
      merged[k] = v
      next
    }
  }
  END { flush() }
' "$CATALOG_FILE")"

if [ -z "$PARSED" ]; then
  echo "ERROR: No topics parsed from $CATALOG_FILE" >&2
  exit 1
fi

printf '%s\n' "$PARSED" | while IFS="$(printf '\t')" read -r topic partitions cfg; do
  [ -z "$topic" ] && continue
  if printf '%s\n' "$EXISTING" | grep -Fxq "$topic"; then
    echo "  -> Topic '$topic' exists; reconciling configs: $cfg"
    if [ -n "$cfg" ]; then
      "$KAFKA_BIN/kafka-configs.sh" \
        --bootstrap-server "$BOOTSTRAP_SERVER" \
        --alter \
        --entity-type topics \
        --entity-name "$topic" \
        --add-config "$cfg" >/dev/null
    fi
  else
    echo "  -> Creating topic '$topic' (partitions=$partitions, rf=$REPLICATION_FACTOR, configs=$cfg)"
    set -- --bootstrap-server "$BOOTSTRAP_SERVER" \
      --create --if-not-exists \
      --topic "$topic" \
      --partitions "$partitions" \
      --replication-factor "$REPLICATION_FACTOR"
    OLD_IFS="$IFS"
    IFS=","
    for kv in $cfg; do
      [ -n "$kv" ] && set -- "$@" --config "$kv"
    done
    IFS="$OLD_IFS"
    "$KAFKA_BIN/kafka-topics.sh" "$@"
  fi
done

echo "All catalog topics provisioned and reconciled."
