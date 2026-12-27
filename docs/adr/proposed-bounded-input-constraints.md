# Proposed: `kwh` and `takenAt` bounds are custom bean-validation constraints with overflow-safe arithmetic

- **Status:** Proposed (spec writer, feature F142); to be accepted at the plan gate
- **Modules:** `com.example.meter` (`KwhBounds`, `TakenAtBounds`, `ReadingController.Reading`, `MeterController.RegisterMeterRequest`)

## Context

F142 bounds `POST /readings` input for a public demo. `kwh` may have at most 12 integer digits and 30 decimal places, and that rule must also reject `1e999999999`, `1e-999999999` and `1e2147483647`. `takenAt` must lie in years 0000-9999. Errors must be 400 `/problems/validation-failed` naming the field, which `MeterProblemHandler` already produces for bean-validation field errors. Jackson turns `1e2147483647` into a `BigDecimal` with scale `-2147483647`, and computing `precision - scale` as `int` overflows to a negative number.

## Decision

1. Two field constraints in `com.example.meter`, each with its validator nested in the annotation:
   - `@KwhBounds` checks `max(0, (long) precision - scale) <= 12` and `max(0, scale) <= 30`. It uses only `precision()` and `scale()`, never `toPlainString`, `setScale`, `toBigInteger` or `stripTrailingZeros`.
   - `@TakenAtBounds` checks the inclusive range `[0000-01-01T00:00:00Z, 9999-12-31T23:59:59Z]`.
2. Their messages never interpolate the rejected value.
3. String lengths use the standard `@Size(max = 64)`.

## Alternatives

1. **`@Digits(integer = 12, fraction = 6)`.** It is standard, but Hibernate Validator computes the integer length as `int` `precision - scale`, so `1e2147483647` overflows and passes. This is the case the issue names.
2. **Jackson-level limits** (a custom `BigDecimal` deserializer or `StreamReadConstraints`). They reject the value before validation, so the response would be `/problems/malformed-request` without a `kwh` field error, which is not what AC-F142-1 asks for. A custom deserializer is also global and harder to see.
3. **Checks in the controller method, throwing `InvalidQueryParameterException`-style errors.** That works, but it splits validation between annotations and code, and it reports one error at a time instead of all field errors together.
4. **Normalising `kwh` (for example `stripTrailingZeros`) before the check.** That changes stored values and their echo (`12.50` stays `12.50` today), and `stripTrailingZeros` itself is a cost on adversarial scales.

## Consequences

- All boundary rules for a reading sit on the `Reading` record, and every violation shows up in one 400 response.
- A reading's `kwh.toPlainString()` is at most 43 characters, so the export and the daily sums are bounded per reading.
- Values with more than 30 decimal places are no longer accepted. The limit was first set at 6, which rejected an existing F115 test value (`1.2000000000000000001`); it was raised to 30 so that test stays unchanged (decided by @Qunfong, 2026-12-27).
- Values that Jackson cannot parse (such as year 10000 written without a sign) still return `malformed-request`.

## Re-evaluation triggers

- A real meter needs more precision than 30 decimal places, or values above 10^12 kWh.
- Hibernate Validator fixes the `@Digits` overflow (then `@Digits` could replace `@KwhBounds`, if a `1e2147483647` test still passes).
