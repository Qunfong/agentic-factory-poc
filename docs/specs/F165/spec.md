# F165: Solar meters give a credit from GET /meters/{id}/cost

Source: feature issue #165, decomposed from design idea [D122](../../design/D122/design.md) (feature 3 of 3; builds on [F164](../F164/spec.md), which shipped `GET /meters/{id}/cost`, `MonthlyCost` and `CostController`, and returns 422 for `solar` until this feature).

## Problem

A solar meter measures energy fed back, and Energy Billing wants it to show as a credit: the same monthly calculation as an electricity meter, but with negative amounts. Today `GET /meters/{id}/cost` answers `422 /problems/no-tariff` for a `solar` meter, although `tariffs.yaml` already holds solar rates (`0.08` / `0.08`). This feature prices `solar` meters and negates every amount in the response. `kwh` and `rate` stay positive. A half cent of credit rounds away from zero, and a zero amount is never written as `-0.00`.

## Grounding

- Capabilities touched:
  - **billing** (`com.example.meter.billing`, red tier per `factory/risk-map.yaml`):
    - `CostController`: `PRICED_TYPES = EnumSet.of(ELECTRICITY, EV_CHARGER)`. A type outside that set gets `NoTariffException.forMeterType`. It formats `unroundedAmount`, band `rate` and band `amount` with `MonthlyCost.money`, and `amount` with `toPlainString()`.
    - `MonthlyCost.calculate(YearMonth, Tariffs.Rates, Collection<Reading>)`: it sums kWh exactly per band, sets band amount = `kwh × rate`, `unroundedAmount` = day + night, and `amount = unroundedAmount.setScale(2, HALF_UP)`.
    - `Tariffs` and `tariffs.yaml`: the shipped version `2026-01` already has `solar: {day: "0.08", night: "0.08"}`. F163 validation rejects negative rates.
  - **readings** and **meters**: read only, unchanged (`ReadingSource.readingsOf`, `MeterService.find`).
- ADRs followed:
  - [proposed-monthly-cost-calculation](../../adr/proposed-monthly-cost-calculation.md), decision 4: "`kwh` is reported as measured (positive). Amounts (bands and total) are negated. A zero total is `0.00`, never `-0.00`." Decision 3: `HALF_UP` on the total only, "so a half cent goes away from zero for charges and credits". D122 decision B: away from zero (−0.805 → −0.81).
  - [proposed-money-as-decimal-string](../../adr/proposed-money-as-decimal-string.md): plain decimal strings, "a leading `-` for credits".
  - F164 spec: response shape, check order, wire formatting (`money`, `energy`). All unchanged.
- New ADR proposal: [proposed-credit-sign-by-meter-type](../../adr/proposed-credit-sign-by-meter-type.md). The code, not the tariff file, decides that a meter type is a credit, and the sign is applied to the amounts, not to the rate.
- **Test-slice check.** `CostController`'s constructor stays `(MeterService, ReadingSource)`, so the five bare `@WebMvcTest` slices still start. The existing `CostControllerTest` covers `gas`, `battery` and `transformer` for 422, plus the electricity and ev_charger examples. It has no solar case. `MonthlyCost.calculate`'s three-argument form is kept with the same result, so no existing test changes.
- No `app/pom.xml` change, no migration, no `tariffs.yaml` change.
- **Protected change needed:** none.

## Data shape

```java
package com.example.meter.billing;

public final class MonthlyCost {
    /** Sign of the amounts. kwh and rate are never negated. */
    public enum Direction {
        CHARGE, CREDIT;
        /** CHARGE: value unchanged; CREDIT: value.negate(). */
        BigDecimal apply(BigDecimal value) { /* not implemented */ }
    }

    /** Unchanged behaviour: delegates to calculate(month, rates, readings, Direction.CHARGE). */
    public static Result calculate(YearMonth month, Tariffs.Rates rates, Collection<ReadingController.Reading> readings) {
        /* not implemented */
    }

    /**
     * As before, except each band amount = direction.apply(bandKwh × rate). BandTotal.kwh, BandTotal.rate and
     * Result.kwh stay positive. unroundedAmount = day.amount + night.amount (already signed);
     * amount = unroundedAmount.setScale(2, RoundingMode.HALF_UP), which rounds a half cent away from zero for both signs.
     */
    public static Result calculate(YearMonth month, Tariffs.Rates rates,
                                   Collection<ReadingController.Reading> readings, Direction direction) {
        /* not implemented */
    }

    // BandTotal, Result, Band, localMonth, band, money, energy: unchanged.
}
```

`java.math.BigDecimal` has no negative zero. `BigDecimal.ZERO.negate()`, and `0.00` negated, compare and print as `0` and `"0.00"`. So `money` and `toPlainString()` never write `-0.00`, and no special case is needed. The builder still adds a unit test that pins this (AC-F165-3).

Response records (`CostResponse`, `BandCost`): unchanged. The signs come from the values only.

Error cases: unchanged from F164, except that `solar` no longer gets 422.

| Case | Problem type | Status | Change |
| --- | --- | --- | --- |
| `month` missing or malformed | `/problems/validation-failed` | 400 | unchanged |
| meter not registered | `/problems/meter-not-found` | 404 | unchanged |
| `gas`, `battery`, `transformer` meter | `/problems/no-tariff` | 422 | unchanged; `solar` removed from this row |
| `solar` meter, month before `2026-01` | `/problems/no-tariff` | 422 | now reached through the version check: detail `No tariff for month 2025-12; the first tariff applies from 2026-01` |
| applicable version has no `solar` rates (not possible with the shipped file) | `/problems/no-tariff` | 422 | existing `forMeterTypeInMonth` |

Rules check:
- Money and energy stay `BigDecimal`. Negation is exact, with no `double`/`float`. Time stays `Instant`.
- Validation stays at the boundary (unchanged check order).
- `GET` is a read with no writes, so no idempotency key is needed.
- No new package or class. The only additions are `MonthlyCost.Direction` and a set in `CostController`.

## Interfaces

```java
package com.example.meter.billing;

@RestController
public class CostController {
    /** Types priced by GET /meters/{id}/cost. */
    static final Set<MeterType> PRICED_TYPES = EnumSet.of(MeterType.ELECTRICITY, MeterType.EV_CHARGER, MeterType.SOLAR);
    /** Priced types whose amounts are credits (negated). Must be a subset of PRICED_TYPES. */
    static final Set<MeterType> CREDIT_TYPES = EnumSet.of(MeterType.SOLAR);

    // constructor unchanged: (MeterService meters, ReadingSource readings), Tariffs.loadFromClasspath()

    @GetMapping("/meters/{id}/cost")
    public CostResponse cost(@PathVariable String id, @RequestParam String month) {
        // not implemented. Same order as F164; the only change is the calculate call:
        // MonthlyCost.Direction d = CREDIT_TYPES.contains(meter.type()) ? CREDIT : CHARGE;
        // MonthlyCost.Result c = MonthlyCost.calculate(ym, rates, readings.readingsOf(id), d);
        // formatting unchanged: money(unroundedAmount), amount.toPlainString(), money(rate), money(band amount), energy(kwh)
    }
}
```

| Method and path | Change |
| --- | --- |
| `GET /meters/{id}/cost?month=YYYY-MM` | `solar` meters now get 200 with negated amounts instead of 422 |
| all other endpoints | unchanged |

## Behaviour per acceptance criterion

### AC-F165-1: a solar month is a credit, with kwh and rate positive
Setup: a `solar` meter with readings of 10 kWh at `2026-03-02T11:00:00Z` (Monday 12:00 CET, day) and 5 kWh at `2026-03-08T11:00:00Z` (Sunday 12:00 CET, night). `GET /meters/{id}/cost?month=2026-03` returns 200, `application/json`:

```json
{"meterId": "<id>", "month": "2026-03", "tariffVersion": "2026-01", "currency": "EUR",
 "kwh": 15, "unroundedAmount": "-1.20", "amount": "-1.20",
 "bands": [{"band": "day",   "kwh": 10, "rate": "0.08", "amount": "-0.80"},
           {"band": "night", "kwh": 5,  "rate": "0.08", "amount": "-0.40"}]}
```

- `kwh` (top level and per band) is the measured, positive JSON number. `rate` is the positive tariff rate as a string.
- Band `amount`, `unroundedAmount` and `amount` are negative decimal strings with a leading `-`, plain notation and the same `money` formatting as F164 (at least 2 decimals, no further trailing zeros).
- Electricity and ev_charger responses are unchanged (the F164 examples still give `"4.05"` etc.).

### AC-F165-2: a half cent of credit rounds away from zero
A `solar` meter with one weekday day reading of 0.0625 kWh in the month (for example `2026-03-02T11:00:00Z`, month `2026-03`): the day band has `kwh` 0.0625, `rate` `"0.08"`, `amount` `"-0.005"` (exact `-0.005000`, trailing zeros stripped). The night band has `kwh` 0 and `amount` `"0.00"`. `unroundedAmount` is `"-0.005"` and `amount` is `"-0.01"` (`HALF_UP` on `-0.005`). It is not `"0.00"` or `"-0.00"`, which rounding toward plus infinity or half even would give.

### AC-F165-3: an empty solar month is `"0.00"`, never `"-0.00"`
A registered `solar` meter with no readings whose local month is M (M on or after `2026-01`) gets 200 with `kwh` `0`, `unroundedAmount` `"0.00"`, `amount` `"0.00"`, and both bands with `kwh` 0, `rate` `"0.08"`, `amount` `"0.00"`. No money field in the body starts with `-`. The same holds for a solar month whose readings are all `0` kWh.

## Out of scope

- A credit flag or negative rates in `tariffs.yaml`, and any `tariffs.yaml` change (see the ADR proposal).
- Netting a solar meter against an electricity meter, or any per-customer total.
- Feed-in caps, salderingsregeling, or a solar rate that differs from the file.
- `battery` meters (charge and discharge), which stay 422.
- Changing the F164 shape, check order or formatting, or any existing test.

## Open questions

1. **Credit rounding is unconfirmed by Energy Billing.** Away from zero (D122 decision B, ADR decision 3) is asserted by AC-F165-2 as written. Billing has not confirmed it (ADR status line). If they choose toward plus infinity, only the rounding call changes.
2. **"Never -0.00" for every money field.** AC-F165-3 names `amount` only. The spec applies it to `unroundedAmount` and both band `amount`s too. This follows from `BigDecimal` having no negative zero, so it costs nothing. Confirm that this is the intended reading.
3. **Solar before the first tariff.** With solar priced, a `solar` meter with `month=2025-12` now gets the month detail of the 422 (`No tariff for month 2025-12; ...`) instead of the meter-type detail. No AC covers this. The spec follows the F164 check order.
