# Contributing to Kiel Canal Live Traffic

This project follows a trunk-like two-branch workflow (`develop` for integration, `main` for
releases), strict module boundaries, and Conventional Commits. See
[Engineering Workflow](docs/engineering/workflow.md) and
[Definition of Done](docs/engineering/definition-of-done.md) for the full process.

## Prerequisites

- **JDK 21 LTS** (pinned in [gradle/libs.versions.toml](gradle/libs.versions.toml); CI uses Temurin 21)
- **Git** with LF line endings (`.gitattributes` enforces LF automatically, including on Windows)
- **Docker** (needed starting in PR 04 for local Kafka + PostGIS and Testcontainers)

## Build & quality commands

Always use the pinned Gradle wrapper (`./gradlew` on macOS/Linux, `.\gradlew.bat` on Windows):

```bash
# Full build: compile (-Werror), ktlintCheck, detekt, unit + architecture tests, bootJar
./gradlew build

# Auto-format Kotlin & Gradle files with ktlint
./gradlew ktlintFormat

# Run static analysis only
./gradlew ktlintCheck detekt

# Run tests only (includes ArchitectureTest)
./gradlew test

# Generate aggregated Kover coverage report (HTML + XML under build/reports/kover/)
./gradlew koverHtmlReport koverXmlReport
```

## Module boundaries (enforced by CI)

Dependency boundaries are defined in [System Architecture §3](docs/architecture/02-system-architecture.md)
and enforced on every build by `ArchitectureTest` (`src/test/kotlin/io/kielcanal/ArchitectureTest.kt`):

- `libs/domain` and `libs/geo` are **pure Kotlin** — no Spring, Kafka, or JDBC imports.
- `apps/ingestion`, `apps/processor`, and `apps/api` must **never depend on each other**.
- Only `apps/api` may depend on Spring AI.
- All dependency and plugin versions live in [gradle/libs.versions.toml](gradle/libs.versions.toml);
  shared build logic lives in `build-logic/` convention plugins (`kct.kotlin-library`,
  `kct.spring-boot-app`, `kct.testing`).

## Branching, commits & PRs

- Branch off `develop` using `<type>/<pr-number>-<short-slug>` (e.g. `feat/05-event-contracts`).
- Follow Conventional Commits (`type(scope): imperative summary`) for commits and PR titles.
  Allowed types: `feat`, `fix`, `test`, `docs`, `refactor`, `perf`, `build`, `ci`, `chore`, `spike`.
- Target `develop` for feature/fix/docs/build PRs (squash merge). Release PRs merge `develop` into
  `main` via merge commit.
- Never commit secrets, `.env` files, or raw AIS recordings.
