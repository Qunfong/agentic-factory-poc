# F115: Consumption per day for one meter (`GET /meters/{id}/consumption?from=&to=`)

Source: feature issue #115.

## Problem

An energy analyst can list raw readings (`GET /readings?meterId=`), but has to add them up by hand to see how much a meter used per day. They need the consumption of one meter per UTC date over a short date range. Each reading's `kwh` is the amount used in that interval, not a running meter total, so a day's consumption is the plain sum of that day's readings.

## Grounding

- Capability touched: readings and meters, package `com.example.meter`. No new package.
  - `ReadingController` (class-level `@RequestMapping("/readings")`) holds the readings in memory (`CopyOnWriteArrayList<Reading>`) and the record `Reading(String meterId, Instant takenAt, BigDecimal kwh)`. It already gets `MeterService` by constructor injection and calls `meters.find(id)` for registration checks (`POST /readings`, `/readings/count`, `/readings/latest`).
  - `MeterController` (`@RequestMapping("/meters")`) has `GET /meters/{id}`; it has no access to readings.
  - `MeterService.find(id)` returns the registered meter or throws `MeterNotFoundException` -> 404 `/problems/meter-not-found`.
  - `MeterProblemHandler`: a missing required `@RequestParam` -> 400 `/problems/validation-failed` with `errors: [{"field", "message"}]`; private `validationFailed(...)` builds that 400 shape.
- ADRs read: 0001; [proposed-meter-service-storage](../../adr/proposed-meter-service-storage.md) (not implemented: readings are still in the controller), [proposed-problem-field-errors](../../adr/proposed-problem-field-errors.md) (400 shape, followed), [proposed-reading-quantity-field](../../adr/proposed-reading-quantity-field.md) (not implemented: the field is still `kwh`).
- Real choice: where the `/meters/{id}/consumption` mapping lives, given the readings are inside `ReadingController`. See [proposed-consumption-endpoint-in-reading-controller](../../adr/proposed-consumption-endpoint-in-reading-controller.md).
- No `app/pom.xml` change, no migration, no red-tier path, no edit to an existing test.

## Data shape

```java
// in ReadingController: one new response record
/** Consumption of one meter on one UTC date; kwh is the sum of that date's readings, 0 if none. */
public record DailyConsumption(LocalDate date, BigDecimal kwh) {}

// in ReadingController: query bounds
static final int MAX_RANGE_DATES = 31;
// strict yyyy-MM-dd; STRICT rejects 2026-02-30, the pattern rejects 2026-1-5, offsets and times
static final DateTimeFormatter ISO_DATE_STRICT =
        DateTimeFormatter.ofPattern("uuuu-MM-dd").withResolverStyle(ResolverStyle.STRICT);
```

- `kwh` is `BigDecimal` (sum with `BigDecimal.add`, starting at `BigDecimal.ZERO`; no rounding).
- `date` is a `LocalDate` that always means a UTC calendar date. Readings keep their `Instant takenAt`; the bucket of a reading is `LocalDate.ofInstant(takenAt, ZoneOffset.UTC)`. On the wire `date` is `"YYYY-MM-DD"` (Jackson's ISO format for `LocalDate`, which Spring Boot uses by default).

New exception for a query parameter that fails a rule Spring cannot check on its own:

```java
package com.example.meter;

/** A query parameter is malformed or breaks a rule across parameters; mapped to 400 /problems/validation-failed. */
public class InvalidQueryParameterException extends RuntimeException {
    private final FieldError error;
    public InvalidQueryParameterException(String field, String message) {
        // not implemented: super(field + " " + message); this.error = new FieldError(field, message);
    }
    public FieldError error() { /* not implemented */ }
}
```

Wire examples (meter `m-1` registered; readings of `m-1`: `2026-03-01T23:59:59Z` 1.5, `2026-03-01T08:00:00Z` 2.25, `2026-03-02T00:00:00Z` 4; reading of `m-2`: `2026-03-01T10:00:00Z` 100):

```text
GET /meters/m-1/consumption?from=2026-03-01&to=2026-03-03
-> 200 application/json
   [{"date": "2026-03-01", "kwh": 3.75},
    {"date": "2026-03-02", "kwh": 4},
    {"date": "2026-03-03", "kwh": 0}]

GET /meters/nope/consumption?from=2026-03-01&to=2026-03-03
-> 404 application/problem+json
   {"type": "/problems/meter-not-found", "title": "Meter not found", "status": 404,
    "detail": "Meter 'nope' is not registered"}

GET /meters/m-1/consumption?to=2026-03-03
-> 400 application/problem+json
   {"type": "/problems/validation-failed", "title": "Invalid request", "status": 400,
    "detail": "Invalid field(s): from", "errors": [{"field": "from", "message": "is required"}]}

GET /meters/m-1/consumption?from=2026-3-1&to=2026-03-03
-> 400 application/problem+json, type /problems/validation-failed,
   errors [{"field": "from", "message": "must be a date YYYY-MM-DD"}]

GET /meters/m-1/consumption?from=2026-03-05&to=2026-03-01
-> 400 application/problem+json, type /problems/validation-failed,
   errors [{"field": "from", "message": "must not be after to"}]

GET /meters/m-1/consumption?from=2026-03-01&to=2026-04-01      (32 dates)
-> 400 application/problem+json, type /problems/validation-failed,
   errors [{"field": "to", "message": "range must not exceed 31 dates"}]
```

## Interfaces

```java
// ReadingController: the class-level @RequestMapping("/readings") moves onto each existing method
// (@PostMapping("/readings"), @GetMapping("/readings"), @GetMapping("/readings/count"), ...),
// so the class can also serve one /meters path. Existing paths and behaviour do not change.

@GetMapping("/meters/{id}/consumption")
public List<DailyConsumption> consumption(@PathVariable String id,
                                          @RequestParam String from,   // String: we parse strictly; missing -> 400 (existing handler)
                                          @RequestParam String to) {
    // not implemented:
    // LocalDate start = parseDate("from", from);          // malformed -> InvalidQueryParameterException (AC-F115-6)
    // LocalDate end   = parseDate("to", to);
    // if (start.isAfter(end)) throw new InvalidQueryParameterException("from", "must not be after to");   // AC-F115-7
    // if (ChronoUnit.DAYS.between(start, end) + 1 > MAX_RANGE_DATES)
    //     throw new InvalidQueryParameterException("to", "range must not exceed 31 dates");                // AC-F115-8
    // meters.find(id);                                     // MeterNotFoundException -> 404 (AC-F115-5)
    // Map<LocalDate, BigDecimal> sums = readings of exactly `id` (AC-F115-4)
    //         with LocalDate.ofInstant(takenAt, UTC) in [start, end], summed per date (AC-F115-1, AC-F115-2);
    // return start.datesUntil(end.plusDays(1))
    //         .map(d -> new DailyConsumption(d, sums.getOrDefault(d, BigDecimal.ZERO)))   // AC-F115-3
    //         .toList();
}

/** Strict YYYY-MM-DD; throws InvalidQueryParameterException(field, "must be a date YYYY-MM-DD"). */
static LocalDate parseDate(String field, String value) { /* not implemented */ }

// MeterProblemHandler: one new handler that reuses the existing 400 shape
@ExceptionHandler
ResponseEntity<Object> invalidQueryParameter(InvalidQueryParameterException e, WebRequest request) {
    // not implemented: return validationFailed(e, List.of(e.error()), new HttpHeaders(), request);
}
```

No new service or repository method; `MeterService` and `MeterController` are unchanged.

Error cases:

| Case | Exception | ProblemDetail type | Status |
| --- | --- | --- | --- |
| `from` or `to` missing | `MissingServletRequestParameterException` (existing handler) | `/problems/validation-failed` | 400 |
| `from` or `to` empty or not a strict `YYYY-MM-DD` date | `InvalidQueryParameterException` (new) | `/problems/validation-failed` | 400 |
| `from` after `to` | `InvalidQueryParameterException` | `/problems/validation-failed` | 400 |
| more than 31 dates | `InvalidQueryParameterException` | `/problems/validation-failed` | 400 |
| meter `id` not registered | `MeterNotFoundException` (existing handler) | `/problems/meter-not-found` | 404 |

- Validation at the boundary: the controller parses and checks all parameters before it looks up the meter or reads any reading. Order of checks: missing (Spring) -> malformed `from` -> malformed `to` -> `from` after `to` -> range size -> registration (see Open question 2).
- Meter id matching is exact and case-sensitive, as everywhere else.
- Read-only `GET`; no write, so no idempotency key.
- Route: `GET /meters/{id}` (MeterController) and `GET /meters/{id}/consumption` (ReadingController) do not overlap; no other mapping starts with `/meters/{id}/`.
- The result is computed over a snapshot of the reading list; a reading posted concurrently may or may not be counted.

## Behaviour per AC

### AC-F115-1

For a registered meter `<id>` and valid `from` <= `to` (at most 31 dates), `GET /meters/<id>/consumption?from=<from>&to=<to>` returns 200 `application/json` with a bare JSON array holding exactly one `{"date", "kwh"}` object per date from `from` to `to`, both included, in ascending date order. `date` is `"YYYY-MM-DD"`; `kwh` is a JSON number equal to the sum of `kwh` of all stored readings of `<id>` whose UTC date is that date. `from` = `to` gives one entry. The sum keeps the scale of `BigDecimal.add` (no rounding); clients and tests compare `kwh` numerically, not as text.

### AC-F115-2

A reading belongs to the UTC date of its `takenAt`: `LocalDate.ofInstant(takenAt, ZoneOffset.UTC)`. A reading at `D T23:59:59Z` counts for `D`; a reading at `D+1 T00:00:00Z` counts for `D+1`. Readings whose UTC date is outside `[from, to]` are not counted, even if they are seconds outside.

### AC-F115-3

A date in the range with no reading of `<id>` is still listed, with `kwh` `0`. A registered meter with no readings at all returns one `0` entry per date.

### AC-F115-4

Only readings whose `meterId` equals `<id>` exactly are summed. Readings of other meters, also on the same dates, do not change any entry.

### AC-F115-5

For an `id` that is not registered (and valid parameters), it returns 404 with `Content-Type: application/problem+json`, `type` `/problems/meter-not-found`, `title` `Meter not found`, `detail` `Meter '<id>' is not registered`, from the existing handler.

### AC-F115-6

- `from` or `to` absent: 400 `application/problem+json`, `type` `/problems/validation-failed`, `errors` `[{"field": "<param>", "message": "is required"}]` (existing handler).
- `from` or `to` present but not a strict `YYYY-MM-DD` calendar date: 400 `application/problem+json`, `type` `/problems/validation-failed`, `errors` `[{"field": "<param>", "message": "must be a date YYYY-MM-DD"}]`. Malformed includes: empty value (`from=`), wrong format (`2026-3-1`, `01-03-2026`, `20260301`), a time or offset (`2026-03-01T00:00:00Z`, `2026-03-01+01:00`), and impossible dates (`2026-02-30`, `2026-13-01`).
- If both are malformed, only the first failing parameter (`from`) is reported.

### AC-F115-7

Valid `from` later than valid `to` (e.g. `from=2026-03-05&to=2026-03-01`): 400 `application/problem+json`, `type` `/problems/validation-failed`, `errors` `[{"field": "from", "message": "must not be after to"}]`. `from` = `to` is valid.

### AC-F115-8

The number of dates is `DAYS.between(from, to) + 1`. Up to 31 dates (e.g. `2026-01-01` to `2026-01-31`) returns 200 with 31 entries; 32 dates (e.g. `2026-01-01` to `2026-02-01`) returns 400 `application/problem+json`, `type` `/problems/validation-failed`, `errors` `[{"field": "to", "message": "range must not exceed 31 dates"}]`.

## Out of scope

- Other bucket sizes (hour, week, month), several meters at once, time zones other than UTC (issue).
- Unit conversion or per-type rules (see Open question 1).
- Moving readings into `MeterService` or a store bean, persistence (see the ADR proposal).
- Any change to the behaviour of existing endpoints.

## Open questions

1. **Meters whose unit is not kWh.** `MeterType` gives gas meters `m3` and transformer meters `kW` (a power, for which a daily sum has no meaning as consumption). The issue says "consumption" and sums `kwh` without naming types. This spec sums the `kwh` field for every registered meter, whatever its type, and keeps the field name `kwh`. Should gas/transformer meters be rejected (e.g. 400 or 409) or returned with their unit? Tests and hidden scenarios should use `electricity` meters until answered.
2. **404 versus 400 when both apply** (unregistered id and bad parameters). The issue does not say which wins. This spec validates parameters first (Spring already does that for a missing parameter, so doing the same for malformed and range errors keeps it consistent), so the answer is 400. Tests should not assert on this combination until confirmed.
3. **Which field a cross-parameter error names.** The issue only requires 400 `application/problem+json` for AC-F115-7 and AC-F115-8. This spec names `from` for "after to" and `to` for "too many dates". Tests should assert status, content type and `type`, not the `errors` entries, for those two ACs until confirmed.
