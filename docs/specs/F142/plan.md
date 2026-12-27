# F142 plan: bounded input and storage limits

Spec: [spec.md](spec.md). Work items: [work-items.json](work-items.json).

## Modules that change

All in `com.example.meter`. No new package.

| File | WI | Change |
| --- | --- | --- |
| `MeterController.java` | WI-1 | `@Size(max = 64)` on `RegisterMeterRequest.id` |
| `ReadingController.java` | WI-1, WI-2 | WI-1: constraints on `Reading` (`meterId`, `takenAt`, `kwh`). WI-2: `maxReadings` constructor parameter, capacity check in `add` |
| `WithinCalendarRange.java`, `WithinCalendarRangeValidator.java` (new) | WI-1 | field-level `Instant` range constraint |
| `MeterService.java` | WI-2 | `maxMeters` constructor parameter, `register` under one lock with the 409, then 507, then put order |
| `StoreFullException.java` (new) | WI-2 | exception carrying what and limit |
| `MeterProblemHandler.java` | WI-2 | 507 `/problems/store-full` handler |
| `README.md` | WI-1, WI-2 | HTTP API rows: new 400 reasons (WI-1), 507 and the two properties (WI-2) |
| new tests `InputBoundsTest.java` (WI-1), `StoreLimitsTest.java` (WI-2) | | new files only; no existing test is edited |

## Ordered steps

### WI-1: input bounds (AC-F142-1..4)
1. Add `WithinCalendarRange` plus its validator. It treats null as valid, and its `@Target` includes `FIELD` and `RECORD_COMPONENT`.
2. Annotate `Reading`: `meterId` gets `@Size(max = 64)`, `takenAt` gets `@WithinCalendarRange`, and `kwh` gets `@DecimalMax("999999999999.999999") @Digits(integer = 12, fraction = 6)`.
3. Annotate `RegisterMeterRequest.id` with `@Size(max = 64)`.
4. Write tests in `InputBoundsTest` (`@WebMvcTest` + `@Import(MeterService.class)`). Cover `1e999999999`, `1e-999999999`, `1e2147483647`, 13 integer digits, 7 decimals, the 201 for `999999999999.999999`, 64/65 characters for both fields, and the four `takenAt` edge instants. After each rejected reading, assert that `GET /readings/count?meterId=` is unchanged. Give each test a time bound (`assertTimeoutPreemptively`, a few seconds), so a regression to an expanding check fails instead of hanging.
5. Update the README rows. Run `mvn -B -f app/pom.xml verify`.

### WI-2: capacity limits (AC-F142-5, AC-F142-6), after WI-1
1. Add `StoreFullException` and the 507 handler in `MeterProblemHandler` (same shape as the existing 409 handlers).
2. `MeterService`: add the constructor `@Value("${meter.limits.max-meters:1000}") int maxMeters` and a private lock. `register` does containsKey (409), then size check (507), then put.
3. `ReadingController`: add the constructor parameter `@Value("${meter.limits.max-readings:10000}") int maxReadings`. Inside the existing `writeLock` block, after the stored-reading branch, check the size before `add`.
4. Write tests in `StoreLimitsTest` with `@TestPropertySource(properties = {"meter.limits.max-meters=<small>", "meter.limits.max-readings=<small>"})`. The cached Spring context is shared, so each test needs its own context (distinct properties) or must account for prior state. Cover: 507 beyond the limit; 409 for a known id when full; 200 and 409 reposts when full; `DELETE` freeing room; a concurrent burst (for example 50 threads on an `ExecutorService` and a `CountDownLatch`) that stores exactly the limit; and both defaults (1000 and 10000) read with no property set.
5. Update README (507 on both POST rows, plus the two properties). Run verify.

## Risks

- **Overflow in `@Digits`.** A builder who drops `@DecimalMax` leaves `1e2147483647` accepted. The spec explains why both are needed, and the WI-1 test covers it.
- **Accidental expansion.** Any new log line or message that formats `kwh` with `toPlainString` before validation reopens the out-of-memory hole. `BigDecimal.toString()` (scientific) is safe. Review should look for it.
- **Existing tests.** `FieldValidationProblemTest` checks `errors[0]` for a negative `kwh`, a blank `meterId` and a missing `takenAt`. None of those inputs trips a new constraint (the new validator accepts null, `@Size` accepts `""`, and `-1` passes `@Digits` and `@DecimalMax`), so the error lists stay the same. `ReadingControllerTest` mocks `MeterService`, so the new constructor parameter does not touch it. If either breaks anyway, that is a protected change: stop and ask, do not edit the test.
- **Shared test context and the global limits.** All `@WebMvcTest` slices with the same configuration share one context. The existing suites store far fewer than 1000 meters or 10000 readings, but a later suite that loops many posts could hit 507. Hidden acceptance scenarios for AC-F142-5/6 will need their own property values.
- **Lock scope.** `MeterService.register` becomes serialised. That is fine at demo scale. `find` and `findAll` stay lock-free on the `ConcurrentHashMap`.
- **WI order.** Both work items edit `ReadingController.java` and `README.md`, so WI-2 depends on WI-1 to avoid merge conflicts.
