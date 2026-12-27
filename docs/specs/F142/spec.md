# F142: Bounded input and storage limits for the public demo

Source: feature issue #142.

## Problem

The meter service may get a public demo deploy with no authentication. The operator needs to know that no single request, and no stream of requests, can use up the service's memory. Today the service has four gaps:

- `kwh` has no bound on size or scale. `1e999999999` is accepted. Later, `toPlainString` in `GET /readings/export`, or the `BigDecimal::add` in `GET /meters/{id}/consumption`, then builds a number with a billion digits.
- `id` (`POST /meters`) and `meterId` (`POST /readings`) have no length limit.
- The meter registry and the reading list grow without limit.
- `takenAt` accepts any `Instant`, and an `Instant` reaches about ±1,000,000,000 years. `LocalDate.ofInstant` in the consumption endpoint throws for years outside ±999,999,999, so that meter's consumption request fails.

## Grounding

- Capability touched: meters and readings, package `com.example.meter`. No new package.
  - `MeterController`: `RegisterMeterRequest(@NotBlank String id, @NotNull MeterType type)`. `MeterService.register` does an atomic `putIfAbsent` on a `ConcurrentHashMap` and throws `MeterAlreadyRegisteredException` (409).
  - `ReadingController`: `Reading(@NotBlank String meterId, @NotNull Instant takenAt, @NotNull @DecimalMin("0") BigDecimal kwh)`. Readings live in a `CopyOnWriteArrayList`. One `writeLock` guards the dedup-and-add in `POST` and the `removeIf` in `DELETE` (F119).
  - `MeterProblemHandler`: every error becomes a `ProblemDetail`. Bean Validation failures on a body become 400 `/problems/validation-failed`, with `errors[].field` holding the JSON property name.
- ADRs read: 0001; [proposed-meter-service-storage](../../adr/proposed-meter-service-storage.md); [proposed-reading-natural-key-idempotency](../../adr/proposed-reading-natural-key-idempotency.md) (the write lock and the 200/409 order, both kept here); [proposed-problem-field-errors](../../adr/proposed-problem-field-errors.md) (the `errors` shape, unchanged here).
- Real choices, each with an ADR proposal:
  - How `kwh` is bounded: [proposed-kwh-bounds-as-written](../../adr/proposed-kwh-bounds-as-written.md).
  - Where capacity is enforced, and how the limits are configured: [proposed-in-memory-capacity-limits](../../adr/proposed-in-memory-capacity-limits.md).
- This needs no `app/pom.xml` change (Bean Validation is already on the classpath), no migration, no red-tier path and no edit to an existing test (see Plan, risks).

### Why a plain `@Digits(integer = 12, fraction = 6)` is not enough

Hibernate Validator's `DigitsValidatorForNumber` computes the integer length as `precision() - scale()` in `int`. For `1e2147483647` that is `1 - (-2147483647)`, which overflows to `-2147483648`, so the check passes. A `@DecimalMax` closes that hole. `BigDecimal.compareTo` compares adjusted exponents as `long` and never expands the number, so the comparison is cheap for every exponent.

## Data shape

```java
package com.example.meter;

// MeterController
public record RegisterMeterRequest(
        @NotBlank @Size(max = 64) String id,                              // AC-F142-3
        @NotNull MeterType type) {}

// ReadingController
public record Reading(
        @NotBlank @Size(max = 64) String meterId,                         // AC-F142-3
        @NotNull @WithinCalendarRange Instant takenAt,                    // AC-F142-4
        @NotNull @DecimalMin("0") @DecimalMax("999999999999.999999")
        @Digits(integer = 12, fraction = 6) BigDecimal kwh) {}            // AC-F142-1, AC-F142-2
```

New constraint (field-level, so the error names `takenAt`):

```java
package com.example.meter;

/** The Instant lies in [0000-01-01T00:00:00Z, 9999-12-31T23:59:59Z], both ends inclusive; null is valid (use @NotNull). */
@Target({ElementType.FIELD, ElementType.RECORD_COMPONENT, ElementType.PARAMETER})
@Retention(RetentionPolicy.RUNTIME)
@Constraint(validatedBy = WithinCalendarRangeValidator.class)
public @interface WithinCalendarRange {
    String message() default "must be between 0000-01-01T00:00:00Z and 9999-12-31T23:59:59Z";
    Class<?>[] groups() default {};
    Class<? extends Payload>[] payload() default {};
}

public class WithinCalendarRangeValidator implements ConstraintValidator<WithinCalendarRange, Instant> {
    static final Instant MIN = Instant.parse("0000-01-01T00:00:00Z");
    static final Instant MAX = Instant.parse("9999-12-31T23:59:59Z");
    @Override public boolean isValid(Instant value, ConstraintValidatorContext ctx) {
        // not implemented: value == null || (!value.isBefore(MIN) && !value.isAfter(MAX))
    }
}
```

Note on placement: the record component's annotation has to reach the generated field, which is where Hibernate Validator reads it. `@Target` must therefore include `FIELD`, as the built-in constraints do.

Capacity:

```java
package com.example.meter;

/** A new meter or reading would exceed the configured store limit; maps to 507 /problems/store-full. */
public class StoreFullException extends RuntimeException {
    public StoreFullException(String what, int limit) { /* message: "At most <limit> <what> can be stored" */ }
}

@Service
public class MeterService {
    public MeterService(@Value("${meter.limits.max-meters:1000}") int maxMeters) { /* not implemented */ }

    /** Under one lock: id present -> MeterAlreadyRegisteredException (409); size >= maxMeters -> StoreFullException (507); else put. */
    public Meter register(String id, MeterType type) { /* not implemented */ }
    // find, findAll unchanged and lock-free
}

@RestController
public class ReadingController {
    public ReadingController(MeterService meters,
                             @Value("${meter.limits.max-readings:10000}") int maxReadings) { /* not implemented */ }

    /** Order: 400 (validation) -> 404 (meter) -> under writeLock: same key and equal kwh 200, different kwh 409,
     *  readings.size() >= maxReadings 507, else add and 201. */
    @PostMapping("/readings")
    public ResponseEntity<Reading> add(@Valid @RequestBody Reading reading) { /* not implemented */ }
}

// MeterProblemHandler
@ExceptionHandler
ResponseEntity<ProblemDetail> storeFull(StoreFullException e) {
    // not implemented: 507 INSUFFICIENT_STORAGE, type /problems/store-full, title "Store full",
    // detail e.getMessage(), Content-Type application/problem+json (same pattern as the existing 409 handlers)
}
```

Configuration (Spring properties; `@TestPropertySource` and `application.properties` may override them):

| Property | Default | Meaning |
| --- | --- | --- |
| `meter.limits.max-meters` | `1000` | most meters the registry holds |
| `meter.limits.max-readings` | `10000` | most readings stored across all meters |

The defaults live in the `@Value` expressions, so a `@WebMvcTest` slice that does not set the properties still starts.

## Interfaces

| Request | New outcome | Problem |
| --- | --- | --- |
| `POST /readings`, `kwh` out of bounds | 400 | `/problems/validation-failed`, `errors[].field` = `kwh` |
| `POST /readings`, `takenAt` out of range | 400 | `/problems/validation-failed`, `errors[].field` = `takenAt` |
| `POST /readings`, `meterId` longer than 64 | 400 | `/problems/validation-failed`, `errors[].field` = `meterId` |
| `POST /meters`, `id` longer than 64 | 400 | `/problems/validation-failed`, `errors[].field` = `id` |
| `POST /meters`, new id, registry full | 507 | `/problems/store-full`, title `Store full` |
| `POST /readings`, new reading, store full | 507 | `/problems/store-full`, title `Store full` |

All other outcomes stay as they are. The `README.md` HTTP API rows for `POST /meters` and `POST /readings` gain the new 400 reasons and the 507. The existing README test expects their 201/400/409 tokens, and they stay.

## Behaviour per acceptance criterion

### AC-F142-1: `kwh` beyond 12 integer digits or 6 decimal places is rejected
`kwh` is checked by `@DecimalMax("999999999999.999999")`, which bounds the integer part (and catches the `int` overflow in `@Digits`), and by `@Digits(integer = 12, fraction = 6)`, which bounds the decimal places. `@DecimalMin("0")` stays. Decimal places are counted as written, using the `BigDecimal` scale Jackson parses: `1.5000000` has 7 and is rejected (Open question 1). A violation returns 400 `/problems/validation-failed`, with at least one `errors[]` entry whose `field` is `kwh`. `detail` contains `kwh`. Validation runs before the handler body, so nothing is stored and `GET /readings/count` does not change. This covers `1e999999999` (`@Digits` integer length and `@DecimalMax`), `1e-999999999` (scale 999999999 > 6) and `1e2147483647` (`@DecimalMax`; `@Digits` alone overflows and would pass it). None of these checks expands the number: `precision()`, `scale()` and `compareTo` are all cheap for any exponent. No code path may call `toPlainString`, `setScale` or arithmetic on a `kwh` before it has been validated.

### AC-F142-2: the largest allowed `kwh` is accepted
`999999999999.999999` parses to precision 18 and scale 6, so its integer length is 12. It is equal to the `@DecimalMax` bound, which is inclusive by default. With a registered meter and a new `takenAt`, it returns 201 and the echoed body has `kwh` equal to that value. Jackson parses a `BigDecimal` property from the number's text, not through `double`, so no precision is lost.

### AC-F142-3: `id` and `meterId` are at most 64 characters
`@Size(max = 64)` on `RegisterMeterRequest.id` and on `Reading.meterId`. 65 characters returns 400 `/problems/validation-failed` with `errors[].field` `id` (or `meterId`). Exactly 64 is accepted: 201 from `POST /meters`, and for `POST /readings` the request reaches the meter lookup (201 once that 64-character meter is registered). `@Size` counts `String.length()` (UTF-16 code units). See Open question 2. `@NotBlank` stays, so a blank value still gives its existing message.

### AC-F142-4: `takenAt` outside year 0000 to 9999 is rejected
`@WithinCalendarRange` on `Reading.takenAt`. A value is valid when it is neither before `0000-01-01T00:00:00Z` nor after `9999-12-31T23:59:59Z`. Both ends are inclusive, and `9999-12-31T23:59:59.5Z` is after the upper bound, so it is rejected. A violation returns 400 `/problems/validation-failed` with `errors[].field` `takenAt`, and nothing is stored. Example: `-0001-12-31T23:59:59Z` and `+10000-01-01T00:00:00Z` are rejected, and `0000-01-01T00:00:00Z` and `9999-12-31T23:59:59Z` are accepted. A missing `takenAt` keeps its `must not be null` error only, because the validator treats null as valid. A `takenAt` that Jackson cannot turn into an `Instant` at all (beyond `Instant`'s own range, or not ISO-8601) stays 400 `/problems/malformed-request`, as today (Open question 3).

### AC-F142-5: at most `meter.limits.max-meters` meters
`MeterService.register` runs its check and its insert under one private lock: (1) if the id is registered, throw `MeterAlreadyRegisteredException` (409), even when the registry is full; (2) if `meters.size() >= maxMeters`, throw `StoreFullException` (507 `/problems/store-full`); (3) otherwise put. Holding the lock across the size check and the put means N concurrent registrations of distinct new ids against room for k store exactly k, and the other N-k get 507. `find` and `findAll` stay lock-free. No meter is ever removed, because the service has no delete-meter endpoint. Default 1000.

### AC-F142-6: at most `meter.limits.max-readings` readings
Inside the existing `writeLock` section of `POST /readings`, after the natural-key lookup: a stored reading with the same key and an equal `kwh` returns 200, one with a different `kwh` returns 409 (both unchanged, even when the store is full). Only a new reading checks `readings.size() >= maxReadings` and throws `StoreFullException` (507 `/problems/store-full`). `DELETE /readings?meterId=` already removes under the same lock, so the next new reading fits once the size is below the limit again. The check sits under the lock that already serialises writes, so the limit also holds under concurrent posts. Default 10000. Validation (400) and the meter lookup (404) still come first.

## Out of scope

From the issue: authentication, rate limiting, a request body size limit, persistence, and the deploy configuration. Also out of scope: length limits on path and query parameters (`GET /meters/{id}`, `?meterId=`), which store nothing; a per-meter reading quota; evicting old data instead of rejecting new data; deleting meters; and a `Retry-After` header on 507.

## Open questions

1. **Decimal places: as written or by value?** The spec counts the scale as written, so `1.5000000` (7 places, value 1.5) is rejected. The alternative strips trailing zeros first and would accept it. See [proposed-kwh-bounds-as-written](../../adr/proposed-kwh-bounds-as-written.md). Tech lead to confirm.
2. **What is a "character" in AC-F142-3?** `@Size` counts UTF-16 code units, so an id of 64 emoji (128 code units) is rejected. Counting Unicode code points needs a custom constraint. The spec uses `@Size` unless the issue author means code points.
3. **Unparseable extremes.** `kwh` exponents beyond `int` (`1e2147483648`), and `takenAt` values beyond `Instant`'s range, fail in Jackson before validation, so they give 400 `/problems/malformed-request`, not `/problems/validation-failed`. Both are bounded and store nothing. The AC examples (`1e999999999`, `1e-999999999`, `1e2147483647`) all parse, so they meet AC-F142-1 as specified. Is malformed-request acceptable for the rest?
4. **Invalid limit values.** The issue does not say what `max-meters=0` or a negative value means. The spec reads 0 as "store nothing new" (every new item gets 507), and a negative value behaves the same. Should startup fail instead?
