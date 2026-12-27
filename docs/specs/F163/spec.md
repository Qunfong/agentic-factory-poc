# F163: GET /tariffs returns the day and night rates from a versioned tariff file

Source: feature issue #163, decomposed from design idea [D122](../../design/D122/design.md) (feature 1 of 3; the cost endpoint and solar credits follow in later features).

## Problem

The monthly cost per meter (D122) needs day and night rates per meter type, changed about twice a year by people who do not write Java. The rates live in a versioned file in the repo ([proposed-tariff-file](../../adr/proposed-tariff-file.md)). This feature adds that file, validates it at startup so that a bad file never reaches a request, and exposes its content read-only as `GET /tariffs`. Nothing is priced yet.

## Grounding

- Capability touched: **billing**, package `com.example.meter.billing`. It is **greenfield**: the package does not exist yet. ADRs D122 / proposed-tariff-file / proposed-monthly-cost-calculation already name it, so it is not a new top-level technical package. `factory/risk-map.yaml` makes `app/src/main/java/**/billing/**` and `app/src/main/resources/tariffs.yaml` **red tier** (domain owner); the maintainer has already added the `tariffs.yaml` rule.
- Read, unchanged: `MeterType` (wire values `electricity`, `solar`, `ev_charger`, `gas`, `battery`, `transformer`; `fromWire` is exact and case-sensitive and throws `UnknownMeterTypeException`), `MeterProblemHandler` (no new problem type needed), `MeterApplication` (default component scan of `com.example.meter`, so `billing` is scanned).
- **Test-slice constraint (decisive for the shape).** `FieldValidationProblemTest`, `GlobalValidationProblemTest`, `OverviewPageTest` and `UnregisteredMeterReadingTest` use a bare `@WebMvcTest` + `@Import(MeterService.class)`. These slices load **every** `@Controller` under `com.example.meter`, including a new `billing.TariffController`, but no plain `@Component`. A controller that injects a new tariff bean would stop those four protected tests from starting. Therefore `TariffController` gets **no constructor dependency**: it loads the file itself, once, when it is constructed. See [proposed-tariff-file-loading](../../adr/proposed-tariff-file-loading.md).
- YAML: SnakeYAML is on the classpath already (transitively through `spring-boot-starter`). **No `app/pom.xml` change.** `jackson-dataformat-yaml` is *not* on the classpath and is not used.
- ADRs followed: [proposed-tariff-file](../../adr/proposed-tariff-file.md) (file location, monthly versions, quoted decimal strings, startup validation, red rule), [proposed-money-as-decimal-string](../../adr/proposed-money-as-decimal-string.md) (rates are JSON strings as written, one `"currency": "EUR"`). New proposal: [proposed-tariff-file-loading](../../adr/proposed-tariff-file-loading.md).
- No migration, no existing test changed, no `.github/**` or `factory/**` change.
- **Protected change needed:** none. (The red-tier review of `billing/**` and `tariffs.yaml` is intended, not a protected change.)

## Data shape

The tariff file `app/src/main/resources/tariffs.yaml`, as shipped:

```yaml
# Tariffs per kWh in EUR. Add a new version for a new month; never edit a version once a month it covers has been billed.
# Rates must be quoted decimal strings ("0.30"), effectiveFrom a month (2026-01).
versions:
  - effectiveFrom: "2026-01"
    rates:
      electricity: {day: "0.30", night: "0.21"}
      ev_charger:  {day: "0.34", night: "0.24"}
      solar:       {day: "0.08", night: "0.08"}
```

Domain types (package `com.example.meter.billing`; all immutable):

```java
/** All tariff versions, ascending by effectiveFrom. Parsed and validated once; never changes at runtime. */
public final class Tariffs {
    public static final String CURRENCY = "EUR";
    public static final String CLASSPATH_LOCATION = "tariffs.yaml";

    /** One version: applies from effectiveFrom until the next version's month. */
    public record TariffVersion(YearMonth effectiveFrom, Map<MeterType, Rates> rates) {}
    /** Per-kWh rates; scale as written in the file ("0.30" keeps scale 2). */
    public record Rates(BigDecimal day, BigDecimal night) {}

    /** Reads CLASSPATH_LOCATION; throws InvalidTariffFileException if missing or invalid. */
    public static Tariffs loadFromClasspath() { /* not implemented */ }
    /** Pure: parses and validates YAML text; source is the name used in error messages. */
    public static Tariffs parse(String yaml, String source) { /* not implemented */ }

    public List<TariffVersion> versions() { /* not implemented */ }
}

/** The tariff file is invalid; the message names the file and the entry. Thrown at startup only. */
public class InvalidTariffFileException extends IllegalStateException {
    public InvalidTariffFileException(String message) { super(message); }
}
```

Response records (wire values are pre-formatted strings, so Jackson never writes a `BigDecimal` as a number or in exponent form):

```java
// nested in TariffController
public record TariffsResponse(String currency, List<VersionResponse> versions) {}
public record VersionResponse(String effectiveFrom, Map<String, RatesResponse> rates) {}   // keys = MeterType.wire(), ascending
public record RatesResponse(String day, String night) {}                                  // BigDecimal.toPlainString()
```

Validation rules applied by `Tariffs.parse` (the file is the boundary; there is no request input):

| Entry | Rule |
| --- | --- |
| document | a mapping with exactly the key `versions`, whose value is a non-empty list (see Open question 2) |
| version | a mapping with exactly the keys `effectiveFrom` and `rates` |
| `effectiveFrom` | a YAML **string** matching `[0-9]{4}-(0[1-9]\|1[0-2])` (quoted or plain; `2026-01` loads as a string either way); parsed with `YearMonth.parse`; unique across versions |
| `rates` | a mapping; each key is a `MeterType` wire value (exact, case-sensitive, via `MeterType.fromWire`); duplicate keys are rejected (SnakeYAML `LoaderOptions.setAllowDuplicateKeys(false)`); types may be omitted (an omitted type has no tariff in that version) |
| rate entry | a mapping with exactly the keys `day` and `night` |
| `day`, `night` | a YAML **string** (a plain `0.30` loads as a `Double` and is rejected) matching `(0\|[1-9][0-9]*)(\.[0-9]+)?`, read with `new BigDecimal(text)`; no float ever touches the value |

YAML is loaded with `new Yaml(new SafeConstructor(loaderOptions))` (no arbitrary object construction). A YAML syntax error is also an `InvalidTariffFileException` naming the file.

Error cases (all at startup; `GET /tariffs` has no endpoint-specific error):

| Case | Effect |
| --- | --- |
| any rule above violated, file missing, or YAML unreadable | `InvalidTariffFileException` while the `TariffController` bean is constructed, so the application fails to start. Message format: `tariffs.yaml: <entry path>: <reason>`, e.g. `tariffs.yaml: versions[0] (effectiveFrom 2026-01).rates.electricity.day: must be a non-negative decimal written as a quoted string, e.g. "0.30"` |
| `GET /tariffs` | none specific (200 always once the app is up) |

Rules check: rates are `BigDecimal` and go out as plain-decimal strings; months are `YearMonth`, so no `Instant` is involved (no time of day in this feature); validation happens at the boundary, which for this feature is the file at startup; `GET /tariffs` is a read, idempotent, with no writes and so no idempotency key; `billing` is a capability package named by accepted design, not a technical one.

## Interfaces

```java
package com.example.meter.billing;

@RestController
public class TariffController {
    private final Tariffs tariffs;

    /** Only constructor, with no parameters (see proposed-tariff-file-loading): loads and validates tariffs.yaml once. */
    public TariffController() {
        // not implemented: this.tariffs = Tariffs.loadFromClasspath();
    }

    @GetMapping("/tariffs")
    public TariffsResponse tariffs() {
        // not implemented: map tariffs.versions() (ascending) to VersionResponse(effectiveFrom.toString(),
        //   TreeMap<wire, RatesResponse(day.toPlainString(), night.toPlainString())>), currency Tariffs.CURRENCY
    }
}
```

| Method and path | Change |
| --- | --- |
| `GET /tariffs` | new: 200, `application/json`, `{"currency": "EUR", "versions": [...]}` |
| all other endpoints | unchanged |

## Behaviour per acceptance criterion

### AC-F163-1: GET /tariffs returns the shipped tariff, every rate a JSON string
`GET /tariffs` returns 200 with Content-Type `application/json` and exactly this body (property order of objects not significant):

```json
{"currency": "EUR",
 "versions": [{"effectiveFrom": "2026-01",
               "rates": {"electricity": {"day": "0.30", "night": "0.21"},
                         "ev_charger":  {"day": "0.34", "night": "0.24"},
                         "solar":       {"day": "0.08", "night": "0.08"}}}]}
```

- Every `day` and `night` is a JSON **string** holding the rate exactly as written in the file (trailing zeros kept: `"0.30"`, never `0.3` or `"0.3"`).
- `effectiveFrom` is a JSON string `YYYY-MM`. `versions` is ordered by `effectiveFrom` ascending. Within `rates`, keys are meter-type wire values (written ascending by wire name), and only the types the version lists appear: `gas`, `battery` and `transformer` are absent, never priced at zero.
- The top-level object has exactly `currency` and `versions`; a version exactly `effectiveFrom` and `rates`; a rate entry exactly `day` and `night`.
- The response does not depend on registered meters or readings, and repeated calls return the same body.

### AC-F163-2: an invalid tariff file stops the application, naming the entry (no scenario)
Not testable over HTTP, because the app would not start. Listed under `no_scenario` in work-items.json. When `app/src/main/resources/tariffs.yaml` has any of the following, `Tariffs.parse` throws `InvalidTariffFileException`, the `TariffController` bean cannot be created, and Spring Boot aborts startup. The exception message names the file and the entry by path (`versions[<i>]`, plus `(effectiveFrom <value>)` when that value is valid, then `.rates.<type>.<day|night>` as far as it applies):
1. **a rate that is not a non-negative decimal written as a string**: unquoted (`0.30`), negative (`"-0.30"`), non-numeric (`"abc"`), exponent (`"3E-1"`), comma (`"0,30"`), empty (`""`), or with a leading `+`, a leading zero (`"00.30"`) or a trailing `.` (`"0."`);
2. **an `effectiveFrom` that is not `YYYY-MM`**: `"2026-1"`, `"2026-13"`, `"2026-01-01"` (which plain YAML loads as a date), `202601`, missing;
3. **a duplicate `effectiveFrom`**: two versions with `"2026-01"`; the message names both indexes;
4. **an unknown meter type**: `rates` key `heat_pump` or `Electricity` (case-sensitive, same values as `POST /meters` accepts).

The builder covers it with unit tests on `Tariffs.parse` (one case per item above, asserting the exception type and that the message contains the entry path), plus a test that `new TariffController()` loads the shipped file without error.

## Out of scope

- The cost endpoint, choosing the applicable version for a month, `422 /problems/no-tariff`, bands, rounding, Europe/Amsterdam (D122 features 2 and 3).
- Editing tariffs at runtime, an admin endpoint, a file outside the jar, reload without restart.
- Query parameters on `/tariffs` (filter by type or month), a single-version endpoint.
- Currencies other than EUR, VAT, mid-month tariffs, public holidays.
- An architecture test banning `double`/`float` in `billing` (proposed by the cost ADR; belongs with feature 2).
- Any change to `factory/risk-map.yaml` (already done by the maintainer).

## Open questions

1. **Shape rules beyond AC-F163-2.** The issue lists four failure cases. The spec also fails startup for: a missing `day` or `night`, an extra key at any level, an empty `rates` mapping, a missing `versions` key, and a YAML syntax error, because a lenient parser would let a typo (`nigth:`) leave a type half-priced. Please confirm strict is wanted.
2. **Empty file / zero versions.** The spec treats `versions: []` as invalid (no tariff at all is almost certainly a mistake). If an empty tariff list is a legitimate state, say so and AC-F163-1 would return `"versions": []`.
3. **Version order in the file.** The spec does not require the file to list versions in ascending order; the response sorts them. Rejecting out-of-order files would be stricter. Confirm which is wanted.
4. **Rate syntax and range.** "Non-negative decimal" is read as plain digits with an optional fraction, no sign, no exponent, no leading zeros, any number of decimals, zero allowed (`"0.00"`), no upper bound. Billing may want an upper bound or a maximum number of decimals.
5. **Currency.** `EUR` is a code constant, not a field in the file. That matches D122 (one currency, out of scope to change). If the non-Java team should see the currency in the file, it becomes a file key with its own validation.
6. **Transitive SnakeYAML.** The parser uses SnakeYAML through `spring-boot-starter`'s transitive dependency, so no `app/pom.xml` change is needed. Declaring it explicitly would be an amber protected change; the spec does not request it.
