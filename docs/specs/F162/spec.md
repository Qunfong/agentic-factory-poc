# F162: GET /meters/health also flags SPIKE when the latest reading exceeds 3 x the mean of the 10 before it

Source: feature issue #162, decomposed from design idea [D120](../../design/D120/design.md) (feature 2 of 2; builds on [F161](../F161/spec.md), which shipped `GET /meters/health` with `OK` / `SILENT`).

## Problem

`GET /meters/health` tells an operator which meters went quiet, but not which ones suddenly use far more than usual. D120 fixes the rule: a meter is SPIKE when its latest reading's kWh is greater than 3 x the mean of the 10 readings immediately before it (by `takenAt`), and never with fewer than 10 such readings. SPIKE can appear together with SILENT. The response shape does not change; only a new value can appear in `statuses`.

## Grounding

- Capability touched: meters and readings, package `com.example.meter`. No new package, no new bean.
  - `ReadingController.health()` (F161) reads `Instant.now()` once, walks the `readings` snapshot once building `Map<String, Instant>` (latest `takenAt` per meter, skipping future readings), and maps `meters.findAll()` to `MeterHealth(id, List.of(status(latest, now)))`.
  - `ReadingController.Reading(String meterId, Instant takenAt, BigDecimal kwh)`; `kwh` is `@DecimalMin("0")` and `@KwhBounds` (at most 12 integer digits, 30 decimals; F142), so a sum of 10 values cannot overflow and is never negative.
  - One reading per (`meterId`, `takenAt`) (F119), so ordering by `takenAt` needs no tie-break.
  - `MeterService.findAll()` is ordered by id ascending.
- ADRs read and followed (no new ADR needed):
  - [proposed-meter-health-on-demand](../../adr/proposed-meter-health-on-demand.md) (D120): mapping in `ReadingController`; on demand; one "now" per request; "latest" and "the 10 before it" ordered by `takenAt` over readings not after "now"; limits (24 h, factor 3, window 10) are constants in code; no new bean; `statuses` is `["OK"]` or a non-empty subset of `["SILENT", "SPIKE"]` in that order.
  - [proposed-consumption-endpoint-in-reading-controller](../../adr/proposed-consumption-endpoint-in-reading-controller.md) (F115): readings stay in `ReadingController`.
  - [proposed-reading-natural-key-idempotency](../../adr/proposed-reading-natural-key-idempotency.md) (F119).
  - D120 decisions: strict boundaries (exactly 3 x is not a spike), exact `BigDecimal` comparison `latest x 10 > 3 x sum` with no rounding (decision in "Recommendation"); mean of zero keeps the literal rule, so any positive latest over ten zero readings is SPIKE (decision 4).
- Existing test `MeterHealthTest` (F161) stays unchanged and must stay green: its meters have at most two readings, so none can become SPIKE.
- No `app/pom.xml` change, no migration, no red-tier path, no existing test changed.
- **Protected change needed:** none.

## Data shape

```java
package com.example.meter;

// ReadingController: unchanged wire record; only the Javadoc changes
/** Health of one registered meter; statuses is ["OK"] or a non-empty subset of ["SILENT", "SPIKE"] in that order. */
public record MeterHealth(String meterId, List<String> statuses) {}

// ReadingController: new constants next to the F161 ones (D120 decision: fixed, not configuration)
static final String STATUS_SPIKE = "SPIKE";
static final int SPIKE_WINDOW = 10;                              // readings before the latest
static final BigDecimal SPIKE_FACTOR = BigDecimal.valueOf(3);    // latest > 3 x mean
```

Energy is `BigDecimal` throughout; no `double`, no division, no rounding. Time is `Instant` (UTC); "now" stays `Instant.now()` read once per request (no `Clock` bean).

Error cases: none new. `GET /meters/health` is a read with no side effects and no endpoint-specific error (never 404; empty registry gives `[]`).

Rules check: energy `BigDecimal`, time `Instant`; nothing new to validate (no new input); no write, so no idempotency key needed; no new package or bean.

## Interfaces

```java
// ReadingController
@GetMapping("/meters/health")
public List<MeterHealth> health() {
    // not implemented:
    // Instant now = Instant.now();                                  // once per request
    // one pass over the readings snapshot: group readings with !takenAt.isAfter(now) by meterId
    // per registered meter (meters.findAll(), ordered by id):
    //   sort that meter's readings by takenAt descending; latest = first (or none)
    //   statuses = statuses(latest == null ? null : latest.takenAt(), now,
    //                       spike(latest kwh, kwh of the next SPIKE_WINDOW readings))
}

/** Unchanged from F161: SILENT if latest is null or more than SILENT_AFTER before now; otherwise OK. */
static String status(Instant latestNotAfterNow, Instant now) { /* existing */ }

/**
 * True iff before.size() >= SPIKE_WINDOW and latest x SPIKE_WINDOW > SPIKE_FACTOR x sum(first SPIKE_WINDOW of before).
 * `before` holds the readings immediately before the latest, newest first. latest null -> false. Pure, static.
 */
static boolean spike(BigDecimal latest, List<BigDecimal> before) { /* not implemented */ }

/** ["OK"] when neither applies; else ["SILENT"], ["SPIKE"] or ["SILENT", "SPIKE"], in that order. Pure, static. */
static List<String> statuses(Instant latestNotAfterNow, Instant now, boolean spike) { /* not implemented */ }
```

| Method and path | Change |
| --- | --- |
| `GET /meters/health` | `statuses` can now also be `["SPIKE"]` or `["SILENT", "SPIKE"]`; shape, order, status code and media type unchanged |
| all other endpoints | unchanged |

## Behaviour per acceptance criterion

Common definitions (from D120 and F161): for a registered meter, take its readings whose `takenAt` is not after "now" and order them by `takenAt`. "Latest" is the one with the greatest `takenAt`; "the 10 before it" are the 10 with the next-greatest `takenAt`, regardless of posting order. A meter is SPIKE iff it has at least 10 readings before its latest and `latest.kwh x 10 > 3 x (sum of those 10 kwh)`, compared with `BigDecimal.compareTo` (scale-insensitive, exact).

### AC-F162-1: latest > 3 x mean -> ["SPIKE"]; exactly 3 x -> ["OK"]
A meter with 10 readings of 1 kWh (for example 2 h to 11 h ago) and a latest reading of 3.1 kWh 1 hour ago has `statuses` `["SPIKE"]` (31 > 30). The result is the same if the 3.1 kWh reading is posted first and the 10 older ones after it, because order is by `takenAt`, not by arrival. With exactly 3 kWh as the latest (30 > 30 is false) `statuses` is `["OK"]`. Since the latest is 1 h old, SILENT does not apply.

### AC-F162-2: fewer than 10 readings before the latest -> never SPIKE
With 0 to 9 readings before the latest (counting only readings not after "now"), SPIKE is never added. Example: 9 readings of 1 kWh, then a latest of 100 kWh 1 h ago gives `["OK"]`. A meter with no reading is still `["SILENT"]` (F161).

### AC-F162-3: only the 10 immediately before the latest count; future readings never count
Readings older than the 10 immediately before the latest are ignored. Example: one reading of 1000 kWh (oldest), then 10 of 1 kWh, then a latest of 4 kWh 1 h ago gives `["SPIKE"]` (40 > 30; the 1000 kWh reading is the 12th newest and outside the window). A reading with `takenAt` after "now" is dropped before "latest" and the window are chosen: it is never the latest and never in the window. Example for tests: 10 readings of 1 kWh, a latest of 3.1 kWh 1 h ago and a reading of 1 kWh 48 h in the future gives `["SPIKE"]`; 10 readings of 1 kWh and only a future reading of 100 kWh (no other latest) gives `["OK"]` if the newest past reading is less than 24 h old, because the newest past reading (1 kWh) becomes the latest with only 9 before it.

### AC-F162-4: SILENT and SPIKE together, in that order; OK is never combined
A meter with 10 readings of 1 kWh (older than the latest) and a latest reading of 10 kWh 25 h old has `statuses` `["SILENT", "SPIKE"]`, in exactly that order. `statuses` is always exactly one of `["OK"]`, `["SILENT"]`, `["SPIKE"]`, `["SILENT", "SPIKE"]`; `"OK"` never appears with another value, and no value appears twice.

## Out of scope

- Configurable factor, window or 24 h limit; a `Clock` bean.
- A minimum absolute kWh for SPIKE (D120 decision 4 keeps the literal rule over a mean of zero).
- Query filters (`?status=`), a single-meter variant, paging, history of past spikes.
- Changing SILENT, the response shape, `GET /readings/latest`, or `POST /readings` validation.
- Moving the readings out of `ReadingController`.

## Open questions

1. **Timing of the earlier readings in the ACs.** AC-F162-1, -2 and -3 fix only the latest reading's age (1 h, where given) and kWh; they do not say when the 10 earlier readings were taken. The spec treats them as any `takenAt` before the latest and not after "now" (tests use hour offsets, for example 2 h to 12 h ago). AC-F162-3's example gives no age for its latest 4 kWh reading; the expected `["SPIKE"]` (without SILENT) implies it is less than 24 h old, so tests use 1 h. Please confirm.
2. **Mean of zero.** Not in the issue; the spec follows D120 decision 4 (ten readings of 0 kWh and any positive latest is SPIKE; a latest of 0 is not). Not asserted by the ACs.
