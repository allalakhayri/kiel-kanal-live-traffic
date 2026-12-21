# 04 — Maritime Domain, Geospatial Model, State Model, Lock Waits and ETA

AIS is not GPS telemetry. It is a self-reported, partially manual, lossy radio broadcast that
reaches us through third-party receivers and aggregators. Every rule below follows from that.

## 1. AIS facts the design depends on

| Fact | Status | Design consequence |
|------|--------|--------------------|
| Position reports carry only a **UTC second (0–59)**. 60 = not available, 61–63 = special modes. | [Verified: aisstream schema "AIS UTC-second timestamp"] | Event time = reception time (refined). See [03 §5](03-streaming-design.md). |
| "Not available" sentinels: lat 91, lon 181, SOG 102.3 kn, COG 360°, heading 511, ROT −128 | [Assumption: ITU-R M.1371, verify against the decoder library and spike data] | Mapped to `null` plus a quality flag, never treated as numbers |
| Class A reporting interval depends on speed and status: ~3 min at anchor or moored, 2–10 s underway. Class B: ~30 s moving, ~3 min slow. Static data every ~6 min. | [Assumption: ITU-R M.1371] | Staleness thresholds depend on class and motion (§6.3). The stationarity window needs ≥ 2 reports. |
| Static and voyage data (name, type, dimensions, destination, draught, ETA) are **entered manually** and often wrong or outdated | [Assumption: well-known data-quality issue] | Weak signals only. Never the basis of state transitions. |
| Navigational status (at anchor, moored, underway) is **set manually** and often stale | [Assumption] | Supporting evidence only. Motion comes from positions. |
| MMSI is 9 digits. The first digits encode the type of station: ship stations start with a MID (2xx–7xx, e.g. 211/218 = Germany). `00` = coast station, `111` = SAR aircraft, `970/972/974` = SART/MOB/EPIRB, `98` = craft tied to a parent ship, `99` = AtoN. | [Assumption: ITU-R M.585] | Classify MMSIs. Only ship stations enter the canal tracker. Others are counted or ignored. |
| Duplicate or shared MMSIs occur (misconfigured transponders, default values like 123456789, spoofing) | [Assumption] | Jump filter, collision metric, conditional fix PR C1 |
| GPS jitter of a stationary vessel is roughly 5–20 m. SOG noise is 0–0.3 kn. | [Assumption: verify on spike data] | Motion uses **displacement over a window**, not instantaneous SOG |
| Ship type is a 2-digit code: 30 fishing, 31–32 towing, 35 military, 36 sailing, 37 pleasure, 50 pilot, 51 SAR, 52 tug, 53 port tender, 55 law enforcement, 6x passenger, 7x cargo, 8x tanker | [Assumption: ITU-R M.1371] | Exclusion categories for waiting statistics |
| aisstream delivers 25 message types, including PositionReport, ShipStaticData, StandardClassBPositionReport, ExtendedClassBPositionReport and StaticDataReport | [Verified] | Subscribe only to position and static types (FilterMessageTypes) to save bandwidth |

### 1.1 Relevant message types

| AIS msg | aisstream name | Use |
|---------|----------------|-----|
| 1, 2, 3 | PositionReport | Class A position |
| 5 | ShipStaticData | Class A static and voyage data (name, IMO, type, dimensions, draught, destination) |
| 18 | StandardClassBPositionReport | Class B position |
| 19 | ExtendedClassBPositionReport | Class B position + static |
| 24 | StaticDataReport | Class B static, in **two parts (A: name, B: type/dimensions)**, which must be merged |
| 4, 21, 27, others | — | Ignored (counted) |

## 2. The Kiel Canal: what we need to know and where it comes from

| Item | Prototype value | Status | Authoritative source to consult |
|------|-----------------|--------|--------------------------------|
| Length / kilometre system | ≈ 98 km, km 0 at Brunsbüttel (west, Elbe), increasing toward Kiel-Holtenau (east, Kiel Fjord) | [Assumption] | WSV (Wasserstraßen- und Schifffahrtsamt Nord-Ostsee-Kanal), ELWIS |
| Lock complexes | Brunsbüttel and Kiel-Holtenau, each with large and small chambers. Some chambers are under construction or out of service. | [Assumption] | WSV publications. Verify chamber geometry visually on OSM and aerial imagery. |
| Speed limit | ≈ 15 km/h (≈ 8.1 kn) for most vessels | [Assumption] | Seeschifffahrtsstraßen-Ordnung / NOK traffic rules |
| Passing places (Weichen / sidings) | Large vessels wait in sidings for oncoming traffic, depending on size-based traffic groups | [Assumption] | NOK traffic regulations |
| Typical transit | ≈ 7–9 h | [Assumption] | Our own measurements (PR 39 publishes them) |
| Side entry | **Gieselau Canal** (link to the Eider), so a vessel may enter or exit the NOK without passing Brunsbüttel or Holtenau | [Assumption] | OSM, WSV |
| Ferries | Many free ferry crossings over the canal: constant short cross-canal movements | [Assumption] | OSM (`route=ferry`) |
| Ports / berths inside the canal | Rendsburg, Brunsbüttel and Holtenau harbour berths and others: voyages can start or end mid-canal | [Assumption] | OSM, port websites |

**Decision ([ADR-0010](../adr/0010-canal-geometry-and-crs.md)):** for the prototype we hand-build
the geofences from OpenStreetMap geometry and aerial imagery, **calibrated against recorded data**:
a heat map of stationary positions from the PR 02 recording shows where ships actually wait.
The data set is versioned (`geofenceVersion`), documented in `data/geo/PROVENANCE.md`, and
licensed as an OSM derivative (ODbL) with attribution. We never call it official.

## 3. Geospatial model

### 3.1 Coordinate reference systems

- **Storage and interchange:** WGS 84 (EPSG:4326), as AIS uses.
- **Metric computation:** ETRS89 / UTM zone 32N (**EPSG:25832**), the standard projected CRS for
  northern Germany. Distances, buffers and linear referencing in metres happen here (proj4j
  transform in the processor; `ST_Transform` in PostGIS).
- We do not compute distances in degrees. A unit test asserts a known canal-km distance to ±0.5 %.

### 3.2 Geofence feature set (`data/geo/kiel-canal.geojson`)

| Feature kind | Geometry | Purpose |
|--------------|----------|---------|
| `CANAL_CENTERLINE` | LineString, km 0 → km end | Linear referencing (canal km), direction |
| `CANAL_CORRIDOR` | Polygon (waterway, excluding lock chambers) | "Inside canal" |
| `LOCK_CHAMBER` | Polygon per chamber, `lock` = BRUNSBUETTEL / KIEL_HOLTENAU, `chamber=…` | "In lock" |
| `LOCK_FOREBAY` | Polygon per lock and side (`side` = SEAWARD / CANAL) | Waiting area candidates |
| `APPROACH` | Larger polygon per end (Elbe off Brunsbüttel; Kiel Fjord off Holtenau) | "Approaching", ETA to lock |
| `SIDING` | Polygons for passing places | `STOPPED_IN_CANAL` explanation |
| `BERTH_EXCLUSION` | Polygons for known berths (pilot, bunkering, harbour) | Stationary here does not count as waiting |
| `SIDE_ENTRY` | Polygon at the Gieselau junction | Entry or exit not via the locks |
| `FERRY_CROSSING` | Small polygons around ferry routes | Ferry heuristics |

### 3.3 Classification rules

1. Transform the position to UTM. Query an STR-tree for candidate features.
2. **Priority when features overlap:** `LOCK_CHAMBER` > `LOCK_FOREBAY` > `CANAL_CORRIDOR` > `APPROACH` > outside.
3. **Hysteresis against GPS noise on borders:** a new location is adopted only after **2
   consecutive reports or 30 s** inside it, whichever comes later. Boundaries have a 15 m
   tolerance buffer for the "still inside" check.
4. **Linear referencing:** project onto the centreline (JTS `LengthIndexedLine`) to get `canalKm` and
   the lateral offset. If the offset is > 300 m, the projection is invalid (e.g. a vessel in a
   side harbour), so `canalKm = null`.
5. **Direction:** `EASTBOUND` if canal km increases over the last 10 min (robust) or, if that
   is not determinable, if COG lies within ±60° of the centreline bearing at that km.

## 4. Why the proposed linear state machine is not enough

The brief proposed `UNKNOWN → APPROACHING → ENTERED_CANAL → INSIDE_CANAL → APPROACHING_LOCK →
WAITING_AT_LOCK → TRANSITING_LOCK → EXITED`. It is a good first intuition, but it breaks on real data:

| Real situation | Problem with a single linear enum |
|----------------|-----------------------------------|
| A vessel stops in a siding for 40 min to let a large ship pass | It is neither "inside canal" nor "waiting at lock". A single enum forces a wrong label. |
| The AIS signal disappears for 20 min in the middle of the canal | Where is "LOST" in the sequence? It is orthogonal to location. |
| A vessel waits at Holtenau, enters, then **turns back** | The sequence assumes progress in one direction |
| A transit starts at a Rendsburg berth or via the Gieselau Canal | There is no ENTERED_CANAL through a lock |
| A ferry crosses the canal 60 times a day | Each crossing would look like "entered/exited canal" |
| A vessel is in the Holtenau forebay right after **exiting** the lock (pilot change) | "APPROACHING_LOCK → WAITING_AT_LOCK" would count it as waiting |
| ENTERED_CANAL and EXITED are moments, not states | Mixing events and states in one enum makes durations ambiguous |

## 5. Refined model: orthogonal dimensions + transit entity

```text
VesselTrackState
├── location  : OUTSIDE | APPROACH(end) | LOCK_FOREBAY(lock, side) | LOCK_CHAMBER(lock) | CANAL(km) | SIDE_ENTRY
├── motion    : MOVING | SLOW | STATIONARY | UNKNOWN          (from a displacement window)
├── freshness : LIVE | STALE | LOST                            (from report age, class-aware)
├── activity  : derived = f(location, motion, history, vessel category)
│               TRANSITING | WAITING_FOR_LOCK | IN_LOCK | STOPPED_IN_CANAL | MOORED | UNDERWAY_OUTSIDE | UNKNOWN
├── transit   : null | Transit(id, direction, entry, startedAt, lastCanalKm)
└── lockWait  : null | WaitSession(lock, since, evidence, quality)
```

**Events, not states:** `TRANSIT_STARTED`, `TRANSIT_COMPLETED`, `LOCK_ENTERED`, `LOCK_EXITED`,
`LOCK_WAIT_STARTED`, `LOCK_WAIT_ENDED`, `VESSEL_LOST`, `VESSEL_REACQUIRED` are emitted on
transitions. The user's original "ENTERED_CANAL"/"EXITED" become events.

### 5.1 Location transitions (eastbound example; westbound is symmetric)

```mermaid
stateDiagram-v2
  [*] --> OUTSIDE
  OUTSIDE --> APPROACH_WEST: enters Elbe approach polygon
  APPROACH_WEST --> OUTSIDE: leaves (not canal-bound)
  APPROACH_WEST --> FOREBAY_BRB_SEA: enters seaward forebay
  FOREBAY_BRB_SEA --> CHAMBER_BRB: enters lock chamber / LOCK_ENTERED
  CHAMBER_BRB --> FOREBAY_BRB_CANAL: leaves chamber canal-side / LOCK_EXITED
  FOREBAY_BRB_CANAL --> CANAL: enters corridor / TRANSIT_STARTED(EASTBOUND)
  CANAL --> CANAL: canal km advances (sidings, stops allowed)
  CANAL --> FOREBAY_HOL_CANAL: reaches Holtenau canal-side forebay
  FOREBAY_HOL_CANAL --> CHAMBER_HOL: LOCK_ENTERED
  CHAMBER_HOL --> FOREBAY_HOL_SEA: LOCK_EXITED / TRANSIT_COMPLETED
  FOREBAY_HOL_SEA --> APPROACH_EAST
  APPROACH_EAST --> OUTSIDE
  CANAL --> SIDE_ENTRY: leaves via Gieselau / TRANSIT_COMPLETED(exit=GIESELAU)
  FOREBAY_BRB_CANAL --> CHAMBER_BRB: turns back / TRANSIT_ABANDONED
```

### 5.2 Transit lifecycle

```mermaid
stateDiagram-v2
  [*] --> NONE
  NONE --> IN_PROGRESS: passed a lock into the canal, or entered via side entry, or first seen moving in canal (entry=UNKNOWN, partial)
  IN_PROGRESS --> COMPLETED: exited at the opposite end (lock or side entry)
  IN_PROGRESS --> ABANDONED: exited at the same end it entered
  IN_PROGRESS --> UNRESOLVED: LOST for longer than 6 h while inside
  IN_PROGRESS --> IN_PROGRESS: STALE / reacquired (gap recorded)
  COMPLETED --> [*]
  ABANDONED --> [*]
  UNRESOLVED --> [*]
```

Only `COMPLETED` transits with a known entry and no gap longer than 30 min feed the historical
statistics and ETA v2.

### 5.3 Activity derivation (evaluated on every applied update and punctuation)

| Activity | Rule (all conditions) |
|----------|----------------------|
| `IN_LOCK` | location = `LOCK_CHAMBER` |
| `WAITING_FOR_LOCK` | location ∈ {`LOCK_FOREBAY`, `APPROACH` within `waitRadius` of a lock} ∧ motion ∈ {STATIONARY, SLOW with displacement < 150 m/10 min} for ≥ 5 min ∧ not in `BERTH_EXCLUSION` ∧ category not excluded ∧ **no `LOCK_EXITED` toward this side in the last 30 min** ∧ duration < 24 h |
| `STOPPED_IN_CANAL` | location = `CANAL` ∧ motion = STATIONARY for ≥ 3 min |
| `TRANSITING` | location = `CANAL` ∧ motion ∈ {MOVING, SLOW} |
| `MOORED` | STATIONARY for > 12 h, **or** in `BERTH_EXCLUSION` and STATIONARY for ≥ 10 min |
| `UNDERWAY_OUTSIDE` | location ∈ {OUTSIDE, APPROACH} ∧ MOVING |
| `UNKNOWN` | insufficient evidence (e.g. a single report) |

**Excluded categories** for waiting and transit statistics (still shown on the map): pilot (50),
SAR (51), tug (52), port tender (53), law enforcement (55), dredging (33), vessels with a
`FERRY_CROSSING` pattern (≥ 6 crossings of the corridor per day with near-perpendicular COG), and
unknown type with length < 20 m.

## 6. Motion, waiting and freshness: the details that make it correct

### 6.1 Motion classification (displacement window, with hysteresis)

The motion window keeps the last positions over 10 min (bounded to 64 points) per vessel.

- `STATIONARY`: window span ≥ 3 min **and** ≥ 2 reports **and** all points within **50 m**
  (Class A) / **100 m** (Class B) of the window's medoid.
- `MOVING`: median SOG ≥ 2.0 kn **and** displacement over the window consistent with SOG (±50 %).
- `SLOW`: everything else with enough evidence.
- **Hysteresis:** leaving `STATIONARY` requires displacement > 100 m **or** SOG > 1.5 kn on 2
  consecutive reports. This stops a vessel swinging at anchor from flapping.

**Why not SOG < 0.5 kn?** A moored vessel can report SOG 0.3 kn from GPS noise, and a vessel
creeping toward a lock at 0.4 kn is not waiting. Displacement over time is physically meaningful.
SOG is supporting evidence.

### 6.2 Lock waiting sessions

```text
start:  activity becomes WAITING_FOR_LOCK
        → since = timestamp of the FIRST point of the stationarity window (back-dated),
          not the detection time (which is ≥ 5 min later)
merge:  if the vessel repositions inside the forebay/approach and is stationary again within
        20 min → same session continues
end:    ENTERED_LOCK      — vessel enters a chamber of the same lock         → counted
        DEPARTED_AREA     — leaves the waiting area without entering the lock → not counted
        SIGNAL_LOST       — freshness LOST during the wait                    → not counted
        RECLASSIFIED      — exceeds 24 h → MOORED, session discarded          → not counted
quality: HIGH   — no report gap > 10 min within the session
         MEDIUM — largest gap 10–30 min
         LOW    — gap > 30 min or overlaps a FEED_GAP_DETECTED
```

**Statistics** (`median`, `p90` wait per lock, direction and day) use only `ENTERED_LOCK`
sessions with quality HIGH or MEDIUM and non-excluded categories. Every published statistic
carries `n` (sample size). With n < 10 we show "insufficient data".

**How we avoid wrong waiting times (checklist):**

1. Back-dated start (otherwise systematic underestimation of 5 min).
2. The end is the chamber entry, not "starts moving" (vessels move up inside the forebay in steps).
3. Post-exit stops are excluded (pilot or line handling after leaving the lock).
4. Berths are excluded, and long stays are reclassified as moored.
5. Service craft are excluded.
6. Gaps reduce quality. Feed outages are not treated as vessel silence.
7. Interrupted waits are merged (repositioning).
8. Golden scenarios exist for each of the above (PR 24, PR 26).

### 6.3 Freshness

| Class / motion | STALE after | LOST after |
|----------------|-------------|------------|
| Class A, MOVING | 2 min | 15 min |
| Class A, SLOW / STATIONARY | 8 min (expected interval 3 min) | 30 min |
| Class B, any | 10 min | 30 min |

Freshness is evaluated by **stream-time punctuation**, with the feed-gap grace rule ([03 §5](03-streaming-design.md)).
A LOST vessel stays in state for 24 h (so it can be reacquired into the same transit), and is
then evicted with a tombstone.

## 7. ETA: three levels, stated honestly

> ETAs and waiting times are **estimates derived from public AIS data**. They are not lock
> schedules, not WSV information, and not suitable for navigation or commercial planning. The
> UI, the API (`method`, `excludes`) and the assistant all carry this.

### 7.1 ETA v1: distance / speed (transparent, PR 27)

For a vessel in `CANAL` with a known direction:

```text
target      = next lock in direction of travel (or SIDE_ENTRY if heading there is not inferable → none)
d_remaining = |km(target) − canalKm|                               (metres, along centreline)
v           = EWMA(SOG over last 10 min, α = 0.3), clamped to [3.0, 8.1] kn
              if STOPPED_IN_CANAL: v = typical canal speed (6.5 kn) and band widened
eta         = asOf + d_remaining / v
band        = [asOf + d/(1.2·v), asOf + d/(0.8·v)]
excludes    = ["LOCK_WAITING", "SIDING_STOPS"]
```

For a vessel in `APPROACH` moving toward a lock (COG within ±30° of the bearing to the lock
forebay, SOG > 2 kn): ETA to the **forebay**, using great-circle distance / SOG. Otherwise ETA = null with
`reason = "NOT_APPROACHING"`.

**Known weaknesses (documented, measured):** it ignores siding waits, convoy effects and lock
cycles. Error grows with distance. It is still useful as a baseline.

### 7.2 ETA v2: historical segment times (PR 39)

- Split the canal into 10 km segments. For completed transits, compute the traversal time per
  segment by direction × size class (length < 100 m, 100–200 m, > 200 m; a proxy for the canal
  traffic groups [Assumption]).
- ETA = asOf + Σ median(remaining segments), band = Σ p25 … Σ p75.
- Use v2 when every remaining segment has n ≥ 20 samples in the last 60 days. Otherwise fall
  back to v1 (and say so in `method`).

### 7.3 Backtesting (part of PR 39, and the most valuable artefact)

Replay the archive. For each vessel in the canal, every 10 min, record the prediction, then compare
with the actual `LOCK_ENTERED`/exit time. Publish in `docs/reports/eta-backtest.md`:

- MAE and P90 absolute error by remaining-distance bucket (0–20, 20–50, 50–100 km), v1 vs v2
- **Band coverage:** the share of actual arrivals inside the band (target: ~50 % for a p25–p75 band)
- An honest discussion of failure cases

### 7.4 ETA v3 (not built)

Gradient-boosted models with features such as opposing traffic, time of day and size class are
explicitly **out of scope**. A senior engineer ships the measurable baseline first and models
later, and only when backtesting shows v2's error is the bottleneck.

## 8. Missing data matrix

| Missing | Effect | Handling |
|---------|--------|----------|
| Position (91/181) | No location update | Drop the position, keep the static part |
| SOG | Motion relies on displacement only | Flag `SOG_UNAVAILABLE`. ETA v1 uses displacement-derived speed. |
| COG / heading | Direction from the km trend only | Flag |
| Static data (type, size) | Category UNKNOWN | Included on the map, excluded from wait stats if < 20 m or unknown length |
| Reports for > STALE threshold | Freshness STALE | UI greys the vessel. The assistant mentions staleness. |
| Our feed is down | Stream time stops | No false LOST. FEED_GAP event. API `feedStatus` = DEGRADED / DOWN. |
