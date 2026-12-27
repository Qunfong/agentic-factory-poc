# F142: Bounded input and storage limits for the public demo

Source: feature issue #142.

## Problem

The meter service may run as a public demo with no authentication. Today one request, or a stream of them, can exhaust its memory or break an endpoint:

- `POST /readings` accepts a `kwh` such as `1e999999999`. `GET /readings/export` (`toPlainString`) and the sums in `GET /meters/{id}/consumption` then build numbers with a billion digits.
- `id` (`POST /meters`) and `meterId` (`POST /readings`) have no length limit.
- The number of stored readings has no limit.
- `takenAt` accepts instants far outside years 0000-9999. For example, `LocalDate.ofInstant` fails for `Instant.MIN`, so `GET /meters/{id}/consumption` breaks for that meter.

The operator needs hard bounds on each input and on the reading store.

## Grounding

- Capability touched: meters and readings, package `com.example.meter`. No new package.
  - `ReadingController` holds the readings in memory (`CopyOnWriteArrayList<Reading>`), with one `writeLock` around the dedup-and-add in `POST /readings` and around `removeIf` in `DELETE /readings`. `Reading(@NotBlank String meterId, @NotNull Instant takenAt, @NotNull @DecimalMin("0") BigDecimal kwh)` is validated at the boundary with `@Valid`.
  - `MeterController`: `RegisterMeterRequest(@NotBlank String id, @NotNull MeterType type)`, validated with `@Valid`. `MeterService` holds the registry (`ConcurrentHashMap`).
  - `MeterProblemHandler`: a bean-validation failure becomes 400 `/problems/validation-failed`, with `errors: [{field, message}]` sorted by field and `detail` set to `Invalid field(s): <fields>`. Each domain exception has its own `@ExceptionHandler` that returns `application/problem+json`.
- ADRs read: 0001; [proposed-problem-field-errors](../../adr/proposed-problem-field-errors.md) (400 shape, followed); [proposed-reading-natural-key-idempotency](../../adr/proposed-reading-natural-key-idempotency.md) (200/409 semantics and the write lock, followed and extended by the cap); [proposed-meter-service-storage](../../adr/proposed-meter-service-storage.md) (not implemented: readings still live in the controller, and this spec keeps them there).
- Real choices:
  - How the numeric and instant bounds are checked. `@Digits` has an `int` overflow for `1e2147483647`. See [proposed-bounded-input-constraints](../../adr/proposed-bounded-input-constraints.md).
  - Where the store cap lives and how it orders against idempotency. See [proposed-reading-store-cap](../../adr/proposed-reading-store-cap.md).
- No `app/pom.xml` change, no migration, no red-tier path.
- **Protected change needed:** one existing test, `DailyConsumptionTest` (daily sums, F115), must be edited. See Open question 1.

## Data shape

Wire shapes do not change. Only the constraints on the request records change, and one new problem type is added.

```java
package com.example.meter;

// ReadingController: request/response record, constraints added (wire shape unchanged)
public record Reading(@NotBlank @Size(max = 64, message = "must be at most 64 characters") String meterId,
                      @NotNull @TakenAtBounds Instant takenAt,
                      @NotNull @DecimalMin("0") @KwhBounds BigDecimal kwh) {}

// MeterController: request record, constraint added
public record RegisterMeterRequest(@NotBlank @Size(max = 64, message = "must be at most 64 characters") String id,
                                   @NotNull MeterType type) {}
```

New field constraints. Each file holds its annotation and its validator, which is nested in the annotation:

```java
package com.example.meter;

/** kwh has at most 12 integer digits and at most 6 decimal places; null is valid (@NotNull covers it). */
@Target({FIELD, PARAMETER, RECORD_COMPONENT}) @Retention(RUNTIME)
@Constraint(validatedBy = KwhBounds.Validator.class)
public @interface KwhBounds {
    int INTEGER_DIGITS = 12;
    int FRACTION_DIGITS = 6;
    String message() default "must have at most 12 integer digits and 6 decimal places";
    Class<?>[] groups() default {};
    Class<? extends Payload>[] payload() default {};

    class Validator implements ConstraintValidator<KwhBounds, BigDecimal> {
        /** integer digits = max(0, (long) precision - scale); decimal places = max(0, scale); long arithmetic only, never toPlainString/setScale/stripTrailingZeros. */
        public boolean isValid(BigDecimal value, ConstraintValidatorContext ctx) { /* not implemented */ }
    }
}

/** takenAt lies in [0000-01-01T00:00:00Z, 9999-12-31T23:59:59Z], both ends inclusive; null is valid. */
@Target({FIELD, PARAMETER, RECORD_COMPONENT}) @Retention(RUNTIME)
@Constraint(validatedBy = TakenAtBounds.Validator.class)
public @interface TakenAtBounds {
    String message() default "must be between 0000-01-01T00:00:00Z and 9999-12-31T23:59:59Z";
    Class<?>[] groups() default {};
    Class<? extends Payload>[] payload() default {};

    class Validator implements ConstraintValidator<TakenAtBounds, Instant> {
        static final Instant MIN = Instant.parse("0000-01-01T00:00:00Z");
        static final Instant MAX = Instant.parse("9999-12-31T23:59:59Z");
        public boolean isValid(Instant value, ConstraintValidatorContext ctx) { /* not implemented: !value.isBefore(MIN) && !value.isAfter(MAX) */ }
    }
}
```

Store cap:

```java
// ReadingController: constructor gains the limit; readings stay in the controller
static final String MAX_READINGS_PROPERTY = "meter.limits.max-readings";

public ReadingController(MeterService meters,
                         @Value("${meter.limits.max-readings:10000}") int maxReadings) {
    // not implemented: maxReadings < 0 -> IllegalArgumentException (startup fails)
}

/** A new reading would exceed meter.limits.max-readings; mapped to 507 /problems/store-full. */
public class ReadingStoreFullException extends RuntimeException {
    public ReadingStoreFullException(int maxReadings) { /* not implemented: message names the limit */ }
    public int maxReadings() { /* not implemented */ }
}

// MeterProblemHandler
@ExceptionHandler
ResponseEntity<ProblemDetail> storeFull(ReadingStoreFullException e) {
    // not implemented: 507, type /problems/store-full, title "Reading store full",
    // detail "The reading store holds the maximum of <n> readings; delete readings to free room",
    // Content-Type application/problem+json (same pattern as readingConflict)
}
```

`application.properties` gains `meter.limits.max-readings=10000`, and the `@Value` default of 10000 stays too, so a context without the line still works.

Error cases:

| Case | Status | `type` | Notes |
| --- | --- | --- | --- |
| `kwh` out of digit bounds | 400 | `/problems/validation-failed` | `errors[].field = "kwh"` |
| `id` / `meterId` longer than 64 | 400 | `/problems/validation-failed` | `errors[].field = "id"` / `"meterId"` |
| `takenAt` outside the year 0000-9999 range | 400 | `/problems/validation-failed` | `errors[].field = "takenAt"` |
| new reading while the store is full | 507 | `/problems/store-full` | new |

Rules check: `kwh` stays `BigDecimal` and `takenAt` stays `Instant` (UTC). Every new check runs at the HTTP boundary (bean validation on the request record), except the cap, which depends on the store's state. Retried writes stay idempotent on the natural key (`meterId`, `takenAt`), and a full store does not change that (AC-F142-5). No new package.

## Interfaces

| Method and path | Change |
| --- | --- |
| `POST /meters` | `id` longer than 64 -> 400 validation-failed (field `id`). |
| `POST /readings` | `meterId` longer than 64, `kwh` out of digit bounds, `takenAt` out of range -> 400 validation-failed naming the field. New reading while the store is full -> 507 `/problems/store-full`. |
| `DELETE /readings?meterId=` | Unchanged; the readings it removes free room in the store. |
| all `GET` endpoints | Unchanged. |

Order of checks in `POST /readings` (existing order, plus the cap at the end):
1. JSON parse (400 malformed-request, unchanged).
2. Bean validation (400 validation-failed; all field errors at once).
3. `meters.find(meterId)` (404 meter-not-found).
4. Under `writeLock`: look up the natural key. If a reading is stored with an equal `kwh` -> 200. If one is stored with a different `kwh` -> 409. If none is stored: when `readings.size() >= maxReadings` -> 507, otherwise add it -> 201.

## Behaviour per acceptance criterion

### AC-F142-1: `kwh` beyond 12 integer digits or 6 decimal places is rejected
`POST /readings` with a `kwh` whose integer digits (`max(0, precision - scale)`, computed as `long`) exceed 12, or whose decimal places (`max(0, scale)`) exceed 6, returns 400 `/problems/validation-failed`. `errors` contains `{"field": "kwh", ...}`, `detail` names `kwh`, and nothing is stored (`GET /readings/count` is unchanged). Examples:

| Value | Integer digits | Decimal places | Result |
| --- | --- | --- | --- |
| `1e999999999` | 1,000,000,000 | 0 | 400 |
| `1e2147483647` | 2,147,483,648 (overflows `int`; must be `long`) | 0 | 400 |
| `1e-999999999` | 0 | 999,999,999 | 400 |
| `1000000000000` | 13 | 0 | 400 |
| `0.0000001` | 0 | 7 | 400 |

The validator must not call any method whose cost grows with the exponent (`toPlainString`, `setScale`, `toBigInteger`, `stripTrailingZeros` on huge scales). Its message must not interpolate the rejected value. A negative out-of-bounds value, such as `-1e999999999`, gets two `kwh` errors (`@DecimalMin` and `@KwhBounds`). The response is still 400 naming `kwh`.

### AC-F142-2: the largest allowed `kwh` is accepted
`POST /readings` with `kwh` `999999999999.999999` (12 integer digits, 6 decimal places) for a registered meter and a new natural key returns 201. The echoed body and later reads keep the value exactly (`999999999999.999999`). `1E+11` (12 integer digits) and `0.000001` are also accepted.

### AC-F142-3: `id` and `meterId` are at most 64 characters
`POST /meters` with an `id` of 65 or more characters returns 400 `/problems/validation-failed` with field `id`. `POST /readings` with a `meterId` of 65 or more characters returns 400 with field `meterId`. That check is bean validation, so it runs before the registration lookup, and the response is never a 404. An `id` of exactly 64 characters registers with 201. A reading for that registered 64-character `meterId` is accepted with 201. Length is `String.length()` (UTF-16 code units), see Open question 3.

### AC-F142-4: `takenAt` must lie between year 0000 and year 9999
`POST /readings` with a `takenAt` that parses as an `Instant` but lies before `0000-01-01T00:00:00Z` (for example `-0001-12-31T23:59:59Z`) or after `9999-12-31T23:59:59Z` (for example `+10000-01-01T00:00:00Z`) returns 400 `/problems/validation-failed`, with field `takenAt`. Nothing is stored. Both bounds are accepted. A value that Jackson cannot parse as an `Instant` still returns 400 `/problems/malformed-request` (unchanged), see Open question 4.

### AC-F142-5: at most `meter.limits.max-readings` readings are stored
- The limit comes from the property `meter.limits.max-readings` (default 10000). It counts all readings of all meters (`readings.size()`).
- If the store holds `max-readings` readings, a post whose natural key is not stored returns 507 `/problems/store-full`, and nothing is stored.
- In a full store, reposting a stored reading (same `meterId`, `takenAt`, equal `kwh`) still returns 200 with the stored reading, and a post with a stored key but a different `kwh` still returns 409 `/problems/reading-conflict`. The cap is checked only when the post would add a reading.
- `DELETE /readings?meterId=` removes that meter's readings. After that, new posts are accepted with 201 until the store is full again.
- The size check and the add happen in the same `writeLock` block, so concurrent posts can never push the store past the limit.
- `max-readings=0` is allowed (every new reading gets 507). A negative value makes startup fail.

## Out of scope

From the issue: authentication, rate limiting, a request body size limit, persistence, the deploy configuration, and a cap on the number of meters (the meter count stays unbounded).

Also out of scope: length limits on path and query parameters (`GET /meters/{id}`, `?meterId=`), since nothing is stored from them; changing `kwh` to normalise its scale on storage; and any change to `GET` response shapes.

## Open questions

1. **AC-F142-1 conflicts with the F115 daily-sum criterion (protected change).** The existing test `DailyConsumptionTest.ac_f115_1_returns_inclusive_ascending_daily_sums_without_rounding` posts `kwh` `1.2000000000000000001` (19 decimal places) and expects the sum `3.5400000000000000001`. Under AC-F142-1 that post returns 400, and the test fails. The plan asks for permission to change the values to `1.200001` and `3.540001`, which still proves "no rounding" within 6 decimal places. A hidden scenario for the F115 daily sums that uses more than 6 decimal places would fail in the same way. The tech lead needs to check and update it in the acceptance repo. The builder must not edit the test until this is approved.
2. **Do trailing zeros count as decimal places?** The spec counts the literal scale, so `1.5000000` (7 places) is rejected. That keeps `toPlainString` within 12 + 1 + 6 characters. The other reading strips trailing zeros first (`1.5000000` accepted, `0E-7` accepted). Please confirm the literal reading.
3. **What is a "character" for the 64 limit?** The spec uses `String.length()` (UTF-16 code units, the same as `@Size`), so 64 emoji (128 code units) are rejected. Counting code points would accept them. ASCII ids behave the same either way.
4. **`takenAt` forms that Jackson cannot parse.** Year 10000 written without a sign (`10000-01-01T00:00:00Z`), and epoch-second numbers outside the `Instant` range, fail in Jackson. They get 400 `/problems/malformed-request` without a `takenAt` field error. AC-F142-4 asks for `validation-failed` naming `takenAt` only for values that parse. If the hidden scenarios send unparseable out-of-range forms and expect `validation-failed`, `MeterProblemHandler` needs a mapping from an `InvalidFormatException` on `takenAt` to a field error. That is a broader change, so please say if it is wanted.
5. **Sub-second values after the upper bound.** `9999-12-31T23:59:59.5Z` is after `9999-12-31T23:59:59Z`, so the spec rejects it (literal reading of the AC). Please confirm.
6. **507 detail wording and `Retry-After`.** The issue fixes only the status and type. The spec uses title `Reading store full`, a detail that names the limit, and no `Retry-After` header.
