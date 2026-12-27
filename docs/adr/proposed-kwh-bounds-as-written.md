# Proposed: `kwh` is bounded by `@DecimalMax` plus `@Digits`, with decimal places counted as written

- **Status:** Proposed (spec writer, feature F142); to be accepted at the plan gate
- **Modules:** `com.example.meter` (`ReadingController.Reading`)

## Context

F142 limits `kwh` to 12 integer digits and 6 decimal places. It must reject extreme exponents (`1e999999999`, `1e-999999999`, `1e2147483647`) cheaply, so that no check expands the number. Hibernate Validator's `@Digits` computes the integer length as `precision() - scale()` in `int`. That overflows for `1e2147483647` and lets the value through. Clients will code against whatever rule we pick for "decimal places", so changing it later breaks them.

## Decision

1. `kwh` carries `@DecimalMin("0")`, `@DecimalMax("999999999999.999999")` and `@Digits(integer = 12, fraction = 6)`, all standard Bean Validation constraints. `@DecimalMax` bounds the magnitude: `BigDecimal.compareTo` compares adjusted exponents as `long`, so it is overflow-safe and does not expand the number. `@Digits` bounds the scale.
2. Decimal places are the scale as written in the JSON number: `1.5000000` has 7 and is rejected. Values are not normalised (`stripTrailingZeros`) before the check.

## Alternatives

1. **`@Digits` alone.** The obvious choice, but it accepts `1e2147483647` because of the `int` overflow.
2. **A custom `@KwhBounds` validator that strips trailing zeros and counts places by value.** Accepts `1.5000000`, but it is custom code for every later amount field, and the stored scale can still reach about 1000 (Jackson's number-length limit), which export then prints.
3. **Normalise in the controller (`setScale(6)` or `stripTrailingZeros`) and store the normalised value.** It changes what the API echoes and exports, and `setScale` on an unvalidated huge exponent is exactly the expansion we must avoid.

## Consequences

- A gateway that pads decimals (`12.5000000`) gets 400. Six places is already finer than any meter reports.
- The stored scale is at most 6 and the integer part at most 12 digits, so `toPlainString` in export and the daily sum stay small.
- Both annotations can fire on one value. The `errors` array may then list `kwh` twice, with different messages.

## Re-evaluation triggers

- A client needs trailing zeros beyond 6 places accepted (switch to alternative 2).
- `kwh` moves to persistence: the column becomes `NUMERIC(18, 6)`, which has the same bounds.
