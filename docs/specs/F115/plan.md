# F115 plan: consumption per day for one meter

Spec: [spec.md](spec.md). Work items: [work-items.json](work-items.json). ADR proposal: [proposed-consumption-endpoint-in-reading-controller](../../adr/proposed-consumption-endpoint-in-reading-controller.md).

## Modules that change

All in `com.example.meter` (no new package):

- `ReadingController`: class-level `@RequestMapping("/readings")` replaced by the full path on each existing method (no path or behaviour change); new record `DailyConsumption`; new `GET /meters/{id}/consumption` mapping; static `parseDate` helper.
- `InvalidQueryParameterException` (new): unchecked, carries one `FieldError`.
- `MeterProblemHandler`: new `@ExceptionHandler` for `InvalidQueryParameterException` that calls the existing private `validationFailed(...)` -> 400 `/problems/validation-failed`.
- Tests: one new class, `DailyConsumptionTest`. No existing test is edited.
- `README.md`: one new row in the HTTP API table.

`MeterController`, `MeterService`, `Meter`, `MeterType`, `app/pom.xml`, resources: unchanged. No migration, no red-tier path.

One work item: the eight ACs are outcomes of one endpoint on the same three files; splitting would make a serial chain where no slice is useful alone.

## Ordered steps (WI-1)

1. `ReadingController`: move `"/readings"` from the class-level `@RequestMapping` into each method mapping (`@PostMapping("/readings")`, `@GetMapping("/readings")`, `"/readings/count"`, `"/readings/latest"`, `"/readings/export"`, `@DeleteMapping("/readings")`). Run `mvn -B -f app/pom.xml verify` once here: all existing tests must stay green before anything is added.
2. `InvalidQueryParameterException(String field, String message)` alongside `MeterNotFoundException`, exposing `FieldError error()`.
3. `MeterProblemHandler.invalidQueryParameter(InvalidQueryParameterException e, WebRequest request)`: `return validationFailed(e, List.of(e.error()), new HttpHeaders(), request);` so the body, title, `errors` and `Content-Type: application/problem+json` match the other 400s.
4. `ReadingController`:
   - `record DailyConsumption(LocalDate date, BigDecimal kwh)`, `MAX_RANGE_DATES = 31`, `ISO_DATE_STRICT = DateTimeFormatter.ofPattern("uuuu-MM-dd").withResolverStyle(ResolverStyle.STRICT)`.
   - `parseDate(field, value)`: `LocalDate.parse(value, ISO_DATE_STRICT)`; `DateTimeParseException` -> `InvalidQueryParameterException(field, "must be a date YYYY-MM-DD")`.
   - `consumption(@PathVariable String id, @RequestParam String from, @RequestParam String to)`: checks in the order of the spec (parse `from`, parse `to`, `from` after `to`, range > 31, `meters.find(id)`), then group readings of exactly `id` by `LocalDate.ofInstant(takenAt, ZoneOffset.UTC)` inside `[start, end]`, reduce with `BigDecimal::add`, and emit `start.datesUntil(end.plusDays(1))` with `getOrDefault(d, BigDecimal.ZERO)`.
5. `DailyConsumptionTest` (`@WebMvcTest(ReadingController.class)`, `@Import(MeterService.class)`, `@DirtiesContext(BEFORE_EACH_TEST_METHOD)` as `LatestReadingTest` does; register meters via `MeterService` or `POST /meters` only if `MeterController` is in the slice), at least one test per AC, tagged `@Tag("AC-F115-n")`:
   - AC-F115-1: register `m-1`; readings on two dates; `from..to` over three dates -> 200, three entries ascending, sums compared numerically (`closeTo` / `BigDecimal.compareTo`), not as strings. Also `from = to` -> one entry.
   - AC-F115-2: readings at `2026-03-01T23:59:59Z` and `2026-03-02T00:00:00Z` -> each in its own date; a reading at `2026-02-28T23:59:59Z` with `from=2026-03-01` is not counted.
   - AC-F115-3: a date between two dates with readings, and a meter with no readings -> `kwh` 0.
   - AC-F115-4: readings of `m-2` on the same dates -> `m-1` sums unchanged.
   - AC-F115-5: `GET /meters/nope/consumption?from=2026-03-01&to=2026-03-01` -> 404, `application/problem+json`, `type` `/problems/meter-not-found`.
   - AC-F115-6: missing `from`, missing `to`, `from=`, `from=2026-3-1`, `to=2026-02-30`, `to=2026-03-01T00:00:00Z` -> 400 `application/problem+json`, `type` `/problems/validation-failed`.
   - AC-F115-7: `from=2026-03-05&to=2026-03-01` -> 400 `application/problem+json`; `from=to` -> 200.
   - AC-F115-8: `2026-01-01..2026-01-31` -> 200 with 31 entries; `2026-01-01..2026-02-01` -> 400 `application/problem+json`.
   - Use registered (valid) meters in the 400 tests and valid parameters in the 404 test, so no test depends on spec Open question 2. Use `electricity` meters (Open question 1).
6. `README.md`: add a row after the last `/readings` row: `` `GET /meters/{id}/consumption?from={date}&to={date}` `` | 200 OK, JSON array of `{"date", "kwh"}`, one per UTC date from `from` to `to` (inclusive, ascending; `kwh` 0 if no readings) | 400: `from`/`to` missing or not `YYYY-MM-DD`, `from` after `to`, or more than 31 dates; 404: meter not registered (`/problems/meter-not-found`). Do not edit existing rows (`ReadmeHttpApiSectionTest` matches them).
7. `mvn -B -f app/pom.xml verify`.

## Risks

- **Moving the class-level mapping** touches every existing reading endpoint. A typo changes a public path; step 1 runs verify on its own so a regression shows before new code is added. Existing tests cover POST, GET, count, latest, export and DELETE paths.
- **Test slices.** `@WebMvcTest(MeterController.class)` slices do not load the new mapping (it lives in `ReadingController`). Hidden scenarios for this feature must slice `ReadingController` (or all controllers) and import `MeterService`; see the ADR consequences.
- **`LocalDate` as a `String` param.** Binding as `LocalDate` would rely on Spring's default formatter (locale-dependent without `@DateTimeFormat`) or `ISO.DATE`, which also accepts an offset; parsing a `String` strictly in the controller keeps the format exact and the 400 shape our own.
- **BigDecimal scale.** `1.5 + 2.25` serializes as `3.75`, `0` as `0`, `4` as `4`; a client comparing text would see scale differences. The spec says compare numerically.
- **Unit of non-electricity meters** (spec Open question 1): if the answer is to reject them, step 4 adds one type check after `meters.find`, plus a new problem type; the response shape does not change.
- **Shared in-memory state.** Readings live in the controller bean; tests use `@DirtiesContext` or unique meter ids.
- **ArchitectureTest:** no new bean, constructor injection only; already satisfied.
