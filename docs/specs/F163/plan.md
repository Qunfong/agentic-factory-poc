# F163 plan: GET /tariffs from a versioned tariff file

Spec: [spec.md](spec.md). Work items: [work-items.json](work-items.json). ADRs followed: [proposed-tariff-file](../../adr/proposed-tariff-file.md), [proposed-money-as-decimal-string](../../adr/proposed-money-as-decimal-string.md). New proposal: [proposed-tariff-file-loading](../../adr/proposed-tariff-file-loading.md).

## Modules that change

New package `com.example.meter.billing` (red tier, named by D122). No new Spring bean apart from the controller, no `app/pom.xml` change, no existing file under `app/src` changed.

| File | WI | Change |
| --- | --- | --- |
| `app/src/main/resources/tariffs.yaml` (new, red) | WI-1 | first version `effectiveFrom: "2026-01"` with electricity, ev_charger and solar rates, plus a two-line comment on how to edit |
| `billing/Tariffs.java` (new, red) | WI-1 | `Tariffs`, nested `TariffVersion`, `Rates`; `parse(yaml, source)`, `loadFromClasspath()`, `versions()`, `CURRENCY` |
| `billing/InvalidTariffFileException.java` (new, red) | WI-1 | `extends IllegalStateException` |
| `billing/TariffController.java` (new, red) | WI-1 | no-argument constructor loads tariffs; `GET /tariffs`; nested response records |
| `billing/TariffsTest.java` (new test) | WI-1 | AC-F163-1 over MockMvc; AC-F163-2 as unit tests on `parse` |
| `README.md` | WI-1 | new row `GET /tariffs`; one sentence that money is a JSON string and `kwh` a number |

## Ordered steps

### WI-1: tariff file, startup validation, GET /tariffs (AC-F163-1, AC-F163-2)
1. Add `tariffs.yaml` exactly as in the spec's Data shape.
2. `InvalidTariffFileException(String message)`.
3. `Tariffs.parse(String yaml, String source)`:
   - `LoaderOptions` with `setAllowDuplicateKeys(false)`; `new Yaml(new SafeConstructor(options)).load(yaml)`; wrap any `YAMLException` as `InvalidTariffFileException(source + ": not valid YAML: " + reason)`.
   - Check the document shape (mapping, exactly `versions`, a non-empty list), then each version in index order: exact keys; `effectiveFrom` `instanceof String` and matches `[0-9]{4}-(0[1-9]|1[0-2])`, then `YearMonth.parse`; `rates` a non-empty mapping; each key through `MeterType.fromWire` (catch `UnknownMeterTypeException`); each value a mapping with exactly `day` and `night`; each rate `instanceof String` and matches `(0|[1-9][0-9]*)(\.[0-9]+)?`, then `new BigDecimal(text)`.
   - Track `effectiveFrom` → first index in a `HashMap`; a repeat throws naming both indexes.
   - Error message: `<source>: versions[<i>] (effectiveFrom <v>).rates.<type>.<band>: <reason>`, truncated to the deepest entry reached. Use an `EnumMap` for rates and sort versions by `effectiveFrom`; wrap in unmodifiable collections.
4. `Tariffs.loadFromClasspath()`: read `new ClassPathResource(CLASSPATH_LOCATION)` as UTF-8. If it is missing, throw `InvalidTariffFileException("tariffs.yaml: not found on the classpath")`; otherwise `parse(text, "tariffs.yaml")`.
5. `TariffController`: one public no-argument constructor calling `Tariffs.loadFromClasspath()`; `@GetMapping("/tariffs")` maps to `TariffsResponse` with a `TreeMap<String, RatesResponse>` keyed by `wire()`, rates via `toPlainString()`.
6. `TariffsTest`:
   - AC-F163-1: `@WebMvcTest(TariffController.class)`, `GET /tariffs` → 200, `application/json`, `$.currency == "EUR"`, `$.versions.length() == 1`, `$.versions[0].effectiveFrom == "2026-01"`, each of the six rates equals its string. Assert the JSON type with `jsonPath(...).isString()`, which also guards against `0.3`. Absent keys: `$.versions[0].rates.gas` does not exist. Run it twice for the same body.
   - AC-F163-2 (no scenario): plain JUnit on `Tariffs.parse` with inline YAML, one test per bad case from the spec (unquoted, negative, `"abc"`, `"3E-1"`, `"00.30"`; `"2026-13"`, `2026-01-01`, `202601`, missing; duplicate `"2026-01"`; `heat_pump`, `Electricity`). Each asserts `InvalidTariffFileException` and that the message contains the expected entry path. Add one positive test: `new TariffController()` does not throw, and `Tariffs.loadFromClasspath().versions()` has size 1.
   - Tag tests with `@Tag("AC-F163-1")` / `@Tag("AC-F163-2")`.
7. README row, then `mvn -B -f app/pom.xml verify`.

## Risks

- **Bare `@WebMvcTest` slices load `TariffController`.** Four existing protected tests load all controllers. They keep starting only because the controller has no injected dependency. Its constructor reads the real `tariffs.yaml`, so a broken file also turns those four tests red. That is acceptable, since the app would not start either. Do **not** turn `Tariffs` into a `@Component` injected into the controller (see the ADR).
- **YAML type resolution.** SnakeYAML's default resolver turns a plain `0.30` into a `Double` and `2026-01-01` into a `Date`, while plain `2026-01` stays a `String`. The `instanceof String` checks rely on this; the unit tests pin it.
- **Transitive dependency.** `org.yaml.snakeyaml` comes from `spring-boot-starter`. A future Boot upgrade that dropped it would break compilation visibly, not silently. Declaring it explicitly is a protected `app/pom.xml` change and is not part of this WI.
- **Red tier.** Every file under `billing/` plus `tariffs.yaml` is red: two review families and a human, so no plain auto-merge (ADR-0019). That is intended.
- **Feature 2** (cost endpoint) needs the same `Tariffs` in a `CostController` that bare slices would also load. It should construct `Tariffs` the same way, or revisit the ADR. Its spec decides.
