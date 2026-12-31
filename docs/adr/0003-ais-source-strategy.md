# ADR-0003: Pluggable AIS sources; replay as a first-class source

- **Status:** Proposed (for review), **urgent**
- **Date:** 2026-12-10
- **Related:** FR-ING-1..5, R1, R2, R6, PR 02, PR 06, PR 08, PR 09

## Context

Verified on 2026-12-10:

- **aisstream.io** "will be deprecated and shut down on December 31, 2026 (UTC)". API key creation is
  "currently disabled". There is "no SLA" and "events are not durably replayed". Direct browser
  connections are not permitted. Slow readers lose messages ("the service drops messages"). The
  subscription must be sent within 3 s and updated at most once per second. Limits: 3 connections
  per account and per IP. ([aisstream docs](https://aisstream.io/documentation))
- **Open Waters AIS** offers `wss://ais.openwaters.io/v0/stream`, described as "frozen to aisstream.io's
  wire format", plus a native `/v1` API and SSE. Personal use is free (token without an account;
  personal tier ~50 msg/s, 400 sq° area). Sources: Kystverket, Digitraffic, volunteer receivers,
  AISHub, and **aisstream.io as an upstream until its shutdown**. Germany/Baltic coverage is not
  stated. Redistribution terms differ per upstream source, and the `source` field must be kept.
  ([openwaters.io](https://openwaters.io/ais/))
- **BSH** publishes AIS logs from a **Kiel measurement site** (2018–2025, `.log` files) under
  Datenlizenz Deutschland – Namensnennung 2.0 (per the 2025 record). The exact receiver location
  and range are **not yet verified** (the catalogue was unreachable for detailed reading).
- **Own receiver:** AIS-catcher (open source, RTL-SDR) can emit NMEA or JSON over UDP/TCP/HTTP/MQTT.
  Range depends on the antenna site [Assumption: 20–40 km].

The original brief made aisstream.io the only source. That design fails on 1 January 2027.

## Decision

1. Ingestion depends on an **`AisSource` port** (`Flow<RawAisMessage>`). Adapters:
   - `AisStreamProtocolSource`: a WebSocket client for the aisstream wire protocol, **configurable
     URL and token**, so it works for aisstream.io until 31-Dec and for Open Waters `/v0`
     afterwards with no code change (PR 06).
   - `ReplaySource`: compressed JSONL recordings with speed and time-shift control (PR 08).
   - `NmeaSource`: NMEA 0183 `!AIVDM` lines from files (BSH archive) or TCP (AIS-catcher) (PR 09, P1).
   - (Not planned) an Open Waters `/v1` native adapter, only if `/v0` proves insufficient.
2. Raw payloads are published **unchanged** with a `content-type` header
   (`application/vnd.aisstream+json`, `text/x-nmea-aivdm`). Decoding happens in the processor,
   using a decoder strategy chosen by content type.
3. **Record now:** from 2026-12-11 to 2026-12-31, record aisstream (if a key is available) and Open
   Waters in parallel for the canal bounding box (PR 02). This gives us coverage numbers per source
   and per upstream `source` field, and a private multi-week dataset for calibration and backtesting.
4. **Demo modes:** `LIVE` (best available live source) and `REPLAY` (licence-clean BSH-derived
   fixtures, time-shifted to "now"). The mode is visible in the API (`meta.feed.mode`) and UI.
   The public demo defaults to REPLAY unless live redistribution is cleared (ADR-0016).
5. The long-term raw archive is the ingestion recorder sink (hourly files, S3 in cloud). Kafka
   Connect S3 sink is rejected for now as operationally heavy.

## Alternatives considered

| Alternative | Why not chosen |
|-------------|----------------|
| Keep aisstream only | Dies in three weeks |
| Switch to Open Waters native `/v1` now | Coverage unknown. The `/v0` compatibility gives the same result at lower risk. |
| Commercial API (Spire/Kpler, MarineTraffic, …) | Paid. Licence restrictions on display. Not justified for a portfolio project. |
| AISHub | Requires contributing a receiver. Redistribution terms are restrictive. |
| Replay only, no live mode | Loses the "real-time" credibility. Kept as a fallback. |

## Consequences

- Positive: survives provider changes; deterministic demos; legally clean public data; a strong
  interview story (risk discovered early, design adapted).
- Negative: an NMEA decoder is needed (library or own implementation for message types
  1/2/3/5/18/19/24, decided in PR 09). Two raw formats exist in one topic. Live coverage
  after Jan 1 is uncertain.
- Follow-up: PR 02 analysis report decides the primary live source and whether PR 09 is P0 or P1.

## Revisit when

- PR 02 shows Open Waters coverage of the canal drops below a usable level after Jan 1 (then
  evaluate an own receiver or REPLAY-only live mode).
- A source with clear redistribution terms and canal coverage appears.
