# F107: Latest reading for one meter (`GET /readings/latest?meterId=`)

Source: feature issue #107.

## Problem

An operator can list all readings of a meter (`GET /readings?meterId=`), but has to search that list for the most recent one. They need the latest reading directly, to check what a meter last reported.

## Grounding

- Capability touched: readings, package `com.example.meter`. No new package.
  - `ReadingController` (`@RequestMapping("/readings")`) holds the in-memory readings (`CopyOnWriteArrayList<Reading>`, insertion order) and the record `Reading(String meterId, Instant takenAt, BigDecimal kwh)`. `GET /readings` sorts by `takenAt` with a stable sort; `GET /readings/count?meterId=` (F100) already checks registration with `meters.find(meterId)` before reading the list.
  - `MeterService.find(id)` returns the registered meter or throws `MeterNotFoundException`. `POST /readings` uses it, so the API never stores a reading for an unregistered id.
  - `MeterProblemHandler` turns every error into `application/problem+json`: `MeterNotFoundException` -> 404 `/problems/meter-not-found`; a missing required `@RequestParam` -> 400 `/problems/validation-failed` with `errors: [{"field": "<param>", "message": "is required"}]` (F34/F60).
- ADRs: 0001; [proposed-meter-service-storage](../../adr/proposed-meter-service-storage.md) (registry), [proposed-problem-field-errors](../../adr/proposed-problem-field-errors.md) (400 shape) are followed. The new problem type follows the existing one-exception-one-`@ExceptionHandler` pattern; the issue fixes 404 (not 204) for "no readings". No real choice left, so no ADR proposal.
- No `app/pom.xml` change, no migration, no red-tier path, no edit to an existing test.

## Data shape

Reuses the existing record; no new response type:

```java
// in ReadingController (unchanged)
public record Reading(@NotBlank String meterId, @NotNull Instant takenAt,
                      @NotNull @DecimalMin("0") BigDecimal kwh) {}
```

`kwh` stays `BigDecimal`, `takenAt` stays `Instant` (UTC, ISO-8601 on the wire).

New exception, same shape as `MeterNotFoundException`:

```java
package com.example.meter;

public class ReadingNotFoundException extends RuntimeException {
    public ReadingNotFoundException(String meterId) {
        // not implemented: super("Meter '" + meterId + "' has no readings");
    }
}
```

Wire examples:

```text
GET /readings/latest?meterId=m-1     (m-1 registered; readings posted in order
                                      takenAt 2026-01-02, 2026-01-03, 2026-01-01)
-> 200 application/json
   {"meterId": "m-1", "takenAt": "2026-01-03T00:00:00Z", "kwh": 14.0}

GET /readings/latest?meterId=m-2     (m-2 registered, no readings)
-> 404 application/problem+json
   {"type": "/problems/reading-not-found", "title": "Reading not found", "status": 404,
    "detail": "Meter 'm-2' has no readings"}

GET /readings/latest?meterId=nope    (not registered)
-> 404 application/problem+json
   {"type": "/problems/meter-not-found", "title": "Meter not found", "status": 404,
    "detail": "Meter 'nope' is not registered"}

GET /readings/latest                 (no meterId)
-> 400 application/problem+json
   {"type": "/problems/validation-failed", "title": "Invalid request", "status": 400,
    "detail": "Invalid field(s): meterId",
    "errors": [{"field": "meterId", "message": "is required"}]}
```

## Interfaces

```java
// ReadingController: one new mapping
@GetMapping("/latest")
public Reading latest(@RequestParam String meterId) {   // required: missing -> 400 (AC-F107-4)
    // not implemented:
    // meters.find(meterId);   // first: throws MeterNotFoundException -> 404 meter-not-found (AC-F107-3)
    // return readings.stream()
    //         .filter(r -> r.meterId().equals(meterId))
    //         .max(Comparator.comparing(Reading::takenAt))      // see Open question 1 for ties
    //         .orElseThrow(() -> new ReadingNotFoundException(meterId));   // AC-F107-2
}

// MeterProblemHandler: one new handler, same pattern as notFound(MeterNotFoundException)
@ExceptionHandler
ResponseEntity<ProblemDetail> readingNotFound(ReadingNotFoundException e) {
    // not implemented: 404, type /problems/reading-not-found, title "Reading not found",
    // detail e.getMessage(), Content-Type application/problem+json
}
```

No new service or repository method; readings stay in `ReadingController`, as F21/F100 left them. `MeterService` is unchanged.

Error cases:

| Case | Exception | ProblemDetail type | Status |
| --- | --- | --- | --- |
| `meterId` missing | `MissingServletRequestParameterException` (existing handler) | `/problems/validation-failed` | 400 |
| `meterId` not registered | `MeterNotFoundException` (existing handler) | `/problems/meter-not-found` | 404 |
| registered, no readings | `ReadingNotFoundException` (new) | `/problems/reading-not-found` | 404 |

- Validation at the boundary: the controller requires `meterId` and checks registration before it looks at readings. Matching is exact and case-sensitive, as in `GET /readings?meterId=` and `GET /readings/count?meterId=`.
- Read-only; no write, so no idempotency key.
- `/latest` is a literal path segment under `/readings`; no existing mapping uses a path variable there, so there is no route clash.
- The result is taken over a snapshot of the list; a reading posted concurrently may or may not be considered.

## Behaviour per AC

### AC-F107-1

For a registered meter `<id>` with at least one stored reading, `GET /readings/latest?meterId=<id>` returns 200 `application/json` with body `{"meterId", "takenAt", "kwh"}` of the stored reading of `<id>` whose `takenAt` is the greatest. Posting order does not matter: a reading posted later with an earlier `takenAt` does not replace it. Readings of other meters are never returned, even if their `takenAt` is later. Readings removed by `DELETE /readings?meterId=<id>` are not considered.

### AC-F107-2

For a registered meter with no stored readings (none posted yet, or all deleted), it returns 404 with `Content-Type: application/problem+json`, `type` `/problems/reading-not-found`, `title` `Reading not found`, `detail` `Meter '<id>' has no readings`.

### AC-F107-3

For a `meterId` that is not registered, it returns 404 with `Content-Type: application/problem+json` and the same problem `POST /readings` gives (`type` `/problems/meter-not-found`, `title` `Meter not found`, `detail` `Meter '<id>' is not registered`). The registration check runs before readings are looked at, so this holds even if readings exist under that id. Note: through the public API that state cannot arise today (`POST /readings` rejects unregistered ids and there is no meter deletion); the ordering in the controller is what guarantees the AC.

### AC-F107-4

`GET /readings/latest` without a `meterId` parameter returns 400 `application/problem+json` via the existing handler: `type` `/problems/validation-failed`, `errors` `[{"field": "meterId", "message": "is required"}]`.

## Out of scope

- Time ranges, the latest reading of several meters at once, latest per meter type.
- Any change to other endpoints (`GET /readings`, `POST /readings`, `DELETE /readings`, `/readings/count`, `/readings/export`, `/meters`).
- Moving readings into `MeterService`, persistence.

## Open questions

1. **Ties on `takenAt`.** Two readings of the same meter may have the same `takenAt` (POST does not reject this). The issue does not say which one is "the latest". Options: the one posted last (matches the last element of `GET /readings?meterId=`, whose sort is stable), the one posted first, or the larger `kwh`. Until answered, the builder should return the one posted last among equal `takenAt` (so `/latest` agrees with the end of the list), and tests and hidden scenarios should not assert on ties.
2. **Empty `meterId` (`GET /readings/latest?meterId=`).** Spring binds an empty value as `""`, not missing, so with the shape above it is treated as an id: no meter can be registered with a blank id, so it returns 404 `/problems/meter-not-found`, the same as F100 open question 1. Alternative: 400 as in AC-F107-4. The issue only covers an absent parameter; the builder should not add extra validation until this is answered.
