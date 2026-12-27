# F142 plan: bounded input and storage limits

Spec: [spec.md](spec.md). Work items: [work-items.json](work-items.json). ADRs: [proposed-bounded-input-constraints](../../adr/proposed-bounded-input-constraints.md), [proposed-reading-store-cap](../../adr/proposed-reading-store-cap.md).

## Modules that change

All files are in `com.example.meter`, and there is no new package.

| File | WI | Change |
| --- | --- | --- |
| `KwhBounds.java` (new) | WI-1 | constraint annotation + nested validator (12 integer digits, 30 decimal places, `long` arithmetic) |
| `TakenAtBounds.java` (new) | WI-1 | constraint annotation + nested validator (0000-01-01T00:00:00Z .. 9999-12-31T23:59:59Z inclusive) |
| `ReadingController.java` | WI-1, WI-2 | `Reading` constraints (WI-1); constructor `@Value` limit and cap check in `add` (WI-2) |
| `MeterController.java` | WI-1 | `@Size(max = 64)` on `RegisterMeterRequest.id` |
| `ReadingStoreFullException.java` (new) | WI-2 | the 507 exception |
| `MeterProblemHandler.java` | WI-2 | `@ExceptionHandler` -> 507 `/problems/store-full` |
| `application.properties` | WI-2 | `meter.limits.max-readings=10000` |
| `README.md` | WI-1, WI-2 | `POST /meters` / `POST /readings` error columns: length, digit and range limits, and 507 (the rows must keep the tokens `ReadmeHttpApiSectionTest` checks) |
| `BoundedInputTest.java` (new test) | WI-1 | AC-F142-1..4 |
| `ReadingStoreLimitTest.java` (new test) | WI-2 | AC-F142-5, with `@WebMvcTest(controllers = ReadingController.class, properties = "meter.limits.max-readings=3")` + `@Import(MeterService.class)` |

## Ordered steps

### WI-1: input bounds (AC-F142-1, -2, -3, -4)
1. Plan gate: check that the hidden AC-F115-1 scenario stays within 30 decimal places.
2. Add `KwhBounds` with the rule `max(0, (long) precision - scale) <= 12 && max(0, scale) <= 30`. Null is valid. The message gives no value.
3. Add `TakenAtBounds` with inclusive `MIN`/`MAX`. Null is valid.
4. Annotate `Reading.meterId` (`@Size(max = 64)`), `Reading.takenAt` (`@TakenAtBounds`), `Reading.kwh` (`@KwhBounds`) and `RegisterMeterRequest.id` (`@Size(max = 64)`).
5. Tests in `BoundedInputTest`:
   - `1e999999999`, `1e-999999999` and `1e2147483647`, each sent as a raw JSON number in the request body (not via a `double`), get 400 naming `kwh`, and the count stays the same.
   - `1000000000000` and a value with 31 decimal places get 400.
   - 12 integer digits with 30 decimal places gets 201 and the value round-trips.
   - A 65-character `id` and `meterId` get 400 naming the field. A 64-character id gets 201 on both endpoints.
   - `-0001-12-31T23:59:59Z` and `+10000-01-01T00:00:00Z` get 400 naming `takenAt`. Both bounds get 201.
   - Every assertion uses a fresh meter id, because the context is shared.
6. Update `README.md` and run `mvn -B -f app/pom.xml verify`.

### WI-2: reading store cap (AC-F142-5), after WI-1 has merged
1. Add the constructor parameter `@Value("${meter.limits.max-readings:10000}") int maxReadings`, which fails fast if it is negative, and the property line in `application.properties`.
2. In `add`, inside the existing `writeLock` block, on the "not stored" branch only: `if (readings.size() >= maxReadings) throw new ReadingStoreFullException(maxReadings)`.
3. Add `ReadingStoreFullException`, and a handler in `MeterProblemHandler` that returns 507, type `/problems/store-full`, title `Reading store full`, as `application/problem+json`.
4. Tests in `ReadingStoreLimitTest` (limit 3, with `@DirtiesContext` per method, because the store is shared state):
   - Filling the store gives 201 three times, then 507.
   - A repost of a stored reading gives 200. A different `kwh` on a stored key gives 409.
   - `DELETE /readings?meterId=` and then a new post gives 201.
   - The count never exceeds 3.
   - A concurrent burst of more than 3 distinct posts stores exactly 3.
5. Update `README.md` (POST /readings: 507 `/problems/store-full`), then run verify.

## Risks

- **Jackson parses before validation.** The design assumes Jackson 2.19 (Spring Boot 3.5) turns `1e2147483647` and `1e-999999999` into a `BigDecimal` without an error, because `new BigDecimal("1e2147483647")` has scale `-2147483647`, which is within `int`. If Jackson rejects one of them, the answer is 400 `malformed-request`, not `validation-failed` naming `kwh`. The WI-1 tests must post the literals as raw JSON to catch this. If it happens, the builder stops and reports it. The fix would be in `MeterProblemHandler`, outside WI-1's paths.
- **`@Digits` overflow.** `@Digits(integer = 12, fraction = 30)` computes `precision - scale` as `int` and accepts `1e2147483647`. That is why `KwhBounds` exists (ADR). A later "simplification" back to `@Digits` would reopen the bug, so the `1e2147483647` test guards it.
- **Shared app instance in the hidden scenarios.** With the default limit of 10000, other scenarios never hit the cap. A scenario for AC-F142-5 must set a small limit in its own context (`@WebMvcTest(properties = ...)` or `@TestPropertySource`). Constructor `@Value` works in a `@WebMvcTest` slice. A `@ConfigurationProperties` bean would not be picked up by `@WebMvcTest(ReadingController.class)` + `@Import(MeterService.class)` (see the ADR).
- **Messages.** No validator message may interpolate `${validatedValue}`. Rendering a value with a billion digits into the problem body is the exact attack being fixed.
- **Both WIs edit `ReadingController.java` and `README.md`.** WI-2 depends on WI-1 to avoid merge conflicts.
