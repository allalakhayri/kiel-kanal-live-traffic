# ADR-0005: Topic design: MMSI keys, 6 partitions, versioned topic names

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** R5, [03-streaming-design §1–3](../architecture/03-streaming-design.md)

## Context

All core logic is per vessel. Ordering across vessels does not matter. Ordering within a vessel
does. Stream-table joins require co-partitioning: the same partition count, key serialisation and
partitioner. The partition count of a keyed topic is effectively immutable once state exists.

## Decision

- **Key every vessel-related topic by MMSI** (UTF-8 string of the 9 digits). The default murmur2
  partitioner is used everywhere.
- **6 partitions** for all MMSI-keyed topics (raw, position, static, vessel.static, vessel.state,
  vessel.events), giving up to 6 processor instances. One broker can handle this easily.
- Naming: `<domain>.<stage-or-entity>.v<major>`. `ais.*` is source-near; `vessel.*` is derived.
- `vessel.static.v1` and `vessel.state.v1` are **compacted** (latest value per key), with tombstones
  on eviction. The others are time-retained.
- Topics are declared in one catalog file and created by tooling. Auto-creation is disabled.

## Alternatives considered

| Alternative | Why not chosen |
|-------------|----------------|
| Key by geographic cell | Breaks per-vessel ordering when vessels cross cells |
| 1 partition | No parallelism headroom. Hides partitioning concepts. |
| 12+ partitions | More overhead per broker, more changelog partitions, no benefit at this volume |
| Unversioned names | Breaking changes would need in-place migrations of consumers |

## Consequences

- Positive: total order per vessel; joins without repartitioning; a simple mental model.
- Negative: hot keys are possible (very chatty transmitters); negligible here, but monitored.
  Changing the partition count later requires a v2 topic migration.

## Revisit when

- Sustained throughput needs more than 6 processor instances (very unlikely).
- A multi-region or multi-canal expansion makes a canal ID part of the key.
