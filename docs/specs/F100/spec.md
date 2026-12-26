# F100: Count readings for one meter (`GET /readings/count?meterId=`)

Source: feature issue #100.

## Problem

An operator can see the total number of stored readings (`GET /readings/count`, F21), but not how many belong to one meter. They need the per-meter count to spot a meter that has stopped reporting.

## Grounding

- Capability touched: readings, package `com.example.meter`. No new package.
  - `ReadingController` (`@RequestMapping("/readings")`) holds the in-memory readings (`CopyOnWriteArrayList<Reading>`) and the mapping `GET /readings/count` -> `ReadingCount(long count)` = `readings.size()`. `GET /readings` already filters by an optional `meterId` with an exact, case-sensitive `equals`.
  - `MeterService.find(id)` returns the registered meter or throws `MeterNotFoundException`; `POST /readings` already uses it to reject unregistered meters.
  - `MeterProblemHandler.notFound(MeterNotFoundException)` renders 404 `application/problem+json`, type `/problems/meter-not-found`, title `Meter not found`.
- ADRs: 0001. [proposed-meter-service-storage](../../adr/proposed-meter-service-storage.md) (F7) is followed for the registry; the readings themselves still live in `ReadingController`, as F21 and later features left them, and this spec does not move them. No new design decision, so no ADR proposal.
- No `app/pom.xml` change, no migration, no red-tier path, no edit to an existing test.

## Data shape

Unchanged type, reused for both forms of the endpoint (only its Javadoc changes):

```java
// in ReadingController
/** Number of stored readings, of all meters or of one meter; never negative. */
public record ReadingCount(long count) {}
```

`long`, not `BigDecimal`: a count of records, not money or energy. No time fields, no request body.

Wire examples:

```text
GET /readings/count?meterId=m-1      (m-1 registered, 3 readings; other meters have more)
-> 200 application/json  {"count": 3}

GET /readings/count?meterId=m-2      (m-2 registered, no readings)
-> 200 application/json  {"count": 0}

GET /readings/count?meterId=nope     (not registered)
-> 404 application/problem+json
   {"type": "/problems/meter-not-found", "title": "Meter not found", "status": 404,
    "detail": "Meter 'nope' is not registered"}

GET /readings/count                  (no meterId)
-> 200 application/json  {"count": <total of all meters>}
```

## Interfaces

```java
// ReadingController: the existing method gains an optional parameter
@GetMapping("/count")
public ReadingCount count(@RequestParam(required = false) String meterId) {
    // not implemented:
    // meterId == null -> new ReadingCount(readings.size())            (AC-F100-4, unchanged)
    // else meters.find(meterId);  // throws MeterNotFoundException -> 404 (AC-F100-3)
    //      new ReadingCount(readings.stream().filter(r -> r.meterId().equals(meterId)).count())
}
```

No new service, repository or exception type. `MeterService` and `MeterProblemHandler` are unchanged.

Error cases:

| Case | Exception | ProblemDetail type | Status |
| --- | --- | --- | --- |
| `meterId` given, not registered | `MeterNotFoundException` | `/problems/meter-not-found` | 404 |

- Validation at the boundary: the controller checks registration before counting; nothing else is validated. The match is exact and case-sensitive, the same as `GET /readings?meterId=` and `DELETE /readings?meterId=`.
- Read-only; no write, so no idempotency key.
- The count is taken over a snapshot of the list; a reading posted concurrently may or may not be counted.

## Behaviour per AC

### AC-F100-1

For a registered meter `<id>`, `GET /readings/count?meterId=<id>` returns 200 `application/json` with body `{"count": n}`, where `n` is the number of stored readings whose `meterId` equals `<id>` exactly. Readings of other meters are not counted. Readings removed by `DELETE /readings?meterId=<id>` are not counted; readings posted after that are.

### AC-F100-2

For a registered meter that has no stored readings (none posted yet, or all deleted), it returns 200 with `{"count": 0}`, not 404.

### AC-F100-3

For a `meterId` that is not registered, it returns 404 with `Content-Type: application/problem+json`, the same problem `POST /readings` gives for an unregistered meter (`type` `/problems/meter-not-found`, `title` `Meter not found`, `detail` `Meter '<id>' is not registered`).

### AC-F100-4

`GET /readings/count` without a `meterId` parameter behaves as before (F21): 200 with `{"count": n}`, `n` the total number of stored readings of all meters. The existing `ReadingCountTest` must keep passing unchanged.

## Out of scope

- Time ranges, counts for several meters at once, grouping by meter or type.
- Any change to other endpoints (`GET /readings`, `POST /readings`, `DELETE /readings`, `/readings/export`, `/meters`).
- Moving readings into `MeterService`, persistence.

## Open questions

1. **Empty `meterId` (`GET /readings/count?meterId=`).** Spring binds an empty value as `""`, not `null`, so with the shape above it is treated as a meter id: no meter can be registered with a blank id (`POST /meters` rejects it), so it returns 404 `/problems/meter-not-found`. Alternatives are 400 `/problems/validation-failed` or treating it as absent (total count). The issue does not say; the builder should implement the 404 reading above and not add extra validation until this is answered.
