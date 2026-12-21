# ADR-0016: Data licensing and privacy: licence-clean public demo, restricted live view, minimised personal data

- **Status:** Proposed (for review); not legal advice, needs your own review of the terms
- **Date:** 2026-12-10
- **Related:** R6, PR 02, PR 46

## Context

- aisstream.io: "no published reuse terms" (per Open Waters' source table) [Verified via Open Waters page].
- Open Waters: "Passing AIS records to someone else as a feed, API response, or download is
  redistribution". Per-source terms apply: Kystverket NLOD 2.0, Digitraffic CC BY 4.0, volunteer
  receptions CC0 with the aggregate under ODbL, and **AISHub prohibits passing positions to others** (for
  existing members from 1 January 2027). The `source` field must be kept. [Verified]
- BSH Kiel AIS archive: Datenlizenz Deutschland – Namensnennung 2.0 (per the 2025 record)
  [Verified via catalogue search snippet; confirm per dataset].
- OSM-derived geofences: ODbL.
- Under GDPR, MMSIs and tracks of **leisure craft** (often Class B, owned by individuals) can be
  personal data. Commercial vessel positions are broadcast for safety and widely published, but
  retention and purpose limitation still apply.

## Decision

1. **Public demo = REPLAY mode on BSH-derived fixtures** with attribution ("Datenquelle: BSH, dl-de/by-2-0").
2. **LIVE mode is restricted** (basic-auth demo login for reviewers) until the redistribution terms of
   the live source are confirmed for the planned use. Upstream `source` is kept in raw envelopes
   and states.
3. **Privacy minimisation:** in public views, Class B vessels without a commercial ship type are
   shown without name or MMSI (category only). Retention: positions 30 d, raw Kafka 7 d, archives
   private. Fixtures are pseudonymised (HMAC MMSI mapping, Class B names replaced).
4. Attribution page in the web UI (BSH, OSM/ODbL, tile provider, live source).
5. A short privacy note in the README (purpose, data categories, retention, contact).

## Alternatives considered

| Alternative | Why not chosen |
|-------------|----------------|
| Public live map from Open Waters | Redistribution terms are unclear for mixed upstreams, especially AISHub-derived data |
| Ignore licensing ("it's public data") | Unprofessional. A German hiring manager will notice. |

## Consequences

- Positive: a defensible public demo; a visible compliance mindset (DSGVO awareness is valued in Germany).
- Negative: the public demo is not "live" (clearly labelled); extra work for pseudonymisation and attribution.

## Revisit when

- Live source terms are confirmed for public display.
- An own receiver provides first-party data (it is then yours to publish, minus privacy constraints).
