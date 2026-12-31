# ADR-0014: Frontend with React + TypeScript + Vite + MapLibre GL JS; polling first, then SSE

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** FR-WEB-1..2, FR-API-6, PR 17, PR 30, PR 32

## Context

The frontend is a demo surface, not the focus. It must show a few hundred moving vessels, polygon
overlays, side panels and a chat. It must be quick to build and familiar to reviewers.

## Decision

- **React + TypeScript + Vite** for panels and chat. **MapLibre GL JS** (open source, WebGL, vector
  tiles) for the map, with vessel rendering through a GeoJSON source and symbol layers rotated by COG/heading.
- Tiles from a configurable provider with correct attribution (OpenFreeMap or a MapTiler free tier
  [Assumption: verify terms]). Never the OSM tile servers for production traffic (usage policy).
- **Live updates:** polling `/vessels` every 5 s in the walking skeleton (PR 17), replaced by **SSE**
  in PR 32. SSE is one-directional server push, HTTP/1.1-friendly and auto-reconnecting. That is
  all we need. WebSockets would add bidirectional complexity for nothing.
- Scope cap: about 1.5–2.5k lines of TypeScript, one Vitest suite, one Playwright smoke test.

## Alternatives considered

| Alternative | Why not chosen |
|-------------|----------------|
| Leaflet | Simpler, raster-oriented; rotation and many markers are less smooth. A fine fallback. |
| Flutter Web (author's background) | Heavier for map work. Less common for map dashboards in backend-focused portfolios. |
| Angular | More boilerplate for a small UI |
| Server-side rendered (Thymeleaf) | Poor fit for live maps |
| WebSocket | Unnecessary bidirectionality |

## Consequences

- Positive: fast to build, widely recognised, good performance.
- Negative: a second toolchain (Node) in the repo and CI. Kept isolated in `apps/web`.

## Revisit when

- Vessel counts grow into thousands (consider deck.gl or tiled server-side rendering).
