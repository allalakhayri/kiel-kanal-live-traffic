# ADR-0011: PostgreSQL/PostGIS with JdbcClient and Flyway (no JPA); downsampled, partitioned history

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** NFR-6, NFR-7, [05-data-and-api](../architecture/05-data-and-api.md)

## Context

The database holds read models (upserted at a high rate), append-only events and history, and is
queried with spatial predicates, percentiles and window functions. There is no rich aggregate
whose behaviour lives in the database. The behaviour lives in the stream processor.

## Decision

- PostgreSQL 16+ with PostGIS 3 and pg_trgm.
- Spring `JdbcClient` with SQL in versioned resource files. Small hand-written row mappers.
- Flyway migrations, **forward-only**. Each migration is tested on Testcontainers. Destructive
  changes follow expand/contract over two PRs.
- History: downsampled (30 s / 100 m / 15° / activity change), monthly range partitions, 30-day retention.
- Separate DB roles: `kct_migrator` (DDL) and `kct_app` (DML).

## Alternatives considered

| Alternative | Pros | Cons | Why not chosen |
|-------------|------|------|----------------|
| Spring Data JPA + Hibernate Spatial | Familiar. Less SQL. | Upserts with conditional `ON CONFLICT`, geometry mapping, `percentile_cont`, partition handling all fight the ORM. N+1 risks. | Wrong tool for read models |
| Spring Data JDBC repositories | Simple aggregates | Weak for custom spatial SQL | Partially. `JdbcClient` is more direct. |
| jOOQ | Type-safe SQL, very popular in Germany | Code generation needs a DB at build time (Testcontainers + Flyway in the Gradle build) | Good option. Deferred to keep the build simple; noted as an upgrade path. |
| TimescaleDB for history | Hypertables, compression | Extension availability on RDS [Assumption: not available] | Not portable to RDS |

## Consequences

- Positive: explicit, reviewable SQL; full use of PostGIS; no ORM surprises.
- Negative: more mapping code; SQL typos are found by integration tests, not the compiler.

## Revisit when

- Query count grows enough that type-safety pays off (adopt jOOQ).
- History volume needs compression (consider TimescaleDB outside RDS, or Parquet exports).
