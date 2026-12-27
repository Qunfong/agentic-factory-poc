# F164: GET /meters/{id}/cost?month=YYYY-MM returns the monthly cost of an electricity or ev_charger meter

Source: feature issue #164, decomposed from design idea [D122](../../design/D122/design.md) (feature 2 of 3; builds on [F163](../F163/spec.md), which shipped `tariffs.yaml`, `Tariffs` and `GET /tariffs`; solar credits follow in feature 3).

## Problem

Energy Billing needs the kWh and the euro amount of one meter for one calendar month, split into day and night bands, priced from the versioned tariff file, in exact decimal arithmetic and rounded once on the total. This feature adds `GET /meters/{id}/cost?month=YYYY-MM` for `electricity` and `ev_charger` meters. Every other meter type, and every month before the first tariff version, gets `422 /problems/no-tariff`.

## Grounding

- Capabilities touched:
  - **billing** (`com.example.meter.billing`, red tier per `factory/risk-map.yaml`): `Tariffs` (parsed `tariffs.yaml`, versions ascending by `effectiveFrom`, `Rates(day, night)` as `BigDecimal` with the scale as written) and `TariffController` (loads `Tariffs` itself in a no-argument constructor). The new controller and calculation go here.
  - **readings** (`com.example.meter`, amber): `ReadingController` holds the readings in a private `CopyOnWriteArrayList<Reading>`; `Reading(String meterId, Instant takenAt, BigDecimal kwh)` with `kwh >= 0`, at most 12 integer digits and 30 decimals (F142), one reading per (`meterId`, `takenAt`) (F119).
  - **meters**: `MeterService.find(id)` throws `MeterNotFoundException`, which `MeterProblemHandler` maps to `404 /problems/meter-not-found`; `MeterType.wire()` gives `electricity`, `solar`, `ev_charger`, `gas`, `battery`, `transformer`.
  - **problems**: `MeterProblemHandler extends ResponseEntityExceptionHandler`; `InvalidQueryParameterException(field, message)` gives `400 /problems/validation-failed` with `errors: [{field, message}]` and detail `Invalid field(s): month`. A missing `@RequestParam` becomes `MissingServletRequestParameterException`, mapped to the same 400 with `{"field": "month", "message": "is required"}`. The overridden `createResponseEntity` makes every `ProblemDetail` going through the base handler `application/problem+json`. That includes `ErrorResponseException` (Spring 6, Boot 3.5.0).
- ADRs followed, no new ADR needed:
  - [proposed-monthly-cost-calculation](../../adr/proposed-monthly-cost-calculation.md): Europe/Amsterdam for month and band; each reading priced whole at the band of its `takenAt`; night = Sat/Sun or local time in `[23:00, 07:00)`; exact `BigDecimal`, only the month total rounded `HALF_UP` to 2 decimals; no `double`/`float` in billing; empty month gives `0` kWh and `"0.00"`; placement 4e (a read-only `ReadingSource` interface in `com.example.meter`, implemented by `ReadingController`, used by a `CostController` in `billing`).
  - [proposed-money-as-decimal-string](../../adr/proposed-money-as-decimal-string.md): money is a JSON string in plain notation, one `"currency": "EUR"`, `kwh` a JSON number.
  - [proposed-tariff-file](../../adr/proposed-tariff-file.md) and [proposed-tariff-file-loading](../../adr/proposed-tariff-file-loading.md): a version applies from its `effectiveFrom` month until the next version's month. Its "Consequences" already foresee that the cost controller "loads `Tariffs` the same way", so `CostController` calls `Tariffs.loadFromClasspath()` in its constructor and gets no `Tariffs` bean.
  - [proposed-consumption-endpoint-in-reading-controller](../../adr/proposed-consumption-endpoint-in-reading-controller.md): its re-evaluation trigger fires. D122 decision H resolves it with 4e.
- **Test-slice check (decisive for the shape).** Five protected tests use a bare `@WebMvcTest` with `@Import(MeterService.class)` (plus a test controller in one case): `FieldValidationProblemTest`, `GlobalValidationProblemTest`, `OverviewPageTest`, `ProblemFormatTest`, `UnregisteredMeterReadingTest`. They load every `@Controller`, so they will also load `CostController`. Its constructor dependencies are `MeterService` (imported) and `ReadingSource` (the `ReadingController` that is loaded in the same slice). Tariffs are loaded without a bean. So those slices still start. Slices naming `ReadingController` or `MeterController` do not load `CostController`, and `TariffsTest` (`@WebMvcTest(TariffController.class)`) does not either. `ReadingController` gets no new constructor parameter. **No existing test changes.**
- No `app/pom.xml` change: `ZoneId`, `BigDecimal`, `ErrorResponseException` come from the JDK and Spring Web. No migration. No `tariffs.yaml` change.
- **Protected change needed:** none. (Red-tier review of `billing/**` is intended, not a protected change.)

## Data shape

```java
package com.example.meter;

/** Read-only view of the stored readings, for consumers outside ReadingController (D122 4e). */
public interface ReadingSource {
    /** Snapshot of every stored reading of this meter, in no particular order; empty if none. Never null, unmodifiable. */
    List<ReadingController.Reading> readingsOf(String meterId);
}

// ReadingController: the only change is "implements ReadingSource" plus this method
@Override
public List<Reading> readingsOf(String meterId) {
    // not implemented: readings.stream().filter(r -> r.meterId().equals(meterId)).toList()  (snapshot iterator)
}
```

```java
package com.example.meter.billing;

// Tariffs: one new query method
/** The version with the greatest effectiveFrom <= month; empty if month is before the first version. */
public Optional<TariffVersion> versionFor(YearMonth month) { /* not implemented */ }

/** Pure monthly-cost calculation. No double or float, no Spring. */
public final class MonthlyCost {
    public static final ZoneId ZONE = ZoneId.of("Europe/Amsterdam");
    static final LocalTime NIGHT_START = LocalTime.of(23, 0);   // inclusive
    static final LocalTime NIGHT_END = LocalTime.of(7, 0);      // exclusive

    public enum Band {
        DAY, NIGHT;
        public String wire() { /* not implemented: "day" / "night" */ }
    }

    /** kwh and amount are exact (unrounded); rate as in the tariff. */
    public record BandTotal(Band band, BigDecimal kwh, BigDecimal rate, BigDecimal amount) {}

    /** kwh and unroundedAmount exact; amount = unroundedAmount rounded HALF_UP to scale 2. */
    public record Result(BigDecimal kwh, BigDecimal unroundedAmount, BigDecimal amount, BandTotal day, BandTotal night) {}

    /** Calendar month of t in ZONE. */
    public static YearMonth localMonth(Instant t) { /* not implemented */ }

    /** NIGHT iff the local day in ZONE is SATURDAY or SUNDAY, or local time >= NIGHT_START or < NIGHT_END. */
    public static Band band(Instant t) { /* not implemented */ }

    /**
     * Keeps readings with localMonth(takenAt) == month and sums kwh and kwh x rate per band, exactly.
     * unroundedAmount = day.amount + night.amount; amount = unroundedAmount.setScale(2, HALF_UP).
     */
    public static Result calculate(YearMonth month, Tariffs.Rates rates, Collection<ReadingController.Reading> readings) {
        /* not implemented */
    }

    /** Wire form of an exact money value: plain, trailing zeros stripped, but at least 2 decimals ("3.00", "0.0225", "4.05"). */
    static String money(BigDecimal value) { /* not implemented */ }

    /** Wire form of energy: trailing zeros stripped, scale never negative (15, not 1.5E+1 or 15.000; 0, not 0E-30). */
    static BigDecimal energy(BigDecimal value) { /* not implemented */ }
}

/** 422 /problems/no-tariff. Extends Spring's ErrorResponseException, so MeterProblemHandler's base class renders it unchanged. */
public class NoTariffException extends ErrorResponseException {
    public static NoTariffException forMeterType(MeterType type) { /* not implemented */ }
    public static NoTariffException forMonth(YearMonth month, YearMonth firstTariffMonth) { /* not implemented */ }
    public static NoTariffException forMeterTypeInMonth(MeterType type, YearMonth month) { /* not implemented */ }
}
```

Response records (nested in `CostController`). Money is pre-formatted to `String`, so Jackson never writes it as a number. `kwh` is a `BigDecimal` passed through `MonthlyCost.energy`, so Jackson writes a plain JSON number:

```java
public record CostResponse(String meterId, String month, String tariffVersion, String currency,
                           BigDecimal kwh, String unroundedAmount, String amount, List<BandCost> bands) {}
public record BandCost(String band, BigDecimal kwh, String rate, String amount) {}   // bands: day first, then night
```

Error cases:

| Case | Problem type | Status | Detail / errors |
| --- | --- | --- | --- |
| `month` absent | `/problems/validation-failed` | 400 | `errors: [{"field": "month", "message": "is required"}]`, detail `Invalid field(s): month` (existing handler) |
| `month` present but not matching `[0-9]{4}-(0[1-9]\|1[0-2])` (e.g. `2026-3`, `2026-13`, `2026-03-01`, `202603`, empty, ` 2026-03`) | `/problems/validation-failed` | 400 | `InvalidQueryParameterException("month", "must be a month YYYY-MM")` |
| meter id not registered | `/problems/meter-not-found` | 404 | existing `MeterNotFoundException` |
| meter type not priced by this feature (`gas`, `battery`, `transformer`, `solar`) | `/problems/no-tariff` | 422 | title `No tariff`, detail `No tariff for meter type <wire>` |
| month before the first tariff version | `/problems/no-tariff` | 422 | detail `No tariff for month <YYYY-MM>; the first tariff applies from <YYYY-MM>` |
| applicable version has no rates for the type (not possible with the shipped file) | `/problems/no-tariff` | 422 | detail `No tariff for meter type <wire> in month <YYYY-MM>` |

Checks run in this order, and the first failure wins: `month` present → `month` format → meter registered → meter type priced → version for month → rates for type in that version. Validating `month` before the registry lookup matches `GET /meters/{id}/consumption` (F115).

Rules check:
- Money and energy are `BigDecimal` and never `double`. Time is `Instant` and is converted to local time only for band and month.
- `month` is validated at the boundary (in the controller, before any lookup). The tariff file was validated at startup (F163).
- `GET` is a read with no writes, so it needs no idempotency key. Repeated calls give the same body while the readings are unchanged.
- No new package. `ReadingSource` sits in the existing `com.example.meter` package, and the rest is in `billing`.

## Interfaces

```java
package com.example.meter.billing;

@RestController
public class CostController {
    /** Types priced by this feature; feature 3 (solar credits) adds SOLAR. */
    static final Set<MeterType> PRICED_TYPES = EnumSet.of(MeterType.ELECTRICITY, MeterType.EV_CHARGER);
    static final Pattern MONTH = Pattern.compile("[0-9]{4}-(0[1-9]|1[0-2])");

    private final MeterService meters;
    private final ReadingSource readings;
    private final Tariffs tariffs;

    /** Tariffs are loaded here, not injected (proposed-tariff-file-loading, consequence for feature 2). */
    public CostController(MeterService meters, ReadingSource readings) {
        // not implemented: this.tariffs = Tariffs.loadFromClasspath();
    }

    @GetMapping("/meters/{id}/cost")
    public CostResponse cost(@PathVariable String id, @RequestParam String month) {
        // not implemented, in this order:
        // YearMonth ym = parseMonth(month);                            // 400
        // Meter meter = meters.find(id);                               // 404
        // if (!PRICED_TYPES.contains(meter.type())) throw NoTariffException.forMeterType(meter.type());           // 422
        // TariffVersion v = tariffs.versionFor(ym).orElseThrow(() -> NoTariffException.forMonth(ym, first));     // 422
        // Rates r = v.rates().get(meter.type()); if null throw NoTariffException.forMeterTypeInMonth(...);       // 422
        // Result c = MonthlyCost.calculate(ym, r, readings.readingsOf(id));
        // return new CostResponse(id, ym.toString(), v.effectiveFrom().toString(), Tariffs.CURRENCY,
        //         MonthlyCost.energy(c.kwh()), money(c.unroundedAmount()), c.amount().toPlainString(),
        //         List.of(band(c.day()), band(c.night())));
    }

    /** Strict YYYY-MM via MONTH then YearMonth.parse; else InvalidQueryParameterException("month", "must be a month YYYY-MM"). */
    static YearMonth parseMonth(String value) { /* not implemented */ }
}
```

| Method and path | Change |
| --- | --- |
| `GET /meters/{id}/cost?month=YYYY-MM` | new: 200 `application/json` `CostResponse`; 400, 404, 422 as above, all `application/problem+json` |
| all other endpoints | unchanged |

## Behaviour per acceptance criterion

### AC-F164-1: priced month, response shape and wire types
Setup: an `electricity` meter with readings of 10 kWh at `2026-03-02T11:00:00Z` (Monday 12:00 local, so day) and 5 kWh at `2026-03-07T11:00:00Z` (Saturday, so night). `GET /meters/{id}/cost?month=2026-03` returns 200, `application/json`:

```json
{"meterId": "<id>", "month": "2026-03", "tariffVersion": "2026-01", "currency": "EUR",
 "kwh": 15, "unroundedAmount": "4.05", "amount": "4.05",
 "bands": [{"band": "day",   "kwh": 10, "rate": "0.30", "amount": "3.00"},
           {"band": "night", "kwh": 5,  "rate": "0.21", "amount": "1.05"}]}
```

- `bands` always has exactly two entries, `day` then `night`, including a band with no readings (`kwh` 0, `amount` `"0.00"`, the rate still shown).
- `tariffVersion` is the `effectiveFrom` of the version that `Tariffs.versionFor(month)` picks, and `currency` is `Tariffs.CURRENCY`.
- `rate`, band `amount` and `unroundedAmount` are JSON strings formed by `MonthlyCost.money`: plain notation, at least 2 decimals, no further trailing zeros. `amount` is a JSON string with exactly 2 decimals. Rates go through the same `money` formatting. The shipped `"0.30"` and `"0.21"` come out unchanged (see Open question 3).
- `kwh` (top level and per band) is a JSON number, the exact sum of the readings' `kwh`, with trailing zeros stripped and no exponent (`15`, not `15.0` or `1.5E+1`).
- An `ev_charger` meter is priced the same way, with its own rates (`0.34` / `0.24` in the shipped file).
- The object has exactly the keys shown. A band object has exactly `band`, `kwh`, `rate`, `amount`.

### AC-F164-2: month and band in Europe/Amsterdam
Each reading's `takenAt` is converted with `ZoneId.of("Europe/Amsterdam")` (JDK rules, so CET or CEST). A reading counts in month M iff its local date is in M. It is night iff the local day is Saturday or Sunday, or the local time is `>= 23:00` or `< 07:00`. Otherwise it is day. A reading is priced entirely at its own band. Required cases (all weekdays unless stated):

| `takenAt` | Local | Band / month |
| --- | --- | --- |
| `2026-03-02T21:30:00Z` | Mon 22:30 CET | day |
| `2026-03-02T22:00:00Z` | Mon 23:00 CET | night (start inclusive) |
| `2026-01-05T04:30:00Z` | Mon 05:30 CET | night |
| `2026-07-06T03:30:00Z` | Mon 05:30 CEST | night (summer offset +02:00 applied) |
| `2026-03-02T06:00:00Z` | Mon 07:00 CET | day (end exclusive) |
| `2026-03-31T22:30:00Z` | Wed 2026-04-01 00:30 CEST | counts in `2026-04`, not in `2026-03` (and it is night) |

The last case is observable over HTTP: `month=2026-03` excludes the reading and `month=2026-04` includes it. The F115 daily consumption (UTC) is unchanged and puts the same reading on 2026-03-31. That difference is intended and gets documented in the README.

### AC-F164-3: only the month total is rounded, half up to 2 decimals
Every `kwh × rate` product and every sum is an exact `BigDecimal` with no `MathContext` and no intermediate `setScale`. Only `amount` is `unroundedAmount.setScale(2, RoundingMode.HALF_UP)`.
- Three weekday day readings of 0.025 kWh in one month on one electricity meter (for example at 12:00 local on three weekdays): day band `kwh` 0.075, `amount` `"0.0225"` (3 × 0.00750, trailing zero stripped). `unroundedAmount` is `"0.0225"` and `amount` is `"0.02"`.
- One weekday day reading of 0.15 kWh (on another meter, or another month): `unroundedAmount` `"0.045"`, `amount` `"0.05"` (half up, not half even).

### AC-F164-4: empty month, unknown meter, bad month, no tariff
- **Empty month:** a registered electricity or ev_charger meter with no readings whose local month is M gets 200, `kwh` `0`, `unroundedAmount` `"0.00"`, `amount` `"0.00"`, both bands with `kwh` 0 and `amount` `"0.00"`, and `tariffVersion` as for any month on or after `2026-01`.
- **Unregistered meter:** 404 `/problems/meter-not-found` (with a valid `month`).
- **Missing or malformed month:** 400 `/problems/validation-failed`, whose `errors` contain field `month` and whose detail names `month`. This is checked before the meter lookup, so it also applies to an unregistered id. "Strictly YYYY-MM" means exactly 4 digits, `-`, and 2 digits from 01 to 12. Nothing before or after is allowed: no day, no time, no zone, no whitespace, no sign.
- **No tariff:** 422 `/problems/no-tariff`, `application/problem+json`, title `No tariff`:
  - a `gas`, `battery` or `transformer` meter, for any valid month: the detail contains the wire type (`gas`, `battery`, `transformer`);
  - an electricity or ev_charger meter with a month before `2026-01` (e.g. `2025-12`): the detail contains the requested month `2025-12`;
  - a `solar` meter also gets 422 naming `solar`, through `PRICED_TYPES`, although `tariffs.yaml` lists solar rates. No scenario asserts on solar, because feature 3 changes it.
- 422 is not 404: a registered meter without a tariff is never priced at zero.

## Out of scope

- Solar credits (negated amounts, `-0.00` handling): feature 3 of D122. Here solar is 422.
- A per-reading breakdown (`?detail=readings`), VAT, currencies other than EUR, public holidays, tariff changes within a month.
- Splitting a reading's energy across bands by an interval.
- Storing issued amounts or persisting readings (D122 decision E).
- Authentication (D122 decision F).
- Moving the readings out of `ReadingController` into a `ReadingStore`.
- Narrowing the bare `@WebMvcTest` slices, or any existing test change.
- An ArchUnit-style test banning `double`/`float` in `billing`. ArchUnit is not on the classpath and adding it changes `app/pom.xml`. The builder may add a plain unit test that scans `billing` sources for `double`/`float` (see the plan).
- Any `tariffs.yaml` or `factory/**` change.

## Open questions

1. **Order of the two 422 causes.** For a `gas` meter with `month=2025-12`, the spec names the meter type (the type check runs before the version lookup). AC-F164-4 accepts either. Confirm that the type first is wanted.
2. **Upper bound on `month`.** Future months (e.g. `2099-12`) are accepted. They are priced with the latest version and usually give an empty month. Billing may prefer a 400 or 422 for months after the current one. Not asked by the issue, so not done.
3. **Rate formatting vs. "as written".** proposed-money-as-decimal-string says rates appear "as written in the tariff file". AC-F164-1 says every money value has "at least 2 decimals and no further trailing zeros". For the shipped file both give `"0.30"`/`"0.21"`/`"0.34"`/`"0.24"`. They differ only for a future rate written like `"0.300"` or `"0.3"`. The spec applies the AC rule (`money`) in the cost response, and `GET /tariffs` keeps the file text. Confirm.
4. **Band boundaries and the 22:30 example** follow D122 decision A (night `[23:00, 07:00)`), which Energy Billing has not confirmed. AC-F164-2 asserts it as written.
