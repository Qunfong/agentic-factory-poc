# Proposed: meter health is computed on demand by `ReadingController` at `GET /meters/health`

- **Status:** Proposed (design writer, idea D120); to be accepted at the idea sign-off
- **Modules:** `com.example.meter` (`ReadingController`, web tests and hidden scenarios)
- **Related:** [proposed-consumption-endpoint-in-reading-controller](proposed-consumption-endpoint-in-reading-controller.md) (F115),
  [proposed-meter-service-storage](proposed-meter-service-storage.md) (F7, not built),
  design [D120](../design/D120/design.md)

## Context

Operators find out too late when a meter goes silent or suddenly uses far more than usual. The
proposal drawing for idea #120 fixes the rules:

- SILENT: the latest reading is older than 24 h, or there is none.
- SPIKE: the latest kWh is greater than 3 × the mean of the 10 readings before it, and never with
  fewer than 10.
- Decided when asked, with no scheduler, no database and no new dependency, on one instance.
- The limits are fixed.

The meter registry lives in `MeterService`. The readings live in a private list in
`ReadingController`, which already serves `GET /meters/{id}/consumption` because the existing test
slices make moving the readings a protected change (see the F115 ADR).

## Decision

1. `GET /meters/health` is a mapping in `ReadingController`. It lists meters through
   `MeterService.findAll()`, reads its own reading list once per request, and returns one entry
   per registered meter, ordered by id, with `statuses` either `["OK"]` or a non-empty subset of
   `["SILENT", "SPIKE"]` in that order.
2. Nothing is stored, cached or scheduled. Each request judges every meter against a single
   "now" read at the start of that request.
3. "Latest" and "the 10 before it" are ordered by `takenAt`, over the meter's readings that are not
   dated after "now". A meter never holds two readings with one `takenAt` (409 on a different
   `kwh`), so no tie-break is needed. `GET /readings/latest` keeps including future readings.
4. The limits (24 h, factor 3, window 10) are constants in code, not configuration.
5. No new bean is added for the rule or for the time source, so existing `ReadingController` test
   slices keep starting unchanged. No existing test changes.
6. `POST /meters` rejects the id `health` with 400 `/problems/validation-failed` on field `id`, so
   no registered meter is shadowed by the new path.

## Alternatives

1. **A `MeterHealthService` bean behind `MeterController`.** Cleaner ownership, but the readings
   must first move out of `ReadingController`. That breaks `ReadingControllerTest` and every slice
   that does not import the new bean, which means protected test changes. Deferred until the
   readings move for another reason.
2. **A `health` field on every item of `GET /meters`.** No new path, but it contradicts the
   drawing, changes an existing response and is served by a controller that cannot see the
   readings.
3. **An Actuator `HealthIndicator`.** No new dependency, but it mixes device health into service
   health, and liveness or readiness could then act on a quiet field device.
4. **A scheduled evaluator with stored state or alerts.** Excluded by the drawing ("decided when
   asked, no scheduler").

## Consequences

- `ReadingController` serves a second path family under `/meters`. Scenarios for this endpoint
  must slice `ReadingController` (or all controllers) and import `MeterService`.
- Every request scans all readings once. The F142 cap (default 10000 readings) bounds that
  scan; the meter registry has no cap, so the response grows with it.
- `health` stops being a valid meter id.
- A gateway whose clock runs ahead has its newest reading ignored until that moment passes.
- Because results depend on the real clock, tests and hidden scenarios use clear offsets (hours)
  and avoid the exact 24 h boundary.
- When the readings move into a service (the F7 proposal or a `ReadingStore`), this mapping and the
  consumption mapping move with them.

## Re-evaluation triggers

- The readings move to a service bean or to persistence.
- A second instance is deployed (on-demand evaluation of per-instance memory would then give
  different answers per instance).
- Operators need alerts pushed to them, not pulled (a scheduler would then be needed, which the
  current constraints rule out).
- The limits need to become configurable.
