# F164 plan: monthly cost endpoint

One work item (WI-1). All four ACs share one endpoint, one controller and one calculation, so splitting them would create PRs that touch the same files and cannot merge alone. Spec: [spec.md](spec.md).

## Modules that change

| Module | Path | Tier | Change |
| --- | --- | --- | --- |
| readings | `app/src/main/java/com/example/meter/ReadingSource.java` | amber | new read-only interface |
| readings | `app/src/main/java/com/example/meter/ReadingController.java` | amber | `implements ReadingSource`, plus `readingsOf`; no constructor change |
| billing | `app/src/main/java/com/example/meter/billing/Tariffs.java` | red | new `versionFor(YearMonth)` |
| billing | `app/src/main/java/com/example/meter/billing/MonthlyCost.java` | red | new pure calculation |
| billing | `app/src/main/java/com/example/meter/billing/NoTariffException.java` | red | new `ErrorResponseException`, 422 `/problems/no-tariff` |
| billing | `app/src/main/java/com/example/meter/billing/CostController.java` | red | new endpoint |
| tests (new files only) | `app/src/test/java/com/example/meter/billing/MonthlyCostTest.java`, `CostControllerTest.java` | red | unit and web-slice tests |
| docs | `README.md` | green | HTTP API row for the cost endpoint, plus a note that cost months are Europe/Amsterdam while daily consumption is UTC |

Unchanged: `MeterProblemHandler` (it renders `ErrorResponseException` through its base class), `tariffs.yaml`, `app/pom.xml`, every existing test.

## Ordered steps (WI-1)

1. `Tariffs.versionFor(YearMonth)`: the last version with `effectiveFrom <= month` (the list is already ascending), or empty.
2. `MonthlyCost`: `localMonth`, `band`, `calculate`, `money`, `energy` as in the spec. Use exact `BigDecimal` only, with no `MathContext` and no `double`/`float`. `amount` is `unroundedAmount.setScale(2, HALF_UP)`.
3. `MonthlyCostTest` (plain JUnit): every row of the AC-F164-2 table for `band` and `localMonth`. Also Saturday and Sunday at 12:00 local, and 06:59:59 / 22:59:59 local. The AC-F164-3 numbers. `money` on `0`, `3.00`, `0.02250`, `4.05`, a value with 32 decimals (plain, no exponent). `energy` on `15.000`, `10`, `0E-30`, `1E+1`. Optional: a source scan that fails if a file under `src/main/java/com/example/meter/billing` contains the token `double` or `float`. That covers the ADR's architecture rule without ArchUnit.
4. `ReadingSource` and `ReadingController implements ReadingSource` (`readingsOf` filters the snapshot iterator and calls `toList()`).
5. `NoTariffException` (status 422, type `/problems/no-tariff`, title `No tariff`, details as in the spec) and `CostController` (constructor `(MeterService, ReadingSource)`, loads `Tariffs` itself, checks in the spec's order).
6. `CostControllerTest`: `@WebMvcTest({CostController.class, ReadingController.class, MeterController.class})` with `@Import(MeterService.class)`. It registers meters and posts readings over HTTP and asserts:
   - AC-F164-1: the exact body, JSON types (`$.amount` is a string, `$.kwh` a number), both bands present, and ev_charger rates;
   - AC-F164-2: the `2026-03-31T22:30:00Z` month edge, and the day/night cases through band totals;
   - AC-F164-3: both rounding examples;
   - AC-F164-4: the empty month, 404, 400 for a missing month and for `2026-3`, `2026-13`, `2026-03-01`, empty, and 422 for gas, battery, transformer, solar and `2025-12`, with the detail contents.
7. README HTTP API row and the UTC-vs-local note.
8. `mvn -B -f app/pom.xml verify`. All existing tests must stay green unchanged, in particular the five bare `@WebMvcTest` slices, which now also construct `CostController`.

## Risks

- **Bare slices.** If `CostController` gains any dependency other than `MeterService` and `ReadingSource` (for example an injected `Tariffs` or a `Clock`), five protected tests stop starting. Mitigation: keep the constructor exactly as specified. If a builder finds it needs more, it stops and escalates (D122 decision H).
- **Two `ReadingSource` beans.** Only `ReadingController` may implement it. A test controller implementing it would make the injection ambiguous.
- **Exponent notation.** `stripTrailingZeros()` on `10` gives `1E+1`. `energy` must restore scale 0, and `money` must use `toPlainString()`.
- **DST.** The month edge in AC-F164-2 falls just after the 2026-03-29 switch to CEST. Using a fixed `+01:00` offset would fail it, so `ZoneId` must be used, never `ZoneOffset`.
- **Red tier.** All of `billing/**` needs two review families and a human (ADR-0003 and ADR-0005), so the PR will not auto-merge on `required` alone (ADR-0019). This is intended for money.
- **Unconfirmed billing rules** (night window, first tariff month) are D122 decisions A and C. A change from Energy Billing would change constants and tests, not the shape.
