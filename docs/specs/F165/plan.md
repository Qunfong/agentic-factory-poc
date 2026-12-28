# F165 plan: solar credits from the cost endpoint

One work item (WI-1). The three ACs share one endpoint and one calculation. Splitting them would make PRs that edit the same two lines of `CostController` and `MonthlyCost`, and none of them could merge alone. Spec: [spec.md](spec.md).

## Modules that change

| Module | Path | Tier | Change |
| --- | --- | --- | --- |
| billing | `app/src/main/java/com/example/meter/billing/MonthlyCost.java` | red | `Direction` enum; four-argument `calculate` that signs the band amounts; the three-argument form delegates with `CHARGE` |
| billing | `app/src/main/java/com/example/meter/billing/CostController.java` | red | add `SOLAR` to `PRICED_TYPES`; new `CREDIT_TYPES`; pass the direction to `calculate` |
| tests (new files only) | `app/src/test/java/com/example/meter/billing/MonthlyCostTest.java`, `app/src/test/java/com/example/meter/billing/SolarCostTest.java` | red | unit and web-slice tests |
| docs | `README.md` | green | the cost row names `solar` and says its amounts are negative credits |

Unchanged: `CostControllerTest` (existing, protected; it has no solar case), `Tariffs`, `tariffs.yaml`, `NoTariffException`, `ReadingController`, `ReadingSource`, `MeterProblemHandler`, `app/pom.xml`.

## Ordered steps (WI-1)

1. `MonthlyCost.Direction { CHARGE, CREDIT }` with `apply(BigDecimal)` (`CREDIT` → `negate()`). Add `calculate(month, rates, readings, direction)`. Band amount = `direction.apply(kwh.multiply(rate))`. Keep the kWh sums, `rate` and `Result.kwh` unsigned. `unroundedAmount` = day + night. `amount = unroundedAmount.setScale(2, HALF_UP)`. The existing three-argument `calculate` delegates with `CHARGE`. Use no `MathContext` and no `double`/`float`.
2. `CostController`: `PRICED_TYPES` gains `SOLAR`. Add `CREDIT_TYPES = EnumSet.of(SOLAR)`, pick the direction from it, and leave everything else as is. Update the `PRICED_TYPES` Javadoc ("feature 3 adds SOLAR" is now done).
3. `MonthlyCostTest` (new, plain JUnit):
   - the AC-F165-1 numbers through `calculate(..., CREDIT)`;
   - `-0.005` → amount `-0.01`, `compareTo` and `toPlainString()` (AC-F165-2);
   - an empty reading list with `CREDIT`: every amount `signum() == 0`, `money(...)` gives `"0.00"` and `amount.toPlainString()` gives `"0.00"` (AC-F165-3);
   - zero-kWh readings with `CREDIT`, same result;
   - `CHARGE` and the three-argument form give identical results.
4. `SolarCostTest` (new): `@WebMvcTest({CostController.class, MeterController.class, ReadingController.class})` with `@Import(MeterService.class)`, the same slice as `CostControllerTest`. It registers a `solar` meter, posts readings over HTTP and asserts:
   - AC-F165-1: the exact body, `$.amount` is a string, `$.kwh` and the band `kwh` are numbers, and `rate` is `"0.08"` for both bands;
   - AC-F165-2: the 0.0625 kWh case;
   - AC-F165-3: an empty month, with no money field starting with `-`;
   - optionally, an electricity meter in the same test still gives `"4.05"` (a regression guard).
5. README cost row: "for an `electricity`, `ev_charger` or `solar` meter; solar amounts are negative (credits), `kwh` and `rate` stay positive". The 422 cell keeps "meter type not priced".
6. `mvn -B -f app/pom.xml verify`. Every existing test must stay green unchanged.

## Risks

- **Signing the total twice.** If the builder negates both band amounts and the total, the total comes out positive. Sign only the band amounts, and derive the total from them.
- **Negating the rate.** That would make `rate` `"-0.08"` and break AC-F165-1. The sign belongs on the amounts.
- **Rounding before signing.** `HALF_UP` is symmetric, so rounding then negating gives the same result. A builder who uses `CEILING` or `HALF_EVEN` would fail AC-F165-2.
- **`-0.00`.** `BigDecimal` cannot produce it, but a hand-written formatter (`"-" + abs`) could. Keep `money` and `toPlainString()`.
- **Bare slices.** Keep the `CostController` constructor exactly `(MeterService, ReadingSource)` (F164 risk). Otherwise five protected tests stop starting.
- **Red tier.** Two review families and a human review `billing/**`, so it does not auto-merge (ADR-0019). This is intended.
- **Unconfirmed billing rule:** the direction of credit rounding (Open question 1).
