# F119: Sending a reading twice must be safe (idempotent `POST /readings`)

Source: feature issue #119.

## Problem

A meter gateway resends a reading when it gets no answer. Today `POST /readings` appends every request, so a resend is stored again and counts (`/readings/count`), sums (`/meters/{id}/consumption`), lists and the CSV export come out too high. The gateway operator needs a resend to be safe: the same reading posted again must not be stored twice, and a resend that disagrees with what is stored must be reported, not silently stored or overwritten.

## Grounding

- Capability touched: readings, package `com.example.meter`. No new package.
  - `ReadingController` holds the readings in memory (`CopyOnWriteArrayList<Reading>`), with the record `Reading(@NotBlank String meterId, @NotNull Instant takenAt, @NotNull @DecimalMin("0") BigDecimal kwh)`. `POST /readings` validates (`@Valid`), calls `meters.find(meterId)` (404 `/problems/meter-not-found`) and then `readings.add(...)` unconditionally, returning 201. `DELETE /readings?meterId=` does `readings.removeIf(...)`. All reads iterate a snapshot.
  - `MeterService.register` already shows the house pattern for a conflict: atomic `putIfAbsent`, exception, 409 problem.
  - `MeterProblemHandler` maps each domain exception to an RFC 9457 `ProblemDetail` with `Content-Type: application/problem+json` (e.g. `alreadyRegistered` -> 409 `/problems/meter-already-registered`).
- ADRs read: 0001; [proposed-meter-service-storage](../../adr/proposed-meter-service-storage.md) (not implemented: readings still live in `ReadingController`; this feature does not move them), [proposed-problem-global-errors](../../adr/proposed-problem-global-errors.md) and [proposed-problem-field-errors](../../adr/proposed-problem-field-errors.md) (problem shape, followed).
- Real choice: what makes two posts "the same reading" (natural key in the body versus an `Idempotency-Key` header or a client id) and how the check-then-store is made atomic. See [proposed-reading-natural-key-idempotency](../../adr/proposed-reading-natural-key-idempotency.md).
- No `app/pom.xml` change, no migration, no red-tier path.
- **Protected change needed:** two existing tests assert the old "store every post" behaviour and fail once this feature is built. See Open question 1 and the protected-change request there.

## Data shape

The wire shape of `Reading` does not change. Idempotency key: **(`meterId`, `takenAt`)**, compared as `String.equals` (exact, case-sensitive, as everywhere else) and `Instant.equals` (so every textual form of the same instant is one key). `kwh` is not part of the key; it decides between "same reading" (`compareTo == 0`) and "conflict".

```java
// in ReadingController: private key of the dedup check; never on the wire
private record ReadingKey(String meterId, Instant takenAt) {}

// in ReadingController: one lock for every write to `readings` (POST and DELETE); reads stay lock-free
private final Object writeLock = new Object();
```

New exception:

```java
package com.example.meter;

/** A reading with the same meterId and takenAt but a different kwh is already stored; mapped to 409 /problems/reading-conflict. */
public class ReadingConflictException extends RuntimeException {
    private final ReadingController.Reading stored;
    public ReadingConflictException(ReadingController.Reading stored) {
        // not implemented: super("Meter '" + stored.meterId() + "' already has a reading at " + stored.takenAt()
        //                        + " with a different kwh"); this.stored = stored;
    }
    public ReadingController.Reading stored() { /* not implemented */ }
}
```

Wire examples (meter `m-1` registered, nothing stored yet):

```text
POST /readings {"meterId":"m-1","takenAt":"2026-01-01T00:00:00Z","kwh":12.5}
-> 201 application/json {"meterId":"m-1","takenAt":"2026-01-01T00:00:00Z","kwh":12.5}

POST /readings {"meterId":"m-1","takenAt":"2026-01-01T00:00:00.000Z","kwh":12.50}
-> 200 application/json {"meterId":"m-1","takenAt":"2026-01-01T00:00:00Z","kwh":12.5}     (the stored reading)

POST /readings {"meterId":"m-1","takenAt":"2026-01-01T00:00:00Z","kwh":13}
-> 409 application/problem+json
   {"type":"/problems/reading-conflict","title":"Reading conflict","status":409,
    "detail":"Meter 'm-1' already has a reading at 2026-01-01T00:00:00Z with a different kwh"}

POST /readings {"meterId":"m-2","takenAt":"2026-01-01T00:00:00Z","kwh":13}      (m-2 registered)
-> 201
```

## Interfaces

```java
// ReadingController: POST /readings now returns ResponseEntity so it can answer 201 or 200.
// @ResponseStatus(HttpStatus.CREATED) is removed from this method.
@PostMapping("/readings")
public ResponseEntity<Reading> add(@Valid @RequestBody Reading reading) {
    // not implemented:
    // meters.find(reading.meterId());                         // 404 first, as today; nothing stored
    // synchronized (writeLock) {                               // AC-F119-6: check and add are one step
    //     Optional<Reading> stored = readings.stream()
    //             .filter(r -> r.meterId().equals(reading.meterId()) && r.takenAt().equals(reading.takenAt()))
    //             .findFirst();
    //     if (stored.isEmpty()) { readings.add(reading); return ResponseEntity.status(CREATED).body(reading); } // AC-F119-1, -4
    //     if (stored.get().kwh().compareTo(reading.kwh()) == 0) return ResponseEntity.ok(stored.get());        // AC-F119-2, -5
    //     throw new ReadingConflictException(stored.get());                                                       // AC-F119-3
    // }
}

@DeleteMapping("/readings")
@ResponseStatus(HttpStatus.NO_CONTENT)
public void deleteByMeter(@RequestParam String meterId) {
    // not implemented: synchronized (writeLock) { readings.removeIf(r -> r.meterId().equals(meterId)); }   // AC-F119-7
}

// MeterProblemHandler: one new handler in the style of alreadyRegistered
@ExceptionHandler
ResponseEntity<ProblemDetail> readingConflict(ReadingConflictException e) {
    // not implemented: 409, type /problems/reading-conflict, title "Reading conflict", detail e.getMessage(),
    //                  Content-Type application/problem+json
}
```

No `MeterService` or repository method changes. Every GET endpoint is unchanged.

Error cases of `POST /readings` (in this order):

| Case | Exception | ProblemDetail type | Status |
| --- | --- | --- | --- |
| body invalid (blank `meterId`, missing `takenAt`, negative or missing `kwh`) | `MethodArgumentNotValidException` (existing) | `/problems/validation-failed` | 400 |
| body unreadable | `HttpMessageNotReadableException` (existing) | `/problems/malformed-request` | 400 |
| meter not registered | `MeterNotFoundException` (existing) | `/problems/meter-not-found` | 404 |
| same `meterId` and `takenAt`, different `kwh` | `ReadingConflictException` (new) | `/problems/reading-conflict` | 409 |

- Validation at the boundary: unchanged (`@Valid` and Jackson before the controller body runs).
- Idempotency key: (`meterId`, `takenAt`). A retried POST with an equal `kwh` is a no-op returning 200 with the stored reading; nothing else (no header, no client id) is needed.
- Atomicity: one in-process lock covers the dedup scan and the add, and also the delete, so a concurrent delete cannot interleave with a check-then-add. Readers keep using the `CopyOnWriteArrayList` snapshot iterators without the lock. The scan is O(readings); acceptable for this in-memory POC (see the ADR re-evaluation triggers).
- Single instance only: the lock does not work across two app instances (none are deployed; in-memory storage already implies one).

## Behaviour per AC

### AC-F119-1

For a registered meter, `POST /readings` with a valid body whose (`meterId`, `takenAt`) is not stored returns 201 `application/json` with the posted reading as body (as today), and the reading is stored once: `GET /readings/count?meterId=` rises by 1.

### AC-F119-2

When a reading with the same `meterId` and the same `takenAt` (AC-F119-5) is stored and the posted `kwh` is numerically equal to the stored one (`BigDecimal.compareTo == 0`, so `12.5`, `12.50` and `1.25E+1` are equal), `POST /readings` returns 200 `application/json` whose body is the **stored** reading (its `kwh` keeps the stored scale, e.g. `12.5` even when `12.50` was posted; clients compare numerically). Nothing is stored or changed: count, list, export and consumption are the same as before the request.

### AC-F119-3

When a reading with the same `meterId` and the same `takenAt` is stored and the posted `kwh` is numerically different, `POST /readings` returns 409 with `Content-Type: application/problem+json`, `type` `/problems/reading-conflict`, `title` `Reading conflict`, `status` 409, `detail` `Meter '<meterId>' already has a reading at <takenAt as Instant.toString()> with a different kwh`. The stored reading is kept unchanged (same `kwh` in `GET /readings?meterId=`), and nothing is added.

### AC-F119-4

The key includes the meter: a reading with a `takenAt` already stored for a different meter (exact, case-sensitive `meterId` comparison, so `m-1` and `M-1` are different meters) returns 201 and is stored, whatever its `kwh`.

### AC-F119-5

`takenAt` values are compared as `Instant`s, not as text. `2026-01-01T00:00:00Z` and `2026-01-01T00:00:00.000Z` are the same `takenAt`: the second post is treated per AC-F119-2 (equal `kwh` -> 200) or AC-F119-3 (different `kwh` -> 409), never as a new reading. Instants that differ by any amount (e.g. `...00:00:00.001Z`) are different `takenAt`s. Offset forms that Jackson accepts for `Instant` (e.g. `2026-01-01T01:00:00+01:00`, if accepted at all) denote the same instant and therefore the same `takenAt`; tests for this AC use the two `Z` forms of the issue.

### AC-F119-6

When 20 identical valid requests for a (`meterId`, `takenAt`) not stored before arrive at the same time, exactly one returns 201, the other 19 return 200 with the stored reading, and `GET /readings/count?meterId=` afterwards is 1. Guaranteed by the write lock (check and add are one step). A test sends the requests from 20 threads released together (e.g. `CountDownLatch` + `ExecutorService` around `MockMvc.perform`) and counts statuses.

### AC-F119-7

`DELETE /readings?meterId=<id>` removes every reading of `<id>`, including its keys. Afterwards, posting the same reading again (same `meterId`, `takenAt`, any `kwh`) is treated as new: 201, stored once.

## Out of scope

- Cleaning up duplicates already stored (issue). There are none at start: storage is in memory and starts empty.
- Updating a stored reading, e.g. a `PUT` or "last write wins" on conflict (issue).
- An `Idempotency-Key` header, idempotency across restarts or across several instances, persistence (see the ADR proposal).
- Moving readings into `MeterService` or a store bean.
- Any change to GET endpoints. Ties on `takenAt` for one meter (F107 open question 1) can no longer be created by new posts; the `/readings/latest` tie rule stays as it is.

## Open questions

1. **Two existing tests contradict this feature (protected change, needs approval).** Existing tests under `app/src/test` are "ask first" for the builder, but these two will fail once AC-F119-2 and AC-F119-3 are built:
   - `ReadingCountTest.ac_f21_1_returns_count_and_reflects_successful_posts_only` posts the *identical* reading twice and expects 201 both times and `count` 2 ("can be duplicates"). Under AC-F119-2 the second post returns 200 and `count` is 1.
   - `ReadingRangePageTest.ac_f33_2_stable_sort_equal_timestamps` posts three readings of the *same* meter at the *same* `takenAt` with different `kwh` (2.0, 3.0, 4.0) and expects 201 for each. Under AC-F119-3 the second and third return 409.

   **Protected-change request:** allow WI-1 to edit these two files, keeping the intent of both tests (F21: successful posts raise the count; F33: equal `takenAt` keep insertion order across pages):
   - `ReadingCountTest`: give the second post a different `takenAt` (e.g. `2026-01-01T00:00:01Z`) so two successful posts still raise the count by 2.
   - `ReadingRangePageTest` (stable-sort test): post the three equal-`takenAt` readings under three different meter ids (unique to this test) and query `GET /readings?from=<ts>&to=<ts>&size=2` without `meterId`, so stable insertion order across pages is still checked.
   Both files are in WI-1's `paths` so the guard allows exactly these edits; if the request is refused, WI-1 cannot pass verify and the feature must be rejected or the ACs changed. Do the hidden acceptance scenarios of F21 and F33 also post duplicates? The spec writer cannot see them; whoever maintains them should check before WI-1 runs, since ADR-0022 runs the scenarios of merged work items too.
2. **Order of 404 and 409/200.** The issue does not say. This spec keeps the current order: an unregistered meter returns 404 before any dedup check. With storage gated by registration, a stored reading always belongs to a registered meter, so the order only matters if meters could be removed (they cannot today).
3. **Body of the 409.** The issue requires only the status, content type and `type`. This spec does not put the stored reading into the problem body (the gateway can `GET /readings?meterId=` it). Tests should assert status, content type, `type` and that the stored reading is unchanged, not the exact `detail` text, until confirmed.
