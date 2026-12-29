# F197: GET /meters/health reads meters and readings as one consistent view

Issue #197; follow-up of #180 (PR #171, finding 1). Builds on [F161](../F161/spec.md) (GET /meters/health).

## Problem

`ReadingController.health()` (`app/src/main/java/com/example/meter/ReadingController.java`) currently iterates the
`readings` list first and calls `meters.findAll()` afterwards. Under concurrent writes, a meter can be registered and
given a reading between those two reads. The response then lists the meter, because it is in the registry snapshot, but
not its reading, because the readings snapshot is older. The meter shows as `["SILENT"]` with a stored, recent reading.
No state of the service ever looked like that.

Why reading the registry first fixes it: `POST /readings` calls `meters.find(meterId)` before it stores anything
(`ReadingController.add`), so every stored reading belongs to a meter that was registered before it. If the registry is
read at time T1 and the readings snapshot is taken at T2 >= T1, then every meter in the response was registered before
T1, and every reading stored before T1 is in the T2 snapshot. Readings stored between T1 and T2 can also appear. That is
fine, because they are real data for a meter that was already registered.

## Grounding

- Capability package: `com.example.meter` (no sub-package). Touched: `ReadingController.health()`. Read only:
  `MeterService.findAll()` (a sorted copy of a `ConcurrentHashMap`'s values) and `ReadingController.readings` (a
  `CopyOnWriteArrayList` whose iterator is a snapshot).
- ADRs: none cover the `meter` application packages; ADRs 0001–0030 are about the factory. ADR-0022/0030 govern
  `no_scenario` (used for AC-F197-1).
- Not greenfield: this changes the order of two reads in an existing method.

## Data shape

Unchanged. The response is still `List<ReadingController.MeterHealth>`, with `MeterHealth(String meterId, List<String> statuses)`.
There is no new record, field, status, `ProblemDetail` type, or storage.

## Interfaces

```java
// ReadingController (existing class, existing signature; only the body order changes)
@GetMapping("/meters/health")
public List<MeterHealth> health() {
    // 1. Instant now = Instant.now();                       one "now" per response (unchanged)
    // 2. List<Meter> registered = meters.findAll();         registry FIRST, before any reading is read
    // 3. iterate readings (snapshot iterator), keep !takenAt.isAfter(now), group by meterId
    // 4. map `registered` (already id-ascending) to MeterHealth exactly as today (statuses/spike unchanged)
    // not implemented
}

// MeterService (unchanged, read only)
public List<Meter> findAll();   // id ascending, never null

// ReadingSource / readingsOf: unchanged and not used by health()
```

Error cases: none new. `health()` has no inputs and throws no domain exception, so it is always 200.

Rule check:
- Money/energy `BigDecimal`, time `Instant`: unchanged (`kwh` is `BigDecimal`, `now` and `takenAt` are `Instant`).
- Validation at the boundary: there is no input.
- Idempotency: GET is read-only, and there is no write.
- No new top-level technical packages, no `app/pom.xml` change, no migration.

## Behaviour per AC

### AC-F197-1: registry is read before any reading (no scenario)
`health()` calls `meters.findAll()` exactly once, and before it touches `readings` in any way (iteration, `size()`,
`stream()`). It uses that list as the set of meters in the response. It does not call `findAll()` again after the
readings are read. The result: for every meter in the response, every reading stored for it before `health()` began is
part of the readings snapshot. Its statuses are then computed from that snapshot with the unchanged F161 rules. A stored
reading whose `takenAt` is after `now` is still ignored, as the fourth criterion of F161 requires; that is not "lacking" a reading.

This cannot be reached by a black-box scenario (the issue says so), so it is listed under `no_scenario` in
`work-items.json`. Cover it with a new unit test, `MeterHealthConsistencyTest`, that makes the race deterministic. Sketch:

```java
// Construct ReadingController directly with a MeterService whose findAll() injects a write.
// In findAll(): register "m-race" in the real registry and store a recent reading for it via
// controller.add(...), then return super.findAll() (or the equivalent with a Mockito spy + doAnswer).
// Assert: health() contains m-race with ["OK"].
// With the old order (readings first), the readings snapshot is taken before the injected reading, so m-race is
// ["SILENT"] and the test fails.
```

The test must fail against the current code and pass after the change. It has the tag `@Tag("AC-F197-1")`.

### AC-F197-2: 200, every pre-registered meter exactly once, same statuses as before
`GET /meters/health` returns 200 with `application/json`. It holds one `MeterHealth` per meter registered before the
request, with no duplicates, ordered by id ascending as today. Statuses (`OK`, `SILENT`, `SPIKE`, combinations and
order) are computed exactly as before this change. Every existing test in `MeterHealthTest` and
`MeterHealthSpikeTest` stays green without edits. The new test class adds one test with the tag `@Tag("AC-F197-2")`.
It registers several meters, some with recent readings, some with stale readings and one with none, and checks that
each id appears once with the expected statuses.

## Out of scope

- Locking writes, or making `health()` take `writeLock`.
- Any change to the response format, status rules, ordering or `now` semantics.
- Changing other endpoints (`/readings/latest`, `/readings/count`, consumption, export), which read a single meter
  after `meters.find` and do not have this two-snapshot problem.
- `MeterService` changes.

## Open questions

None. The issue gives the business rule completely. Interpretation used, not a new rule: "a meter never lacks a reading"
means the reading is part of the snapshot used for the status. Readings with a future `takenAt` remain ignored, as in
the fourth criterion of F161, which keeps AC-F197-2's "same statuses as before".
